"""G0: compare original record_is_legal (extracted verbatim from the frozen contract) with
Design-R6 section 3.4 ten rules (implemented literally) on the 7680 base combinations plus
a set of named field-level counterexamples."""
import re, sys, itertools, dataclasses

CONTRACT = sys.argv[1]
src = open(CONTRACT, encoding="utf-8").read()
blocks = re.findall(r"```python gate:(\w+)\n(.*?)```", src, re.S)
ns = {}
for name, code in blocks:
    if name in ("host_attempt_record_types", "record_is_legal"):
        exec(code, ns)
HAR = ns["HostAttemptRecord"]; orig = ns["record_is_legal"]
SS, TT, CC, RR, FK, TR = (ns[k] for k in ("SubmissionState", "CleanupTrigger", "CancelOutcome", "AggregateTerminal", "HostFailureKind", "TimestampRelation"))

def member(x, E):
    return any(x is m for m in E)

def r6(r):
    """Design-R6 section 3.4, rules 1..10, read literally."""
    try:
        if type(r) is not HAR:
            return False
        # 1 exact types
        for f in ("seq", "engine_index", "completion_seq", "polls", "requests", "dropped_url_count", "begin_event", "end_event"):
            if type(getattr(r, f)) is not int:
                return False
        for f in ("cancel_post_attempted", "cancel_request_confirmed", "nonterminal_observed", "display_title_diverged"):
            if type(getattr(r, f)) is not bool:
                return False
        for f in ("number", "attempt_id"):
            if type(getattr(r, f)) is not str:
                return False
        for f in ("host_task_id", "task_known_event", "cancel_event", "metadata_id"):
            v = getattr(r, f)
            if not (v is None or type(v) is int):
                return False
        if not (r.terminal_status is None or type(r.terminal_status) is str):
            return False
        if type(r.elapsed_ms) not in (int, float):
            return False
        if not (member(r.submission, SS) and member(r.cleanup_trigger, TT) and member(r.cancel, CC) and member(r.terminal, RR) and member(r.timestamp_relation, TR)):
            return False
        if not (r.outcome is None or member(r.outcome, FK)):
            return False
        if not (r.seq >= 1 and r.completion_seq >= 1 and r.polls >= 0 and r.requests >= 0 and r.dropped_url_count >= 0):
            return False
        S, T, C, R = r.submission, r.cleanup_trigger, r.cancel, r.terminal
        cpa, cf, nt = r.cancel_post_attempted, r.cancel_request_confirmed, r.nonterminal_observed
        # 2
        if S is SS.SUBMISSION_ATTEMPTED:
            return False
        # 3
        if (r.host_task_id is not None) != (S is SS.CREATION_CONFIRMED):
            return False
        # 4
        if (T is TT.NONE) != (C is CC.NOT_APPLICABLE):
            return False
        # 5
        if S is SS.SUBMISSION_NOT_ATTEMPTED and not (C in (CC.NOT_APPLICABLE, CC.NOTHING_TO_CANCEL) and cpa is False):
            return False
        # 6
        if S is SS.CREATION_UNKNOWN and T is not TT.NONE and not (C is CC.UNCERTAIN_SUBMISSION_UNRESOLVED and cpa is False):
            return False
        # 7
        if R is RR.SUCCESS and not (r.outcome is None and T is TT.NONE and S is SS.CREATION_CONFIRMED and r.terminal_status == "done" and r.metadata_id is not None):
            return False
        # 8
        if R is RR.FAILED and r.outcome is None:
            return False
        if R in (RR.RAISED, RR.CANCELLED) and T not in (TT.CALLER_CANCEL, TT.INTERNAL_ERROR, TT.FATAL_BASEEXCEPTION):
            return False
        # 9
        if cf and not cpa: return False
        if nt and not cf: return False
        if C in (CC.TERMINAL_FAILED_OBSERVED, CC.TERMINAL_DONE_OBSERVED, CC.UNCERTAIN_NOT_TERMINAL, CC.UNCERTAIN_OBSERVATION_FAILED) and not cf:
            return False
        if C is CC.UNCERTAIN_NO_RESPONSE and not (cpa and not cf):
            return False
        # 10
        if not (r.begin_event < r.end_event): return False
        for e in (r.task_known_event, r.cancel_event):
            if e is not None and not (r.begin_event < e < r.end_event):
                return False
        if r.task_known_event is not None and r.cancel_event is not None and not (r.task_known_event < r.cancel_event):
            return False
        return True
    except Exception:
        return "CRASH"

