"""Interactive sketch tools. Every tool edits the SketchManager (model) and previews through the overlay.
Coordinates handed to tools are model-space mm (y up) and already snapped."""
import math
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QInputDialog
from app.core.sketch import geometry as G
from app.core.sketch.geometry import dist, unit
from app.ui.dialogs import PropertyDialog, F


def ask_float(ov, title, label, default, lo=-1e6, hi=1e6):
    v, ok = QInputDialog.getDouble(ov, title, label, float(default), lo, hi, 3)
    return v if ok else None


def ask_int(ov, title, label, default, lo=1, hi=500):
    v, ok = QInputDialog.getInt(ov, title, label, int(default), lo, hi)
    return v if ok else None


class Tool:
    def __init__(self, ov):
        self.ov, self.m, self.pts = ov, ov.manager, []

    def click(self, p, raw, ev):
        pass

    def move(self, p, raw, down):
        pass

    def release(self, p, raw):
        pass

    def right_click(self, p):
        self.ov.finish_current_tool()

    def double_click(self):
        self.ov.finish_current_tool()

    def finish(self):
        pass

    def cancel(self):
        self.ov.clear_preview()

    def prev(self, prims):
        self.ov.set_preview(prims)

    def end(self, kind, label):
        self.ov.created(kind, label)
        self.ov.tool_done()

    def later(self, fn):
        QTimer.singleShot(0, fn)


class SelectTool(Tool):
    """default mode: click to select, drag end points / centres / radii (solver keeps relations & dimensions)"""
    def __init__(self, ov):
        super().__init__(ov)
        self.drag, self.started = None, False

    def _handle(self, raw):
        tol = self.ov.px(9)
        best, bd = None, tol
        for e in self.m.entities:
            cands = [(k, pt) for k, pt in G.entity_endpoints(e) if e["type"] in ("line", "arc")]
            if e["type"] in ("circle", "arc", "ellipse"):
                cands.append(("center", G.xy(e["center"])))
            if e["type"] == "point":
                cands.append(("p", G.xy(e["p"])))
            for k, pt in cands:
                d = dist(raw, pt)
                if d < bd:
                    best, bd = (e["id"], k), d
        if best is None:
            for e in self.m.entities:
                if "radius" in e and e["id"] in self.ov.selection and e["type"] in ("circle", "arc"):
                    if abs(dist(raw, G.xy(e["center"])) - e["radius"]) < tol:
                        return (e["id"], "radius")
        return best

    def click(self, p, raw, ev):
        h = self._handle(raw)
        e = self.ov.pick(raw)
        ctrl = bool(ev.modifiers() & Qt.ControlModifier)
        if h:
            self.drag, self.started = h, False
            if h[0] not in self.ov.selection:
                self.ov.select([h[0]], add=ctrl)
            return
        if e:
            self.ov.toggle_select(e["id"]) if ctrl else self.ov.select([e["id"]])
        else:
            self.ov.clear_selection()

    def move(self, p, raw, down):
        if self.drag and down:
            if not self.started:
                self.m.begin_drag()
                self.started = True
            eid, key = self.drag
            self.m.drag_point(eid, key, raw if key == "radius" else p)

    def release(self, p, raw):
        if self.drag and self.started:
            self.ov.historyRecorded.emit("Drag Entity")
            self.ov.validate_sketch_logic()
        self.drag, self.started = None, False

    def right_click(self, p):
        self.ov.clear_selection()

    def double_click(self):
        pass


class LineTool(Tool):
    def __init__(self, ov, mode="line"):
        super().__init__(ov)
        self.mode = mode

    def _add(self, a, b):
        prev = self.m.construction_mode
        if self.mode == "center":
            self.m.set_construction_mode(True)
        self.m.add_line(a, b)
        self.m.set_construction_mode(prev)
        self.ov.created("line", "Centerline" if self.mode == "center" else "Line")

    def click(self, p, raw, ev):
        if not self.pts:
            self.pts = [p]
            return
        e = self.ov.line_constrain(self.pts[0], p)
        if self.mode == "mid":
            c = self.pts[0]
            self._add((2 * c[0] - e[0], 2 * c[1] - e[1]), e)
            self.ov.tool_done()
        elif dist(self.pts[0], e) > 1e-6:
            self._add(self.pts[0], e)
            self.pts = [e]

    def move(self, p, raw, down):
        if self.pts:
            e = self.ov.line_constrain(self.pts[0], p)
            a = self.pts[0] if self.mode != "mid" else (2 * self.pts[0][0] - e[0], 2 * self.pts[0][1] - e[1])
            self.prev([("poly", [a, e]), ("text", ((a[0] + e[0]) / 2, (a[1] + e[1]) / 2), f"{dist(a, e):.2f}")])

    def finish(self):
        self.pts = []


class PointTool(Tool):
    def click(self, p, raw, ev):
        self.m.add_point(p)
        self.ov.created("point", "Point")


