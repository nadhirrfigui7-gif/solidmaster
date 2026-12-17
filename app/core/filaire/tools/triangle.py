from PySide6.QtWidgets import QGraphicsPolygonItem
from PySide6.QtCore import QPointF
from PySide6.QtGui import QPolygonF
from ..sketch_item import SketchItem
from ..utils.geometry import distance
from .base_tool import BaseTool
import math


class TriangleTool(BaseTool):
    name = "Triangle"

    def __init__(self, overlay, mode="3-point"):
        super().__init__(overlay)
        self.mode = mode
        self.points = []
        self.start = None
        self.preview = None

    def activate(self):
        self.points = []
        self.start = None
        self.preview = None

    def _ensure_preview(self):
        if self.preview is None:
            self.preview = QGraphicsPolygonItem()
            self.preview.setPen(self.overlay.pen)
            self.overlay.scene().addItem(self.preview)

    def _equilateral_poly(self, center, radius):
        poly = QPolygonF()
        for i in range(3):
            ang = -math.pi / 2 + i * (2 * math.pi / 3)
            poly.append(QPointF(center.x() + radius * math.cos(ang), center.y() + radius * math.sin(ang)))
        return poly

    def _right_poly(self, p0, p1):
        return QPolygonF([
            QPointF(p0),
            QPointF(p1.x(), p0.y()),
            QPointF(p0.x(), p1.y())
        ])

    def on_click(self, snapped, screen_pos):
        if self.mode == "3-point":
            self.points.append(QPointF(snapped))
            self._ensure_preview()
            if len(self.points) == 3:
                poly = QPolygonF(self.points)
                self._clear_preview()
                g_item = self.overlay.scene().addPolygon(poly, self.overlay.pen)
                sk = SketchItem("Triangle", g_item, {"mode": "3-point", "points": list(self.points)})
                sk.handles = list(self.points)
                self.overlay.items.append(sk)
                self.points = []
                self.overlay.finish_current_tool()
        elif self.mode == "equilateral":
            if self.start is None:
                self.start = QPointF(snapped)
                self._ensure_preview()
            else:
                r = distance(self.start, snapped)
                poly = self._equilateral_poly(self.start, r)
                self._clear_preview()
                g_item = self.overlay.scene().addPolygon(poly, self.overlay.pen)
                sk = SketchItem("Triangle", g_item, {"mode": "equilateral", "center": QPointF(self.start), "radius": r})
                sk.handles = list(poly)
                self.overlay.items.append(sk)
                self.overlay.show_modify_box("Radius:", r, sk, lambda v: self._update_eq(sk, v), screen_pos)
                self.start = None
                self.overlay.finish_current_tool()
        elif self.mode == "right":
            if self.start is None:
                self.start = QPointF(snapped)
                self._ensure_preview()
            else:
                poly = self._right_poly(self.start, snapped)
                self._clear_preview()
                g_item = self.overlay.scene().addPolygon(poly, self.overlay.pen)
                sk = SketchItem("Triangle", g_item, {"mode": "right", "points": list(poly)})
                sk.handles = list(poly)
                self.overlay.items.append(sk)
                self.start = None
                self.overlay.finish_current_tool()

    def on_move(self, snapped):
        if not self.preview:
            return
        if self.mode == "3-point" and len(self.points) >= 1:
            self.preview.setPolygon(QPolygonF(self.points + [QPointF(snapped)]))
        elif self.mode == "equilateral" and self.start is not None:
            self.preview.setPolygon(self._equilateral_poly(self.start, distance(self.start, snapped)))
        elif self.mode == "right" and self.start is not None:
            self.preview.setPolygon(self._right_poly(self.start, snapped))

    def _clear_preview(self):
        if self.preview:
            self.overlay.scene().removeItem(self.preview)
            self.preview = None

    def _update_eq(self, sk, new_r):
        if new_r <= 0:
            return
        c = sk.data["center"]
        poly = self._equilateral_poly(c, new_r)
        sk.g_item.setPolygon(poly)
        sk.data["radius"] = new_r
        sk.handles = list(poly)

    def on_finish(self):
        self._clear_preview()
        self.points = []
        self.start = None
