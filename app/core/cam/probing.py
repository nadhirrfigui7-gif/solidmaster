"""Probing cycle generator (Fanuc Macro-B style, G31 skip).  Returns raw G-code lines (to be inserted in a program)."""
from app.core.cam.models import F

COMMON = [
    F("probe_tool", "Probe tool #", "int", 20, (1, 999)),
    F("wcs", "Work offset to update", "choice", "G54", ["G54", "G55", "G56", "G57", "G58", "G59"]),
    F("x", "Nominal centre/point X", "float", 0.0, (-99999, 99999)),
    F("y", "Nominal centre/point Y", "float", 0.0, (-99999, 99999)),
    F("z_depth", "Measure depth (Z)", "float", -5.0, (-99999, 99999)),
    F("safe_z", "Safe Z", "float", 30.0, (-99999, 99999)),
    F("feed", "Probe feed", "float", 100.0, (1, 5000)),
    F("overtravel", "Search overtravel", "float", 5.0, (0.5, 200)),
    F("tolerance", "Tolerance (+/-)", "float", 0.05, (0.0001, 10)),
    F("update_offset", "Update work offset", "bool", True),
    F("sim_error", "Simulation: actual size error", "float", 0.0, (-5, 5)),
    F("sim_shift", "Simulation: actual position shift X", "float", 0.0, (-10, 10)),
]
SIZE = F("size", "Nominal size (dia / width)", "float", 20.0, (0.01, 9999))
KINDS = {
    "Bore": COMMON + [SIZE],
    "Boss": COMMON + [SIZE],
    "Web (X)": COMMON + [SIZE],
    "Pocket (X)": COMMON + [SIZE],
    "Surface Z": [f for f in COMMON if f["key"] not in ("z_depth",)] + [F("z_nominal", "Nominal surface Z", "float", 0.0, (-99999, 99999))],
    "Corner (X/Y datum)": COMMON,
    "Angle (edge)": COMMON + [F("span", "Probe span along edge", "float", 40.0, (1, 9999))],
}
WCS_VAR = {"G54": 5221, "G55": 5241, "G56": 5261, "G57": 5281, "G58": 5301, "G59": 5321}


def defaults(kind):
    return {f["key"]: f["default"] for f in KINDS[kind]}