class CircleTool(Tool):
    def __init__(self, ov, mode="center"):
        super().__init__(ov)
        self.mode, self.n = mode, (3 if mode == "perimeter" else 2)

    def _shape(self, pts):
        if self.mode == "center" and len(pts) == 2:
            return pts[0], dist(pts[0], pts[1])
        if self.mode == "diameter" and len(pts) == 2:
            return ((pts[0][0] + pts[1][0]) / 2, (pts[0][1] + pts[1][1]) / 2), dist(pts[0], pts[1]) / 2
        if self.mode == "perimeter" and len(pts) == 3:
            return G.circle_3pts(*pts) or (None, None)
        return None, None

    def click(self, p, raw, ev):
        self.pts.append(p)
        if len(self.pts) == self.n:
            c, r = self._shape(self.pts)
            if c is not None and r > 1e-3:
                self.m.add_circle(c, r)
                self.end("circle", "Circle")
            else:
                self.pts = []

    def move(self, p, raw, down):
        if self.pts:
            pts = self.pts + [p]
            c, r = self._shape(pts)
            if c is not None:
                self.prev([("circle", c, r), ("text", c, f"Ø{2 * r:.2f}")])
            elif len(pts) >= 2:
                self.prev([("poly", pts)])


class RectTool(Tool):
    def __init__(self, ov, mode="corner"):
        super().__init__(ov)
        self.mode, self.n = mode, (3 if mode == "parallelogram" else 2)

    def _corners(self, pts):
        a, b = pts[0], pts[1]
        if self.mode == "corner":
            return [a, (b[0], a[1]), b, (a[0], b[1])]
        if self.mode == "center":
            dx, dy = abs(b[0] - a[0]), abs(b[1] - a[1])
            return [(a[0] - dx, a[1] - dy), (a[0] + dx, a[1] - dy), (a[0] + dx, a[1] + dy), (a[0] - dx, a[1] + dy)]
        if len(pts) == 3:
            c = pts[2]
            return [a, b, c, (a[0] + c[0] - b[0], a[1] + c[1] - b[1])]
        return None

    def click(self, p, raw, ev):
        self.pts.append(p)
        if len(self.pts) == self.n:
            c = self._corners(self.pts)
            xs, ys = [q[0] for q in c], [q[1] for q in c]
            if c and max(xs) - min(xs) > 1e-3 and max(ys) - min(ys) > 1e-3 or (self.mode == "parallelogram" and c):
                if self.mode == "parallelogram":
                    self.m.add_polyline(c, True, "Parallelogram")
                else:
                    self.m.add_rectangle((min(xs), min(ys)), (max(xs), max(ys)))
                self.end("rect", "Rectangle")
            else:
                self.pts = []

    def move(self, p, raw, down):
        if self.pts:
            pts = self.pts + [p]
            c = self._corners(pts) if len(pts) >= 2 and (self.mode != "parallelogram" or len(pts) == 3) else None
            if c:
                w, h = abs(c[2][0] - c[0][0]), abs(c[2][1] - c[0][1])
                self.prev([("poly", c, True), ("text", c[2], f"{w:.2f} x {h:.2f}")])
            elif len(pts) >= 2:
                self.prev([("poly", pts)])


class TriangleTool(Tool):
    def __init__(self, ov, mode="3pt"):
        super().__init__(ov)
        self.mode, self.n = mode, (3 if mode == "3pt" else 2)

    def _pts(self, pts):
        if self.mode == "3pt":
            return pts if len(pts) == 3 else None
        if self.mode == "equilateral":
            return G.regular_polygon(pts[0], pts[1], 3)
        return [pts[0], (pts[1][0], pts[0][1]), (pts[0][0], pts[1][1])]

    def click(self, p, raw, ev):
        self.pts.append(p)
        if len(self.pts) == self.n:
            t = self._pts(self.pts)
            if t and abs(G.circle_3pts(*t)[1] if G.circle_3pts(*t) else 0) > 1e-6:
                self.m.add_polyline(t, True, "Triangle")
                self.end("triangle", "Triangle")
            else:
                self.pts = []

    def move(self, p, raw, down):
        if self.pts:
            pts = self.pts + [p]
            t = self._pts(pts) if len(pts) >= self.n else None
            self.prev([("poly", t, True)] if t else [("poly", pts)])


class PolygonTool(Tool):
    def __init__(self, ov, circumscribed=False):
        super().__init__(ov)
        self.circ = circumscribed
        self.sides = ask_int(ov, "Polygon", "Number of sides:", 6, 3, 64)
        if self.sides is None:
            self.later(ov.tool_done)

    def click(self, p, raw, ev):
        if not self.sides:
            return
        self.pts.append(p)
        if len(self.pts) == 2:
            if dist(*self.pts) > 1e-3:
                self.m.add_polyline(G.regular_polygon(self.pts[0], self.pts[1], self.sides, self.circ), True, f"Polygon {self.sides}")
                self.end("polygon", "Polygon")
            else:
                self.pts = []

    def move(self, p, raw, down):
        if self.pts and self.sides:
            self.prev([("poly", G.regular_polygon(self.pts[0], p, self.sides, self.circ), True), ("circle", self.pts[0], dist(self.pts[0], p))])


