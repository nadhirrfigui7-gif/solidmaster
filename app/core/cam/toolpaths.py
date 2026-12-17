"""Toolpath operations (Mastercam-style) + post processor.  Operations produce neutral Moves; Poster formats G-code."""
import datetime
import math
from app.core.features import profiles as PR
from app.core.sketch import geometry as G


class Move:
    def __init__(self, kind, x=None, y=None, z=None, f=None, i=None, j=None, cw=None, text="", **extra):
        self.kind, self.x, self.y, self.z, self.f, self.i, self.j, self.cw, self.text, self.extra = kind, x, y, z, f, i, j, cw, text, extra


class Op:
    def __init__(self, name, tool, moves, raw=None):
        self.name, self.tool, self.moves, self.raw = name, tool, moves, raw


def _tool_defaults(tool, p):
    q = dict(p)
    q.setdefault("feed", tool.get("feed", 500.0))
    q.setdefault("plunge", tool.get("plunge", q["feed"] * 0.4))
    q.setdefault("rpm", tool.get("rpm", 3000))
    return q


def _orient(loop, ccw):
    return loop if (PR.area(loop) > 0) == ccw else loop[::-1]


def op_contour(loop, tool, **p):
    """p: top, depth, step_down, safe, side('Outside'|'Inside'|'On'), climb(bool), feed, plunge"""
    p = _tool_defaults(tool, p)
    r = tool["diameter"] / 2.0
    top, depth, sd, safe = p.get("top", 0.0), abs(p.get("depth", 5.0)), abs(p.get("step_down", 2.0)) or 2.0, p.get("safe", 5.0)
    side, climb = p.get("side", "Outside"), p.get("climb", True)
    base = _orient(list(loop), True)
    if side == "Outside":
        path = PR.offset_loop(base, r)
    elif side == "Inside":
        path = PR.offset_loop(base, -r)
    else:
        path = base
    # climb: outside -> CW travel ; inside/on(ccw loop) -> CCW travel
    want_ccw = (not climb) if side == "Outside" else climb
    path = _orient(path, want_ccw)
    mv = [Move("comment", text=f"CONTOUR {side.upper()} {'CLIMB' if climb else 'CONV'}")]
    mv.append(Move("rapid", z=safe + top))
    mv.append(Move("rapid", x=path[0][0], y=path[0][1]))
    z = top
    while z > top - depth - 1e-9:
        z = max(top - depth, z - sd)
        mv.append(Move("feed", z=z, f=p["plunge"]))
        for pt in path[1:] + [path[0]]:
            mv.append(Move("feed", x=pt[0], y=pt[1], f=p["feed"]))
        if z <= top - depth + 1e-9:
            break
    mv.append(Move("rapid", z=safe + top))
    return Op(f"Contour {side}", tool, mv)


def op_pocket(loop, tool, **p):
    """spiral-in clearing with offset rings. p: top, depth, step_down, stepover(frac), safe"""
    p = _tool_defaults(tool, p)
    r = tool["diameter"] / 2.0
    top, depth, sd, safe = p.get("top", 0.0), abs(p.get("depth", 5.0)), abs(p.get("step_down", 2.0)) or 2.0, p.get("safe", 5.0)
    step = max(0.05, p.get("stepover", 0.5)) * tool["diameter"]
    base = _orient(list(loop), True)
    a0 = PR.area(base)
    rings, k = [], 0
    while True:
        ring = PR.offset_loop(base, -(r + k * step))
        a = PR.area(ring)
        if a <= 1e-3 or a > a0 or not (a < (rings and PR.area(rings[-1]) or a0) + 1e-9):
            break
        rings.append(ring)
        k += 1
        if k > 500:
            break
    if not rings:
        raise ValueError("Pocket is smaller than the tool")
    rings.reverse()   # inside-out: plunge at the centre ring, finish on the wall
    mv = [Move("comment", text="POCKET"), Move("rapid", z=safe + top), Move("rapid", x=rings[0][0][0], y=rings[0][0][1])]
    z = top
    while z > top - depth - 1e-9:
        z = max(top - depth, z - sd)
        mv.append(Move("feed", z=z, f=p["plunge"]))
        for ring in rings:
            mv.append(Move("feed", x=ring[0][0], y=ring[0][1], f=p["feed"]))
            for pt in ring[1:] + [ring[0]]:
                mv.append(Move("feed", x=pt[0], y=pt[1], f=p["feed"]))
        mv.append(Move("feed", x=rings[0][0][0], y=rings[0][0][1], f=p["feed"]))
        if z <= top - depth + 1e-9:
            break
    mv.append(Move("rapid", z=safe + top))
    return Op("Pocket", tool, mv)


def op_drill(points, tool, **p):
    """p: top, depth, peck (0 = G81), dwell, retract"""
    p = _tool_defaults(tool, p)
    top, depth = p.get("top", 0.0), abs(p.get("depth", 10.0))
    rz = top + p.get("retract", 2.0)
    mv = [Move("comment", text="DRILL"), Move("rapid", z=top + p.get("safe", 10.0))]
    g = 82 if p.get("dwell") else (83 if p.get("peck", 0) else 81)
    for n, (x, y) in enumerate(points):
        mv.append(Move("cycle", x=x, y=y, z=top - depth, f=p["plunge"], g=g, r=rz, q=p.get("peck", 0.0), dwell=p.get("dwell", 0.0), first=(n == 0)))
    mv.append(Move("cancel"))
    mv.append(Move("rapid", z=top + p.get("safe", 10.0)))
    return Op("Drill", tool, mv)


