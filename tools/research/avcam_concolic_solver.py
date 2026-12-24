"""Expressions over supplied inputs and a bounded input solver for `avcam_concolic_v16_specs`.

Python, not Rust: it runs inside the Python-only Unicorn harness chain, once per
traced instruction, and has no use outside it.

The solver only proposes replay inputs. A wrong proposal costs one run and can
never promote a function, because promotion depends on concrete runs alone.
"""

from __future__ import annotations

M32 = 0xFFFFFFFF
MAX_NODE = 160
MAX_INVERT = 200
Key = tuple[str, int]


class Node:
    """One operation on 32-bit values. Operands are `Node` or `int`."""

    __slots__ = ("op", "a", "b", "size", "vars")

    def __init__(self, op: str, a, b=0) -> None:
        self.op = op
        self.a = a
        self.b = b
        sa, va = (a.size, a.vars) if isinstance(a, Node) else (0, frozenset())
        sb, vb = (b.size, b.vars) if isinstance(b, Node) else (0, frozenset())
        self.size = 1 + sa + sb
        self.vars = va | vb if vb else va


class Var(Node):
    """A supplied input: `("r", n)` or `("m", word_address)`."""

    __slots__ = ("key",)

    def __init__(self, key: Key) -> None:
        self.op = "var"
        self.a = self.b = 0
        self.size = 1
        self.key = key
        self.vars = frozenset((key,))


def s32(v: int) -> int:
    return v - 0x100000000 if v & 0x80000000 else v


def apply_op(op: str, a: int, b: int) -> int:
    if op == "add":
        return (a + b) & M32
    if op == "sub":
        return (a - b) & M32
    if op == "and":
        return a & b
    if op == "or":
        return a | b
    if op == "xor":
        return a ^ b
    if op == "mul":
        return (a * b) & M32
    if op == "lsl":
        return (a << (b & 0xFF)) & M32 if (b & 0xFF) < 32 else 0
    if op == "lsr":
        return a >> (b & 0xFF) if (b & 0xFF) < 32 else 0
    if op == "asr":
        return (s32(a) >> min(b & 0xFF, 31)) & M32
    if op == "ror":
        n = b & 31
        return ((a >> n) | (a << (32 - n))) & M32 if n else a
    if op == "udiv":
        return a // b if b else 0
    if op == "sdiv":
        if not b:
            return 0
        sa, sb = s32(a), s32(b)
        q = abs(sa) // abs(sb)
        return (q if (sa < 0) == (sb < 0) else -q) & M32
    if op == "clz":
        return 32 - a.bit_length()
    if op == "umulh":
        return (a * b) >> 32
    if op == "smulh":
        return ((s32(a) * s32(b)) >> 32) & M32
    raise ValueError(op)


def mk(op: str, a, b=0):
    """Build a node, fold constants and drop identities. `None` means unknown or too large."""
    if a is None or b is None:
        return None
    na, nb = isinstance(a, Node), isinstance(b, Node)
    if not na and not nb:
        return apply_op(op, a, b)
    if na and not nb:
        if b == 0 and op in ("add", "sub", "or", "xor", "lsl", "lsr", "asr", "ror"):
            return a
        if op == "and":
            if b == M32:
                return a
            if b == 0:
                return 0
            if a.op == "and" and not isinstance(a.b, Node):
                return mk("and", a.a, a.b & b)
        if op in ("add", "sub") and a.op in ("add", "sub") and isinstance(a.a, Node) and not isinstance(a.b, Node):
            k = (a.b if a.op == "add" else -a.b) + (b if op == "add" else -b)
            return mk("add", a.a, k & M32)
    n = Node(op, a, b)
    return n if n.size <= MAX_NODE else None


def ev(e, asg: dict[Key, int], memo: dict | None = None) -> int:
    """Evaluate an expression under an input assignment."""
    if not isinstance(e, Node):
        return e
    if e.op == "var":
        return asg[e.key]
    if memo is None:
        memo = {}
    k = id(e)
    if k in memo:
        return memo[k]
    r = apply_op(e.op, ev(e.a, asg, memo), ev(e.b, asg, memo))
    memo[k] = r
    return r


CC_NEG = {"eq": "ne", "hs": "lo", "mi": "pl", "vs": "vc", "hi": "ls", "ge": "lt", "gt": "le"}
CC_NEG.update({v: k for k, v in list(CC_NEG.items())})


