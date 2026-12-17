"""SketchManager: the single source of truth for a 2D sketch.
Entities, relations (constraints) and driving dimensions live here; the overlay only draws/edits them."""
import copy
import math
from app.core.geometry.geometry_math import Point2D
from app.core.sketch import geometry as G
from app.core.sketch.geometry import P, xy, dist, unit

COINCIDENT_TOL = 1e-6


class SketchManager:
    def __init__(self):
        self.entities = []
        self.relations = []
        self.dimensions = []
        self.construction_mode = False
        self.history = []
        self._undo_stack = []
        self._listeners = []
        self._next_id = 1
        self.current_plane = "Front Plane"

    # ------------------------------------------------------------ plumbing
    def subscribe(self, cb):
        self._listeners.append(cb)

    def _notify(self):
        for cb in self._listeners:
            try:
                cb(self.entities)
            except Exception as e:  # never let a view break the model
                print(f"Notify error: {e}")

    def _save_state(self):
        self._undo_stack.append(copy.deepcopy((self.entities, self.relations, self.dimensions, self._next_id)))
        if len(self._undo_stack) > 200:
            self._undo_stack.pop(0)

    def undo(self):
        if self._undo_stack:
            self.entities, self.relations, self.dimensions, self._next_id = self._undo_stack.pop()
            self._notify()
            return True
        return False

    def reset(self):
        self.entities, self.relations, self.dimensions = [], [], []
        self._undo_stack.clear()
        self.history.clear()
        self._next_id = 1
        self._notify()

    def export_state(self):
        return copy.deepcopy({"entities": self.entities, "relations": self.relations,
                              "dimensions": self.dimensions, "next_id": self._next_id})

    def import_state(self, state=None, items=None):
        if state:
            st = copy.deepcopy(state)
            self.entities, self.relations, self.dimensions = st["entities"], st["relations"], st["dimensions"]
            self._next_id = st["next_id"]
        else:
            self.entities = list(items or [])
            self.relations, self.dimensions = [], []
            self._next_id = 1 + max([e.get("id", 0) for e in self.entities] + [0])
            for e in self.entities:
                if "id" not in e:
                    e["id"] = self._new_id()
        self._undo_stack.clear()
        self._notify()

    def _new_id(self):
        i = self._next_id
        self._next_id += 1
        return i

    def _add(self, etype, **kw):
        e = {"id": self._new_id(), "type": etype, "is_construction": self.construction_mode}
        e.update(kw)
        self.entities.append(e)
        return e

    def find(self, eid):
        for e in self.entities:
            if e["id"] == eid:
                return e
        return None

    def set_construction_mode(self, enabled):
        self.construction_mode = bool(enabled)

    def set_plane(self, plane):
        self.current_plane = plane

    def _log(self, name, detail=""):
        self.history.append((name, detail))

    # -------------------------------------------------------------- creation
    def add_line(self, p1, p2):
        self._save_state()
        e = self._add("line", p1=P(*p1), p2=P(*p2))
        self._log("Line", f"({p1[0]:.1f},{p1[1]:.1f})->({p2[0]:.1f},{p2[1]:.1f})")
        self._notify()
        return e

    def add_circle(self, center, radius):
        self._save_state()
        e = self._add("circle", center=P(*center), radius=float(radius))
        self._log("Circle", f"C=({center[0]:.1f},{center[1]:.1f}) R={radius:.1f}")
        self._notify()
        return e

    def add_arc(self, center, radius, a1, a2):
        self._save_state()
        e = self._add("arc", center=P(*center), radius=float(radius), a1=float(a1) % 360, a2=float(a2) % 360)
        self._log("Arc", f"R={radius:.1f}")
        self._notify()
        return e

    def add_ellipse(self, center, rx, ry, rot=0.0):
        self._save_state()
        e = self._add("ellipse", center=P(*center), rx=float(rx), ry=float(ry), rot=float(rot))
        self._log("Ellipse")
        self._notify()
        return e

    def add_spline(self, points, closed=False):
        self._save_state()
        e = self._add("spline", points=[P(*p) for p in points], closed=bool(closed))
        self._log("Spline", f"{len(points)} pts")
        self._notify()
        return e

    def add_point(self, p):
        self._save_state()
        e = self._add("point", p=P(*p))
        self._log("Point")
        self._notify()
        return e

    def add_text(self, pos, text):
        self._save_state()
        e = self._add("text", pos=P(*pos), text=str(text))
        e["is_construction"] = True  # annotation: never part of a profile
        self._log("Text", text)
        self._notify()
        return e

    def add_polyline(self, pts, closed=True, label="Polygon", auto_relations=None):
        """chain of lines; auto_relations: list of ('horizontal'|'vertical', index)"""
        self._save_state()
        n = len(pts)
        made = []
        for i in range(n if closed else n - 1):
            made.append(self._add("line", p1=P(*pts[i]), p2=P(*pts[(i + 1) % n])))
        for kind, i in (auto_relations or []):
            self.relations.append({"id": self._new_id(), "type": kind, "ents": [made[i]["id"]], "refs": []})
        self._log(label, f"{n} pts")
        self._notify()
        return made

    def add_rectangle(self, p1, p2):
        x1, y1 = p1
        x2, y2 = p2
        pts = [(x1, y1), (x2, y1), (x2, y2), (x1, y2)]
        self.add_polyline(pts, True, "Rectangle", [("horizontal", 0), ("vertical", 1), ("horizontal", 2), ("vertical", 3)])
        return pts

    def add_slot(self, c1, c2, half_w):
        self._save_state()
        l1, l2, a2, a1 = G.slot_geometry(c1, c2, half_w)
        self._add("line", p1=P(*l1[0]), p2=P(*l1[1]))
        self._add("arc", center=P(*a2["center"]), radius=a2["radius"], a1=a2["a1"], a2=a2["a2"])
        self._add("line", p1=P(*l2[0]), p2=P(*l2[1]))
        self._add("arc", center=P(*a1["center"]), radius=a1["radius"], a1=a1["a1"], a2=a1["a2"])
        self._log("Slot")
        self._notify()

    def trim_at(self, x, y, tolerance=10.0):
        """power trim: remove the portion of the entity under (x,y) between its nearest intersections."""
        best, bd = None, float("inf")
        for e in self.entities:
            d = G.entity_distance(e, (x, y))
            if d < bd:
                best, bd = e, d
        if best is None or bd > tolerance:
            return False
        self._save_state()
        cuts = []
        for o in self.entities:
            if o is not best:
                cuts += G.intersect_entities(best, o)
        t = best["type"]
        done = False
        if t == "line" and cuts:
            a, b = xy(best["p1"]), xy(best["p2"])
            L = dist(a, b)
            ts = sorted(set([0.0, 1.0] + [dist(a, c) / L for c in cuts if L > 1e-9]))
            tc = min(1.0, max(0.0, dist(a, G_closest_on_seg((x, y), a, b)) / L))
            lo = max([v for v in ts if v <= tc + 1e-9] or [0.0])
            hi = min([v for v in ts if v >= tc - 1e-9] or [1.0])
            pt = lambda v: (a[0] + (b[0] - a[0]) * v, a[1] + (b[1] - a[1]) * v)
            self.entities.remove(best)
            if lo > 1e-6:
                self._add("line", p1=P(*a), p2=P(*pt(lo)), is_construction=best["is_construction"])
            if hi < 1 - 1e-6:
                self._add("line", p1=P(*pt(hi)), p2=P(*b), is_construction=best["is_construction"])
            done = True
        elif t in ("circle", "arc") and len(cuts) >= (2 if t == "circle" else 1):
            c = xy(best["center"])
            angs = sorted(set(round(math.degrees(math.atan2(p[1] - c[1], p[0] - c[0])) % 360, 6) for p in cuts))
            ac = math.degrees(math.atan2(y - c[1], x - c[0])) % 360
            if t == "circle":
                nxt = min(angs, key=lambda a: (a - ac) % 360)
                prv = min(angs, key=lambda a: (ac - a) % 360)
                if nxt != prv or len(angs) == 1:
                    self.entities.remove(best)
                    self._add("arc", center=P(*c), radius=best["radius"], a1=nxt, a2=prv, is_construction=best["is_construction"])
                    done = True
            else:
                a1, a2 = best["a1"], best["a2"]
                allp = sorted(set(angs + [a1, a2]), key=lambda a: (a - a1) % 360)
                lo = max([a for a in allp if (a - a1) % 360 <= (ac - a1) % 360 + 1e-9], key=lambda a: (a - a1) % 360)
                hi = min([a for a in allp if (a - a1) % 360 >= (ac - a1) % 360 - 1e-9], key=lambda a: (a - a1) % 360)
                self.entities.remove(best)
                if (lo - a1) % 360 > 1e-6:
                    self._add("arc", center=P(*c), radius=best["radius"], a1=a1, a2=lo, is_construction=best["is_construction"])
                if (a2 - hi) % 360 > 1e-6:
                    self._add("arc", center=P(*c), radius=best["radius"], a1=hi, a2=a2, is_construction=best["is_construction"])
                done = True
        if not done:
            self.entities.remove(best)
        self._purge_refs()
        self._log("Trim", f"({x:.1f},{y:.1f})")
        self._notify()
        return True

    def extend_at(self, x, y, tolerance=10.0):
        """extend the line end nearest to (x,y) up to the first entity it would hit."""
        cand = [(min(dist((x, y), xy(e["p1"])), dist((x, y), xy(e["p2"]))), e) for e in self.entities if e["type"] == "line"]
        if not cand:
            return False
        d, ln = min(cand, key=lambda t: t[0])
        if d > tolerance * 3:
            return False
        a, b = xy(ln["p1"]), xy(ln["p2"])
        key, origin, other = ("p2", b, a) if dist((x, y), b) < dist((x, y), a) else ("p1", a, b)
        direction = unit((origin[0] - other[0], origin[1] - other[1]))
        best = None
        for o in self.entities:
            if o is ln:
                continue
            for t, pt in G.ray_hits(origin, direction, o):
                if best is None or t < best[0]:
                    best = (t, pt)
        if not best:
            return False
        self._save_state()
        self._move_group(ln, key, best[1])
        self._log("Extend")
        self._notify()
        return True

    def delete_ids(self, ids):
        ids = set(ids)
        if not ids:
            return False
        self._save_state()
        self.entities = [e for e in self.entities if e["id"] not in ids]
        self._purge_refs()
        self._log("Delete", f"{len(ids)} entities")
        self._notify()
        return True

    def clear(self):
        if not self.entities:
            return
        self._save_state()
        self.entities.clear()
        self.relations.clear()
        self.dimensions.clear()
        self._log("Clear")
        self._notify()

    def _purge_refs(self):
        alive = {e["id"] for e in self.entities}
        self.relations = [r for r in self.relations if all(i in alive for i in r["ents"])]
        self.dimensions = [d for d in self.dimensions if all(i in alive for i in d["ents"])]

    # ------------------------------------------------------------ 2D editing
    def fillet(self, id1, id2, r):
        l1, l2 = self.find(id1), self.find(id2)
        if not l1 or not l2 or l1["type"] != "line" or l2["type"] != "line":
            return False
        res = G.fillet_lines(l1, l2, r)
        if not res:
            return False
        self._save_state()
        (k1, t1), (k2, t2), arc = res
        l1[k1], l2[k2] = P(*t1), P(*t2)
        self._add("arc", center=P(*arc["center"]), radius=arc["radius"], a1=arc["a1"], a2=arc["a2"])
        self._log("Fillet", f"R={r:.2f}")
        self._notify()
        return True

    def chamfer(self, id1, id2, d):
        l1, l2 = self.find(id1), self.find(id2)
        if not l1 or not l2 or l1["type"] != "line" or l2["type"] != "line":
            return False
        res = G.chamfer_lines(l1, l2, d)
        if not res:
            return False
        self._save_state()
        (k1, t1), (k2, t2) = res
        l1[k1], l2[k2] = P(*t1), P(*t2)
        self._add("line", p1=P(*t1), p2=P(*t2))
        self._log("Chamfer", f"D={d:.2f}")
        self._notify()
        return True

    def offset_ids(self, ids, d, side_pt=None):
        src = [e for e in (self.find(i) for i in ids) if e]
        if not src:
            return []
        bb = G.bbox(src)
        cx, cy = ((bb[0] + bb[2]) / 2, (bb[1] + bb[3]) / 2) if bb else (0, 0)
        self._save_state()
        made, pairs = [], []
        for e in src:
            t = e["type"]
            if t == "line":
                a, b = xy(e["p1"]), xy(e["p2"])
                u = unit((b[0] - a[0], b[1] - a[1]))
                n = (-u[1], u[0])
                ref = side_pt if (side_pt and len(src) == 1) else None
                if ref is not None:
                    sgn = 1.0 if ((ref[0] - a[0]) * n[0] + (ref[1] - a[1]) * n[1]) >= 0 else -1.0
                    off = abs(d) * sgn
                else:
                    mid = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
                    away = (mid[0] - cx) * n[0] + (mid[1] - cy) * n[1]
                    off = d if away >= 0 else -d
                ne = self._add("line", p1=P(a[0] + n[0] * off, a[1] + n[1] * off), p2=P(b[0] + n[0] * off, b[1] + n[1] * off))
                pairs.append((e, ne))
                made.append(ne)
            elif t in ("circle", "arc"):
                c = xy(e["center"])
                if side_pt and len(src) == 1:
                    sgn = 1.0 if dist(side_pt, c) >= e["radius"] else -1.0
                    r = e["radius"] + abs(d) * sgn
                else:
                    r = e["radius"] + d
                if r > 0.01:
                    kw = dict(center=P(*c), radius=r)
                    if t == "arc":
                        kw.update(a1=e["a1"], a2=e["a2"])
                    made.append(self._add(t, **kw))
        # join corners of offset chains
        for i, (e1, n1) in enumerate(pairs):
            for e2, n2 in pairs[i + 1:]:
                for k1 in ("p1", "p2"):
                    for k2 in ("p1", "p2"):
                        if dist(xy(e1[k1]), xy(e2[k2])) < 1e-6:
                            X = G.line_line_infinite(xy(n1["p1"]), xy(n1["p2"]), xy(n2["p1"]), xy(n2["p2"]))
                            if X:
                                n1[k1], n2[k2] = P(*X), P(*X)
        self._log("Offset", f"{d:+.2f}")
        self._notify()
        return made

    def _targets(self, ids):
        return [e for e in (self.find(i) for i in ids) if e] or []

    def _apply(self, ids, fn, label, copy_=False, **tkw):
        src = self._targets(ids)
        if not src:
            return []
        self._save_state()
        out = []
        for e in src:
            tgt = copy.deepcopy(e) if copy_ else e
            if copy_:
                tgt["id"] = self._new_id()
                self.entities.append(tgt)
            G.transform_entity(tgt, fn, **tkw)
            out.append(tgt)
        self._log(label)
        self._notify()
        return out

    def move_ids(self, ids, dx, dy, copy_=False):
        return self._apply(ids, lambda p: (p[0] + dx, p[1] + dy), "Copy" if copy_ else "Move", copy_)

    def rotate_ids(self, ids, center, deg, copy_=False):
        return self._apply(ids, G.rotate_fn(center, deg), "Rotate", copy_, d_angle=deg)

    def scale_ids(self, ids, center, k, copy_=False):
        return self._apply(ids, lambda p: (center[0] + (p[0] - center[0]) * k, center[1] + (p[1] - center[1]) * k),
                           "Scale", copy_, scale=k)

    def mirror_ids(self, ids, a, b, keep=True):
        fn, phi = G.reflect_fn(a, b)
        return self._apply(ids, fn, "Mirror", keep, mirror_phi=phi)

    def linear_pattern(self, ids, dx, dy, count):
        src = self._targets(ids)
        if not src or count < 2:
            return []
        self._save_state()
        out = []
        for k in range(1, int(count)):
            for e in src:
                c = copy.deepcopy(e)
                c["id"] = self._new_id()
                G.transform_entity(c, lambda p, k=k: (p[0] + dx * k, p[1] + dy * k))
                self.entities.append(c)
                out.append(c)
        self._log("Linear Pattern", f"x{count}")
        self._notify()
        return out

    def grid_pattern(self, ids, nx, ny, dx, dy):
        src = self._targets(ids)
        if not src:
            return []
        self._save_state()
        out = []
        for i in range(int(nx)):
            for j in range(int(ny)):
                if i == 0 and j == 0:
                    continue
                for e in src:
                    c = copy.deepcopy(e)
                    c["id"] = self._new_id()
                    G.transform_entity(c, lambda p, i=i, j=j: (p[0] + dx * i, p[1] + dy * j))
                    self.entities.append(c)
                    out.append(c)
        self._log("Grid Pattern", f"{nx}x{ny}")
        self._notify()
        return out

    def circular_pattern(self, ids, center, count, total_deg=360.0):
        src = self._targets(ids)
        if not src or count < 2:
            return []
        self._save_state()
        step = total_deg / count if abs(total_deg - 360.0) < 1e-9 else total_deg / (count - 1)
        out = []
        for k in range(1, int(count)):
            for e in src:
                c = copy.deepcopy(e)
                c["id"] = self._new_id()
                G.transform_entity(c, G.rotate_fn(center, step * k), d_angle=step * k)
                self.entities.append(c)
                out.append(c)
        self._log("Circular Pattern", f"x{count}")
        self._notify()
        return out

    # ---------------------------------------------- relations & dimensions
    def add_relation(self, kind, ids, refs=None):
        ids = list(ids)
        need = {"horizontal": 1, "vertical": 1, "fixed": 1, "parallel": 2, "perpendicular": 2, "equal": 2,
                "concentric": 2, "tangent": 2, "collinear": 2, "coincident": 2, "midpoint": 2}
        if kind not in need or len(ids) < need[kind]:
            return None
        self._save_state()
        if kind == "fixed":
            for i in ids:
                if self.find(i):
                    self.find(i)["fixed"] = True
            r = {"id": self._new_id(), "type": kind, "ents": ids, "refs": []}
        else:
            r = {"id": self._new_id(), "type": kind, "ents": ids[:need[kind]], "refs": refs or []}
        self.relations.append(r)
        self.solve()
        self._log("Relation", kind)
        self._notify()
        return r

    def remove_relation(self, rid):
        self._save_state()
        self.relations = [r for r in self.relations if r["id"] != rid]
        self._notify()

    def set_dimension(self, kind, ids, value, pos=None):
        self._save_state()
        for d in self.dimensions:
            if d["kind"] == kind and d["ents"] == list(ids):
                d["value"] = float(value)
                if pos:
                    d["pos"] = tuple(pos)
                break
        else:
            self.dimensions.append({"id": self._new_id(), "kind": kind, "ents": list(ids), "value": float(value),
                                    "pos": tuple(pos) if pos else None})
        self.solve()
        self._log("Dimension", f"{kind}={value:.3f}")
        self._notify()

    def remove_dimension(self, did):
        self._save_state()
        self.dimensions = [d for d in self.dimensions if d["id"] != did]
        self._notify()

    def dim_current(self, d):
        es = [self.find(i) for i in d["ents"]]
        if any(e is None for e in es):
            return d["value"]
        k, e = d["kind"], es[0]
        if k == "length":
            return dist(xy(e["p1"]), xy(e["p2"]))
        if k == "hlength":
            return abs(e["p2"].x - e["p1"].x)
        if k == "vlength":
            return abs(e["p2"].y - e["p1"].y)
        if k == "diameter":
            return e["radius"] * 2
        if k == "radius":
            return e["radius"]
        if k == "angle" and len(es) == 2:
            return abs(self._angle_between(es[0], es[1])[0])
        return d["value"]

    def _line_dirs(self, l1, l2):
        a1, b1, a2, b2 = xy(l1["p1"]), xy(l1["p2"]), xy(l2["p1"]), xy(l2["p2"])
        piv = None
        for p in (a1, b1):
            for q in (a2, b2):
                if dist(p, q) < 1e-6:
                    piv = p
        if piv is None:
            return unit((b1[0] - a1[0], b1[1] - a1[1])), unit((b2[0] - a2[0], b2[1] - a2[1])), a2
        far1 = b1 if dist(a1, piv) < 1e-6 else a1
        far2 = b2 if dist(a2, piv) < 1e-6 else a2
        return unit((far1[0] - piv[0], far1[1] - piv[1])), unit((far2[0] - piv[0], far2[1] - piv[1])), piv

    def _angle_between(self, l1, l2):
        d1, d2, piv = self._line_dirs(l1, l2)
        return math.degrees(math.atan2(d1[0] * d2[1] - d1[1] * d2[0], d1[0] * d2[0] + d1[1] * d2[1])), piv

    # ------------------------------------------------------------ solver
    def _movable_ends(self):
        for e in self.entities:
            if e["type"] == "line":
                yield e, "p1"
                yield e, "p2"
            elif e["type"] == "arc":
                yield e, "a1"
                yield e, "a2"

    def _get_point(self, e, key):
        if e["type"] == "arc" and key in ("a1", "a2"):
            s, en = G.arc_end_points(e)
            return s if key == "a1" else en
        return xy(e[key])

    def _set_arc_end(self, e, key, pt):
        c = xy(e["center"])
        e[key] = math.degrees(math.atan2(pt[1] - c[1], pt[0] - c[0])) % 360

    def _move_group(self, e, key, newpt):
        """move a point and every endpoint coincident with it."""
        if e.get("fixed"):
            return 0.0
        old = self._get_point(e, key)
        mv = dist(old, newpt)
        if mv < 1e-12:
            return 0.0
        if key in ("center", "p"):
            e[key] = P(*newpt)
            return mv
        for o, k in list(self._movable_ends()):
            if o.get("fixed"):
                continue
            if dist(self._get_point(o, k), old) <= COINCIDENT_TOL:
                if o["type"] == "arc":
                    self._set_arc_end(o, k, newpt)
                else:
                    o[k] = P(*newpt)
        return mv

    def solve(self, iterations=60):
        for _ in range(iterations):
            moved = 0.0
            for r in self.relations:
                moved += self._apply_relation(r)
            for d in self.dimensions:
                moved += self._apply_dimension(d)
            if moved < 1e-9:
                return True
        return False

    def _apply_relation(self, r):
        es = [self.find(i) for i in r["ents"]]
        if any(e is None for e in es):
            return 0.0
        k, mv = r["type"], 0.0
        e = es[0]
        if k == "horizontal" and e["type"] == "line":
            mv += self._move_group(e, "p2", (e["p2"].x, e["p1"].y))
        elif k == "vertical" and e["type"] == "line":
            mv += self._move_group(e, "p2", (e["p1"].x, e["p2"].y))
        elif k in ("parallel", "perpendicular") and len(es) == 2 and es[0]["type"] == "line" == es[1]["type"]:
            a, b = es
            da = unit((a["p2"].x - a["p1"].x, a["p2"].y - a["p1"].y))
            ln = dist(xy(b["p1"]), xy(b["p2"]))
            tgt = da if k == "parallel" else (-da[1], da[0])
            cur = unit((b["p2"].x - b["p1"].x, b["p2"].y - b["p1"].y))
            if tgt[0] * cur[0] + tgt[1] * cur[1] < 0:
                tgt = (-tgt[0], -tgt[1])
            mv += self._move_group(b, "p2", (b["p1"].x + tgt[0] * ln, b["p1"].y + tgt[1] * ln))
        elif k == "equal" and len(es) == 2:
            a, b = es
            if a["type"] == "line" and b["type"] == "line":
                u = unit((b["p2"].x - b["p1"].x, b["p2"].y - b["p1"].y))
                ln = dist(xy(a["p1"]), xy(a["p2"]))
                mv += self._move_group(b, "p2", (b["p1"].x + u[0] * ln, b["p1"].y + u[1] * ln))
            elif "radius" in a and "radius" in b and abs(a["radius"] - b["radius"]) > 1e-9:
                mv += abs(a["radius"] - b["radius"])
                b["radius"] = a["radius"]
        elif k == "concentric" and len(es) == 2 and "center" in es[0] and "center" in es[1]:
            mv += self._move_group(es[1], "center", xy(es[0]["center"]))
        elif k == "coincident" and len(r["refs"]) == 2:
            (i1, k1), (i2, k2) = r["refs"]
            a, b = self.find(i1), self.find(i2)
            if a and b:
                mv += self._move_group(b, k2, self._get_point(a, k1))
        elif k == "collinear" and len(es) == 2 and es[0]["type"] == "line" == es[1]["type"]:
            a, b = es
            p, q = xy(a["p1"]), xy(a["p2"])
            u = unit((q[0] - p[0], q[1] - p[1]))
            for key in ("p1", "p2"):
                v = xy(b[key])
                t = (v[0] - p[0]) * u[0] + (v[1] - p[1]) * u[1]
                mv += self._move_group(b, key, (p[0] + u[0] * t, p[1] + u[1] * t))
        elif k == "tangent" and len(es) == 2:
            ln, ci = (es[0], es[1]) if es[0]["type"] == "line" else (es[1], es[0])
            if ln["type"] == "line" and "radius" in ci:
                c = xy(ci["center"])
                a, b = xy(ln["p1"]), xy(ln["p2"])
                u = unit((b[0] - a[0], b[1] - a[1]))
                d = abs((c[0] - a[0]) * u[1] - (c[1] - a[1]) * u[0])
                if abs(d - ci["radius"]) > 1e-9 and d > 0.01:
                    mv += abs(d - ci["radius"])
                    ci["radius"] = d
        elif k == "midpoint" and len(r["refs"]) >= 1 and es[1]["type"] == "line":
            a = self.find(r["refs"][0][0])
            if a:
                ln = es[1]
                mv += self._move_group(a, r["refs"][0][1], ((ln["p1"].x + ln["p2"].x) / 2, (ln["p1"].y + ln["p2"].y) / 2))
        return mv

    def _apply_dimension(self, d):
        es = [self.find(i) for i in d["ents"]]
        if any(e is None for e in es):
            return 0.0
        k, v, e = d["kind"], d["value"], es[0]
        if k in ("length", "hlength", "vlength") and e["type"] == "line":
            a, b = xy(e["p1"]), xy(e["p2"])
            if k == "length":
                u = unit((b[0] - a[0], b[1] - a[1])) if dist(a, b) > 1e-9 else (1.0, 0.0)
                tgt = (a[0] + u[0] * v, a[1] + u[1] * v)
            elif k == "hlength":
                tgt = (a[0] + (1 if b[0] >= a[0] else -1) * v, b[1])
            else:
                tgt = (b[0], a[1] + (1 if b[1] >= a[1] else -1) * v)
            if e.get("fixed"):
                return 0.0
            return self._move_group(e, "p2", tgt)
        if k in ("diameter", "radius") and "radius" in e:
            r = v / 2.0 if k == "diameter" else v
            if abs(e["radius"] - r) > 1e-9:
                m = abs(e["radius"] - r)
                e["radius"] = max(1e-6, r)
                return m
        if k == "angle" and len(es) == 2 and es[0]["type"] == "line" == es[1]["type"]:
            cur, piv = self._angle_between(es[0], es[1])
            tgt = math.copysign(abs(v), cur if abs(cur) > 1e-9 else 1.0)
            delta = tgt - cur
            if abs(delta) < 1e-7:
                return 0.0
            b = es[1]
            rf = G.rotate_fn(piv, delta)
            mv = 0.0
            for key in ("p1", "p2"):
                if dist(xy(b[key]), piv) > 1e-6:
                    mv += self._move_group(b, key, rf(xy(b[key])))
            return mv + abs(delta) * 1e-3
        return 0.0

    # ------------------------------------------------------------ interactive drag
    def begin_drag(self):
        self._save_state()

    def drag_point(self, eid, key, pt):
        e = self.find(eid)
        if e is None:
            return
        if key == "radius" and "center" in e:
            e["radius"] = max(0.01, dist(xy(e["center"]), pt))
        else:
            self._move_group(e, key, pt)
        self.solve()
        self._notify()

    # ------------------------------------------------------------ queries
    def validate(self):
        """returns list of (level, message) problems"""
        out = []
        for e in self.entities:
            if e["type"] == "line" and dist(xy(e["p1"]), xy(e["p2"])) < 1.0e-3:
                out.append(("error", "Zero-length line"))
            elif "radius" in e and e["radius"] <= 1e-3:
                out.append(("error", "Illogical radius"))
        return out


def G_closest_on_seg(p, a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    l2 = dx * dx + dy * dy
    t = 0.0 if l2 < 1e-12 else max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / l2))
    return (a[0] + t * dx, a[1] + t * dy)