def _ang(c, p):
    return math.degrees(math.atan2(p[1] - c[1], p[0] - c[0])) % 360


class ArcTool(Tool):
    def __init__(self, ov, mode="3pt"):
        super().__init__(ov)
        self.mode, self.n = mode, (2 if mode == "tangent" else 3)
        self.tan = None

    def _arc(self, pts):
        if self.mode == "3pt" and len(pts) == 3:
            return G.arc_3pts(pts[0], pts[1], pts[2])
        if self.mode == "center" and len(pts) == 3:
            r = dist(pts[0], pts[1])
            return {"center": pts[0], "radius": r, "a1": _ang(pts[0], pts[1]), "a2": _ang(pts[0], pts[2])} if r > 1e-6 else None
        if self.mode == "tangent" and len(pts) == 2 and self.tan:
            return G.tangent_arc(pts[0], self.tan, pts[1])
        return None

    def _tangent_at(self, p):
        for e in self.m.entities:
            for k, pt in G.entity_endpoints(e):
                if dist(pt, p) < self.ov.px(10):
                    if e["type"] == "line":
                        o = e["p2"] if k == "p1" else e["p1"]
                        return unit((pt[0] - o.x, pt[1] - o.y))
                    if e["type"] == "arc":
                        a = math.radians(e["a2"] if k == "a2" else e["a1"])
                        t = (-math.sin(a), math.cos(a))
                        return t if k == "a2" else (-t[0], -t[1])
        return None

    def click(self, p, raw, ev):
        if self.mode == "tangent" and not self.pts:
            self.tan = self._tangent_at(p)
            if not self.tan:
                self.ov.logicStatusChanged.emit("warn", "Tangent arc: start on the end point of a line or arc")
                return
        self.pts.append(p)
        if len(self.pts) == self.n:
            a = self._arc(self.pts)
            if a and a["radius"] > 1e-3:
                self.m.add_arc(a["center"], a["radius"], a["a1"], a["a2"])
                self.end("arc", "Arc")
            else:
                self.pts = []

    def move(self, p, raw, down):
        if self.pts:
            pts = self.pts + [p]
            a = self._arc(pts) if len(pts) >= self.n else None
            if a:
                self.prev([("arc", a["center"], a["radius"], a["a1"], a["a2"]), ("text", p, f"R{a['radius']:.2f}")])
            else:
                self.prev([("poly", pts)])


class EllipseTool(Tool):
    def __init__(self, ov, mode="3pt"):
        super().__init__(ov)
        self.mode, self.n = mode, (3 if mode == "3pt" else 2)

    def _params(self, pts):
        c = pts[0]
        if self.mode == "3pt":
            if len(pts) < 3:
                return None
            rx = dist(c, pts[1])
            u = unit((pts[1][0] - c[0], pts[1][1] - c[1]))
            ry = abs((pts[2][0] - c[0]) * -u[1] + (pts[2][1] - c[1]) * u[0])
            return c, rx, ry, _ang(c, pts[1])
        r = dist(c, pts[1])
        return (c, r, r / 2, 0.0) if self.mode == "wide" else (c, r / 2, r, 0.0)

    def click(self, p, raw, ev):
        self.pts.append(p)
        if len(self.pts) == self.n:
            c, rx, ry, rot = self._params(self.pts)
            if rx > 1e-3 and ry > 1e-3:
                self.m.add_ellipse(c, rx, ry, rot)
                self.end("ellipse", "Ellipse")
            else:
                self.pts = []

    def move(self, p, raw, down):
        if self.pts:
            pts = self.pts + [p]
            pr = self._params(pts) if len(pts) >= self.n else None
            self.prev([("poly", G.ellipse_points(pr[0], max(pr[1], 1e-3), max(pr[2], 1e-3), pr[3]))] if pr else [("poly", pts)])


class SlotTool(Tool):
    def __init__(self, ov, mode="straight"):
        super().__init__(ov)
        self.mode, self.n = mode, (3 if mode == "straight" else 2)

    def _hw(self, pts):
        a, b = pts[0], pts[1]
        L = dist(a, b)
        if self.mode == "wide":
            return L * 0.25
        if self.mode == "compact":
            return L * 0.12
        if len(pts) < 3:
            return None
        u = unit((b[0] - a[0], b[1] - a[1]))
        return abs((pts[2][0] - a[0]) * -u[1] + (pts[2][1] - a[1]) * u[0])

    def click(self, p, raw, ev):
        self.pts.append(p)
        if len(self.pts) == self.n:
            hw = self._hw(self.pts)
            if hw and hw > 1e-3 and dist(self.pts[0], self.pts[1]) > 1e-3:
                self.m.add_slot(self.pts[0], self.pts[1], hw)
                self.end("slot", "Slot")
            else:
                self.pts = []

    def move(self, p, raw, down):
        if self.pts:
            pts = self.pts + [p]
            if len(pts) >= self.n and self._hw(pts):
                l1, l2, a2, a1 = G.slot_geometry(pts[0], pts[1], max(self._hw(pts), 1e-3))
                self.prev([("poly", list(l1)), ("poly", list(l2)), ("arc", a2["center"], a2["radius"], a2["a1"], a2["a2"]),
                           ("arc", a1["center"], a1["radius"], a1["a1"], a1["a2"])])
            else:
                self.prev([("poly", pts)])