def outcome_for(T, R, C):
    if R is not RR.FAILED:
        return None
    return {TT.NONE: FK.HOST_TASK_FAILED, TT.DEADLINE: FK.HOST_DEADLINE, TT.ECHO_MISMATCH: FK.HOST_SCHEMA_INVALID,
            TT.SUBMISSION_UNRESOLVED: FK.HOST_TIMEOUT,
            TT.OBSERVATION_FAILURE: (FK.HOST_TASK_VANISHED if C is CC.UNCERTAIN_TASK_VANISHED else FK.HOST_SERVER_ERROR)}.get(T, FK.HOST_TIMEOUT)

def make(S, T, C, R, cpa, cf, nt, **over):
    conf = S is SS.CREATION_CONFIRMED
    ts = None
    if T is TT.NONE and conf:
        ts = "failed" if (R is RR.FAILED) else "done"
    elif C is CC.TERMINAL_FAILED_OBSERVED: ts = "failed"
    elif C is CC.TERMINAL_DONE_OBSERVED: ts = "done"
    kw = dict(seq=1, engine_index=1, attempt_id="e1-a1", completion_seq=1, number="FC2-PPV-1234567",
              host_task_id=7 if conf else None, outcome=outcome_for(T, R, C), terminal_status=ts,
              submission=S, cleanup_trigger=T, cancel=C, terminal=R,
              cancel_post_attempted=cpa, cancel_request_confirmed=cf, nonterminal_observed=nt,
              begin_event=1, task_known_event=2 if conf else None, cancel_event=3 if cpa else None, end_event=10,
              polls=0, requests=1, dropped_url_count=0, display_title_diverged=False,
              timestamp_relation=TR.INDETERMINATE, metadata_id=5 if R is RR.SUCCESS else None, elapsed_ms=1.0)
    kw.update(over)
    obj = object.__new__(HAR)
    for k, v in kw.items():
        object.__setattr__(obj, k, v)
    return obj

S_vals = [SS.SUBMISSION_NOT_ATTEMPTED, SS.CREATION_CONFIRMED, SS.CREATION_UNKNOWN]
both = r6only = origonly = 0
r6_extra = []
orig_rows = []
for S, T, C, R, cpa, cf, nt in itertools.product(S_vals, list(TT), list(CC), list(RR), (False, True), (False, True), (False, True)):
    rec = make(S, T, C, R, cpa, cf, nt)
    a, b = orig(rec), r6(rec)
    if a is True: orig_rows.append((S, T, C, R, cpa, cf, nt))
    if a is True and b is True: both += 1
    elif a is True and b is not True: origonly += 1; print("R6 REJECTS ORIGINAL-LEGAL:", S.name, T.name, C.name, R.name, cpa, cf, nt, b)
    elif b is True: r6only += 1; r6_extra.append((S.name, T.name, C.name, R.name, cpa, cf, nt))
print("original accepted:", len(orig_rows), " both:", both, " orig-only:", origonly, " r6-only (over-acceptance):", r6only)
for row in r6_extra[:0]:
    print(row)

def show(label, rec):
    print(f"{label:70s} orig={orig(rec)!s:5s} r6={r6(rec)!s:5s}")

