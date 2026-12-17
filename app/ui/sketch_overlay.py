"""Sketch overlay (SolidWorks-style 2D sketch editor drawn over the 3D viewport).
Model coordinates are mm, y-up; the QGraphicsScene uses (x, -y).  The overlay scale is kept equal to the 3D camera
scale (px per mm) so the sketch is registered with its reference plane.  All geometry lives in SketchManager."""
import math
from PySide6.QtWidgets import QWidget, QGraphicsItem, QGraphicsView, QGraphicsScene, QVBoxLayout, QHBoxLayout, QFrame, QPushButton, QDoubleSpinBox, QLabel
from PySide6.QtCore import Qt, QPointF, Signal
from PySide6.QtGui import QPen, QColor, QPainter, QBrush, QFont, QPainterPath
from app.core.sketch import geometry as G
from app.core.features import profiles as PR


class LineFloatingBar(QFrame):
    def __init__(self, on_color_change, on_mode_change, on_angle_change, parent=None):
        super().__init__(parent)
        self.on_color_change = on_color_change
        self.on_mode_change = on_mode_change
        self.on_angle_change = on_angle_change
        self._current_mode = "Free"
        self._current_color = "#2563eb"
        self.setAttribute(Qt.WA_Hover, True)
        self.setMouseTracking(True)
        self._apply_style(hovered=False)

        lay = QHBoxLayout(self)
        lay.setContentsMargins(7, 4, 7, 4)
        lay.setSpacing(4)

        palette = [
            ("Blue", "#2563eb"),
            ("Green", "#16a34a"),
            ("Purple", "#9333ea"),
            ("Cyan", "#0891b2"),
        ]
        self._color_btns = {}
        for name, hex_col in palette:
            b = QPushButton()
            b.setToolTip(f"Color: {name}")
            b.setFixedSize(16, 16)
            b.setStyleSheet(
                f"background: {hex_col}; border: 1.5px solid #ffffff; border-radius: 8px;"
            )
            b.clicked.connect(lambda checked=False, c=hex_col: self._select_color(c))
            lay.addWidget(b)
            self._color_btns[hex_col] = b

        sep = QFrame()
        sep.setFrameShape(QFrame.VLine)
        sep.setStyleSheet("color: #64748b;")
        lay.addWidget(sep)

        self._mode_btns = {}
        for mode_key, lbl in [("Free", "Free"), ("H", "Hor"), ("V", "Ver"), ("Angle", "Ang")]:
            bm = QPushButton(lbl)
            bm.setToolTip(f"Mode: {lbl}")
            bm.setCheckable(True)
            bm.setChecked(mode_key == self._current_mode)
            bm.setStyleSheet(
                "QPushButton { font-size: 9px; font-weight: bold; padding: 2px 6px; border-radius: 3px; "
                "background: rgba(255,255,255,0.9); color: #0f172a; border: 1px solid #94a3b8; }"
                "QPushButton:checked { background: #2563eb; color: #ffffff; border: 1px solid #1d4ed8; }"
            )
            bm.clicked.connect(lambda checked=False, mk=mode_key: self._select_mode(mk))
            lay.addWidget(bm)
            self._mode_btns[mode_key] = bm

        lbl_ang = QLabel("deg:")
        lbl_ang.setStyleSheet("font-size: 9px; font-weight: bold; color: #0f172a; background: transparent;")
        lay.addWidget(lbl_ang)

        self.spin_angle = QDoubleSpinBox()
        self.spin_angle.setRange(-360.0, 360.0)
        self.spin_angle.setDecimals(1)
        self.spin_angle.setSingleStep(5.0)
        self.spin_angle.setValue(0.0)
        self.spin_angle.setFixedWidth(56)
        self.spin_angle.setStyleSheet("font-size: 9px; font-weight: bold; background: #ffffff; color: #0f172a;")
        self.spin_angle.valueChanged.connect(self._on_angle_spin)
        lay.addWidget(self.spin_angle)

        self.adjustSize()

    def _apply_style(self, hovered: bool):
        if hovered:
            self.setStyleSheet(
                "QFrame { background: rgba(255, 255, 255, 0.98); border: 2px solid #2563eb; border-radius: 6px; }"
            )
        else:
            self.setStyleSheet(
                "QFrame { background: rgba(255, 255, 255, 0.35); border: 1px solid rgba(71, 85, 105, 0.5); border-radius: 6px; }"
            )

    def enterEvent(self, event):
        self._apply_style(hovered=True)
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._apply_style(hovered=False)
        super().leaveEvent(event)

    def _select_color(self, hex_col: str):
        self._current_color = hex_col
        for c, b in self._color_btns.items():
            b.setStyleSheet(
                f"background: {c}; border: {'2.5px solid #0f172a' if c == hex_col else '1.5px solid #ffffff'}; border-radius: 8px;"
            )
        if callable(self.on_color_change):
            self.on_color_change(hex_col)

    def _select_mode(self, mode_key: str):
        self._current_mode = mode_key
        for k, b in self._mode_btns.items():
            b.setChecked(k == mode_key)
        if mode_key == "H":
            self.spin_angle.blockSignals(True)
            self.spin_angle.setValue(0.0)
            self.spin_angle.blockSignals(False)
        elif mode_key == "V":
            self.spin_angle.blockSignals(True)
            self.spin_angle.setValue(90.0)
            self.spin_angle.blockSignals(False)
        if callable(self.on_mode_change):
            self.on_mode_change(mode_key, float(self.spin_angle.value()))

    def _on_angle_spin(self, val: float):
        if self._current_mode != "Angle":
            self._select_mode("Angle")
        if callable(self.on_angle_change):
            self.on_angle_change(float(val))

