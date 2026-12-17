"""Pure-python 2D sketch geometry (no Qt).  Points are (x, y) tuples unless noted.
Entities are dicts: {"id","type","is_construction", ...} using Point2D for points."""
import math
from app.core.geometry.geometry_math import Point2D

EPS = 1e-9


def P(x, y):
    return Point2D(float(x), float(y))


def xy(p):
    return (float(p.x), float(p.y))


def dist(a, b):
    return math.hypot(a[0] - b[0], a[1] - b[1])


def unit(v):
    n = math.hypot(v[0], v[1])
    return (v[0] / n, v[1] / n) if n > EPS else (0.0, 0.0)


def norm_deg(a):
    return a % 360.0


def ang_in_arc(a, a1, a2, tol=1e-6):
    span = (a2 - a1) % 360.0 or 360.0
    return (a - a1) % 360.0 <= span + tol


# ---------------------------------------------------------------- sampling
def arc_points(c, r, a1, a2, n=None):
    span = (a2 - a1) % 360.0 or 360.0
    n = n or max(6, int(span / 6.0))
    return [(c[0] + r * math.cos(math.radians(a1 + span * i / n)),
             c[1] + r * math.sin(math.radians(a1 + span * i / n))) for i in range(n + 1)]


def ellipse_points(c, rx, ry, rot_deg=0.0, n=72):
    cr, sr = math.cos(math.radians(rot_deg)), math.sin(math.radians(rot_deg))
    out = []
    for i in range(n + 1):
        t = 2 * math.pi * i / n
        x, y = rx * math.cos(t), ry * math.sin(t)
        out.append((c[0] + x * cr - y * sr, c[1] + x * sr + y * cr))
    return out


def spline_points(pts, closed=False, per_seg=10):
    pts = [tuple(p) for p in pts]
    if len(pts) < 3:
        return pts + ([pts[0]] if closed and pts else [])
    P_ = pts + [pts[0]] if closed else pts
    ext = ([P_[-2]] if closed else [P_[0]]) + P_ + ([P_[1]] if closed else [P_[-1]])
    out = []
    for i in range(1, len(ext) - 2):
        p0, p1, p2, p3 = ext[i - 1], ext[i], ext[i + 1], ext[i + 2]
        for k in range(per_seg):
            t = k / per_seg
            t2, t3 = t * t, t * t * t
            out.append(tuple(0.5 * ((2 * p1[j]) + (-p0[j] + p2[j]) * t + (2 * p0[j] - 5 * p1[j] + 4 * p2[j] - p3[j]) * t2
                                   + (-p0[j] + 3 * p1[j] - 3 * p2[j] + p3[j]) * t3) for j in (0, 1)))
    out.append(P_[-1])
    return out


def entity_polyline(e):
    t = e["type"]
    if t == "line":
        return [xy(e["p1"]), xy(e["p2"])]
    if t == "circle":
        return arc_points(xy(e["center"]), e["radius"], 0, 360, 72)
    if t == "arc":
        return arc_points(xy(e["center"]), e["radius"], e["a1"], e["a2"])
    if t == "ellipse":
        return ellipse_points(xy(e["center"]), e["rx"], e["ry"], e.get("rot", 0.0))
    if t == "spline":
        return spline_points([xy(p) for p in e["points"]], e.get("closed", False))
    if t == "point":
        return [xy(e["p"])]
    return []


def is_closed_entity(e):
    return e["type"] in ("circle", "ellipse") or (e["type"] == "spline" and e.get("closed"))


def arc_end_points(e):
    c, r = xy(e["center"]), e["radius"]
    f = lambda a: (c[0] + r * math.cos(math.radians(a)), c[1] + r * math.sin(math.radians(a)))
    return f(e["a1"]), f(e["a2"])


def entity_endpoints(e):
    t = e["type"]
    if t == "line":
        return [("p1", xy(e["p1"])), ("p2", xy(e["p2"]))]
    if t == "arc":
        s, en = arc_end_points(e)
        return [("a1", s), ("a2", en)]
    if t == "spline" and not e.get("closed") and e["points"]:
        return [("first", xy(e["points"][0])), ("last", xy(e["points"][-1]))]
    return []


def seg_dist(p, a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    l2 = dx * dx + dy * dy
    t = 0.0 if l2 < EPS else max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / l2))
    return math.hypot(p[0] - (a[0] + t * dx), p[1] - (a[1] + t * dy))


