"""G-code interpreter: turns program text into a flat list of motion Steps (WCS, mm).
Supports modal G/M codes, G90/91, G20/21, G17-19 arcs (IJK or R), G54-G59(.1), G53, G10, canned cycles
(G73/G81/G82/G83), M98/M99 sub-programs, G31 probing moves and Fanuc Macro-B (#vars, expressions, IF/GOTO, WHILE/DO/END)."""
import ast
import math
import re

AX = "XYZABC"
MAX_BLOCKS = 400000
MAX_STEPS = 300000
WCS_BASE = {"G54": 5221, "G55": 5241, "G56": 5261, "G57": 5281, "G58": 5301, "G59": 5321}


class Step:
    __slots__ = ("line", "text", "kind", "p0", "p1", "center", "cw", "plane", "tool", "rpm", "spin", "feed", "wcs", "meta")

    def __init__(self, **kw):
        for s in self.__slots__:
            setattr(self, s, kw.get(s))
        self.meta = kw.get("meta") or {}


class VarDict(dict):
    def __missing__(self, k):
        return 0.0


_FUNCS = {
    "SIN": lambda x: math.sin(math.radians(x)), "COS": lambda x: math.cos(math.radians(x)),
    "TAN": lambda x: math.tan(math.radians(x)), "ATAN": lambda x, y=1.0: math.degrees(math.atan2(x, y)),
    "SQRT": math.sqrt, "ABS": abs, "ROUND": lambda x: float(round(x)), "FIX": lambda x: float(math.floor(x)),
    "FUP": lambda x: float(math.ceil(x)),
}
_OK_NODES = (ast.Expression, ast.BinOp, ast.UnaryOp, ast.Constant, ast.Call, ast.Name, ast.Load, ast.Compare, ast.BoolOp,
             ast.Add, ast.Sub, ast.Mult, ast.Div, ast.Mod, ast.BitXor, ast.USub, ast.UAdd, ast.Not, ast.Eq, ast.NotEq,
             ast.Gt, ast.Lt, ast.GtE, ast.LtE, ast.And, ast.Or)


class _NS(dict):
    def __init__(self, V):
        super().__init__()
        self.V = V

    def __missing__(self, k):
        if k.startswith("V__"):
            return float(self.V[int(k[3:])])
        if k in _FUNCS:
            return _FUNCS[k]
        if k == "ATAN2":
            return _FUNCS["ATAN"]
        raise NameError(k)


def eval_expr(expr, V):
    e = expr.upper().strip()
    e = re.sub(r"ATAN\s*\[([^\[\]]*)\]\s*/\s*\[([^\[\]]*)\]", r"ATAN2[\1,\2]", e)
    e = re.sub(r"#\s*(\d+)", r"V__\1", e)
    e = e.replace("[", "(").replace("]", ")")
    for a, b in (("EQ", "=="), ("NE", "!="), ("GE", ">="), ("LE", "<="), ("GT", ">"), ("LT", "<"),
                 ("MOD", "%"), ("AND", " and "), ("OR", " or "), ("XOR", "^")):
        e = re.sub(r"(?<![A-Z_])" + a + r"(?![A-Z_(])", b, e)
    tree = ast.parse(e, mode="eval")
    for n in ast.walk(tree):
        if not isinstance(n, _OK_NODES):
            raise ValueError(f"unsupported expression element: {type(n).__name__}")
        if isinstance(n, ast.Name) and not (n.id.startswith("V__") or n.id in _FUNCS or n.id == "ATAN2"):
            raise ValueError(f"unknown name {n.id}")
    return float(eval(compile(tree, "<macro>", "eval"), {"__builtins__": {}}, _NS(V)))


def _tokens(s):
    """split a block into (letter, raw_value) words. raw_value: number text, '#n' or '[expr]'"""
    out, i, n = [], 0, len(s)
    while i < n:
        c = s[i]
        if c.isalpha():
            j = i + 1
            while j < n and s[j] == " ":
                j += 1
            k = j
            if k < n and s[k] in "+-":
                k += 1
            if k < n and s[k] == "[":
                d, m = 0, k
                while m < n:
                    d += s[m] == "["
                    d -= s[m] == "]"
                    m += 1
                    if d == 0:
                        break
                out.append((c, s[j:m]))
                i = m
            elif k < n and s[k] == "#":
                m = k + 1
                while m < n and s[m].isdigit():
                    m += 1
                out.append((c, s[j:m]))
                i = m
            else:
                m = k
                while m < n and (s[m].isdigit() or s[m] == "."):
                    m += 1
                out.append((c, s[j:m]))
                i = m
        else:
            i += 1
    return out


