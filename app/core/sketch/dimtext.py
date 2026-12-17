"""Dimension text composition (tolerance types, precision, dual dimension, prefix/suffix) - pure python, no Qt.
Values are millimetres (document units) except angles (degrees)."""
import math

MM_PER = {"mm": 1.0, "cm": 10.0, "m": 1000.0, "inch": 25.4}
TOL_TYPES = ["None", "Basic", "Bilateral", "Limit", "Symmetric", "MIN", "MAX", "Fit", "Fit with tolerance", "Fit tolerance only"]
PRECISIONS = ["Document", "0", "1", "2", "3", "4", "5", "6", "7", "8"]
ARROW_STYLES = ["Filled", "Open", "Closed", "Slash", "Dot", "None"]
ARROW_PLACES = ["Smart", "Outside", "Inside"]
LINE_STYLES = ["Solid", "Dash", "Dot", "DashDot"]
SYMBOLS = [("Ø", "Diameter"), ("°", "Degree"), ("±", "Plus / minus"), ("□", "Square"), ("↧", "Depth"), ("⌴", "Counterbore"), ("⌵", "Countersink")]


def convert(value, frm, to):
    return value * MM_PER[frm] / MM_PER[to]


def _fmt(v, prec):
    s = f"{v:.{max(0, int(prec))}f}"
    return "0" + s[1:] if False else s


def _sgn(v, prec):
    return ("+" if v >= 0 else "-") + _fmt(abs(v), prec)


def format_dimension(d, value, doc_units="mm", doc_precision=2):
    """returns dict: text (main line), stack (top,bottom)|None, tol (upper,lower)|None, dual|None, text2, boxed, unit_suffix"""
    is_angle = d["kind"] == "angle"
    units = d.get("units", "mm") if d.get("override_units") and not is_angle else doc_units
    k = 1.0 if is_angle else MM_PER[doc_units] / MM_PER[units]
    shown = value * k
    prec = doc_precision if d.get("precision") in (None, "Document") else int(d["precision"])
    tprec = prec if d.get("tol_precision") in (None, "Document") else int(d["tol_precision"])
    up, lo = float(d.get("tol_upper", 0.0)) * k, float(d.get("tol_lower", 0.0)) * k
    tt = d.get("tol_type", "None")
    pre = {"diameter": "Ø", "radius": "R"}.get(d["kind"], "")
    suf = "°" if is_angle else ""
    main = _fmt(shown, prec)
    out = {"stack": None, "tol": None, "boxed": tt == "Basic", "dual": None, "text2": d.get("text2", ""), "unit": units if d.get("override_units") else ""}
    fit = d.get("fit", "")
    if tt == "Bilateral":
        out["tol"] = (_sgn(up, tprec), _sgn(-abs(lo), tprec))
    elif tt == "Limit":
        out["stack"] = (_fmt(shown + up, prec), _fmt(shown - abs(lo), prec))
        main = None
    elif tt == "Symmetric":
        main += " ±" + _fmt(abs(up), tprec)
    elif tt == "MIN":
        main += " MIN"
    elif tt == "MAX":
        main += " MAX"
    elif tt == "Fit":
        main += " " + fit
    elif tt == "Fit with tolerance":
        main += " " + fit
        out["tol"] = (_sgn(up, tprec), _sgn(-abs(lo), tprec))
    elif tt == "Fit tolerance only":
        out["tol"] = (_sgn(up, tprec), _sgn(-abs(lo), tprec))
    body = None if main is None else pre + main + suf
    tpl = d.get("text") or "<DIM>"
    if body is not None:
        text = tpl.replace("<DIM>", body).replace("<MOD-DIAM>", "Ø").replace("<MOD-DEG>", "°")
    else:
        text = tpl.replace("<DIM>", "").replace("<MOD-DIAM>", "Ø").replace("<MOD-DEG>", "°")
    if d.get("parens") and text:
        text = f"({text})"
    if d.get("uppercase"):
        text = text.upper()
        out["text2"] = out["text2"].upper()
    out["text"] = text
    if d.get("dual") and not is_angle:
        to = d.get("dual_units", "inch")
        if to == units:
            to = "mm" if units != "mm" else "inch"
        dv = convert(value, doc_units, to)
        dp = int(d.get("dual_precision", 3))
        if d.get("inward") and tt == "Limit":
            f = 10 ** dp
            dv = math.floor(dv * f) / f
        out["dual"] = "[" + pre + _fmt(dv, dp) + suf + "]"
    return out


def plain_text(d, value, doc_units="mm", doc_precision=2):
    f = format_dimension(d, value, doc_units, doc_precision)
    parts = [f["text"]]
    if f["stack"]:
        parts = [f"{f['stack'][0]} / {f['stack'][1]}"]
    if f["tol"]:
        parts.append(f"{f['tol'][0]}/{f['tol'][1]}")
    if f["dual"]:
        parts.append(f["dual"])
    return " ".join(p for p in parts if p)
