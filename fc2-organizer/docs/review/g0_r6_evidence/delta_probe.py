"""G0 delta probe (CPython 3.14):
(1) list every opname inside the exception-table handler range of the R6.1 canonical fatal handler
    (sync, async, _call-style with local rebinding) and compare with the R6.1 section 1 whitelist;
(2) feasibility of CALL-offset injection: raise from a sys.monitoring C_RETURN callback and from a
    PY_RETURN callback; report caller tb_lasti vs CALL offset, whether the callee result was discarded,
    and whether a callee-side handler intercepts a PY_RETURN injection."""
import dis, sys

WHITELIST = {"PUSH_EXC_INFO", "CHECK_EXC_MATCH", "POP_JUMP_IF_FALSE", "POP_JUMP_IF_TRUE", "POP_JUMP_IF_NONE",
             "POP_JUMP_IF_NOT_NONE", "STORE_FAST", "LOAD_FAST", "LOAD_FAST_BORROW", "LOAD_FAST_CHECK",
             "LOAD_FAST_AND_CLEAR", "LOAD_FAST_LOAD_FAST", "LOAD_FAST_BORROW_LOAD_FAST_BORROW", "LOAD_CONST",
             "STORE_ATTR", "COPY", "SWAP", "POP_TOP", "RERAISE", "RAISE_VARARGS", "POP_EXCEPT", "NOP", "CACHE",
             "EXTENDED_ARG", "NOT_TAKEN", "DELETE_FAST"}  # DELETE_FAST = 'as _fe' cleanup
CHECKPOINTS = {"RESUME", "JUMP_BACKWARD", "SEND", "YIELD_VALUE"}

def t1(self, x):
    try:
        return self._impl(x)
    except (KeyboardInterrupt, SystemExit, GeneratorExit) as _fe:
        _fe.__traceback__ = None
        _fe.__context__ = None
        _fe.__cause__ = None
        raise

async def at1(self, x):
    try:
        return await self._impl(x)
    except (KeyboardInterrupt, SystemExit, GeneratorExit) as _fe:
        _fe.__traceback__ = None
        _fe.__context__ = None
        _fe.__cause__ = None
        raise

def call_like(self, a):
    body = obj = None
    try:
        body = self._t(a)
        obj = self._d(body)
        body = None
        return obj
    except (KeyboardInterrupt, SystemExit, GeneratorExit) as _fe:
        body = None
        obj = None
        _fe.__traceback__ = None
        _fe.__context__ = None
        _fe.__cause__ = None
        raise

def handler_ops(f):
    bc = dis.Bytecode(f)
    ins = list(bc)
    # handler = targets of exception-table entries whose handler block matches the fatal tuple
    et = bc.exception_entries
    targets = sorted({e.target for e in et})
    out = []
    for t in targets:
        # walk from target to the end of the function, stop when leaving all ranges whose handler is >= t and code after
        pass
    # simpler: collect all instructions at offset >= first PUSH_EXC_INFO that matches the fatal tuple
    start = None
    for i in ins:
        if i.opname == "PUSH_EXC_INFO" and start is None:
            start = i.offset
    region = [i for i in ins if i.offset >= start and i.opname != "CALL_INTRINSIC_1"]
    return region

for f in (t1, at1, call_like):
    region = handler_ops(f)
    names = [i.opname for i in region]
    not_white = sorted(set(n for n in names if n not in WHITELIST))
    ckpt = [n for n in names if n in CHECKPOINTS or n.startswith("CALL")]
    print(f.__name__, "handler opnames not in R6.1 whitelist:", not_white, "| checkpoint-like:", ckpt)

# ---- (2) C_RETURN / PY_RETURN injection
M = sys.monitoring
TOOL = 3
M.use_tool_id(TOOL, "g0")
E = M.events

class Inj(KeyboardInterrupt):
    pass

state = {"armed": False, "code": None, "where": None}

def c_return(code, offset, callable_, arg0):
    if state["armed"] and code is state["code"]:
        state["armed"] = False
        state["where"] = offset
        raise Inj("c_return")

def py_return(code, offset, retval):
    if state["armed"] and code is state["code"]:
        state["armed"] = False
        state["where"] = offset
        raise Inj("py_return")

def target_c():
    r = None
    r = len([1, 2, 3])          # C callee
    return r

def callee_py():
    try:
        return 41 + 1
    except KeyboardInterrupt:
        return "callee-handler-ran"

def target_py():
    r = None
    r = callee_py()             # Python callee
    return r

def run(target, code_for_event, event, cb):
    M.register_callback(TOOL, event, cb)
    if event == E.C_RETURN:
        M.register_callback(TOOL, E.CALL, lambda *a: None); M.set_local_events(TOOL, target.__code__, E.CALL)
    else:
        M.set_local_events(TOOL, code_for_event, E.PY_RETURN)
    state.update(armed=True, code=(target.__code__ if event == E.C_RETURN else code_for_event))
    try:
        res = target()
        print(target.__name__, "NO EXCEPTION, result=", res)
    except Inj as e:
        tb = e.__traceback__
        frames = []
        while tb:
            frames.append((tb.tb_frame.f_code.co_name, tb.tb_lasti))
            tb = tb.tb_next
        calls = [i.offset for i in dis.get_instructions(target) if i.opname.startswith("CALL")]
        tf = [lf for lf in frames if lf[0] == target.__name__]
        print(target.__name__, "event offset", state["where"], "traceback", frames, "CALL offsets", calls,
              "target lasti==CALL:", bool(tf) and tf[0][1] in calls)
    finally:
        M.set_local_events(TOOL, target.__code__, 0)
        if code_for_event is not None:
            M.set_local_events(TOOL, code_for_event, 0)
        M.register_callback(TOOL, event, None)

run(target_c, None, E.C_RETURN, c_return)
run(target_py, callee_py.__code__, E.PY_RETURN, py_return)
M.free_tool_id(TOOL)