class SplineTool(Tool):
    def __init__(self, ov, closed=False):
        super().__init__(ov)
        self.closed = closed

    def click(self, p, raw, ev):
        if not self.pts or dist(self.pts[-1], p) > 1e-6:
            self.pts.append(p)

    def move(self, p, raw, down):
        if self.pts:
            self.prev([("poly", G.spline_points(self.pts + [p], self.closed)), ("dot", self.pts[0])])

    def finish(self):
        need = 3 if self.closed else 2
        if len(self.pts) >= need:
            self.m.add_spline(self.pts, self.closed)
            self.ov.created("spline", "Spline")
        self.pts = []


class TrimTool(Tool):
    def click(self, p, raw, ev):
        if self.m.trim_at(raw[0], raw[1], self.ov.px(10)):
            self.ov.created("trim", "Trim")

    def move(self, p, raw, down):
        if down and self.m.trim_at(raw[0], raw[1], self.ov.px(6)):
            self.ov.created("trim", "Trim")


class ExtendTool(Tool):
    def click(self, p, raw, ev):
        if self.m.extend_at(raw[0], raw[1], self.ov.px(14)):
            self.ov.created("extend", "Extend")


class DeleteTool(Tool):
    def _del(self, raw, tol):
        e = self.ov.pick(raw, tol)
        if e and self.m.delete_ids([e["id"]]):
            self.ov.selection = [i for i in self.ov.selection if i != e["id"]]
            self.ov.created("delete", "Delete Entity")

    def click(self, p, raw, ev):
        self._del(raw, self.ov.px(10))

    def move(self, p, raw, down):
        if down:
            self._del(raw, self.ov.px(6))


class CornerTool(Tool):
    """fillet / chamfer: pick two lines"""
    def __init__(self, ov, chamfer=False, value=None):
        super().__init__(ov)
        self.chamfer, self.value, self.first = chamfer, value, None

    def click(self, p, raw, ev):
        e = self.ov.pick(raw, self.ov.px(10))
        if not e or e["type"] != "line":
            return
        if self.first is None:
            self.first = e["id"]
            self.ov.select([e["id"]])
            return
        if e["id"] == self.first:
            return
        v = self.value
        if v is None:
            v = ask_float(self.ov, "Sketch Chamfer" if self.chamfer else "Sketch Fillet", "Distance (mm):" if self.chamfer else "Radius (mm):", 5.0 if self.chamfer else 10.0, 0.01)
            if v is None:
                self.first = None
                return
        ok = self.m.chamfer(self.first, e["id"], v) if self.chamfer else self.m.fillet(self.first, e["id"], v)
        self.first = None
        self.ov.clear_selection()
        if ok:
            self.ov.created("chamfer" if self.chamfer else "fillet", "Chamfer" if self.chamfer else "Fillet")
        else:
            self.ov.logicStatusChanged.emit("warn", "Value too large for these lines (or lines parallel)")


class OffsetTool(Tool):
    def __init__(self, ov):
        super().__init__(ov)
        self.ent = None

    def click(self, p, raw, ev):
        if self.ov.selection and self.ent is None:
            d = ask_float(self.ov, "Offset Entities", "Distance (mm, negative = inward):", 10.0)
            if d is not None and self.m.offset_ids(list(self.ov.selection), d):
                self.end("offset", "Offset")
            return
        if self.ent is None:
            e = self.ov.pick(raw, self.ov.px(10))
            if e:
                self.ent = e
                self.ov.select([e["id"]])
            return
        d = max(0.01, G.entity_distance(self.ent, raw))
        self.m.offset_ids([self.ent["id"]], d, side_pt=raw)
        self.ent = None
        self.ov.clear_selection()
        self.end("offset", "Offset")

    def move(self, p, raw, down):
        if self.ent is not None:
            self.prev([("text", raw, f"{G.entity_distance(self.ent, raw):.2f}")])


class MirrorTool(Tool):
    def __init__(self, ov, axis=None):
        super().__init__(ov)
        self.axis = axis
        if axis:
            self.later(self._apply_axis)

    def _apply_axis(self):
        ids = self.ov.target_ids()
        if ids and self.m.mirror_ids(ids, self.axis[0], self.axis[1], True):
            self.end("mirror", "Mirror")
        else:
            self.ov.tool_done()

    def click(self, p, raw, ev):
        if self.axis:
            return
        ax = self.ov.pick(raw, self.ov.px(10))
        if not ax or ax["type"] != "line":
            self.ov.logicStatusChanged.emit("warn", "Mirror: click a line (e.g. a centerline) as the axis")
            return
        ids = [i for i in self.ov.target_ids() if i != ax["id"]]
        if ids and self.m.mirror_ids(ids, G.xy(ax["p1"]), G.xy(ax["p2"]), True):
            self.ov.clear_selection()
            self.end("mirror", "Mirror")