def arc_samples(step, n=None):
    """list of (x,y,z) along an arc step (any plane); handles helical motion"""
    p0, p1, c, cw, pl = step.p0, step.p1, step.center, step.cw, step.plane
    a, b, t = {"G17": (0, 1, 2), "G18": (2, 0, 1), "G19": (1, 2, 0)}[pl]
    r = math.hypot(p0[a] - c[a], p0[b] - c[b])
    s0 = math.atan2(p0[b] - c[b], p0[a] - c[a])
    s1 = math.atan2(p1[b] - c[b], p1[a] - c[a])
    sweep = s1 - s0
    full = math.dist((p0[a], p0[b]), (p1[a], p1[b])) < 1e-6
    if cw:
        if sweep >= -1e-9 or full:
            sweep -= 2 * math.pi
    else:
        if sweep <= 1e-9 or full:
            sweep += 2 * math.pi
    n = n or max(8, int(abs(sweep) * max(r, 1.0) / 0.5), int(abs(sweep) / math.radians(4)))
    n = min(n, 720)
    pts = []
    for i in range(n + 1):
        f = i / n
        q = [0.0, 0.0, 0.0]
        q[a] = c[a] + r * math.cos(s0 + sweep * f)
        q[b] = c[b] + r * math.sin(s0 + sweep * f)
        q[t] = p0[t] + (p1[t] - p0[t]) * f
        pts.append(tuple(q))
    return pts


class Program:
    def __init__(self):
        self.steps, self.issues, self.tools_used = [], [], []
        self.lines = []
        self.bounds = None
        self.time_s = 0.0
        self.final_vars = {}

    def add_issue(self, line, msg, level="warn"):
        self.issues.append((line, level, msg))


