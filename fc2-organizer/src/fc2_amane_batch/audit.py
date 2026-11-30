"""审计模型（原合同 §10.3.1 / §20.5；R6.1 §3 / §6）：记录类型、唯一规范谓词 ``record_is_legal``、审计快照与账本。

前两段（类型与谓词）逐字取自原合同的 gate 代码块；``tests/amane_batch/test_amane_batch_verbatim.py`` 以 AST 比对守卫逐字一致。
"""

import dataclasses
import enum

from fc2_amane_batch.config import MAX_AUDIT_RECORDS
from fc2_amane_batch.errors import AmaneBatchContractError

__all__ = [
    "HostFailureKind", "SubmissionState", "CleanupTrigger", "CancelOutcome", "AggregateTerminal", "TimestampRelation",
    "HostAttemptRecord", "record_is_legal", "InFlightPhase", "AmaneHostAuditSnapshot",
]


class HostFailureKind(enum.Enum):                       # 第 12.1 节：19 个成员；value = 去掉 HOST_ 前缀的小写
    HOST_TIMEOUT = "timeout"
    HOST_CONNECTION = "connection"
    HOST_NETWORK = "network"
    HOST_AUTH_REJECTED = "auth_rejected"
    HOST_RATE_LIMITED = "rate_limited"
    HOST_SERVER_ERROR = "server_error"
    HOST_HTTP_UNEXPECTED = "http_unexpected"
    HOST_RESPONSE_TOO_LARGE = "response_too_large"
    HOST_RESPONSE_TOO_COMPLEX = "response_too_complex"
    HOST_SCHEMA_INVALID = "schema_invalid"
    HOST_TASK_VANISHED = "task_vanished"
    HOST_TASK_FAILED = "task_failed"
    HOST_DEADLINE = "deadline"
    HOST_RESULT_INVALID = "result_invalid"
    HOST_ATTRIBUTION_FOREIGN = "attribution_foreign"
    HOST_METADATA_MISSING = "metadata_missing"
    HOST_METADATA_NUMBER_MISMATCH = "metadata_number_mismatch"
    HOST_METADATA_CONTRACT = "metadata_contract"
    HOST_METADATA_BELOW_MINIMUM = "metadata_below_minimum"


class SubmissionState(enum.Enum):                       # 第 9.2 节
    SUBMISSION_NOT_ATTEMPTED = "not_attempted"
    SUBMISSION_ATTEMPTED = "attempted"                  # 仅瞬态；终态记录不得使用
    CREATION_CONFIRMED = "confirmed"
    CREATION_UNKNOWN = "unknown"


class CleanupTrigger(enum.Enum):                        # 第 10.3 节：终态的决定性触发
    NONE = "none"
    CALLER_CANCEL = "caller_cancel"
    DEADLINE = "deadline"
    OBSERVATION_FAILURE = "observation_failure"
    ECHO_MISMATCH = "echo_mismatch"
    SUBMISSION_UNRESOLVED = "submission_unresolved"
    INTERNAL_ERROR = "internal_error"
    FATAL_BASEEXCEPTION = "fatal_baseexception"


class CancelOutcome(enum.Enum):                         # 第 10.3 节：10 个成员（无任何断言“执行已停止”的成员）
    NOT_APPLICABLE = "not_applicable"
    NOTHING_TO_CANCEL = "nothing_to_cancel"
    TERMINAL_FAILED_OBSERVED = "terminal_failed_observed"
    TERMINAL_DONE_OBSERVED = "terminal_done_observed"
    UNCERTAIN_NO_RESPONSE = "uncertain_no_response"                 # 取消请求本身从未得到有效确认
    UNCERTAIN_NOT_TERMINAL = "uncertain_not_terminal"               # 取消已确认，且观察到过 queued/running，预算耗尽时仍非终态
    UNCERTAIN_OBSERVATION_FAILED = "uncertain_observation_failed"   # 取消已确认，但确认之后没有任何一次成功的状态观察
    UNCERTAIN_SUBMISSION_UNRESOLVED = "uncertain_submission_unresolved"
    UNCERTAIN_TASK_VANISHED = "uncertain_task_vanished"
    UNCERTAIN_CLEANUP_INTERRUPTED = "uncertain_cleanup_interrupted"