class PatternTool(Tool):
    def __init__(self, ov, mode="linear"):
        super().__init__(ov)
        self.mode = mode
        if mode != "circular":
            self.later(self._ask_apply)

    def _ask_apply(self):
        ids = self.ov.target_ids()
        if self.mode == "linear":
            v = PropertyDialog.ask("Linear Sketch Pattern", [F("dx", "Step X (mm)", "float", 20.0), F("dy", "Step Y (mm)", "float", 0.0),
                                                              F("count", "Instances (incl. original)", "int", 3, (2, 500))], None, self.ov)
            ok = v is not None and self.m.linear_pattern(ids, v["dx"], v["dy"], v["count"])
        else:
            v = PropertyDialog.ask("Grid Sketch Pattern", [F("nx", "Columns", "int", 3, (1, 100)), F("ny", "Rows", "int", 3, (1, 100)),
                                                            F("dx", "Step X", "float", 20.0), F("dy", "Step Y", "float", 20.0)], None, self.ov)
            ok = v is not None and self.m.grid_pattern(ids, v["nx"], v["ny"], v["dx"], v["dy"])
        if ok:
            self.end("pattern", "Pattern")
        else:
            self.ov.tool_done()

    def click(self, p, raw, ev):
        if self.mode != "circular":
            return
        v = PropertyDialog.ask("Circular Sketch Pattern", [F("count", "Instances", "int", 6, (2, 500)), F("angle", "Total angle (deg)", "float", 360.0, (1, 360))], None, self.ov)
        if v and self.m.circular_pattern(self.ov.target_ids(), p, v["count"], v["angle"]):
            self.end("pattern", "Circular Pattern")
        else:
            self.ov.tool_done()


class TransformTool(Tool):
    """move / copy (2 clicks), rotate / scale (centre click + value)"""
    def __init__(self, ov, mode="move"):
        super().__init__(ov)
        self.mode = mode

    def click(self, p, raw, ev):
        ids = self.ov.target_ids()
        if not ids:
            return
        if self.mode in ("move", "copy"):
            self.pts.append(p)
            if len(self.pts) == 2:
                a, b = self.pts
                self.m.move_ids(ids, b[0] - a[0], b[1] - a[1], self.mode == "copy")
                self.end("move", "Copy" if self.mode == "copy" else "Move")
        elif self.mode == "rotate":
            v = ask_float(self.ov, "Rotate Entities", "Angle (deg, CCW):", 90.0, -360, 360)
            if v is not None:
                self.m.rotate_ids(ids, p, v)
                self.end("rotate", "Rotate")
        else:
            v = ask_float(self.ov, "Scale Entities", "Scale factor:", 2.0, 0.001, 1000)
            if v is not None:
                self.m.scale_ids(ids, p, v)
                self.end("scale", "Scale")

    def move(self, p, raw, down):
        if self.mode in ("move", "copy") and self.pts:
            self.prev([("poly", [self.pts[0], p]), ("text", p, f"dx={p[0] - self.pts[0][0]:.2f} dy={p[1] - self.pts[0][1]:.2f}")])


class TextTool(Tool):
    def click(self, p, raw, ev):
        t, ok = QInputDialog.getText(self.ov, "Sketch Text", "Text:")
        if ok and t:
            self.m.add_text(p, t)
            self.end("text", "Text")