def cond_holds(cc: str, kind: str, a: int, b: int) -> bool | None:
    """ARM condition after `cmp a, b` (`sub`), `cmn a, b` (`add`) or a logic result `a` (`log`)."""
    if kind == "log":
        return {"eq": a == 0, "ne": a != 0, "mi": bool(a >> 31), "pl": not a >> 31}.get(cc)
    if kind == "add":
        r = (a + b) & M32
        c = (a + b) > M32
        v = bool((~(a ^ b) & (a ^ r)) >> 31 & 1)
    else:
        r = (a - b) & M32
        c = a >= b
        v = bool(((a ^ b) & (a ^ r)) >> 31 & 1)
    z, n = r == 0, bool(r >> 31)
    return {
        "eq": z, "ne": not z, "hs": c, "lo": not c, "mi": n, "pl": not n, "vs": v, "vc": not v,
        "hi": c and not z, "ls": not c or z, "ge": n == v, "lt": n != v,
        "gt": not z and n == v, "le": z or n != v,
    }[cc]


class Pred:
    """`cond_holds(cc, kind, a, b)`, true on the recorded path."""

    __slots__ = ("cc", "kind", "a", "b", "vars")

    def __init__(self, cc: str, kind: str, a, b=0) -> None:
        self.cc, self.kind, self.a, self.b = cc, kind, a, b
        va = a.vars if isinstance(a, Node) else frozenset()
        self.vars = va | b.vars if isinstance(b, Node) else va

    def holds(self, asg: dict[Key, int]) -> bool:
        return bool(cond_holds(self.cc, self.kind, ev(self.a, asg), ev(self.b, asg)))

    def negated(self) -> "Pred":
        return Pred(CC_NEG[self.cc], self.kind, self.a, self.b)