class AggregateTerminal(enum.Enum):
    SUCCESS = "success"
    FAILED = "failed"
    RAISED = "raised"
    CANCELLED = "cancelled"


class TimestampRelation(enum.Enum):                     # 第 11.3.4 节：仅两个时间戳字符串的比较标签
    UPDATED_NOT_AFTER_FINISHED = "updated_not_after_finished"
    UPDATED_AFTER_FINISHED = "updated_after_finished"
    INDETERMINATE = "indeterminate"


@dataclasses.dataclass(frozen=True, slots=True)
class HostAttemptRecord:                                # 唯一定义；__post_init__ 调用第 10.3.1 节的 record_is_legal
    seq: int
    engine_index: int
    attempt_id: str
    completion_seq: int                                 # 完成序号（稠密 1..completed），第 20.5 节
    number: str
    host_task_id: "int | None"
    outcome: "HostFailureKind | None"
    terminal_status: "str | None"                       # "done" | "failed" | None
    submission: SubmissionState
    cleanup_trigger: CleanupTrigger
    cancel: CancelOutcome
    terminal: AggregateTerminal
    cancel_post_attempted: bool                         # L1 见证（自报告）
    cancel_request_confirmed: bool                      # 取消请求得到有效 200 响应（自报告）
    nonterminal_observed: bool                          # 取消确认之后观察到 queued / running（自报告）
    begin_event: int
    task_known_event: "int | None"
    cancel_event: "int | None"
    end_event: int
    polls: int
    requests: int
    dropped_url_count: int
    display_title_diverged: bool
    timestamp_relation: TimestampRelation
    metadata_id: "int | None"
    elapsed_ms: float

    def __post_init__(self):
        if not record_is_legal(self):
            raise AmaneBatchContractError("illegal HostAttemptRecord")