class DimTool(Tool):
    """Smart Dimension: line -> length / horizontal / vertical (decided by where you place it), two lines -> angle,
    circle -> diameter, arc -> radius.  Values are driving: the solver updates the geometry."""
    def __init__(self, ov, pref="smart"):
        super().__init__(ov)
        self.pref, self.first = pref, None

    def _commit(self, kind, ids, cur, pos, title):
        v = ask_float(self.ov, title, "Value:", round(cur, 4), 0.0001)
        if v is not None:
            self.m.set_dimension(kind, ids, v, pos)
            self.ov.dimensionMeasured.emit(v, 0.0, 0.0)
            self.ov.created("dimension", "Smart Dimension")

    def click(self, p, raw, ev):
        e = self.ov.pick(raw, self.ov.px(10))
        if self.first is None:
            if not e:
                return
            if e["type"] in ("circle", "arc"):
                kind = "diameter" if e["type"] == "circle" else "radius"
                cur = e["radius"] * (2 if kind == "diameter" else 1)
                ang = _ang(G.xy(e["center"]), raw)
                self._commit(kind, [e["id"]], cur, (ang, 0), "Diameter" if kind == "diameter" else "Radius")
            elif e["type"] == "line":
                self.first = e
                self.ov.select([e["id"]])
            return
        f = self.first
        if e and e["type"] == "line" and e["id"] != f["id"]:
            ang = abs(self.m._angle_between(f, e)[0])
            self.first = None
            self.ov.clear_selection()
            self._commit("angle", [f["id"], e["id"]], ang, None, "Angle")
            return
        a, b = G.xy(f["p1"]), G.xy(f["p2"])
        mid = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
        u = unit((b[0] - a[0], b[1] - a[1]))
        n = (-u[1], u[0])
        v = (raw[0] - mid[0], raw[1] - mid[1])
        vl = math.hypot(*v) or 1.0
        if self.pref == "horizontal":
            kind = "hlength"
        elif self.pref == "vertical":
            kind = "vlength"
        elif abs((v[0] * n[0] + v[1] * n[1]) / vl) > 0.9 or abs(u[0]) < 1e-9 or abs(u[1]) < 1e-9:
            kind = "length"
        else:
            kind = "hlength" if abs(v[1]) > abs(v[0]) else "vlength"
        cur = {"length": dist(a, b), "hlength": abs(b[0] - a[0]), "vlength": abs(b[1] - a[1])}[kind]
        self.first = None
        self.ov.clear_selection()
        if kind == "length":
            s = v[0] * n[0] + v[1] * n[1]
            pos = (mid[0] + n[0] * s, mid[1] + n[1] * s)
        else:
            pos = raw
        self._commit(kind, [f["id"]], cur, pos, "Dimension")

    def right_click(self, p):
        self.first = None
        self.ov.clear_selection()
        self.ov.finish_current_tool()


def make_tool(name, ov):
    n = name.strip()
    X = ((0.0, 0.0), (1.0, 0.0))
    Y = ((0.0, 0.0), (0.0, 1.0))
    table = {
        "Line": lambda: LineTool(ov), "Centerline": lambda: LineTool(ov, "center"), "Midpoint Line": lambda: LineTool(ov, "mid"),
        "Point": lambda: PointTool(ov),
        "Circle": lambda: CircleTool(ov), "Perimeter Circle": lambda: CircleTool(ov, "perimeter"), "Diameter Circle": lambda: CircleTool(ov, "diameter"),
        "Rectangle": lambda: RectTool(ov), "Center Rectangle": lambda: RectTool(ov, "center"), "Parallelogram": lambda: RectTool(ov, "parallelogram"),
        "3-Point Triangle": lambda: TriangleTool(ov), "Equilateral": lambda: TriangleTool(ov, "equilateral"), "Right Triangle": lambda: TriangleTool(ov, "right"),
        "Polygon": lambda: PolygonTool(ov), "Inscribed Polygon": lambda: PolygonTool(ov), "Circumscribed Polygon": lambda: PolygonTool(ov, True),
        "3-Point Arc": lambda: ArcTool(ov), "Centerpoint Arc": lambda: ArcTool(ov, "center"), "Tangent Arc": lambda: ArcTool(ov, "tangent"),
        "Ellipse": lambda: EllipseTool(ov), "Wide Ellipse": lambda: EllipseTool(ov, "wide"), "Tall Ellipse": lambda: EllipseTool(ov, "tall"),
        "Oblong": lambda: SlotTool(ov), "Wide Slot": lambda: SlotTool(ov, "wide"), "Compact Slot": lambda: SlotTool(ov, "compact"),
        "Spline": lambda: SplineTool(ov), "Smooth Spline": lambda: SplineTool(ov), "Closed Spline": lambda: SplineTool(ov, True),
        "Trim": lambda: TrimTool(ov), "Extend": lambda: ExtendTool(ov), "Delete Entity": lambda: DeleteTool(ov),
        "Fillet": lambda: CornerTool(ov), "Fillet R10": lambda: CornerTool(ov, False, 10.0), "Fillet R20": lambda: CornerTool(ov, False, 20.0),
        "Chamfer": lambda: CornerTool(ov, True), "Chamfer D5": lambda: CornerTool(ov, True, 5.0), "Chamfer D10": lambda: CornerTool(ov, True, 10.0),
        "Offset": lambda: OffsetTool(ov),
        "Mirror": lambda: MirrorTool(ov), "Mirror X": lambda: MirrorTool(ov, X), "Mirror Y": lambda: MirrorTool(ov, Y),
        "Pattern": lambda: PatternTool(ov), "Circular Pattern": lambda: PatternTool(ov, "circular"), "Grid Pattern": lambda: PatternTool(ov, "grid"),
        "Move": lambda: TransformTool(ov), "Copy Entities": lambda: TransformTool(ov, "copy"),
        "Rotate Entities": lambda: TransformTool(ov, "rotate"), "Scale Entities": lambda: TransformTool(ov, "scale"),
        "Text": lambda: TextTool(ov),
        "Smart Dimension": lambda: DimTool(ov), "Horizontal Dimension": lambda: DimTool(ov, "horizontal"), "Vertical Dimension": lambda: DimTool(ov, "vertical"),
        "Dimension": lambda: DimTool(ov),
    }
    f = table.get(n)
    return f() if f else None