def parse_program(text, offsets=None, rapid_mm_min=15000.0, initial=None, probe_model=None):
    prog = Program()
    prog.lines = text.splitlines()
    L = prog.lines
    V = VarDict()
    offs = {k: list(v) for k, v in (offsets or {}).items()}
    for w, base in WCS_BASE.items():
        o = offs.setdefault(w, [0.0] * 6)
        for i in range(6):
            V[base + i] = float(o[i]) if i < len(o) else 0.0
    st = dict(pos=list(initial or [0.0] * 6), g=0, plane="G17", absm=True, unit=1.0, wcs="G54", tool=0, next_tool=0,
              rpm=0.0, spin=0, feed=0.0, canned=None, ret98=True, comp="G40", lcomp="G49", per_rev=False)
    # label maps
    labels, o_labels = {}, {}
    for i, raw in enumerate(L):
        s = re.sub(r"\([^)]*\)", "", raw).split(";")[0].upper().strip()
        m = re.match(r"N(\d+)", s)
        if m:
            labels.setdefault(int(m.group(1)), i)
        m = re.match(r"O(\d+)", s)
        if m:
            o_labels[int(m.group(1))] = i

    def val(raw):
        raw = raw.strip()
        if raw.startswith("["):
            return eval_expr(raw, V)
        if raw.startswith("#"):
            return float(V[int(raw[1:])])
        if raw.startswith("-#") or raw.startswith("+#"):
            return (-1 if raw[0] == "-" else 1) * float(V[int(raw[2:])])
        return float(raw) if raw not in ("", ".", "-", "+") else 0.0

    def emit(ln, kind, p1, **kw):
        s = Step(line=ln, text=L[ln - 1].strip(), kind=kind, p0=tuple(st["pos"]), p1=tuple(p1), tool=st["tool"], rpm=st["rpm"],
                 spin=st["spin"], feed=st["feed"], wcs=st["wcs"], plane=st["plane"], **kw)
        prog.steps.append(s)
        st["pos"] = list(p1)
        return s

    def wcs_off():
        return offs.setdefault(st["wcs"], [0.0] * 6)

    def sync_offsets_from_vars():
        for w, base in WCS_BASE.items():
            offs[w] = [V[base + i] for i in range(6)]

    pc, blocks, stack, whiles = 0, 0, [], {}
    do_stack = []
    ended = False
    while pc < len(L) and not ended:
        blocks += 1
        if blocks > MAX_BLOCKS or len(prog.steps) > MAX_STEPS:
            prog.add_issue(pc + 1, "Execution limit reached (possible infinite loop)", "error")
            break
        ln = pc + 1
        raw = L[pc]
        s = re.sub(r"\([^)]*\)", "", raw).split(";")[0].upper().strip()
        pc += 1
        if not s or s == "%":
            continue
        try:
            s = re.sub(r"^N\d+\s*", "", s)
            if not s:
                continue
            if re.match(r"O\d+", s):
                if stack is not None and s != "" and not re.match(r"O\d+$", s):
                    pass
                continue
            m = re.match(r"IF\s*(\[.*\])\s*GOTO\s*(\d+)\s*$", s)
            if m:
                if eval_expr(m.group(1), V):
                    t = int(m.group(2))
                    if t not in labels:
                        prog.add_issue(ln, f"GOTO target N{t} not found", "error")
                        break
                    pc = labels[t]
                continue
            m = re.match(r"IF\s*(\[.*\])\s*THEN\s*(.+)$", s)
            if m:
                if eval_expr(m.group(1), V):
                    s = m.group(2).strip()
                else:
                    continue
            m = re.match(r"GOTO\s*(\d+)$", s)
            if m:
                t = int(m.group(1))
                if t not in labels:
                    prog.add_issue(ln, f"GOTO target N{t} not found", "error")
                    break
                pc = labels[t]
                continue
            m = re.match(r"WHILE\s*(\[.*\])\s*DO\s*(\d+)$", s)
            if m:
                k = int(m.group(2))
                if eval_expr(m.group(1), V):
                    do_stack.append((k, pc - 1))
                else:  # skip to matching END k
                    depth = 0
                    for j in range(pc, len(L)):
                        t = re.sub(r"\([^)]*\)", "", L[j]).upper().strip()
                        if re.match(rf"END\s*{k}$", t):
                            pc = j + 1
                            break
                continue
            m = re.match(r"END\s*(\d+)$", s)
            if m:
                if do_stack and do_stack[-1][0] == int(m.group(1)):
                    pc = do_stack.pop()[1]  # re-evaluate WHILE
                continue
            m = re.match(r"#\s*(\d+)\s*=\s*(.+)$", s)
            if m:
                V[int(m.group(1))] = eval_expr(m.group(2), V) if not re.fullmatch(r"[-+]?\d*\.?\d+", m.group(2).strip()) else float(m.group(2))
                if V[3000] and int(m.group(1)) == 3000:
                    prog.add_issue(ln, f"Macro alarm #3000={V[3000]:g}", "error")
                    emit(ln, "alarm", st["pos"])
                    break
                sync_offsets_from_vars()
                continue

            words = _tokens(s)
            gs, ms, w = [], [], {}
            for letter, raw_v in words:
                v = val(raw_v)
                if letter == "G":
                    gs.append(round(v, 3))
                elif letter == "M":
                    ms.append(int(v))
                else:
                    w[letter] = v
            f = st["unit"]
            nonmodal = None
            for g in gs:
                if g == 20:
                    st["unit"] = f = 25.4
                elif g == 21:
                    st["unit"] = f = 1.0
                elif g in (17, 18, 19):
                    st["plane"] = f"G{int(g)}"
                elif g == 90:
                    st["absm"] = True
                elif g == 91:
                    st["absm"] = False
                elif g in (54, 55, 56, 57, 58, 59):
                    st["wcs"] = f"G{int(g)}"
                elif g == 54.1:
                    st["wcs"] = f"G54.1P{int(w.get('P', 1))}"
                    offs.setdefault(st["wcs"], [0.0] * 6)
                elif g in (40, 41, 42):
                    st["comp"] = f"G{int(g)}"
                elif g in (43, 44, 49):
                    st["lcomp"] = f"G{int(g)}"
                elif g == 94:
                    st["per_rev"] = False
                elif g == 95:
                    st["per_rev"] = True
                elif g == 98:
                    st["ret98"] = True
                elif g == 99:
                    st["ret98"] = False
                elif g in (0, 1, 2, 3, 73, 81, 82, 83):
                    st["g"] = int(g)
                    st["canned"] = int(g) if g >= 73 else None
                elif g == 80:
                    st["canned"] = None
                    st["g"] = 0 if st["g"] >= 73 else st["g"]
                elif g in (4, 10, 28, 30, 31, 53, 92):
                    nonmodal = g
            if "F" in w:
                st["feed"] = w["F"] * f * (1.0 if not st["per_rev"] else max(st["rpm"], 1.0))
            if "S" in w:
                st["rpm"] = w["S"]
            if "T" in w:
                st["next_tool"] = int(w["T"])
            for m_ in ms:
                if m_ in (3, 4):
                    st["spin"] = 1 if m_ == 3 else -1
                elif m_ == 5:
                    st["spin"] = 0
                elif m_ == 6:
                    st["tool"] = st["next_tool"]
                    if st["tool"] not in prog.tools_used:
                        prog.tools_used.append(st["tool"])
                    emit(ln, "toolchange", st["pos"], meta={"tool": st["tool"]})
                elif m_ in (0, 1):
                    emit(ln, "stop", st["pos"])
                elif m_ in (2, 30):
                    emit(ln, "end", st["pos"])
                    ended = True
                elif m_ == 98 and "P" in w:
                    target = int(w["P"])
                    if target in o_labels and len(stack) < 20:
                        stack.append((pc, int(w.get("L", 1)) - 1, o_labels[target]))
                        pc = o_labels[target] + 1
                    else:
                        prog.add_issue(ln, f"Subprogram O{target} not found", "error")
                elif m_ == 99:
                    if stack:
                        ret, rep, start = stack.pop()
                        if rep > 0:
                            stack.append((ret, rep - 1, start))
                            pc = start + 1
                        else:
                            pc = ret
                    else:
                        ended = True
            if ended:
                break
            if nonmodal == 10 and "P" in w and int(w.get("L", 2)) in (2, 20):
                name = f"G{53 + int(w['P'])}" if 1 <= w["P"] <= 6 else None
                if name:
                    o = offs.setdefault(name, [0.0] * 6)
                    for i, a in enumerate(AX):
                        if a in w:
                            o[i] = w[a] * f if int(w["L"]) == 2 else (st["pos"][i] + wcs_off()[i]) - w[a] * f
                    for i in range(6):
                        V[WCS_BASE[name] + i] = o[i]
                continue
            if nonmodal == 4:
                emit(ln, "dwell", st["pos"], meta={"seconds": w.get("P", w.get("X", 0.0))})
                continue
            if nonmodal in (28, 30):
                emit(ln, "home", st["pos"])
                continue
            has_axis = any(a in w for a in AX)
            if not has_axis and not (st["canned"] and False):
                continue
            tgt = list(st["pos"])
            for i, a in enumerate(AX):
                if a in w:
                    v = w[a] * (f if i < 3 else 1.0)
                    if nonmodal == 53:
                        tgt[i] = v - wcs_off()[i]
                    elif st["absm"]:
                        tgt[i] = v
                    else:
                        tgt[i] += v
            g = st["g"]
            if st["canned"]:
                _canned(prog, st, emit, ln, tgt, w, f)
            elif g == 0:
                emit(ln, "rapid", tgt)
            elif g == 1 or nonmodal == 31:
                if st["feed"] <= 0:
                    prog.add_issue(ln, "Feed move without a feed rate (F)", "warn")
                if nonmodal == 31 and probe_model is not None:
                    hit = probe_model.contact(st["pos"][:3], tgt[:3])
                    if hit:
                        tgt[0], tgt[1], tgt[2] = hit
                s_ = emit(ln, "probe" if nonmodal == 31 else "feed", tgt)
                if nonmodal == 31:
                    for i in range(6):
                        V[5061 + i] = tgt[i]
            elif g in (2, 3):
                a, b, t = {"G17": (0, 1, 2), "G18": (2, 0, 1), "G19": (1, 2, 0)}[st["plane"]]
                ijk = {"G17": ("I", "J"), "G18": ("K", "I"), "G19": ("J", "K")}[st["plane"]]
                p0 = st["pos"]
                c = [0.0, 0.0, 0.0]
                if "R" in w:
                    R = w["R"] * f
                    dx, dy = tgt[a] - p0[a], tgt[b] - p0[b]
                    d = math.hypot(dx, dy)
                    if d < 1e-9 or d > 2 * abs(R) + 1e-9:
                        prog.add_issue(ln, "Arc radius R cannot span the endpoints", "error")
                        continue
                    h = math.sqrt(max(0.0, R * R - d * d / 4.0))
                    sgn = (1 if (g == 3) == (R > 0) else -1)
                    mx, my = p0[a] + dx / 2, p0[b] + dy / 2
                    c[a] = mx - sgn * h * dy / d
                    c[b] = my + sgn * h * dx / d
                else:
                    c[a] = p0[a] + w.get(ijk[0], 0.0) * f
                    c[b] = p0[b] + w.get(ijk[1], 0.0) * f
                if st["feed"] <= 0:
                    prog.add_issue(ln, "Arc move without a feed rate (F)", "warn")
                emit(ln, "arc", tgt, center=tuple(c), cw=(g == 2))
        except Exception as ex:
            prog.add_issue(ln, f"Syntax/Macro error: {ex}", "error")
    prog.final_vars = {k: v for k, v in V.items() if isinstance(k, int) and 100 <= k < 1000}
    _finish(prog, rapid_mm_min)
    return prog


