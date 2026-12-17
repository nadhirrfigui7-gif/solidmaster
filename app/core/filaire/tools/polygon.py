from PySide6.QtWidgets import QGraphicsPolygonItem
from PySide6.QtCore import QPointF
from PySide6.QtGui import QPolygonF
from ..sketch_item import SketchItem
from ..utils.geometry import distance
from .base_tool import BaseTool
import math


class PolygonTool(BaseTool):
    name = "Polygon"

    def __init__(self, overlay, sides=5, circle_type="inscribed"):
        super().__init__(overlay)
        self.sides = max(3, int(sides))
        self.circle_type = circle_type
        self.center = None
        self.preview = None

    def activate(self):
        self.center = None
        self.preview = None

    def _build_poly(self, center, dist):
        r = dist
        if self.circle_type == "circumscribed":
            cos_half = math.cos(math.pi / self.sides)
            if abs(cos_half) > 1e-9:
                r = dist / cos_half
        poly = QPolygonF()
        for i in range(self.sides):
            ang = -math.pi / 2 + i * (2 * math.pi / self.sides)
            poly.append(QPointF(center.x() + r * math.cos(ang), center.y() + r * math.sin(ang)))
        return poly, r

    def on_click(self, snapped, screen_pos):
        if self.center is None:
            self.center = QPointF(snapped)
            self.preview = QGraphicsPolygonItem()
            self.preview.setPen(self.overlay.pen)
            self.overlay.scene().addItem(self.preview)
        else:
            poly, r = self._build_poly(self.center, distance(self.center, snapped))
            if self.preview:
                self.overlay.scene().removeItem(self.preview)
                self.preview = None
            g_item = self.overlay.scene().addPolygon(poly, self.overlay.pen)
            sk = SketchItem("Polygon", g_item, {
                "center": QPointF(self.center),
                "radius": r,
                "sides": self.sides,
                "circle_type": self.circle_type
            })
            sk.handles = list(poly)
            self.overlay.items.append(sk)
            self.overlay.show_modify_box("Radius:", r, sk, lambda v: self._update_poly(sk, v), screen_pos)
            self.center = None
            self.overlay.finish_current_tool()

    def on_move(self, snapped):
        if self.preview and self.center is not None:
            poly, _ = self._build_poly(self.center, distance(self.center, snapped))
            self.preview.setPolygon(poly)

    def _update_poly(self, sk, new_r):
        if new_r <= 0:
            return
        c = sk.data["center"]
        sides = sk.data["sides"]
        poly = QPolygonF()
        for i in range(sides):
            ang = -math.pi / 2 + i * (2 * math.pi / sides)
            poly.append(QPointF(c.x() + new_r * math.cos(ang), c.y() + new_r * math.sin(ang)))
        sk.g_item.setPolygon(poly)
        sk.data["radius"] = new_r
        sk.handles = list(poly)

    def on_finish(self):
        if self.preview:
            self.overlay.scene().removeItem(self.preview)
            self.preview = None
        self.center = None