def generate(kind, p, probe_radius=3.0):
    """returns (lines, probe_model_features)"""
    d = defaults(kind)
    d.update(p)
    p = d
    t, w, x, y = int(p["probe_tool"]), p["wcs"], p["x"], p["y"]
    f, ov, tol, safe, zd = p["feed"], p["overtravel"], p["tolerance"], p["safe_z"], p.get("z_depth", 0.0)
    var = WCS_VAR[w]
    L = [f"(PROBE: {kind.upper()} - {w} - TOL +/-{tol:g})", f"T{t} M6", f"G90 {w} G0 X{x:g} Y{y:g}", f"G43 H{t} Z{safe:g}"]
    feats = []
    sz = p.get("size", 0.0)
    act = sz + p["sim_error"]
    sh = p["sim_shift"]

    def pair(axis, half):
        a = axis.upper()
        c = x if axis == "x" else y
        return [f"G91 G31 {a}{half:g} F{f:g}", "#{P}=#5061" if axis == "x" else "#{P}=#5062", f"G90 G1 {a}{c:g} F{f * 5:g}"]

    def measure(axis, half, slot):
        a = axis.upper()
        c = x if axis == "x" else y
        return [f"G91 G31 {a}{half:g} F{f:g}", f"#{slot}=#{5061 if axis == 'x' else 5062}", f"G90 G1 {a}{c:g} F{f * 5:g}"]

    if kind in ("Bore", "Boss"):
        inside = kind == "Bore"
        s = sz / 2 + ov
        L += [f"G1 Z{zd:g} F{f * 3:g}"] if inside else [f"G0 X{x - sz / 2 - 2 * ov:g}", f"G1 Z{zd:g} F{f * 3:g}"]
        if inside:
            L += measure("x", s, 101) + measure("x", -s, 102) + measure("y", s, 103) + measure("y", -s, 104)
            feats = [{"kind": "bore", "cx": x + sh, "cy": y, "r": act / 2}]
        else:
            # boss: approach from the four sides towards the centre
            o = sz / 2 + 2 * ov
            for ax, sign, slot in (("x", 1, 102), ("x", -1, 101), ("y", 1, 104), ("y", -1, 103)):
                a = ax.upper()
                start = (x - sign * o, y) if ax == "x" else (x, y - sign * o)
                L += [f"G0 Z{safe:g}", f"G0 X{start[0]:g} Y{start[1]:g}", f"G1 Z{zd:g} F{f * 3:g}",
                      f"G91 G31 {a}{sign * (ov * 2 + 0):g} F{f:g}" if False else f"G91 G31 {a}{sign * (o + 0):g} F{f:g}",
                      f"#{slot}=#{5061 if ax == 'x' else 5062}", "G90"]
            L += [f"G0 Z{safe:g}", f"G90 G0 X{x:g} Y{y:g}"]
            feats = [{"kind": "boss", "cx": x + sh, "cy": y, "r": act / 2}]
        L += ["#110=ABS[#101-#102]", "#111=[#101+#102]/2", "#112=ABS[#103-#104]", "#113=[#103+#104]/2", "#114=[#110+#112]/2",
              f"#120=#111-{x:g}", f"#121=#113-{y:g}"]
        L += [f"IF [ABS[#114-{sz:g}] GT {tol:g}] THEN #3000=1 (SIZE OUT OF TOLERANCE)"]
        if p["update_offset"]:
            L += [f"#{var}=#{var}+#120", f"#{var + 1}=#{var + 1}+#121"]
    elif kind in ("Web (X)", "Pocket (X)"):
        web = kind.startswith("Web")
        s = sz / 2 + ov
        if web:
            o = sz / 2 + 2 * ov
            for sign, slot in ((1, 102), (-1, 101)):
                L += [f"G0 Z{safe:g}", f"G0 X{x - sign * o:g} Y{y:g}", f"G1 Z{zd:g} F{f * 3:g}", f"G91 G31 X{sign * o:g} F{f:g}", f"#{slot}=#5061", "G90"]
            L += [f"G0 Z{safe:g}"]
            feats = [{"kind": "plane_x", "x": x - act / 2 + sh}, {"kind": "plane_x", "x": x + act / 2 + sh}]
        else:
            L += [f"G1 Z{zd:g} F{f * 3:g}"] + measure("x", s, 101) + measure("x", -s, 102)
            feats = [{"kind": "plane_x", "x": x - act / 2 + sh}, {"kind": "plane_x", "x": x + act / 2 + sh}]
        L += ["#110=ABS[#101-#102]", "#111=[#101+#102]/2", f"#120=#111-{x:g}",
              f"IF [ABS[#110-{sz:g}] GT {tol:g}] THEN #3000=1 (WIDTH OUT OF TOLERANCE)"]
        if p["update_offset"]:
            L += [f"#{var}=#{var}+#120"]
    elif kind == "Surface Z":
        zn = p["z_nominal"]
        L += [f"G1 Z{zn + ov:g} F{f * 3:g}", f"G91 G31 Z{-(2 * ov):g} F{f:g}", "#105=#5063", f"G90 G0 Z{safe:g}", f"#122=#105-{zn:g}",
              f"IF [ABS[#122] GT {tol + ov:g}] THEN #3000=2 (SURFACE Z OUT OF RANGE)"]
        if p["update_offset"]:
            L += [f"#{var + 2}=#{var + 2}+#122"]
        feats = [{"kind": "plane_z", "z": zn + p["sim_error"]}]
    elif kind == "Corner (X/Y datum)":
        o = 2 * ov + 5
        L += [f"G0 X{x - o:g} Y{y - o:g}", f"G1 Z{zd:g} F{f * 3:g}", f"G91 G31 X{o + ov:g} F{f:g}", "#101=#5061", f"G90 G0 X{x - o:g}",
              f"G0 Y{y - o:g}", f"G0 X{x + o:g} Y{y - o:g}" if False else f"G0 X{x + o:g}", f"G91 G31 Y{o + ov:g} F{f:g}", "#103=#5062", "G90",
              f"G0 Z{safe:g}", f"#120=#101-{x:g}", f"#121=#103-{y:g}"]
        if p["update_offset"]:
            L += [f"#{var}=#{var}+#120", f"#{var + 1}=#{var + 1}+#121"]
        feats = [{"kind": "plane_x", "x": x + sh}, {"kind": "plane_y", "y": y}]
    else:  # Angle (edge): two Y touches along an X edge
        span = p["span"]
        o = 2 * ov + 5
        L += [f"G0 X{x:g} Y{y - o:g}", f"G1 Z{zd:g} F{f * 3:g}", f"G91 G31 Y{o + ov:g} F{f:g}", "#101=#5062", "G90",
              f"G0 Y{y - o:g}", f"G0 X{x + span:g}", f"G91 G31 Y{o + ov:g} F{f:g}", "#102=#5062", "G90", f"G0 Z{safe:g}",
              f"#130=ATAN[#102-#101]/[{span:g}]",
              f"IF [ABS[#130] GT {tol * 10:g}] THEN #3000=3 (EDGE ANGLE OUT OF TOLERANCE)"]
        feats = [{"kind": "plane_y", "y": y}]
    L += [f"G0 Z{safe:g}", f"(PROBE {kind.upper()} DONE: RESULTS IN #101-#130)"]
    return L, feats