def entity_distance(e, p):
    t = e["type"]
    if t == "line":
        return seg_dist(p, xy(e["p1"]), xy(e["p2"]))
    if t == "circle":
        return abs(dist(p, xy(e["center"])) - e["radius"])
    if t == "arc":
        c = xy(e["center"])
        a = math.degrees(math.atan2(p[1] - c[1], p[0] - c[0]))
        if ang_in_arc(a, e["a1"], e["a2"]):
            return abs(dist(p, c) - e["radius"])
        s, en = arc_end_points(e)
        return min(dist(p, s), dist(p, en))
    if t == "point":
        return dist(p, xy(e["p"]))
    pl = entity_polyline(e)
    if len(pl) == 1:
        return dist(p, pl[0])
    return min((seg_dist(p, pl[i], pl[i + 1]) for i in range(len(pl) - 1)), default=1e9)


# ------------------------------------------------------------ intersections
def _prims(e):
    t = e["type"]
    if t == "line":
        return [("seg", xy(e["p1"]), xy(e["p2"]))]
    if t == "circle":
        return [("circ", xy(e["center"]), e["radius"], None)]
    if t == "arc":
        return [("circ", xy(e["center"]), e["radius"], (e["a1"], e["a2"]))]
    pl = entity_polyline(e)
    return [("seg", pl[i], pl[i + 1]) for i in range(len(pl) - 1)]


def seg_seg(a, b, c, d):
    r = (b[0] - a[0], b[1] - a[1])
    s = (d[0] - c[0], d[1] - c[1])
    den = r[0] * s[1] - r[1] * s[0]
    if abs(den) < EPS:
        return None
    qp = (c[0] - a[0], c[1] - a[1])
    t = (qp[0] * s[1] - qp[1] * s[0]) / den
    u = (qp[0] * r[1] - qp[1] * r[0]) / den
    if -1e-9 <= t <= 1 + 1e-9 and -1e-9 <= u <= 1 + 1e-9:
        return (a[0] + t * r[0], a[1] + t * r[1])
    return None


def line_circle(a, b, c, r, ray=False):
    """returns list of (t, point) along a->b (t unbounded when ray)"""
    d = (b[0] - a[0], b[1] - a[1])
    f = (a[0] - c[0], a[1] - c[1])
    A = d[0] ** 2 + d[1] ** 2
    if A < EPS:
        return []
    B = 2 * (f[0] * d[0] + f[1] * d[1])
    C = f[0] ** 2 + f[1] ** 2 - r * r
    disc = B * B - 4 * A * C
    if disc < 0:
        return []
    sq = math.sqrt(disc)
    out = []
    for t in ((-B - sq) / (2 * A), (-B + sq) / (2 * A)):
        if ray or -1e-9 <= t <= 1 + 1e-9:
            out.append((t, (a[0] + t * d[0], a[1] + t * d[1])))
    return out


def circ_circ(c1, r1, c2, r2):
    d = dist(c1, c2)
    if d < EPS or d > r1 + r2 + 1e-9 or d < abs(r1 - r2) - 1e-9:
        return []
    a = (r1 * r1 - r2 * r2 + d * d) / (2 * d)
    h = math.sqrt(max(0.0, r1 * r1 - a * a))
    mx, my = c1[0] + a * (c2[0] - c1[0]) / d, c1[1] + a * (c2[1] - c1[1]) / d
    ox, oy = h * (c2[1] - c1[1]) / d, h * (c2[0] - c1[0]) / d
    pts = [(mx + ox, my - oy)]
    if h > 1e-9:
        pts.append((mx - ox, my + oy))
    return pts


def _on_arc(p, c, span):
    if span is None:
        return True
    return ang_in_arc(math.degrees(math.atan2(p[1] - c[1], p[0] - c[0])), span[0], span[1])


def intersect_entities(e1, e2):
    out = []
    for p in _prims(e1):
        for q in _prims(e2):
            if p[0] == "seg" and q[0] == "seg":
                r = seg_seg(p[1], p[2], q[1], q[2])
                if r:
                    out.append(r)
            elif p[0] == "seg" and q[0] == "circ":
                out += [pt for _, pt in line_circle(p[1], p[2], q[1], q[2]) if _on_arc(pt, q[1], q[3])]
            elif p[0] == "circ" and q[0] == "seg":
                out += [pt for _, pt in line_circle(q[1], q[2], p[1], p[2]) if _on_arc(pt, p[1], p[3])]
            else:
                out += [pt for pt in circ_circ(p[1], p[2], q[1], q[2]) if _on_arc(pt, p[1], p[3]) and _on_arc(pt, q[1], q[3])]
    ded = []
    for pt in out:
        if not any(dist(pt, d) < 1e-6 for d in ded):
            ded.append(pt)
    return ded


def ray_hits(origin, direction, e):
    """parameters t>eps along ray hitting entity e -> list of (t, point)"""
    far = (origin[0] + direction[0] * 1e6, origin[1] + direction[1] * 1e6)
    hits = []
    for q in _prims(e):
        if q[0] == "seg":
            r = seg_seg(origin, far, q[1], q[2])
            if r:
                hits.append((dist(origin, r), r))
        else:
            for t, pt in line_circle(origin, far, q[1], q[2]):
                if _on_arc(pt, q[1], q[3]):
                    hits.append((dist(origin, pt), pt))
    return sorted(h for h in hits if h[0] > 1e-6)