C_, U_, N_ = SS.CREATION_CONFIRMED, SS.CREATION_UNKNOWN, SS.SUBMISSION_NOT_ATTEMPTED
print("--- named counterexamples ---")
show("CX1 CALLER_CANCEL + RAISED (confirmed, cleanup NO_RESPONSE)", make(C_, TT.CALLER_CANCEL, CC.UNCERTAIN_NO_RESPONSE, RR.RAISED, True, False, False))
show("CX2 INTERNAL_ERROR + CANCELLED", make(C_, TT.INTERNAL_ERROR, CC.UNCERTAIN_NO_RESPONSE, RR.CANCELLED, True, False, False))
show("CX3 FATAL + CANCELLED (unknown)", make(U_, TT.FATAL_BASEEXCEPTION, CC.UNCERTAIN_SUBMISSION_UNRESOLVED, RR.CANCELLED, False, False, False))
show("CX4 CALLER_CANCEL + FAILED(HOST_TIMEOUT)", make(C_, TT.CALLER_CANCEL, CC.UNCERTAIN_NO_RESPONSE, RR.FAILED, True, False, False, outcome=FK.HOST_TIMEOUT))
show("CX5 CONFIRMED but task_known_event None (missing H4)", make(C_, TT.NONE, CC.NOT_APPLICABLE, RR.SUCCESS, False, False, False, task_known_event=None))
show("CX6 UNKNOWN + DEADLINE", make(U_, TT.DEADLINE, CC.UNCERTAIN_SUBMISSION_UNRESOLVED, RR.FAILED, False, False, False, outcome=FK.HOST_DEADLINE))
show("CX7 UNKNOWN + T=NONE + NOT_APPLICABLE + FAILED (uncertainty hidden)", make(U_, TT.NONE, CC.NOT_APPLICABLE, RR.FAILED, False, False, False, outcome=FK.HOST_TIMEOUT))
show("CX8 CONFIRMED + CALLER_CANCEL + NOTHING_TO_CANCEL (orphan hidden)", make(C_, TT.CALLER_CANCEL, CC.NOTHING_TO_CANCEL, RR.CANCELLED, False, False, False))
show("CX9 CONFIRMED + FATAL + TERMINAL_DONE_OBSERVED", make(C_, TT.FATAL_BASEEXCEPTION, CC.TERMINAL_DONE_OBSERVED, RR.RAISED, True, True, False))
show("CX10 TERMINAL_FAILED_OBSERVED + terminal_status='done'", make(C_, TT.DEADLINE, CC.TERMINAL_FAILED_OBSERVED, RR.FAILED, True, True, False, outcome=FK.HOST_DEADLINE, terminal_status="done"))
show("CX11 DEADLINE + outcome HOST_TASK_FAILED", make(C_, TT.DEADLINE, CC.UNCERTAIN_NO_RESPONSE, RR.FAILED, True, False, False, outcome=FK.HOST_TASK_FAILED))
show("CX12 CANCELLED with outcome set", make(C_, TT.CALLER_CANCEL, CC.UNCERTAIN_NO_RESPONSE, RR.CANCELLED, True, False, False, outcome=FK.HOST_TIMEOUT))
show("CX13 cpa=True but cancel_event None", make(C_, TT.DEADLINE, CC.UNCERTAIN_NO_RESPONSE, RR.FAILED, True, False, False, cancel_event=None))
show("CX14 attempt_id inconsistent with seq", make(C_, TT.NONE, CC.NOT_APPLICABLE, RR.SUCCESS, False, False, False, attempt_id="e9-a9"))
show("CX15 CLEANUP_INTERRUPTED with T=DEADLINE", make(C_, TT.DEADLINE, CC.UNCERTAIN_CLEANUP_INTERRUPTED, RR.FAILED, True, False, False, outcome=FK.HOST_DEADLINE))
show("CX16 NOT_ATTEMPTED + T=NONE + FAILED", make(N_, TT.NONE, CC.NOT_APPLICABLE, RR.FAILED, False, False, False, outcome=FK.HOST_TIMEOUT))
show("CX17 CONFIRMED + SUBMISSION_UNRESOLVED", make(C_, TT.SUBMISSION_UNRESOLVED, CC.UNCERTAIN_NO_RESPONSE, RR.FAILED, True, False, False, outcome=FK.HOST_TIMEOUT))
show("CX18 elapsed_ms = NaN", make(C_, TT.NONE, CC.NOT_APPLICABLE, RR.SUCCESS, False, False, False, elapsed_ms=float("nan")))
show("CX19 number = '' ", make(C_, TT.NONE, CC.NOT_APPLICABLE, RR.SUCCESS, False, False, False, number=""))
show("CX20 UNKNOWN with metadata_id/task_known_event set", make(U_, TT.SUBMISSION_UNRESOLVED, CC.UNCERTAIN_SUBMISSION_UNRESOLVED, RR.FAILED, False, False, False, outcome=FK.HOST_TIMEOUT, task_known_event=2, metadata_id=5))
show("CX21 uninitialised slots instance", object.__new__(HAR))
show("CX22 P27-like TASK_VANISHED w/o cancel but T=CALLER_CANCEL", make(C_, TT.CALLER_CANCEL, CC.UNCERTAIN_TASK_VANISHED, RR.CANCELLED, False, False, False))