def op_face(bounds, tool, **p):
    p = _tool_defaults(tool, p)
    x0, y0, x1, y1 = bounds
    r = tool["diameter"] / 2.0
    top, depth, safe = p.get("top", 0.0), abs(p.get("depth", 1.0)), p.get("safe", 5.0)
    step = max(0.1, p.get("stepover", 0.7)) * tool["diameter"]
    z = top - depth
    mv = [Move("comment", text="FACE"), Move("rapid", z=safe + top), Move("rapid", x=x0 - r, y=y0 + 0.0)]
    mv.append(Move("feed", z=z, f=p["plunge"]))
    y, dirn = y0, 1
    while True:
        xa, xb = (x0 - r, x1 + r) if dirn > 0 else (x1 + r, x0 - r)
        mv.append(Move("feed", x=xb, y=y, f=p["feed"]))
        if y >= y1:
            break
        y = min(y1, y + step)
        mv.append(Move("feed", x=xb, y=y, f=p["feed"]))
        dirn = -dirn
    mv.append(Move("rapid", z=safe + top))
    return Op("Face", tool, mv)


class Poster:
    def __init__(self, post, machine=None, wcs="G54"):
        self.post, self.machine, self.wcs = post, machine or {}, wcs
        self.inch = post.get("units") == "inch"

    def _n(self, v):
        v = v / 25.4 if self.inch else v
        s = f"{v:.{int(self.post.get('decimals', 3))}f}"
        return s.rstrip("0").rstrip(".") if "." in s and self.post.get("controller") == "Haas" else s

    def generate(self, ops, name="SOLIDMASTER", stock=None):
        P = self.post
        lines, nn = [], [int(P.get("line_start", 10))]
        step = int(P.get("line_step", 10))
        use_n = bool(P.get("line_numbers"))
        fmt = dict(prog=P.get("program_number", 1000), name=name, date=datetime.date.today().isoformat(), machine=self.machine.get("name", ""),
                   wcs=self.wcs, units_code="G20" if self.inch else "G21")

        def out(t, numbered=True):
            if use_n and numbered and t and not t.startswith(("%", "(", ";", "O")):
                t = f"N{nn[0]} {t}"
                nn[0] += step
            lines.append(t)

        for h in P.get("header", "").format(**fmt).splitlines():
            out(h, False)
        cur_tool = None
        for op in ops:
            if op.raw is not None:
                for t in op.raw:
                    out(t)
                continue
            tool = op.tool
            out(f"({op.name.upper()} - T{tool['number']} {tool['name']} D{tool['diameter']:g})", False)
            if tool["number"] != cur_tool:
                out(P.get("tool_change", "T{t} M6").format(t=tool["number"], name=tool["name"]))
                cur_tool = tool["number"]
            rpm = min(int(tool.get("rpm", 3000)), int(self.machine.get("spindle_rpm_max", 100000)))
            out(f"S{rpm} {P.get('spindle_on', 'M3')}")
            state = dict(g=None, x=None, y=None, z=None, f=None, lc=False)
            for m in op.moves:
                if m.kind == "comment":
                    out(f"({m.text})", False)
                    continue
                if m.kind == "cancel":
                    out("G80")
                    state["g"] = None
                    continue
                if m.kind == "cycle":
                    ex = m.extra
                    if ex.get("first") or state["g"] != ex["g"]:
                        s = f"G{ex['g']} X{self._n(m.x)} Y{self._n(m.y)} Z{self._n(m.z)} R{self._n(ex['r'])}"
                        if ex["g"] == 83:
                            s += f" Q{self._n(ex['q'])}"
                        if ex["g"] == 82:
                            s += f" P{int(ex['dwell'] * 1000)}"
                        s += f" F{self._n(m.f)}" if not self.inch else f" F{m.f / 25.4:.2f}"
                        state["g"] = ex["g"]
                    else:
                        s = f"X{self._n(m.x)} Y{self._n(m.y)}"
                    out(s)
                    continue
                code = "G0" if m.kind == "rapid" else "G1"
                words = []
                for ax in "xyz":
                    v = getattr(m, ax)
                    if v is not None and self._n(v) != state[ax]:
                        words.append(f"{ax.upper()}{self._n(v)}")
                        state[ax] = self._n(v)
                if not words:
                    continue
                if m.kind == "feed" and m.f is not None and m.f != state["f"]:
                    words.append(f"F{m.f / 25.4:.2f}" if self.inch else f"F{m.f:g}")
                    state["f"] = m.f
                if not state["lc"] and m.z is not None and m.kind == "rapid" and P.get("tool_length_comp"):
                    words.insert(0, P["tool_length_comp"].format(t=tool["number"]))
                    state["lc"] = True
                pre = f"{code} " if (state["g"] != code) else ""
                state["g"] = code
                out(pre + " ".join(words))
            out(P.get("spindle_off", "M5"))
        for t in P.get("footer", "M30").splitlines():
            out(t, False)
        return "\n".join(lines) + "\n"