def record_is_legal(r):
    """HostAttemptRecord 合法性的唯一规范谓词。只接受上面真实枚举与严格类型；对**任意**输入（None、错误对象、未初始化实例、鸭子类型、
    用 object.__new__(枚举类) 伪造的“同类型但非声明成员”的对象、超大整数）都返回 bool，绝不抛出 AttributeError / KeyError / TypeError / ValueError，
    也不在任何输出里回显字段内容（调用方 __post_init__ 只抛出固定文本）。"""
    SS, TT, CC, RR, FK = SubmissionState, CleanupTrigger, CancelOutcome, AggregateTerminal, HostFailureKind

    def member(x, E):                                    # 封闭成员检查：按**身份**对照声明的成员；从不读取 x 的属性、不对 x 求哈希、不把 x 当映射键
        for m in E:
            if x is m:
                return True
        return False

    def dec(n):                                          # n >= 0 的十进制文本，纯算术（解释器的 int→str 位数上限不适用，也不降低合法 seq 范围）
        parts = []
        while n:
            n, rem = divmod(n, 10 ** 18)
            parts.append(rem)
        if not parts:
            return "0"
        return str(parts[-1]) + "".join("%018d" % p for p in reversed(parts[:-1]))

    def id_matches(aid, e, s):                           # aid == "e%d-a%d" % (e, s)，不经过会触发位数上限的十进制格式化
        head, sep, tail = aid[1:].partition("-a")
        if not (aid[:1] == "e" and sep and head.isascii() and head.isdigit() and tail.isascii() and tail.isdigit()):
            return False
        for n, txt in ((e, head), (s, tail)):
            b = n.bit_length()                           # 位数过滤：digits(n) 必在 [(b-1)*log10(2), b*log10(2)] 附近，长度不符立即拒绝，不做任何转换
            if not ((b - 1) * 30103 // 100000 <= len(txt) <= b * 30103 // 100000 + 1):
                return False
            if dec(n) != txt:
                return False
        return True

    # ---- 0. 对象层：只有真实的冻结 slots 数据类实例（子类、鸭子类型、None 一律拒绝）；字段必须全部已初始化
    if type(r) is not HostAttemptRecord:
        return False
    for _name in HostAttemptRecord.__dataclass_fields__:
        if not hasattr(r, _name):                         # 未初始化的 slots 实例：缺属性 ⇒ 拒绝，不让 AttributeError 逃出
            return False

    def is_int(x, lo):                                   # int（排除 bool）且 >= lo
        return type(x) is int and x >= lo

    def opt_int(x, lo):
        return x is None or is_int(x, lo)

    # ---- 1. 类型层：枚举必须是真实枚举成员（字符串替身、外来枚举、未知值一律拒绝）
    S, T, C, R = r.submission, r.cleanup_trigger, r.cancel, r.terminal
    if not (member(S, SS) and member(T, TT) and member(C, CC) and member(R, RR) and member(r.timestamp_relation, TimestampRelation)):
        return False                                      # 必须是声明的成员（identity）；exact type 不够：object.__new__(SubmissionState) 同类型但不是成员
    if not (r.outcome is None or member(r.outcome, FK)):
        return False
    for flag in (r.cancel_post_attempted, r.cancel_request_confirmed, r.nonterminal_observed, r.display_title_diverged):
        if type(flag) is not bool:                        # 0 / 1 / "x" 都不是 bool
            return False
    if not (type(r.number) is str and r.number and type(r.attempt_id) is str):
        return False
    if not (is_int(r.seq, 1) and is_int(r.engine_index, 1) and is_int(r.completion_seq, 1) and id_matches(r.attempt_id, r.engine_index, r.seq)):
        return False
    if not (is_int(r.polls, 0) and is_int(r.requests, 0) and is_int(r.dropped_url_count, 0)):
        return False
    if not (type(r.elapsed_ms) in (int, float) and r.elapsed_ms >= 0 and r.elapsed_ms == r.elapsed_ms and r.elapsed_ms != float("inf")):
        return False
    if not (opt_int(r.host_task_id, 1) and opt_int(r.metadata_id, 1) and opt_int(r.task_known_event, 1) and opt_int(r.cancel_event, 1)):
        return False
    if not (r.terminal_status is None or (type(r.terminal_status) is str and r.terminal_status in ("done", "failed"))):
        return False                                      # 严格 str：UserString 等“比较行为像 str”的可变对象一律拒绝（x-01）
    if S is SS.SUBMISSION_ATTEMPTED:                      # 瞬态；终态记录不得使用
        return False
    # ---- 2. 事件
    if not (is_int(r.begin_event, 1) and is_int(r.end_event, 1) and r.begin_event < r.end_event):
        return False
    # ---- 3. T -> R（终态由决定性触发唯一确定）与 outcome 的类型一致性
    allowed_R = {TT.NONE: (RR.SUCCESS, RR.FAILED), TT.CALLER_CANCEL: (RR.CANCELLED,), TT.FATAL_BASEEXCEPTION: (RR.RAISED,),
                 TT.INTERNAL_ERROR: (RR.RAISED,), TT.DEADLINE: (RR.FAILED,), TT.OBSERVATION_FAILURE: (RR.FAILED,),
                 TT.ECHO_MISMATCH: (RR.FAILED,), TT.SUBMISSION_UNRESOLVED: (RR.FAILED,)}
    if R not in allowed_R[T]:
        return False
    transport = (FK.HOST_TIMEOUT, FK.HOST_CONNECTION, FK.HOST_NETWORK, FK.HOST_AUTH_REJECTED, FK.HOST_RATE_LIMITED, FK.HOST_SERVER_ERROR,
                 FK.HOST_HTTP_UNEXPECTED, FK.HOST_RESPONSE_TOO_LARGE, FK.HOST_RESPONSE_TOO_COMPLEX, FK.HOST_SCHEMA_INVALID)
    allowed_outcome = {TT.NONE: transport + (FK.HOST_TASK_FAILED, FK.HOST_RESULT_INVALID, FK.HOST_ATTRIBUTION_FOREIGN, FK.HOST_METADATA_MISSING,
                                             FK.HOST_METADATA_NUMBER_MISMATCH, FK.HOST_METADATA_CONTRACT, FK.HOST_METADATA_BELOW_MINIMUM),
                       TT.SUBMISSION_UNRESOLVED: transport, TT.OBSERVATION_FAILURE: transport + (FK.HOST_TASK_VANISHED,),
                       TT.ECHO_MISMATCH: (FK.HOST_SCHEMA_INVALID,), TT.DEADLINE: (FK.HOST_DEADLINE,)}
    if R is RR.FAILED:
        if r.outcome is None or r.outcome not in allowed_outcome[T]:
            return False
    elif r.outcome is not None:
        return False
    if (C is CC.NOT_APPLICABLE) != (T is TT.NONE):        # NOT_APPLICABLE <=> 未触发清理
        return False
    # ---- 4. 不同提交状态下的字段
    no_cancel_witness = (not r.cancel_post_attempted and not r.cancel_request_confirmed and not r.nonterminal_observed and r.cancel_event is None)
    if S is SS.SUBMISSION_NOT_ATTEMPTED:
        return (r.host_task_id is None and r.task_known_event is None and no_cancel_witness and r.terminal_status is None and r.metadata_id is None
                and T in (TT.CALLER_CANCEL, TT.INTERNAL_ERROR, TT.FATAL_BASEEXCEPTION) and C is CC.NOTHING_TO_CANCEL)
    if S is SS.CREATION_UNKNOWN:
        return (r.host_task_id is None and r.task_known_event is None and no_cancel_witness and r.terminal_status is None and r.metadata_id is None
                and T in (TT.SUBMISSION_UNRESOLVED, TT.CALLER_CANCEL, TT.INTERNAL_ERROR, TT.FATAL_BASEEXCEPTION)
                and C is CC.UNCERTAIN_SUBMISSION_UNRESOLVED)
    # ---- 5. CREATION_CONFIRMED：H4 事件、任务 id
    if not (is_int(r.host_task_id, 1) and is_int(r.task_known_event, 1) and r.begin_event < r.task_known_event < r.end_event):
        return False
    if T is TT.SUBMISSION_UNRESOLVED:
        return False
    if R is RR.SUCCESS and r.metadata_id is None:
        return False
    if T is TT.NONE:                                      # 正常路径：不发取消；terminal_status 与 outcome 对应
        if not (C is CC.NOT_APPLICABLE and no_cancel_witness):
            return False
        task_failed = (R is RR.FAILED and r.outcome is FK.HOST_TASK_FAILED)
        return r.terminal_status == ("failed" if task_failed else "done")
    # ---- 6. 清理路径（T != NONE）
    if C in (CC.NOT_APPLICABLE, CC.NOTHING_TO_CANCEL, CC.UNCERTAIN_SUBMISSION_UNRESOLVED):
        return False
    if r.cancel_request_confirmed and not r.cancel_post_attempted:
        return False
    if r.nonterminal_observed and not r.cancel_request_confirmed:
        return False
    if r.cancel_post_attempted:                           # L1 见证：尝试发送取消请求
        if not (is_int(r.cancel_event, 1) and r.task_known_event < r.cancel_event < r.end_event):
            return False
    else:
        if r.cancel_event is not None or C not in (CC.UNCERTAIN_CLEANUP_INTERRUPTED, CC.UNCERTAIN_TASK_VANISHED):
            return False                                  # 其余 C 都以取消尝试为前提
        if C is CC.UNCERTAIN_TASK_VANISHED and T is not TT.OBSERVATION_FAILURE:
            return False                                  # 未发取消而得 404：只来自观察失败
    if (r.outcome is FK.HOST_TASK_VANISHED) != (C is CC.UNCERTAIN_TASK_VANISHED and not r.cancel_post_attempted):
        return False                                      # 观察得 404（未发取消）⇔ outcome = TASK_VANISHED
    # 取消结果与“确认 / 观察”见证的对应（R5-06）
    if C is CC.UNCERTAIN_NO_RESPONSE and (r.cancel_request_confirmed or r.nonterminal_observed):
        return False                                      # 取消请求从未得到有效确认
    if C is CC.UNCERTAIN_NOT_TERMINAL and not (r.cancel_request_confirmed and r.nonterminal_observed):
        return False                                      # 必须确认过取消，且观察到过非终态
    if C is CC.UNCERTAIN_OBSERVATION_FAILED and not (r.cancel_request_confirmed and not r.nonterminal_observed):
        return False                                      # 确认之后一次成功观察都没有
    if C in (CC.TERMINAL_FAILED_OBSERVED, CC.TERMINAL_DONE_OBSERVED) and not r.cancel_request_confirmed:
        return False                                      # 终态只能在确认取消之后经观察得到
    if C is CC.UNCERTAIN_TASK_VANISHED and r.cancel_post_attempted and not r.cancel_request_confirmed:
        return False                                      # 取消响应 missing>=1 或确认后观察 404
    if C is CC.UNCERTAIN_CLEANUP_INTERRUPTED and T not in (TT.CALLER_CANCEL, TT.FATAL_BASEEXCEPTION):
        return False                                      # 清理只会被二次取消或致命异常打断，它们取代 T
    if T is TT.FATAL_BASEEXCEPTION and C is not CC.UNCERTAIN_CLEANUP_INTERRUPTED:
        return False                                      # 致命异常：不做清理 I/O，不会观察到终态
    expected_status = {CC.TERMINAL_FAILED_OBSERVED: "failed", CC.TERMINAL_DONE_OBSERVED: "done"}.get(C)
    return r.terminal_status == expected_status           # 清理路径的 terminal_status = 取消之后观察到的终态


# ======================================================================================================================
# 以上两段（类型 + 谓词）逐字取自原合同 §10.3.1 的 gate:host_attempt_record_types 与 gate:record_is_legal（R6.1 §3：唯一规范）；
# 唯一差异：块内的局部 AmaneBatchContractError 存根由本包错误层次（原合同 §20.2）中的同名类取代（见文件首部 import）。
# 以下为原合同 §20.5 审计快照与 R6.1 §6 的致命后作废。账本状态只由 _AuditLedger 自己的方法写入（R6.1 §4 第 7 条）。
# ======================================================================================================================


class InFlightPhase(enum.Enum):
    BEGUN = "begun"
    ATTEMPTED = "attempted"
    CONFIRMED = "confirmed"


@dataclasses.dataclass(frozen=True, slots=True)
class AmaneHostAuditSnapshot:
    records: "tuple[HostAttemptRecord, ...]"
    dropped_records: int
    highest_dropped_completion_seq: int
    overflowed: bool
    retained_window_peak: int
    in_flight_detail: "tuple[tuple[str, InFlightPhase], ...]"
    last_seq: int
    last_event: int
    started: int
    completed: int
    in_flight: int
    peak_in_flight: int
    submitted: int
    creation_confirmed: int
    creation_unknown: int
    abandoned_attempts: int
    uncertain_cancellations: int
    failure_counts: "tuple[tuple[HostFailureKind, int], ...]"
    fatal_observed: bool


_UNCERTAIN = (CancelOutcome.UNCERTAIN_NO_RESPONSE, CancelOutcome.UNCERTAIN_NOT_TERMINAL,
              CancelOutcome.UNCERTAIN_OBSERVATION_FAILED, CancelOutcome.UNCERTAIN_SUBMISSION_UNRESOLVED,
              CancelOutcome.UNCERTAIN_TASK_VANISHED, CancelOutcome.UNCERTAIN_CLEANUP_INTERRUPTED)


def _window_peak(records):
    events = []
    for record in records:
        events.append((record.begin_event, 1))
        events.append((record.end_event, -1))
    events.sort()
    current = 0
    peak = 0
    for _event, delta in events:
        current += delta
        if current > peak:
            peak = current
    return peak


class _AuditLedger:
    """累计状态 Z（在线更新、溢出后权威）+ 保留窗口 W（仅已完成记录，FIFO）+ 在途明细（原合同 §20.5）。"""

    __slots__ = ("_engine_index", "_last_seq", "_last_event", "_started", "_completed", "_peak", "_submitted",
                 "_confirmed", "_unknown", "_abandoned", "_uncertain", "_failures", "_open", "_window", "_dropped")

    def __init__(self, engine_index):
        self._engine_index = engine_index
        self._last_seq = 0
        self._last_event = 0
        self._started = 0
        self._completed = 0
        self._peak = 0
        self._submitted = 0
        self._confirmed = 0
        self._unknown = 0
        self._abandoned = 0
        self._uncertain = 0
        self._failures = {}
        self._open = {}
        self._window = []
        self._dropped = 0

    def event(self):
        self._last_event += 1
        return self._last_event

    def begin(self):
        """分配 seq / attempt_id / begin_event，登记在途（BEGUN）。返回 (seq, attempt_id, begin_event)。"""
        self._last_seq += 1
        seq = self._last_seq
        attempt_id = "e%d-a%d" % (self._engine_index, seq)
        begin_event = self.event()
        self._open[seq] = [attempt_id, InFlightPhase.BEGUN]
        self._started += 1
        in_flight = self._started - self._completed
        if in_flight > self._peak:
            self._peak = in_flight
        return seq, attempt_id, begin_event

    def attempted(self, seq):
        self._open[seq][1] = InFlightPhase.ATTEMPTED
        self._submitted += 1

    def confirmed(self, seq):
        self._open[seq][1] = InFlightPhase.CONFIRMED
        return self.event()

    def complete(self, record_args):
        """用 record_args（除 completion_seq / end_event 外的全部字段）构造并登记终态记录；记录非法 ⇒ AmaneBatchContractError。"""
        completion_seq = self._completed + 1
        end_event = self._last_event + 1
        record = HostAttemptRecord(completion_seq=completion_seq, end_event=end_event, engine_index=self._engine_index,
                                   **record_args)
        # 提交：只在记录合法构造之后推进计数（无 await）
        self._last_event = end_event
        self._completed = completion_seq
        del self._open[record.seq]
        if record.submission is SubmissionState.CREATION_CONFIRMED:
            self._confirmed += 1
        elif record.submission is SubmissionState.CREATION_UNKNOWN:
            self._unknown += 1
        if record.cleanup_trigger is not CleanupTrigger.NONE and record.submission is not SubmissionState.SUBMISSION_NOT_ATTEMPTED:
            self._abandoned += 1
        if record.cancel in _UNCERTAIN:
            self._uncertain += 1
        if record.outcome is not None:
            self._failures[record.outcome.name] = self._failures.get(record.outcome.name, 0) + 1
        self._window.append(record)
        if len(self._window) > MAX_AUDIT_RECORDS:
            self._window.pop(0)
            self._dropped += 1
        return record

    def snapshot(self, fatal_observed):
        """``fatal_observed`` 来自引擎的 ``poisoned`` 标志（致命处理体只做纯赋值，不调用本账本，R6.1 §6）。"""
        records = tuple(self._window)
        failures = tuple((kind, self._failures[kind.name]) for kind in HostFailureKind if kind.name in self._failures)
        detail = tuple((entry[0], entry[1]) for _seq, entry in sorted(self._open.items()))
        return AmaneHostAuditSnapshot(
            records=records, dropped_records=self._dropped, highest_dropped_completion_seq=self._dropped,
            overflowed=self._dropped > 0, retained_window_peak=_window_peak(records), in_flight_detail=detail,
            last_seq=self._last_seq, last_event=self._last_event, started=self._started, completed=self._completed,
            in_flight=self._started - self._completed, peak_in_flight=self._peak, submitted=self._submitted,
            creation_confirmed=self._confirmed, creation_unknown=self._unknown, abandoned_attempts=self._abandoned,
            uncertain_cancellations=self._uncertain, failure_counts=failures, fatal_observed=fatal_observed)
