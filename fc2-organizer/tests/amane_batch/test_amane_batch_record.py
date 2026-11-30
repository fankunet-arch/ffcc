"""V-RECORD（R6.1 §3）：原合同 ``record_is_legal``（逐字）+ §10.3.4 的 63 行表作为 oracle。"""

from __future__ import annotations

import dataclasses
import itertools
import re
from collections import UserString
from pathlib import Path

import pytest

from fc2_amane_batch.audit import (
    AggregateTerminal,
    CancelOutcome,
    CleanupTrigger,
    HostAttemptRecord,
    HostFailureKind,
    SubmissionState,
    TimestampRelation,
    record_is_legal,
)

CONTRACT = Path(__file__).resolve().parents[2] / "docs" / "specifications" / "PHASE6_C1_AMANE_BATCH_INTEGRATION_CONTRACT.md"
S_NAMES = {"NOT_ATTEMPTED": SubmissionState.SUBMISSION_NOT_ATTEMPTED, "UNKNOWN": SubmissionState.CREATION_UNKNOWN,
           "CONFIRMED": SubmissionState.CREATION_CONFIRMED}
YES = {"是": True, "否": False}


def table_rows():
    rows = []
    for line in CONTRACT.read_text(encoding="utf-8").splitlines():
        match = re.match(r"^\| (P\d\d) \| (\w+) \| (\w+) \| (\w+) \| (\w+) \| (是|否) \| (是|否) \| (是|否) \| (是|否) \| (是|否) \| (是|否) \|", line)
        if match:
            rows.append(match.groups())
    return rows


def table_keys():
    return {(S_NAMES[s], CleanupTrigger[t], CancelOutcome[c], AggregateTerminal[r], YES[cpa], YES[cf], YES[nt])
            for _id, s, t, c, r, cpa, cf, nt, *_rest in table_rows()}


def build(S, T, C, R, cpa, cf, nt, *, outcome=None, terminal_status=None, metadata_id=None, **overrides):
    confirmed = S is SubmissionState.CREATION_CONFIRMED
    values = dict(seq=3, engine_index=2, attempt_id="e2-a3", completion_seq=1, number="FC2-1234567",
                  host_task_id=11 if confirmed else None, outcome=outcome, terminal_status=terminal_status, submission=S,
                  cleanup_trigger=T, cancel=C, terminal=R, cancel_post_attempted=cpa, cancel_request_confirmed=cf,
                  nonterminal_observed=nt, begin_event=1, task_known_event=2 if confirmed else None,
                  cancel_event=3 if cpa else None, end_event=9, polls=1, requests=2, dropped_url_count=0,
                  display_title_diverged=False, timestamp_relation=TimestampRelation.INDETERMINATE,
                  metadata_id=metadata_id, elapsed_ms=1.5)
    values.update(overrides)
    record = object.__new__(HostAttemptRecord)
    for name, value in values.items():
        object.__setattr__(record, name, value)
    return record


def accepted_with_some_filler(S, T, C, R, cpa, cf, nt):
    for outcome in (None, *HostFailureKind):
        for terminal_status in (None, "done", "failed"):
            for metadata_id in (None, 5):
                if record_is_legal(build(S, T, C, R, cpa, cf, nt, outcome=outcome, terminal_status=terminal_status,
                                         metadata_id=metadata_id)):
                    return True
    return False


def test_the_table_has_63_rows_and_its_counters_match_the_ledger_formulas():
    rows = table_rows()
    assert len(rows) == 63
    uncertain = {c for c in CancelOutcome if c.name.startswith("UNCERTAIN_")}
    for _id, s, t, c, _r, _cpa, _cf, _nt, abandoned, uncertain_col, unknown in rows:
        assert YES[abandoned] == (t != "NONE" and s != "NOT_ATTEMPTED"), _id
        assert YES[uncertain_col] == (CancelOutcome[c] in uncertain), _id
        assert YES[unknown] == (s == "UNKNOWN"), _id


def test_predicate_accepts_exactly_the_table_over_all_7680_base_combinations():
    table = table_keys()
    accepted = set()
    combos = 0
    for S, T, C, R, cpa, cf, nt in itertools.product(S_NAMES.values(), CleanupTrigger, CancelOutcome, AggregateTerminal,
                                                     (False, True), (False, True), (False, True)):
        combos += 1
        if accepted_with_some_filler(S, T, C, R, cpa, cf, nt):
            accepted.add((S, T, C, R, cpa, cf, nt))
    assert combos == 7680
    assert accepted == table, {"over": sorted(map(str, accepted - table))[:5], "under": sorted(map(str, table - accepted))[:5]}


def test_transient_attempted_state_is_never_legal():
    for T, C, R in itertools.product(CleanupTrigger, CancelOutcome, AggregateTerminal):
        assert not record_is_legal(build(SubmissionState.SUBMISSION_ATTEMPTED, T, C, R, False, False, False))


