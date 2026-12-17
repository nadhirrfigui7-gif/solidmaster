import math
from PySide6.QtWidgets import QGraphicsLineItem, QGraphicsSimpleTextItem
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QPen, QColor
from ..utils.geometry import distance
from .base_tool import BaseTool


class SmartDimensionTool(BaseTool):
    name = "Smart Dimension"

    def __init__(self, overlay, dim_type="smart"):
        super().__init__(overlay)
        self.dim_type = dim_type
        self._dim_graphics = []

    def activate(self):
        pass

    def _clear_dim_graphics(self):
        for g in self._dim_graphics:
            if g and g.scene():
                self.overlay.scene().removeItem(g)
        self._dim_graphics.clear()

    def _draw_dim_line(self, p1, p2, label_text, offset=14.0):
        self._clear_dim_graphics()
        dx, dy = p2.x() - p1.x(), p2.y() - p1.y()
        length = math.hypot(dx, dy)
        nx, ny = (-dy / length, dx / length) if length > 1e-6 else (0.0, -1.0)
        q1 = QPointF(p1.x() + nx * offset, p1.y() + ny * offset)
        q2 = QPointF(p2.x() + nx * offset, p2.y() + ny * offset)

        pen = QPen(QColor(29, 78, 216), 1.3, Qt.SolidLine)
        ext_pen = QPen(QColor(100, 116, 139), 1.0, Qt.DashLine)

        for a, b, p_use in ((p1, q1, ext_pen), (p2, q2, ext_pen), (q1, q2, pen)):
            line_item = self.overlay.scene().addLine(a.x(), a.y(), b.x(), b.y(), p_use)
            line_item.setZValue(900)
            self._dim_graphics.append(line_item)

        txt = QGraphicsSimpleTextItem(label_text)
        txt.setBrush(QColor(15, 23, 42))
        txt.setPos((q1.x() + q2.x()) * 0.5 + 4, (q1.y() + q2.y()) * 0.5 - 16)
        txt.setZValue(901)
        self.overlay.scene().addItem(txt)
        self._dim_graphics.append(txt)

    def on_click(self, snapped, screen_pos):
        scene_pos = self.overlay.mapToScene(screen_pos)
        item = self.overlay.scene().itemAt(scene_pos, self.overlay.transform())
        if not item:
            return
        for sk in self.overlay.items:
            if sk.g_item == item:
                if hasattr(self.overlay, "push_undo_snapshot"):
                    self.overlay.push_undo_snapshot("Smart Dimension")
                if sk.type == "Line":
                    p1, p2 = sk.data["p1"], sk.data["p2"]
                    if self.dim_type == "horizontal":
                        val = abs(p2.x() - p1.x())
                        self._draw_dim_line(p1, QPointF(p2.x(), p1.y()), f"dX: {val:.2f}")
                        self.overlay.show_modify_box("dX:", val, sk, lambda v: self._update_line_dx(sk, v), screen_pos)
                    elif self.dim_type == "vertical":
                        val = abs(p2.y() - p1.y())
                        self._draw_dim_line(p1, QPointF(p1.x(), p2.y()), f"dY: {val:.2f}")
                        self.overlay.show_modify_box("dY:", val, sk, lambda v: self._update_line_dy(sk, v), screen_pos)
                    else:
                        length = distance(p1, p2)
                        self._draw_dim_line(p1, p2, f"L: {length:.2f}")
                        self.overlay.show_modify_box("Length:", length, sk, lambda v: self._update_line(sk, v), screen_pos)
                elif sk.type == "Circle":
                    r = float(sk.data["radius"])
                    c = sk.data["center"]
                    self._draw_dim_line(c, QPointF(c.x() + r, c.y()), f"R: {r:.2f}")
                    self.overlay.show_modify_box("Radius:", r, sk, lambda v: self._update_circle(sk, v), screen_pos)
                elif sk.type == "Rect":
                    r = sk.data["rect"]
                    self._draw_dim_line(r.topLeft(), r.topRight(), f"W: {r.width():.2f}")
                    self.overlay.show_modify_box("Width:", r.width(), sk, lambda v: self._update_rect_w(sk, v), screen_pos)
                elif sk.type in ("Triangle", "Polygon"):
                    radius = float(sk.data.get("radius", 30.0))
                    c = sk.data.get("center", QPointF(0.0, 0.0))
                    self._draw_dim_line(c, QPointF(c.x() + radius, c.y()), f"R: {radius:.2f}")
                    self.overlay.show_modify_box("Radius:", radius, sk, lambda v: self._update_radius_poly(sk, v), screen_pos)
                break

    def on_move(self, snapped):
        pass

    def on_finish(self):
        self._clear_dim_graphics()

    def _update_line(self, sk, new_len):
        if new_len <= 0:
            return
        p1, p2 = sk.data["p1"], sk.data["p2"]
        old = distance(p1, p2)
        if old < 1e-9:
            return
        s = new_len / old
        new_p2 = QPointF(p1.x() + (p2.x() - p1.x()) * s, p1.y() + (p2.y() - p1.y()) * s)
        sk.g_item.setLine(p1.x(), p1.y(), new_p2.x(), new_p2.y())
        sk.data["p2"] = new_p2
        sk.handles = [p1, new_p2]
        self._draw_dim_line(p1, new_p2, f"L: {new_len:.2f}")

    def _update_line_dx(self, sk, new_dx):
        p1, p2 = sk.data["p1"], sk.data["p2"]
        sign = 1.0 if p2.x() >= p1.x() else -1.0
        new_p2 = QPointF(p1.x() + sign * abs(new_dx), p2.y())
        sk.g_item.setLine(p1.x(), p1.y(), new_p2.x(), new_p2.y())
        sk.data["p2"] = new_p2
        sk.handles = [p1, new_p2]

    def _update_line_dy(self, sk, new_dy):
        p1, p2 = sk.data["p1"], sk.data["p2"]
        sign = 1.0 if p2.y() >= p1.y() else -1.0
        new_p2 = QPointF(p2.x(), p1.y() + sign * abs(new_dy))
        sk.g_item.setLine(p1.x(), p1.y(), new_p2.x(), new_p2.y())
        sk.data["p2"] = new_p2
        sk.handles = [p1, new_p2]

    def _update_circle(self, sk, new_r):
        if new_r <= 0:
            return
        c = sk.data["center"]
        sk.g_item.setRect(QRectF(c.x() - new_r, c.y() - new_r, new_r * 2, new_r * 2))
        sk.data["radius"] = new_r
        self._draw_dim_line(c, QPointF(c.x() + new_r, c.y()), f"R: {new_r:.2f}")

    def _update_rect_w(self, sk, new_w):
        if new_w <= 0:
            return
        r = sk.data["rect"]
        new_r = QRectF(r.x(), r.y(), new_w, r.height())
        sk.g_item.setRect(new_r)
        sk.data["rect"] = new_r
        self._draw_dim_line(new_r.topLeft(), new_r.topRight(), f"W: {new_w:.2f}")

    def _update_radius_poly(self, sk, new_r):
        if new_r <= 0:
            return
        c = sk.data.get("center", QPointF(0.0, 0.0))
        sides = int(sk.data.get("sides", 3 if sk.type == "Triangle" else 6))
        from PySide6.QtGui import QPolygonF
        poly = QPolygonF()
        for i in range(sides):
            ang = -math.pi / 2 + i * (2 * math.pi / sides)
            poly.append(QPointF(c.x() + new_r * math.cos(ang), c.y() + new_r * math.sin(ang)))
        sk.g_item.setPolygon(poly)
        sk.data["radius"] = new_r
        sk.handles = list(poly)