def invert(e, want: int, asg: dict[Key, int], budget: list[int] | None = None) -> list[tuple[Key, int]]:
    """Propose single-input changes that make expression `e` equal `want`.

    Several operators offer two candidate operands, so the work is capped: without
    `budget` a long chain of shifts and masks would double it at every level.
    """
    want &= M32
    if budget is None:
        budget = [MAX_INVERT]
    budget[0] -= 1
    if not isinstance(e, Node) or budget[0] < 0:
        return []
    if e.op == "var":
        return [(e.key, want)]
    out: list[tuple[Key, int]] = []
    a, b, op = e.a, e.b, e.op
    if isinstance(a, Node):
        av, bv = ev(a, asg), ev(b, asg)
        t: list[int] = []
        if op == "add":
            t = [want - bv]
        elif op == "sub":
            t = [want + bv]
        elif op == "and":
            if want & ~bv & M32 == 0:
                t = [(av & ~bv) | want, want]
        elif op == "or":
            # With `bv` in the way this is only a first step; the other side follows.
            t = [want & ~bv, want]
        elif op == "xor":
            t = [want ^ bv]
        elif op == "mul":
            if bv and want % bv == 0:
                t = [want // bv]
            elif bv & 1:
                t = [want * pow(bv, -1, 1 << 32)]
        elif op == "lsl" and bv < 32:
            if want & ((1 << bv) - 1) == 0:
                keep = av & (M32 << (32 - bv)) & M32
                t = [keep | (want >> bv), want >> bv]
        elif op == "lsr" and bv < 32:
            if want >> (32 - bv) == 0:
                t = [(want << bv) | (av & ((1 << bv) - 1)), want << bv]
        elif op == "asr" and bv < 32:
            s = (want << bv) & M32
            if (s32(s) >> bv) & M32 == want:
                t = [s | (av & ((1 << bv) - 1)), s]
        elif op == "ror":
            n = bv & 31
            t = [((want << n) | (want >> (32 - n))) & M32 if n else want]
        elif op == "udiv" and bv:
            t = [want * bv, want * bv + bv - 1]
        elif op == "sdiv" and bv:
            t = [s32(want) * s32(bv)]
        elif op == "clz" and want <= 32:
            t = [0 if want == 32 else 1 << (31 - want)]
        elif op in ("umulh", "smulh") and bv:
            t = [((want << 32) + bv - 1) // bv]
        for w in dict.fromkeys(t):
            out.extend(invert(a, w, asg, budget))
    if isinstance(b, Node):
        av = ev(a, asg)
        t = []
        if op == "add":
            t = [want - av]
        elif op == "sub":
            t = [av - want]
        elif op == "and":
            t = [want] if want & ~av & M32 == 0 else [want | ~av & M32, M32]
        elif op == "or":
            t = [want]
        elif op == "xor":
            t = [want ^ av]
        elif op == "mul" and av and want % av == 0:
            t = [want // av]
        elif op in ("lsl", "lsr", "asr", "ror"):
            t = [n for n in range(33) if apply_op(op, av, n) == want][:4]
        elif op in ("udiv", "sdiv") and want:
            t = [av // want]
        elif op == "udiv":
            t = [av + 1, M32]
        for w in dict.fromkeys(t):
            out.extend(invert(b, w, asg, budget))
    return out


def proposals(p: Pred, asg: dict[Key, int], obj_ptr: int) -> list[tuple[Key, int]]:
    """Single-input changes that should make predicate `p` true."""
    out: list[tuple[Key, int]] = []
    a, b, cc = p.a, p.b, p.cc
    if p.kind == "log":
        if cc == "eq":
            wants = [0]
        elif cc == "ne":
            wants = [1, obj_ptr, 2, 4]
            if isinstance(a, Node) and a.op == "and" and not isinstance(a.b, Node):
                wants = [a.b, a.b & -a.b, *wants]
        elif cc == "mi":
            wants = [M32, 0x80000000]
        else:
            wants = [0, 1, 0x7FFFFFFF]
        for w in wants:
            out.extend(invert(a, w, asg))
        return out
    av, bv = ev(a, asg), ev(b, asg)
    if p.kind == "add":
        for d in (0, 1, -1):
            out.extend(invert(a, d - bv, asg))
        out.extend(invert(b, -av, asg))
        for w in (0, 1, 0x7FFFFFFF, 0x80000000, M32):
            out.extend(invert(a, w, asg))
        return out
    smax, smin = 0x7FFFFFFF, 0x80000000
    table_a = {
        "eq": (bv,), "ne": (bv + 1, bv - 1, obj_ptr, 0, 1, 2),
        "hs": (bv, bv + 1, M32), "hi": (bv + 1, M32, bv + 2), "lo": (bv - 1, 0, bv >> 1), "ls": (bv, 0, bv - 1),
        "ge": (bv, bv + 1, smax), "gt": (bv + 1, smax), "lt": (bv - 1, smin, 0, M32), "le": (bv, bv - 1, smin, 0),
        "mi": (bv - 1, 0), "pl": (bv, bv + 1), "vs": (smin, smax), "vc": (bv, 0),
    }
    table_b = {
        "eq": (av,), "ne": (av + 1, av - 1, 0, 1, obj_ptr),
        "hs": (av, 0, av - 1), "hi": (av - 1, 0), "lo": (av + 1, M32), "ls": (av, av + 1, M32),
        "ge": (av, av - 1, smin, 0), "gt": (av - 1, smin, 0), "lt": (av + 1, smax), "le": (av, av + 1, smax),
        "mi": (av + 1,), "pl": (av, 0), "vs": (smax, smin), "vc": (av, 0),
    }
    if isinstance(a, Node):
        for w in table_a[cc]:
            out.extend(invert(a, w, asg))
    if isinstance(b, Node):
        for w in table_b[cc]:
            out.extend(invert(b, w, asg))
    return out


def solve(prior: list[Pred], goal: Pred, asg0: dict[Key, int], obj_ptr: int, max_nodes: int = 160) -> list[dict[Key, int]]:
    """Bounded repair search for `goal` that keeps the earlier decisions `prior`. Best first."""
    related = set(goal.vars)
    use: list[Pred] = []
    pool = [p for p in prior if p.vars]
    while True:
        rest = []
        for p in pool:
            if p.vars & related:
                use.append(p)
                related |= p.vars
            else:
                rest.append(p)
        if len(rest) == len(pool):
            break
        pool = rest
    cons = [goal, *use[-120:]]
    full: list[dict[Key, int]] = []
    partial: list[tuple[int, dict[Key, int]]] = []
    seen: set[tuple] = set()
    nodes = 0
    stack: list[tuple[dict[Key, int], int, frozenset]] = [(asg0, 0, frozenset())]
    while stack and nodes < max_nodes and len(full) < 3:
        asg, depth, fixed = stack.pop(0)
        bad = next((p for p in cons if not p.holds(asg)), None)
        if bad is None or depth >= 4:
            continue
        for key, val in proposals(bad, asg, obj_ptr)[:12]:
            val &= M32
            if asg.get(key) == val:
                continue
            nxt = dict(asg)
            nxt[key] = val
            sig = tuple(sorted((k, v) for k, v in nxt.items() if asg0.get(k) != v))
            if sig in seen:
                continue
            seen.add(sig)
            nodes += 1
            nbad = sum(1 for p in cons if not p.holds(nxt))
            if nbad == 0:
                full.append(nxt)
                if len(full) >= 3:
                    break
                continue
            if goal.holds(nxt):
                partial.append((nbad, nxt))
            stack.append((nxt, depth + 1, fixed | {key}))
    partial.sort(key=lambda t: t[0])
    return full + [a for _n, a in partial[: max(0, 2 - len(full))]]
