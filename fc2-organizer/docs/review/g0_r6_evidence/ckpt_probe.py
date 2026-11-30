"""G0 probe: empirically map where CPython 3.14 delivers an asynchronous KeyboardInterrupt
(set by another thread via _thread.interrupt_main) inside a busy Python function.
Records the opname at tb_lasti of the innermost frame of the target code objects."""
import _thread, threading, time, dis, sys, collections, random

def leaf_py(a):
    return a + 1

class O:
    pass

def target(n):
    o = O()
    s = 0
    lst = [1, 2, 3]
    for i in range(n):            # FOR_ITER / JUMP_BACKWARD
        s = s + i                 # BINARY_OP
        o.x = s                   # STORE_ATTR
        y = o.x                   # LOAD_ATTR
        z = lst[1]                # BINARY_SUBSCR
        w = leaf_py(z)            # CALL (py)
        v = len(lst)              # CALL (builtin)
        u = abs(-v)               # CALL (builtin)
        t = (y, z, w, v, u)       # BUILD_TUPLE
        if t is None:
            break
    return s

ops = {}
for ins in dis.get_instructions(target):
    ops[ins.offset] = ins.opname
leaf_ops = {ins.offset: ins.opname for ins in dis.get_instructions(leaf_py)}

hist = collections.Counter()
where = collections.Counter()
N = int(sys.argv[1]) if len(sys.argv) > 1 else 3000
stop = False

def fire():
    time.sleep(random.uniform(0.0005, 0.004))
    _thread.interrupt_main()

for k in range(N):
    th = threading.Thread(target=fire)
    th.start()
    try:
        while True:
            target(200000)
    except KeyboardInterrupt as e:
        tb = e.__traceback__
        last = None
        while tb is not None:
            last = tb
            tb = tb.tb_next
        co = last.tb_frame.f_code
        if co is target.__code__:
            hist[("target", last.tb_lasti, ops.get(last.tb_lasti))] += 1
        elif co is leaf_py.__code__:
            hist[("leaf_py", last.tb_lasti, leaf_ops.get(last.tb_lasti))] += 1
        else:
            hist[(co.co_name, last.tb_lasti, None)] += 1
    th.join()

print(sys.version)
for key, c in sorted(hist.items(), key=lambda kv: -kv[1]):
    print(c, key)
print("--- target dis ---")
dis.dis(target)