# === SOLIDMASTER_MEASURE_TOOLS_PATCH ===
from typing import List as _MList, Optional as _MOpt, Tuple as _MTuple
from PySide6.QtCore import QObject as _MQObject, Signal as _MSignal
from PySide6.QtWidgets import (
    QComboBox as _MQComboBox,
    QDialog as _MQDialog,
    QDoubleSpinBox as _MQDoubleSpinBox,
    QFormLayout as _MQFormLayout,
    QHBoxLayout as _MQHBoxLayout,
    QLabel as _MQLabel,
    QPushButton as _MQPushButton,
    QWidget as _MQWidget,
)
from app.core.sketch.dimension_engine import (
    DimensionEngine,
    DimensionRecord,
    LengthUnit,
    MeasureTabMode,
)


class DimensionValueDialog(_MQDialog):
    """نافذة لتعديل قيمة البعد واختيار الوحدة وتطبيقها فوراً على الرسم."""

    def __init__(
        self,
        initial_value: float,
        unit: LengthUnit = LengthUnit.MM,
        mode: MeasureTabMode = MeasureTabMode.SMART,
        parent: _MOpt[_MQWidget] = None,
    ):
        super().__init__(parent)
        self.setWindowTitle("تعديل قيمة البعد — Dimension")
        self.setModal(True)

        layout = _MQFormLayout(self)

        self.spin_value = _MQDoubleSpinBox(self)
        self.spin_value.setRange(0.001, 1_000_000.0)
        self.spin_value.setDecimals(3)
        self.spin_value.setValue(float(initial_value))

        self.combo_unit = _MQComboBox(self)
        self.combo_unit.addItem("mm", LengthUnit.MM.value)
        self.combo_unit.addItem("cm", LengthUnit.CM.value)
        self.combo_unit.addItem("in", LengthUnit.IN.value)
        idx = self.combo_unit.findData(unit.value)
        if idx >= 0:
            self.combo_unit.setCurrentIndex(idx)

        self.lbl_mode = _MQLabel(f"الوضع: {mode.value}", self)
        layout.addRow("الوضع النشط:", self.lbl_mode)
        layout.addRow("القيمة:", self.spin_value)
        layout.addRow("الوحدة:", self.combo_unit)

        btns_row = _MQHBoxLayout()
        self.btn_ok = _MQPushButton("تطبيق (OK)", self)
        self.btn_cancel = _MQPushButton("إلغاء", self)
        self.btn_ok.setDefault(True)
        btns_row.addWidget(self.btn_ok)
        btns_row.addWidget(self.btn_cancel)
        layout.addRow(btns_row)

        self.btn_ok.clicked.connect(self.accept)
        self.btn_cancel.clicked.connect(self.reject)

    def selected_value_and_unit(self) -> _MTuple[float, LengthUnit]:
        val = float(self.spin_value.value())
        unit_str = str(self.combo_unit.currentData() or LengthUnit.MM.value)
        return val, LengthUnit(unit_str)