def line_line_infinite(a, b, c, d):
    r = (b[0] - a[0], b[1] - a[1])
    s = (d[0] - c[0], d[1] - c[1])
    den = r[0] * s[1] - r[1] * s[0]
    if abs(den) < EPS:
        return None
    t = ((c[0] - a[0]) * s[1] - (c[1] - a[1]) * s[0]) / den
    return (a[0] + t * r[0], a[1] + t * r[1])


# ----------------------------------------------------------------- builders
def fillet_lines(l1, l2, r):
    """returns (new_p_for_l1:(key,pt), new_p_for_l2:(key,pt), arc_params) or None"""
    a1, b1, a2, b2 = xy(l1["p1"]), xy(l1["p2"]), xy(l2["p1"]), xy(l2["p2"])
    X = line_line_infinite(a1, b1, a2, b2)
    if X is None:
        return None
    k1, f1 = ("p1", b1) if dist(a1, X) < dist(b1, X) else ("p2", a1)
    k2, f2 = ("p1", b2) if dist(a2, X) < dist(b2, X) else ("p2", a2)
    d1, d2 = unit((f1[0] - X[0], f1[1] - X[1])), unit((f2[0] - X[0], f2[1] - X[1]))
    cosv = max(-1.0, min(1.0, d1[0] * d2[0] + d1[1] * d2[1]))
    th = math.acos(cosv)
    if th < 1e-3 or abs(th - math.pi) < 1e-3:
        return None
    t = r / math.tan(th / 2)
    if t > dist(f1, X) + 1e-9 or t > dist(f2, X) + 1e-9:
        return None
    T1 = (X[0] + d1[0] * t, X[1] + d1[1] * t)
    T2 = (X[0] + d2[0] * t, X[1] + d2[1] * t)
    bis = unit((d1[0] + d2[0], d1[1] + d2[1]))
    cd = r / math.sin(th / 2)
    C = (X[0] + bis[0] * cd, X[1] + bis[1] * cd)
    s = math.degrees(math.atan2(T1[1] - C[1], T1[0] - C[0]))
    e = math.degrees(math.atan2(T2[1] - C[1], T2[0] - C[0]))
    if (e - s) % 360.0 > 180.0:
        s, e = e, s
    return (k1, T1), (k2, T2), {"center": C, "radius": r, "a1": s % 360, "a2": e % 360}


def chamfer_lines(l1, l2, d):
    a1, b1, a2, b2 = xy(l1["p1"]), xy(l1["p2"]), xy(l2["p1"]), xy(l2["p2"])
    X = line_line_infinite(a1, b1, a2, b2)
    if X is None:
        return None
    k1, f1 = ("p1", b1) if dist(a1, X) < dist(b1, X) else ("p2", a1)
    k2, f2 = ("p1", b2) if dist(a2, X) < dist(b2, X) else ("p2", a2)
    if d > dist(f1, X) + 1e-9 or d > dist(f2, X) + 1e-9:
        return None
    d1, d2 = unit((f1[0] - X[0], f1[1] - X[1])), unit((f2[0] - X[0], f2[1] - X[1]))
    T1 = (X[0] + d1[0] * d, X[1] + d1[1] * d)
    T2 = (X[0] + d2[0] * d, X[1] + d2[1] * d)
    return (k1, T1), (k2, T2)


def tangent_arc(p0, tangent, end):
    """arc starting at p0 with direction `tangent`, ending at `end`. returns arc params or None"""
    t = unit(tangent)
    n = (-t[1], t[0])
    ch = (end[0] - p0[0], end[1] - p0[1])
    den = 2 * (n[0] * ch[0] + n[1] * ch[1])
    if abs(den) < EPS:
        return None
    s = (ch[0] ** 2 + ch[1] ** 2) / den
    C = (p0[0] + n[0] * s, p0[1] + n[1] * s)
    r = abs(s)
    a0 = math.degrees(math.atan2(p0[1] - C[1], p0[0] - C[0]))
    a1 = math.degrees(math.atan2(end[1] - C[1], end[0] - C[0]))
    ccw = (-(p0[1] - C[1]) * t[0] + (p0[0] - C[0]) * t[1]) > 0
    if ccw:
        return {"center": C, "radius": r, "a1": a0 % 360, "a2": a1 % 360}
    return {"center": C, "radius": r, "a1": a1 % 360, "a2": a0 % 360}


