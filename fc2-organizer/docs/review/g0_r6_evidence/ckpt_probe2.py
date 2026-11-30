"""G0 probe 2 (CPython 3.14):
(a) which CALL offset delivered; specialized forms after warm-up (dis adaptive=True);
(b) exception-table edge: is the CALL instruction and the instruction after it covered by the same
    exception-table entry in a typical boundary handler? Print exception table for a T1-like trampoline
    and for a body where the call is the last statement of the try."""
import dis, sys

def leaf_py(a):
    return a + 1

class O:
    pass

def target(n):
    o = O()
    s = 0
    lst = [1, 2, 3]
    for i in range(n):
        s = s + i
        o.x = s
        y = o.x
        z = lst[1]
        w = leaf_py(z)
        v = len(lst)
        u = abs(-v)
        t = (y, z, w, v, u)
        if t is None:
            break
    return s

for _ in range(50):
    target(100)
print("== target offsets (adaptive) ==")
for ins in dis.get_instructions(target, adaptive=True):
    if "CALL" in ins.opname or "JUMP_BACKWARD" in ins.opname or ins.opname.startswith("RESUME"):
        print(ins.offset, ins.opname, ins.argrepr)

def _fatal_scrub(e):
    e.__traceback__ = None

def boundary(self, x):
    try:
        return self._impl(x)
    except (KeyboardInterrupt, SystemExit, GeneratorExit) as e:
        e.__traceback__ = e.__cause__ = e.__context__ = None
        raise

def boundary2(self, x):
    r = None
    try:
        r = self._impl(x)
    except (KeyboardInterrupt, SystemExit, GeneratorExit) as e:
        e.__traceback__ = e.__cause__ = e.__context__ = None
        raise
    return r

async def aboundary(self, x):
    try:
        return await self._impl(x)
    except (KeyboardInterrupt, SystemExit, GeneratorExit) as e:
        e.__traceback__ = e.__cause__ = e.__context__ = None
        raise

for f in (boundary, boundary2, aboundary):
    print("==", f.__name__, "==")
    dis.dis(f, show_offsets=True)