_S, _T, _C, _R = SubmissionState, CleanupTrigger, CancelOutcome, AggregateTerminal
GOOD_CANCEL = dict(S=_S.CREATION_CONFIRMED, T=_T.CALLER_CANCEL, C=_C.TERMINAL_FAILED_OBSERVED, R=_R.CANCELLED, cpa=True,
                   cf=True, nt=False)


@pytest.mark.parametrize("name, args, overrides", [
    ("CX1 CALLER_CANCEL + RAISED", dict(GOOD_CANCEL, R=_R.RAISED), dict(terminal_status="failed")),
    ("CX2 INTERNAL_ERROR + CANCELLED", dict(GOOD_CANCEL, T=_T.INTERNAL_ERROR), dict(terminal_status="failed")),
    ("CX5 CONFIRMED without H4", GOOD_CANCEL, dict(terminal_status="failed", task_known_event=None)),
    ("CX6 UNKNOWN + DEADLINE", dict(S=_S.CREATION_UNKNOWN, T=_T.DEADLINE, C=_C.UNCERTAIN_SUBMISSION_UNRESOLVED,
                                    R=_R.FAILED, cpa=False, cf=False, nt=False), dict(outcome=HostFailureKind.HOST_DEADLINE)),
    ("CX7 UNKNOWN + T=NONE hides uncertainty", dict(S=_S.CREATION_UNKNOWN, T=_T.NONE, C=_C.NOT_APPLICABLE, R=_R.FAILED,
                                                    cpa=False, cf=False, nt=False), dict(outcome=HostFailureKind.HOST_TIMEOUT)),
    ("CX8 CONFIRMED + NOTHING_TO_CANCEL hides an orphan", dict(GOOD_CANCEL, C=_C.NOTHING_TO_CANCEL, cpa=False, cf=False),
     dict(cancel_event=None)),
    ("CX10 TERMINAL_FAILED + status done", GOOD_CANCEL, dict(terminal_status="done")),
    ("CX14 attempt_id does not match seq", GOOD_CANCEL, dict(terminal_status="failed", attempt_id="e2-a4")),
    ("CX18 elapsed NaN", GOOD_CANCEL, dict(terminal_status="failed", elapsed_ms=float("nan"))),
    ("CX19 empty number", GOOD_CANCEL, dict(terminal_status="failed", number="")),
    ("x-01 UserString terminal status", GOOD_CANCEL, dict(terminal_status=UserString("failed"))),
    ("bool for an int", GOOD_CANCEL, dict(terminal_status="failed", seq=True)),
    ("non-bool flag", dict(GOOD_CANCEL, cpa=1), dict(terminal_status="failed")),
    ("string stand-in enum", dict(GOOD_CANCEL, C="terminal_failed_observed"), dict(terminal_status="failed")),
])
def test_named_counterexamples_are_rejected(name, args, overrides):
    S, T, C, R, cpa, cf, nt = (args[k] for k in ("S", "T", "C", "R", "cpa", "cf", "nt"))
    assert record_is_legal(build(**dict(zip("STCR", (S, T, C, R))), cpa=cpa, cf=cf, nt=nt, **overrides)) is False, name


def test_the_good_cancel_record_is_legal_so_the_counterexamples_are_not_vacuous():
    assert record_is_legal(build(**GOOD_CANCEL, terminal_status="failed")) is True


def test_predicate_is_total_and_never_raises():
    rogue = object.__new__(SubmissionState)
    good = build(**GOOD_CANCEL, terminal_status="failed")
    assert record_is_legal(None) is False
    assert record_is_legal(object()) is False
    assert record_is_legal(object.__new__(HostAttemptRecord)) is False      # 未初始化的 slots 实例
    forged = build(**dict(GOOD_CANCEL, S=rogue), terminal_status="failed")
    assert record_is_legal(forged) is False
    huge = 10 ** 5000                                   # str(huge) 会触发解释器的位数上限：直接构造十进制文本
    consistent_id = "e2-a1" + "0" * 5000
    assert record_is_legal(build(**GOOD_CANCEL, terminal_status="failed", seq=huge, attempt_id=consistent_id)) is True
    assert record_is_legal(build(**GOOD_CANCEL, terminal_status="failed", seq=huge, attempt_id="e2-a1")) is False


def test_construction_refuses_an_illegal_record_with_a_fixed_message():
    from fc2_amane_batch.errors import AmaneBatchContractError
    with pytest.raises(AmaneBatchContractError) as raised:
        HostAttemptRecord(**{f.name: getattr(build(**GOOD_CANCEL, terminal_status="done"), f.name)
                             for f in dataclasses.fields(HostAttemptRecord)})
    assert str(raised.value) == "illegal HostAttemptRecord"