def circle_3pts(a, b, c):
    d = 2 * (a[0] * (b[1] - c[1]) + b[0] * (c[1] - a[1]) + c[0] * (a[1] - b[1]))
    if abs(d) < EPS:
        return None
    ux = ((a[0] ** 2 + a[1] ** 2) * (b[1] - c[1]) + (b[0] ** 2 + b[1] ** 2) * (c[1] - a[1]) + (c[0] ** 2 + c[1] ** 2) * (a[1] - b[1])) / d
    uy = ((a[0] ** 2 + a[1] ** 2) * (c[0] - b[0]) + (b[0] ** 2 + b[1] ** 2) * (a[0] - c[0]) + (c[0] ** 2 + c[1] ** 2) * (b[0] - a[0])) / d
    return (ux, uy), math.hypot(a[0] - ux, a[1] - uy)


def arc_3pts(start, end, through):
    cr = circle_3pts(start, through, end)
    if not cr:
        return None
    c, r = cr
    ang = lambda p: math.degrees(math.atan2(p[1] - c[1], p[0] - c[0])) % 360
    s, e, m = ang(start), ang(end), ang(through)
    if ang_in_arc(m, s, e):
        return {"center": c, "radius": r, "a1": s, "a2": e}
    return {"center": c, "radius": r, "a1": e, "a2": s}


def regular_polygon(center, vertex, sides, circumscribed=False):
    r = dist(center, vertex)
    a0 = math.atan2(vertex[1] - center[1], vertex[0] - center[0])
    if circumscribed:
        r = r / math.cos(math.pi / sides)
        a0 += math.pi / sides
    return [(center[0] + r * math.cos(a0 + 2 * math.pi * i / sides),
             center[1] + r * math.sin(a0 + 2 * math.pi * i / sides)) for i in range(sides)]


def slot_geometry(c1, c2, half_w):
    """straight slot: returns (line1, line2, arc_at_c2, arc_at_c1) param tuples"""
    ux, uy = unit((c2[0] - c1[0], c2[1] - c1[1]))
    nx, ny = -uy, ux
    a = (c1[0] + nx * half_w, c1[1] + ny * half_w)
    b = (c2[0] + nx * half_w, c2[1] + ny * half_w)
    c = (c2[0] - nx * half_w, c2[1] - ny * half_w)
    d = (c1[0] - nx * half_w, c1[1] - ny * half_w)
    ang = math.degrees(math.atan2(uy, ux))
    return (a, b), (c, d), {"center": c2, "radius": half_w, "a1": (ang - 90) % 360, "a2": (ang + 90) % 360}, \
           {"center": c1, "radius": half_w, "a1": (ang + 90) % 360, "a2": (ang - 90) % 360}


# --------------------------------------------------------------- transforms
def transform_entity(e, fp, d_angle=0.0, scale=1.0, mirror_phi=None):
    """in-place transform. fp: (x,y)->(x,y). For mirror pass mirror_phi=axis angle (deg)."""
    t = e["type"]
    mp = lambda p: P(*fp(xy(p)))
    if t == "line":
        e["p1"], e["p2"] = mp(e["p1"]), mp(e["p2"])
    elif t in ("circle", "arc", "ellipse"):
        e["center"] = mp(e["center"])
        if t == "circle":
            e["radius"] *= scale
        elif t == "arc":
            e["radius"] *= scale
            if mirror_phi is not None:
                a1, a2 = e["a1"], e["a2"]
                e["a1"], e["a2"] = (2 * mirror_phi - a2) % 360, (2 * mirror_phi - a1) % 360
            else:
                e["a1"], e["a2"] = (e["a1"] + d_angle) % 360, (e["a2"] + d_angle) % 360
        else:
            e["rx"] *= scale
            e["ry"] *= scale
            e["rot"] = (2 * mirror_phi - e.get("rot", 0.0)) if mirror_phi is not None else e.get("rot", 0.0) + d_angle
    elif t == "spline":
        e["points"] = [mp(p) for p in e["points"]]
    elif t == "point":
        e["p"] = mp(e["p"])
    elif t == "text":
        e["pos"] = mp(e["pos"])
    return e


def reflect_fn(a, b):
    dx, dy = unit((b[0] - a[0], b[1] - a[1]))

    def f(p):
        vx, vy = p[0] - a[0], p[1] - a[1]
        dot = vx * dx + vy * dy
        return (a[0] + 2 * dot * dx - vx, a[1] + 2 * dot * dy - vy)
    return f, math.degrees(math.atan2(dy, dx))


def rotate_fn(c, deg):
    cs, sn = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return lambda p: (c[0] + (p[0] - c[0]) * cs - (p[1] - c[1]) * sn, c[1] + (p[0] - c[0]) * sn + (p[1] - c[1]) * cs)


def bbox(entities):
    pts = [p for e in entities for p in entity_polyline(e)]
    if not pts:
        return None
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return min(xs), min(ys), max(xs), max(ys)