def _canned(prog, st, emit, ln, tgt, w, f):
    g = st["canned"]
    z_final = w["Z"] * f if "Z" in w else st["pos"][2]
    z_final = (st["pos"][2] + w["Z"] * f) if ("Z" in w and not st["absm"]) else z_final
    r = w.get("R")
    start_z = st["pos"][2]
    rz = (r * f if st["absm"] else start_z + r * f) if r is not None else start_z
    if r is not None and not st["absm"]:
        z_final = rz + (w["Z"] * f if "Z" in w else 0.0)
    emit(ln, "rapid", (tgt[0], tgt[1], max(start_z, rz), tgt[3], tgt[4], tgt[5]))
    if start_z < rz:
        pass
    emit(ln, "rapid", (tgt[0], tgt[1], rz, tgt[3], tgt[4], tgt[5]))
    q = abs(w.get("Q", 0.0) * f) or abs(rz - z_final)
    z = rz
    first = True
    while z > z_final + 1e-9:
        nz = max(z_final, z - q)
        if g == 83 and not first:
            emit(ln, "rapid", (tgt[0], tgt[1], rz, tgt[3], tgt[4], tgt[5]))
            emit(ln, "rapid", (tgt[0], tgt[1], z + 1.0, tgt[3], tgt[4], tgt[5]))
        elif g == 73 and not first:
            emit(ln, "rapid", (tgt[0], tgt[1], z + 1.0, tgt[3], tgt[4], tgt[5]))
            emit(ln, "rapid", (tgt[0], tgt[1], z, tgt[3], tgt[4], tgt[5]))
        emit(ln, "feed", (tgt[0], tgt[1], nz, tgt[3], tgt[4], tgt[5]))
        z, first = nz, False
    if g == 82:
        emit(ln, "dwell", st["pos"], meta={"seconds": w.get("P", 0.0)})
    back = max(start_z, rz) if st["ret98"] else rz
    emit(ln, "rapid", (tgt[0], tgt[1], back, tgt[3], tgt[4], tgt[5]))


def _finish(prog, rapid):
    mn = [1e18] * 3
    mx = [-1e18] * 3
    t = 0.0
    for s in prog.steps:
        pts = arc_samples(s, 24) if s.kind == "arc" else [s.p0[:3], s.p1[:3]]
        for p in pts:
            for i in range(3):
                mn[i], mx[i] = min(mn[i], p[i]), max(mx[i], p[i])
        ln = sum(math.dist(pts[i], pts[i + 1]) for i in range(len(pts) - 1))
        if s.kind == "rapid":
            t += ln / rapid * 60.0
        elif s.kind in ("feed", "arc", "probe") and s.feed and s.feed > 0:
            t += ln / s.feed * 60.0
        elif s.kind == "dwell":
            t += float(s.meta.get("seconds", 0.0) or 0.0)
    prog.bounds = (tuple(mn), tuple(mx)) if prog.steps else None
    prog.time_s = t