class MeasureToolController(_MQObject):
    """يتحكم في خطوات أداة القياس وتفعيل تبويباتها وتحديث الرسم."""

    dimension_created = _MSignal(object)
    dimension_updated = _MSignal(object)
    status_changed = _MSignal(str)

    TAB_LABELS: _MList[_MTuple[MeasureTabMode, str]] = [
        (MeasureTabMode.SMART, "Smart"),
        (MeasureTabMode.HORIZONTAL, "Horizontal"),
        (MeasureTabMode.VERTICAL, "Vertical"),
        (MeasureTabMode.ORDINATE, "Ordinate"),
        (MeasureTabMode.SYMMETRIC_DIAMETER, "Sym. Diameter"),
        (MeasureTabMode.PATH, "Path"),
        (MeasureTabMode.CHAIN, "Chain"),
    ]

    def __init__(self, engine: DimensionEngine, parent: _MOpt[_MQObject] = None):
        super().__init__(parent)
        self.engine = engine
        self._pending_p1: _MOpt[_MTuple[float, float]] = None
        self._pending_entity_ids: _MList[str] = []

    def activate_tab(self, mode: MeasureTabMode | str) -> None:
        m = self.engine.set_mode(mode)
        self._pending_p1 = None
        self._pending_entity_ids.clear()
        self.status_changed.emit(self._prompt_for_mode(m))

    def set_unit(self, unit: LengthUnit | str) -> None:
        u = self.engine.set_unit(unit)
        self.status_changed.emit(f"الوحدة النشطة: {u.value}")

    def _prompt_for_mode(self, mode: MeasureTabMode) -> str:
        prompts = {
            MeasureTabMode.SMART: "اختر عنصراً أو نقطتين لتعيين البعد الذكي",
            MeasureTabMode.HORIZONTAL: "اختر نقطتين أو خطاً لقياس البعد الأفقي فقط",
            MeasureTabMode.VERTICAL: "اختر نقطتين أو خطاً لقياس البعد الرأسي فقط",
            MeasureTabMode.ORDINATE: "اختر نقطة/خط المرجع (0) ثم اختر نقاط القياس المتتالية",
            MeasureTabMode.SYMMETRIC_DIAMETER: "اختر محور الدوران أولاً ثم اختر النقطة/الخط لقياس القطر",
            MeasureTabMode.PATH: "اختر عناصر المسار المتصلة ثم أكد لقياس الطول الكلي",
            MeasureTabMode.CHAIN: "اختر نقطة البداية ثم اختر النقاط المتتالية لقياس السلسلة",
        }
        return prompts.get(mode, "اختر عنصراً للقياس")

    def on_canvas_click(
        self,
        pt: _MTuple[float, float],
        entity_id: _MOpt[str] = None,
        parent_widget: _MOpt[_MQWidget] = None,
        prompt_dialog: bool = True,
    ) -> _MOpt[DimensionRecord]:
        mode = self.engine.active_mode

        if mode == MeasureTabMode.SYMMETRIC_DIAMETER and self.engine.axis_line is None:
            if self._pending_p1 is None:
                self._pending_p1 = pt
                self.status_changed.emit("حدد النقطة الثانية لمحور الدوران")
                return None
            self.engine.axis_line = (self._pending_p1, pt)
            self._pending_p1 = None
            self.status_changed.emit("المحور جاهز — اختر النقطة أو الخط لقياس القطر")
            return None

        if mode == MeasureTabMode.ORDINATE:
            if self.engine.reference_point is None:
                self.engine.reference_point = pt
                self.status_changed.emit("تم تعيين المرجع (0) — اختر النقاط التالية")
                return None
            p1, p2 = self.engine.reference_point, pt
            eids = [entity_id] if entity_id else []
            return self._finalize_dimension(p1, p2, eids, parent_widget, prompt_dialog)

        if mode == MeasureTabMode.CHAIN:
            if self._pending_p1 is None:
                self._pending_p1 = pt
                self._pending_entity_ids = [entity_id] if entity_id else []
                self.status_changed.emit("اختر النقطة التالية في السلسلة")
                return None
            p1, p2 = self._pending_p1, pt
            eids = list(self._pending_entity_ids) + ([entity_id] if entity_id else [])
            rec = self._finalize_dimension(p1, p2, eids, parent_widget, prompt_dialog)
            self._pending_p1 = pt
            self._pending_entity_ids = [entity_id] if entity_id else []
            return rec

        if self._pending_p1 is None:
            self._pending_p1 = pt
            self._pending_entity_ids = [entity_id] if entity_id else []
            self.status_changed.emit("اختر النقطة الثانية أو أكد قيمة البعد")
            return None

        p1, p2 = self._pending_p1, pt
        eids = list(self._pending_entity_ids) + ([entity_id] if entity_id else [])
        self._pending_p1 = None
        self._pending_entity_ids = []
        return self._finalize_dimension(p1, p2, eids, parent_widget, prompt_dialog)

    def _finalize_dimension(
        self,
        p1: _MTuple[float, float],
        p2: _MTuple[float, float],
        entity_ids: _MList[str],
        parent_widget: _MOpt[_MQWidget],
        prompt_dialog: bool,
    ) -> DimensionRecord:
        measured_mm = self.engine.compute_measured_mm(p1, p2)
        display_val = self.engine.from_mm(measured_mm, self.engine.active_unit)
        chosen_unit = self.engine.active_unit

        if prompt_dialog:
            dlg = DimensionValueDialog(
                initial_value=display_val,
                unit=chosen_unit,
                mode=self.engine.active_mode,
                parent=parent_widget,
            )
            if dlg.exec() == _MQDialog.Accepted:
                display_val, chosen_unit = dlg.selected_value_and_unit()

        rec = self.engine.create_dimension(
            value_display=display_val,
            p1=p1,
            p2=p2,
            entity_ids=entity_ids,
            unit=chosen_unit,
        )
        self.dimension_created.emit(rec)
        return rec

    def edit_dimension(
        self,
        dim_id: str,
        parent_widget: _MOpt[_MQWidget] = None,
        direct_value: _MOpt[float] = None,
        unit: _MOpt[LengthUnit] = None,
    ) -> _MOpt[DimensionRecord]:
        rec = next((d for d in self.engine.dimensions if d.dim_id == dim_id), None)
        if rec is None:
            return None

        target_unit = unit or rec.display_unit or self.engine.active_unit
        if direct_value is not None:
            updated = self.engine.update_dimension_value(dim_id, direct_value, target_unit)
            if updated is not None:
                self.dimension_updated.emit(updated)
            return updated

        cur_val = rec.display_value(target_unit)
        dlg = DimensionValueDialog(
            initial_value=cur_val,
            unit=target_unit,
            mode=rec.mode,
            parent=parent_widget,
        )
        if dlg.exec() == _MQDialog.Accepted:
            new_val, new_unit = dlg.selected_value_and_unit()
            updated = self.engine.update_dimension_value(dim_id, new_val, new_unit)
            if updated is not None:
                self.dimension_updated.emit(updated)
            return updated
        return None