RELATION_GLYPH = {"horizontal": "H", "vertical": "V", "parallel": "||", "perpendicular": "T", "equal": "=", "concentric": "(o)",
                  "tangent": "~", "collinear": "/", "coincident": "o", "fixed": "F", "midpoint": "M"}


class SketchOverlay(QWidget):
    entityCreated = Signal(dict)
    hoverPointChanged = Signal(str, float, float)
    dimensionMeasured = Signal(float, float, float)
    toolActivated = Signal(str)
    toolDeactivated = Signal()
    historyRecorded = Signal(str)
    logicStatusChanged = Signal(str, str)
    zoomRequested = Signal(float)
    selectionChanged = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.manager = None
        self.tool = None
        self.tool_name = None
        self.selection = []
        self.show_grid = True
        self.snap_enabled = True
        self.grid_size = 10.0
        self.scale_px = 3.0
        self.for_construction = False
        self.line_color = "#2563eb"
        self.line_mode = "Free"
        self.line_angle_deg = 0.0
        self.dim_color = "#0f172a"
        self.dim_line_style = "Solid"
        self.dim_decimals = 2
        self.plan_origin = QPointF(0.0, 0.0)
        self._preview, self._hover_items = [], []
        self._snap_pt = None
        self._press_active = False

        self.scene = QGraphicsScene(-5000, -5000, 10000, 10000)
        self.view = QGraphicsView(self.scene, self)
        self.view.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.view.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.view.setFrameShape(QGraphicsView.NoFrame)
        self.view.setStyleSheet("background: transparent; border: none;")
        self.view.setRenderHint(QPainter.Antialiasing)
        self.view.setMouseTracking(True)
        self.view.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.view)
        self.line_floating_bar = LineFloatingBar(self._set_line_color, self._set_line_mode, self._set_line_angle, parent=self)
        self.line_floating_bar.hide()
        self.set_scale(self.scale_px)

    # --------------------------------------------------------------- wiring
    def bind_manager(self, manager):
        self.manager = manager
        manager.subscribe(lambda ents: self.redraw())
        self.set_tool(None)

    def set_scale(self, px_per_mm):
        self.scale_px = max(0.05, float(px_per_mm))
        self.view.resetTransform()
        self.view.scale(self.scale_px, self.scale_px)
        self.view.centerOn(0, 0)
        self.redraw()

    def px(self, n=1.0):
        return n / self.scale_px

    def set_for_construction(self, enabled):
        self.for_construction = bool(enabled)
        if self.manager:
            self.manager.set_construction_mode(self.for_construction)

    def set_dimension_style(self, color=None, line_style=None, decimals=None):
        if color:
            self.dim_color = color
        if line_style:
            self.dim_line_style = line_style
        if decimals is not None:
            self.dim_decimals = int(decimals)
        self.redraw()

    def _set_line_color(self, c):
        self.line_color = c
        self.redraw()

    def _set_line_mode(self, mode, angle=0.0):
        self.line_mode, self.line_angle_deg = mode, float(angle)

    def _set_line_angle(self, a):
        self.line_mode, self.line_angle_deg = "Angle", float(a)

    # --------------------------------------------------------------- tools
    def set_tool(self, name):
        from app.ui.sketch_tools import make_tool
        if self.tool is not None:
            try:
                self.tool.cancel()
            except Exception as e:
                print("tool cancel:", e)
        self.clear_preview()
        self.tool, self.tool_name = None, name
        if name:
            self.tool = make_tool(name, self)
            if self.tool is None:
                print(f"[Sketch] tool not available: {name}")
                self.tool_name = None
        if self.tool is None:
            from app.ui.sketch_tools import SelectTool
            self.tool = SelectTool(self)
        self.setCursor(Qt.CrossCursor if self.tool_name else Qt.ArrowCursor)
        show_bar = bool(self.tool_name) and "Line" in self.tool_name
        self.line_floating_bar.setVisible(show_bar)
        if show_bar:
            self._place_floating_bar()
            self.line_floating_bar.raise_()
        self.setFocus()

    def tool_done(self):
        """tool completed its job: go back to selection mode and tell the window"""
        self.set_tool(None)
        self.toolDeactivated.emit()

    def finish_current_tool(self):
        if self.tool is not None and self.tool_name:
            try:
                self.tool.finish()
            except Exception as e:
                print("tool finish:", e)
        self.set_tool(None)
        self.toolDeactivated.emit()

    def cancel_current_tool(self):
        if self.tool_name:
            self.set_tool(None)
            self.toolDeactivated.emit()
        else:
            self.clear_selection()

    def created(self, kind="entity", label=None):
        self.entityCreated.emit({"type": kind})
        if label:
            self.historyRecorded.emit(label)
        self.validate_sketch_logic()

    # --------------------------------------------------------------- selection
    def select(self, ids, add=False):
        ids = [i for i in ids if i is not None]
        self.selection = (self.selection + [i for i in ids if i not in self.selection]) if add else list(ids)
        self.selectionChanged.emit(len(self.selection))
        self.redraw()

    def toggle_select(self, eid):
        if eid in self.selection:
            self.selection.remove(eid)
        else:
            self.selection.append(eid)
        self.selectionChanged.emit(len(self.selection))
        self.redraw()

    def clear_selection(self):
        self.selection = []
        self.selectionChanged.emit(0)
        self.redraw()

    def pick(self, p, tol=None):
        if not self.manager:
            return None
        tol = tol if tol is not None else self.px(8)
        best, bd = None, tol
        for e in self.manager.entities:
            d = G.entity_distance(e, p)
            if d < bd:
                best, bd = e, d
        return best

    def target_ids(self):
        """selection, or every non-construction entity when nothing is selected"""
        if self.selection:
            return list(self.selection)
        return [e["id"] for e in self.manager.entities if not e.get("is_construction")] if self.manager else []

    def delete_selected(self):
        if self.manager and self.selection:
            self.manager.delete_ids(self.selection)
            self.selection = []
            self.historyRecorded.emit("Delete Entity")
            self.validate_sketch_logic()

    def delete_all(self):
        if self.manager and self.manager.entities:
            self.manager.clear()
            self.selection = []
            self.historyRecorded.emit("Delete All")
            self.validate_sketch_logic()

    def apply_relation(self, kind):
        m, ids = self.manager, list(self.selection)
        if not m or not ids:
            self.logicStatusChanged.emit("warn", "Select entities first")
            return None
        refs = []
        if kind == "coincident" and len(ids) >= 2:
            a, b = m.find(ids[0]), m.find(ids[1])
            pa, pb = G.entity_endpoints(a), G.entity_endpoints(b)
            if pa and pb:
                k1, k2 = min(((x, y) for x in pa for y in pb), key=lambda t: G.dist(t[0][1], t[1][1]))
                refs = [[ids[0], k1[0]], [ids[1], k2[0]]]
        r = m.add_relation(kind, ids, refs)
        if r:
            self.historyRecorded.emit(f"Relation: {kind}")
        else:
            self.logicStatusChanged.emit("warn", f"'{kind}' needs more selected entities")
        self.validate_sketch_logic()
        return r

    # ------------------------------------------------------------- snapping
    def line_constrain(self, a, p):
        dx, dy = p[0] - a[0], p[1] - a[1]
        ln = math.hypot(dx, dy)
        if ln < 1e-9 or self.line_mode == "Free":
            return p
        if self.line_mode == "H":
            return (p[0], a[1])
        if self.line_mode == "V":
            return (a[0], p[1])
        rad = math.radians(self.line_angle_deg)
        return (a[0] + ln * math.cos(rad), a[1] + ln * math.sin(rad))

    def snap(self, p, force_grid=False):
        """returns (point, label, colour) ; geometric snaps first, grid last"""
        th = self.px(12)
        best, bd = None, th
        if G.dist(p, (0.0, 0.0)) < bd:
            best, bd = ((0.0, 0.0), "Origin", "#eab308"), G.dist(p, (0.0, 0.0))
        if self.manager:
            for e in self.manager.entities:
                cands = [(pt, "Endpoint", "#ff0055") for _, pt in G.entity_endpoints(e)]
                if e["type"] in ("circle", "arc", "ellipse"):
                    cands.append((G.xy(e["center"]), "Center", "#00cc66"))
                if e["type"] == "point":
                    cands.append((G.xy(e["p"]), "Point", "#ff0055"))
                if e["type"] == "line":
                    cands.append((((e["p1"].x + e["p2"].x) / 2, (e["p1"].y + e["p2"].y) / 2), "Midpoint", "#ff9900"))
                for pt, lbl, col in cands:
                    d = G.dist(p, pt)
                    if d < bd:
                        best, bd = (pt, lbl, col), d
            if best is None:
                for e in self.manager.entities:
                    if e["type"] in ("line", "circle", "arc") and G.entity_distance(e, p) < th * 0.7:
                        if e["type"] == "line":
                            a, b = G.xy(e["p1"]), G.xy(e["p2"])
                            dx, dy = b[0] - a[0], b[1] - a[1]
                            l2 = dx * dx + dy * dy
                            t = max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / l2)) if l2 > 1e-12 else 0.0
                            return (a[0] + t * dx, a[1] + t * dy), "On Edge", "#0891b2"
                        c = G.xy(e["center"])
                        d = G.dist(p, c)
                        if d > 1e-9:
                            return (c[0] + (p[0] - c[0]) * e["radius"] / d, c[1] + (p[1] - c[1]) * e["radius"] / d), "On Curve", "#9333ea"
        if best:
            return best
        if self.snap_enabled or force_grid:
            g = self.grid_size if self.scale_px < 6 else self.grid_size / 2
            return (round(p[0] / g) * g, round(p[1] / g) * g), "Grid", "#64748b"
        return p, "", "#0891b2"

    def to_model(self, qpos):
        s = self.view.mapToScene(qpos)
        return (s.x(), -s.y())

    # --------------------------------------------------------------- drawing
    def _pen(self, color, w=2.0, dashed=False):
        pen = QPen(QColor(color), w, Qt.DashLine if dashed else Qt.SolidLine)
        pen.setCosmetic(True)
        pen.setCapStyle(Qt.RoundCap)
        pen.setJoinStyle(Qt.RoundJoin)
        return pen

    def _poly_item(self, pts, pen, closed=False, target=None):
        path = QPainterPath()
        path.moveTo(pts[0][0], -pts[0][1])
        for q in pts[1:]:
            path.lineTo(q[0], -q[1])
        if closed:
            path.closeSubpath()
        it = self.scene.addPath(path, pen)
        if target is not None:
            target.append(it)
        return it

    def _text(self, pos, txt, color="#0f172a", size=9, bold=True, target=None, bg=False):
        t = self.scene.addText(str(txt), self._font(size, bold))
        t.setDefaultTextColor(QColor(color))
        t.setFlag(QGraphicsItem.ItemIgnoresTransformations, True)
        t.setPos(pos[0], -pos[1])
        t.setZValue(50)
        if target is not None:
            target.append(t)
        return t

    def _font(self, size, bold):
        f = QFont("Segoe UI")
        f.setPointSize(int(size))
        f.setBold(bold)
        return f

    def redraw(self):
        self.scene.clear()
        self._hover_items, self._preview, self._snap_pt = [], [], None
        self._draw_grid_axes()
        if not self.manager:
            return
        for e in self.manager.entities:
            self._draw_entity(e)
        for d in self.manager.dimensions:
            self._draw_dim(d)
        for r in self.manager.relations:
            self._draw_relation(r)
        self.viewport_update()

    def viewport_update(self):
        self.view.viewport().update()

    def _draw_grid_axes(self):
        if self.show_grid:
            step = self.grid_size
            half = 400
            pen = self._pen("#94a3b8", 1.0)
            pen.setColor(QColor(148, 163, 184, 70))
            for v in range(-half, half + 1, int(step)):
                self.scene.addLine(v, -half, v, half, pen)
                self.scene.addLine(-half, v, half, v, pen)
        self.scene.addLine(0, 0, 40, 0, self._pen("#ef4444", 2.2))
        self.scene.addLine(0, 0, 0, -40, self._pen("#22c55e", 2.2))
        r = self.px(5)
        o = self.scene.addEllipse(-r, -r, 2 * r, 2 * r, self._pen("#0f172a", 1.5), QBrush(QColor("#facc15")))
        o.setZValue(40)

    def _entity_color(self, e):
        if self.manager and ((e["type"] == "line" and G.dist(G.xy(e["p1"]), G.xy(e["p2"])) < 1e-3) or ("radius" in e and e["radius"] <= 1e-3)):
            return "#dc2626"
        if e["id"] in self.selection:
            return "#f59e0b"
        if e.get("is_construction"):
            return "#d97706"
        return e.get("color") or self.line_color or "#2563eb"

    def _draw_entity(self, e):
        col = self._entity_color(e)
        sel = e["id"] in self.selection
        pen = self._pen(col, 3.2 if sel else 2.2, dashed=bool(e.get("is_construction")))
        t = e["type"]
        if t == "text":
            self._text(G.xy(e["pos"]), e["text"], "#7e22ce", 11)
        elif t == "point":
            p = G.xy(e["p"])
            r = self.px(4)
            self.scene.addLine(p[0] - r, -p[1], p[0] + r, -p[1], pen)
            self.scene.addLine(p[0], -p[1] - r, p[0], -p[1] + r, pen)
        else:
            pl = G.entity_polyline(e)
            if len(pl) >= 2:
                self._poly_item(pl, pen).setZValue(10)
        if sel:
            for _, pt in G.entity_endpoints(e):
                r = self.px(3.5)
                self.scene.addEllipse(pt[0] - r, -pt[1] - r, 2 * r, 2 * r, self._pen("#ffffff", 1.2), QBrush(QColor("#f59e0b"))).setZValue(30)

    def _draw_relation(self, r):
        es = [self.manager.find(i) for i in r["ents"]]
        if not es or es[0] is None:
            return
        pl = G.entity_polyline(es[0])
        if not pl:
            return
        mid = pl[len(pl) // 2]
        self._text((mid[0] + self.px(6), mid[1] + self.px(10)), RELATION_GLYPH.get(r["type"], "?"), "#16a34a", 8)

    def _draw_dim(self, d):
        m = self.manager
        es = [m.find(i) for i in d["ents"]]
        if any(e is None for e in es):
            return
        val = m.dim_current(d)
        col = self.dim_color
        pen = self._pen(col, 1.3, dashed="Dash" in self.dim_line_style)
        dec = self.dim_decimals
        k, e = d["kind"], es[0]
        off = self.px(22)
        if k in ("length", "hlength", "vlength") and e["type"] == "line":
            a, b = G.xy(e["p1"]), G.xy(e["p2"])
            pos = d.get("pos")
            if k == "hlength":
                y = pos[1] if pos else max(a[1], b[1]) + off
                p1, p2 = (a[0], y), (b[0], y)
                ext = [(a, p1), (b, p2)]
            elif k == "vlength":
                x = pos[0] if pos else max(a[0], b[0]) + off
                p1, p2 = (x, a[1]), (x, b[1])
                ext = [(a, p1), (b, p2)]
            else:
                u = G.unit((b[0] - a[0], b[1] - a[1]))
                n = (-u[1], u[0])
                s = ((pos[0] - a[0]) * n[0] + (pos[1] - a[1]) * n[1]) if pos else off
                p1, p2 = (a[0] + n[0] * s, a[1] + n[1] * s), (b[0] + n[0] * s, b[1] + n[1] * s)
                ext = [(a, p1), (b, p2)]
            for s_, t_ in ext:
                self.scene.addLine(s_[0], -s_[1], t_[0], -t_[1], self._pen(col, 0.9, True))
            self.scene.addLine(p1[0], -p1[1], p2[0], -p2[1], pen)
            self._text(((p1[0] + p2[0]) / 2, (p1[1] + p2[1]) / 2 + self.px(4)), f"{val:.{dec}f}", col, 9)
        elif k in ("diameter", "radius") and "radius" in e:
            c = G.xy(e["center"])
            ang = math.radians(d["pos"][0] if d.get("pos") else 45.0)
            r = e["radius"]
            p = (c[0] + r * math.cos(ang), c[1] + r * math.sin(ang))
            q = (c[0] - r * math.cos(ang), c[1] - r * math.sin(ang)) if k == "diameter" else c
            self.scene.addLine(q[0], -q[1], p[0], -p[1], pen)
            lead = (p[0] + math.cos(ang) * self.px(14), p[1] + math.sin(ang) * self.px(14))
            self.scene.addLine(p[0], -p[1], lead[0], -lead[1], pen)
            self._text(lead, f"{'Ã˜' if k == 'diameter' else 'R'}{val:.{dec}f}", col, 9)
        elif k == "angle" and len(es) == 2:
            _, piv = m._angle_between(es[0], es[1])
            self._text((piv[0] + self.px(14), piv[1] + self.px(14)), f"{val:.{dec}f}Â°", col, 9)

    # preview ------------------------------------------------------------
    def clear_preview(self):
        for it in self._preview:
            try:
                self.scene.removeItem(it)
            except Exception:
                pass
        self._preview = []

    def set_preview(self, prims):
        self.clear_preview()
        pen = self._pen("#ea580c", 1.8, True)
        for pr in prims or []:
            k = pr[0]
            if k == "poly":
                if len(pr[1]) >= 2:
                    self._poly_item(pr[1], pen, closed=bool(pr[2]) if len(pr) > 2 else False, target=self._preview)
            elif k == "circle":
                c, r = pr[1], pr[2]
                self._poly_item(G.arc_points(c, r, 0, 360, 72), pen, target=self._preview)
            elif k == "arc":
                self._poly_item(G.arc_points(pr[1], pr[2], pr[3], pr[4]), pen, target=self._preview)
            elif k == "text":
                self._text(pr[1], pr[2], "#ea580c", 9, target=self._preview)
            elif k == "dot":
                r = self.px(4)
                it = self.scene.addEllipse(pr[1][0] - r, -pr[1][1] - r, 2 * r, 2 * r, self._pen("#ea580c", 1.2), QBrush(QColor("#fdba74")))
                it.setZValue(60)
                self._preview.append(it)

    def _show_snap(self, pt, label, color):
        if self._snap_pt is not None:
            for it in self._snap_pt:
                try:
                    self.scene.removeItem(it)
                except Exception:
                    pass
        self._snap_pt = []
        if label and label != "Grid":
            r = self.px(5)
            it = self.scene.addEllipse(pt[0] - r, -pt[1] - r, 2 * r, 2 * r, QPen(QColor("#ffffff"), 0), QBrush(QColor(color)))
            it.setZValue(70)
            self._snap_pt.append(it)
            self._snap_pt.append(self._text((pt[0] + self.px(8), pt[1] + self.px(8)), label, color, 8))
        self.hoverPointChanged.emit(label or "", pt[0], pt[1])

    # --------------------------------------------------------------- logic
    def validate_sketch_logic(self):
        m = self.manager
        if not m or not m.entities:
            self.logicStatusChanged.emit("ok", "Ref Ready")
            return True
        errs = m.validate()
        if errs:
            self.logicStatusChanged.emit("error", errs[0][1])
            return False
        profs, opens = PR.extract_profiles(m.entities)
        if not profs:
            self.logicStatusChanged.emit("warn", "Open contour - close it to extrude")
            return True
        undefined = [e for e in m.entities if not e.get("is_construction") and not any(e["id"] in d["ents"] for d in m.dimensions)
                     and not any(e["id"] in r["ents"] for r in m.relations)]
        if undefined:
            self.logicStatusChanged.emit("warn", f"{len(profs)} closed profile(s); {len(undefined)} entity(ies) without dimension/relation")
        else:
            self.logicStatusChanged.emit("ok", f"{len(profs)} closed profile(s) - fully defined")
        return True

    def undo_last_snapshot(self):
        if self.manager and self.manager.undo():
            self.selection = [i for i in self.selection if self.manager.find(i)]
            self.validate_sketch_logic()
            return True
        return False

    def clear_all(self):
        """undoable 'delete everything' (used by Delete All); window resets the manager explicitly when starting a sketch"""
        self.delete_all()

    def apply_style_properties(self, color, width, style, coords=None):
        if not self.manager:
            return
        if color:
            self.line_color = color
        for eid in self.selection:
            e = self.manager.find(eid)
            if e is not None:
                e["color"] = color
        self.redraw()

    def rebuild_sketch(self):
        self.selection = []
        self.redraw()
        self.validate_sketch_logic()

    def status_callback(self, message):
        print(f"[Sketch] {message}")

    def add_from_external(self, entities):
        pass

    def toggle_grid(self):
        self.show_grid = not self.show_grid
        self.redraw()
        return self.show_grid

    def toggle_snap(self):
        self.snap_enabled = not self.snap_enabled
        return self.snap_enabled

    # ---------------------------------------------------------------- events
    def _place_floating_bar(self):
        self.line_floating_bar.move(14, max(12, self.height() - self.line_floating_bar.height() - 14))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.view.resize(self.size())
        self.view.centerOn(0, 0)
        self._place_floating_bar()

    def wheelEvent(self, event):
        self.zoomRequested.emit(0.88 if event.angleDelta().y() > 0 else 1.14)
        event.accept()

    def _ev_point(self, event, grid=True):
        raw = self.to_model(event.position().toPoint())
        pt, label, col = self.snap(raw)
        return raw, pt, label, col

    def mousePressEvent(self, event):
        self.setFocus()
        if not self.tool:
            return
        raw, pt, label, col = self._ev_point(event)
        if event.button() == Qt.RightButton:
            self.tool.right_click(pt)
        elif event.button() == Qt.LeftButton:
            self._press_active = True
            self.tool.click(pt, raw, event)
        event.accept()

    def mouseMoveEvent(self, event):
        if not self.tool:
            return
        raw, pt, label, col = self._ev_point(event)
        self._show_snap(pt, label, col)
        self.tool.move(pt, raw, bool(event.buttons() & Qt.LeftButton))
        event.accept()

    def mouseReleaseEvent(self, event):
        if self.tool and event.button() == Qt.LeftButton:
            raw, pt, label, col = self._ev_point(event)
            self.tool.release(pt, raw)
        self._press_active = False
        event.accept()

    def mouseDoubleClickEvent(self, event):
        if self.tool and event.button() == Qt.LeftButton:
            self.tool.double_click()
        event.accept()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Delete:
            self.delete_selected()
        elif event.key() in (Qt.Key_Return, Qt.Key_Enter):
            self.finish_current_tool()
        elif event.key() == Qt.Key_Escape:
            self.cancel_current_tool()
        else:
            super().keyPressEvent(event)

    def leaveEvent(self, event):
        self._show_snap((0, 0), "", "#000000")
        super().leaveEvent(event)

    # ============ TOOLPATH PREVIEW ============
    def set_toolpath_preview(self, points, color="#ff3355"):
        """يرسم مسار الأداة كخطوط فوق الرسم."""
        if not hasattr(self, "_toolpath_items"):
            self._toolpath_items = []
        # احذف المعاينة القديمة
        for it in self._toolpath_items:
            try: self.scene.removeItem(it)
            except: pass
        self._toolpath_items.clear()
        if not points or len(points) < 2:
            return
        pen = QPen(QColor(color), 2.0, Qt.DashLine)
        for i in range(len(points) - 1):
            x1, y1, _ = points[i]
            x2, y2, _ = points[i + 1]
            item = self.scene.addLine(x1, y1, x2, y2, pen)
            self._toolpath_items.append(item)

    def clear_toolpath_preview(self):
        if hasattr(self, "_toolpath_items"):
            for it in self._toolpath_items:
                try: self.scene.removeItem(it)
                except: pass
            self._toolpath_items.clear()

# === SOLIDMASTER_MEASURE_OVERLAY_PATCH ===
from typing import Callable as _MCallable, Optional as _MOOpt
from PySide6.QtCore import Signal as _MOSignal
from PySide6.QtWidgets import (
    QButtonGroup as _MOQButtonGroup,
    QComboBox as _MOQComboBox,
    QHBoxLayout as _MOQHBoxLayout,
    QLabel as _MOQLabel,
    QPushButton as _MOQPushButton,
    QWidget as _MOQWidget,
)
from app.core.sketch.dimension_engine import LengthUnit, MeasureTabMode
from app.ui.sketch_tools import MeasureToolController


class MeasureTabBar(_MOQWidget):
    """شريط تبويبات القياس والوحدات فوق طبقة الاسكتش."""

    tab_selected = _MOSignal(str)
    unit_changed = _MOSignal(str)

    def __init__(self, controller: MeasureToolController, parent: _MOOpt[_MOQWidget] = None):
        super().__init__(parent)
        self.controller = controller
        self.setObjectName("MeasureTabBar")
        self.setStyleSheet(
            """
            QWidget#MeasureTabBar {
                background-color: rgba(30, 34, 42, 235);
                border: 1px solid #465062;
                border-radius: 6px;
            }
            QPushButton {
                color: #e6edf3;
                background: #2b313c;
                border: 1px solid #3d4654;
                border-radius: 4px;
                padding: 4px 8px;
                font-size: 12px;
            }
            QPushButton:checked {
                background: #1f6feb;
                border-color: #58a6ff;
                font-weight: bold;
            }
            QLabel {
                color: #c9d1d9;
                font-size: 12px;
                padding: 0 6px;
            }
            QComboBox {
                color: #e6edf3;
                background: #2b313c;
                border: 1px solid #3d4654;
                border-radius: 4px;
                padding: 2px 6px;
            }
            """
        )

        layout = _MOQHBoxLayout(self)
        layout.setContentsMargins(6, 4, 6, 4)
        layout.setSpacing(4)

        self._group = _MOQButtonGroup(self)
        self._group.setExclusive(True)
        self._buttons: dict[MeasureTabMode, _MOQPushButton] = {}

        for mode, text in MeasureToolController.TAB_LABELS:
            btn = _MOQPushButton(text, self)
            btn.setCheckable(True)
            if mode == self.controller.engine.active_mode:
                btn.setChecked(True)
            self._group.addButton(btn)
            self._buttons[mode] = btn
            layout.addWidget(btn)
            btn.clicked.connect(lambda _checked=False, m=mode: self._on_tab_clicked(m))

        layout.addWidget(_MOQLabel("Unit:", self))
        self.unit_combo = _MOQComboBox(self)
        self.unit_combo.addItem("mm", LengthUnit.MM.value)
        self.unit_combo.addItem("cm", LengthUnit.CM.value)
        self.unit_combo.addItem("in", LengthUnit.IN.value)
        layout.addWidget(self.unit_combo)

        self.status_label = _MOQLabel(self.controller._prompt_for_mode(self.controller.engine.active_mode), self)
        layout.addWidget(self.status_label, 1)

        self.unit_combo.currentIndexChanged.connect(self._on_unit_changed)
        self.controller.status_changed.connect(self.status_label.setText)

    def _on_tab_clicked(self, mode: MeasureTabMode) -> None:
        self.controller.activate_tab(mode)
        self.tab_selected.emit(mode.value)

    def _on_unit_changed(self, _index: int) -> None:
        u = str(self.unit_combo.currentData() or LengthUnit.MM.value)
        self.controller.set_unit(u)
        self.unit_changed.emit(u)


def attach_measure_overlay(
    overlay_widget: _MOQWidget,
    controller: MeasureToolController,
    redraw_callback: _MCallable[[], None],
) -> MeasureTabBar:
    """يربط شريط التبويبات بطبقة الرسم ويعيد رسم المشهد فوراً عند تعديل القيمة."""
    bar = MeasureTabBar(controller, parent=overlay_widget)
    bar.move(12, 12)
    bar.show()
    bar.raise_()

    controller.dimension_created.connect(lambda _rec: redraw_callback())
    controller.dimension_updated.connect(lambda _rec: redraw_callback())
    bar.tab_selected.connect(lambda _mode: redraw_callback())
    bar.unit_changed.connect(lambda _unit: redraw_callback())
    return bar