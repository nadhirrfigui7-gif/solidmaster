from PySide6.QtWidgets import QGraphicsPathItem
from PySide6.QtCore import QPointF
from PySide6.QtGui import QPainterPath
from ..sketch_item import SketchItem
from ..utils.geometry import circle_from_3_points
from .base_tool import BaseTool
import math


class ArcTool(BaseTool):
    name = "Arc"

    def __init__(self, overlay, mode="3-point"):
        super().__init__(overlay)
        self.mode = mode
        self.points = []
        self.center = None
        self.preview = None

    def activate(self):
        self.points = []
        self.center = None
        self.preview = None

    def _ensure_preview(self):
        if self.preview is None:
            self.preview = QGraphicsPathItem()
            self.preview.setPen(self.overlay.pen)
            self.overlay.scene().addItem(self.preview)

    def _arc_path_3pts(self, p1, p2, p3):
        cx, cy, r = circle_from_3_points(p1, p2, p3)
        if r < 1e-6:
            path = QPainterPath()
            path.moveTo(p1)
            path.lineTo(p3)
            return path, (cx, cy, r)
        a1 = math.atan2(p1.y() - cy, p1.x() - cx)
        a2 = math.atan2(p3.y() - cy, p3.x() - cx)
        span = a2 - a1
        if span < 0:
            span += 2 * math.pi
        path = QPainterPath()
        path.moveTo(p1)
        for i in range(1, 31):
            ang = a1 + span * i / 30
            path.lineTo(cx + r * math.cos(ang), cy + r * math.sin(ang))
        return path, (cx, cy, r)

    def on_click(self, snapped, screen_pos):
        if self.mode == "3-point":
            self.points.append(QPointF(snapped))
            self._ensure_preview()
            if len(self.points) == 3:
                path, (cx, cy, r) = self._arc_path_3pts(self.points[0], self.points[1], self.points[2])
                self._clear_preview()
                g_item = self.overlay.scene().addPath(path, self.overlay.pen)
                sk = SketchItem("Arc", g_item, {"center": QPointF(cx, cy), "radius": r})
                sk.handles = list(self.points)
                self.overlay.items.append(sk)
                self.points = []
                self.overlay.finish_current_tool()
        elif self.mode == "centerpoint":
            if self.center is None:
                self.center = QPointF(snapped)
                self.points = [QPointF(snapped)]
                self._ensure_preview()
            elif len(self.points) == 1:
                self.points.append(QPointF(snapped))
            else:
                cx, cy = self.center.x(), self.center.y()
                r = math.hypot(self.points[1].x() - cx, self.points[1].y() - cy)
                a1 = math.atan2(self.points[1].y() - cy, self.points[1].x() - cx)
                a2 = math.atan2(snapped.y() - cy, snapped.x() - cx)
                span = a2 - a1
                if span < 0:
                    span += 2 * math.pi
                path = QPainterPath()
                path.moveTo(cx + r * math.cos(a1), cy + r * math.sin(a1))
                for i in range(1, 31):
                    ang = a1 + span * i / 30
                    path.lineTo(cx + r * math.cos(ang), cy + r * math.sin(ang))
                self._clear_preview()
                g_item = self.overlay.scene().addPath(path, self.overlay.pen)
                sk = SketchItem("Arc", g_item, {"center": QPointF(cx, cy), "radius": r})
                self.overlay.items.append(sk)
                self.center = None
                self.points = []
                self.overlay.finish_current_tool()

    def on_move(self, snapped):
        if not self.preview:
            return
        if self.mode == "3-point":
            if len(self.points) == 1:
                path = QPainterPath()
                path.moveTo(self.points[0])
                path.lineTo(snapped)
                self.preview.setPath(path)
            elif len(self.points) == 2:
                path, _ = self._arc_path_3pts(self.points[0], self.points[1], snapped)
                self.preview.setPath(path)
        elif self.mode == "centerpoint" and self.center is not None and len(self.points) == 2:
            cx, cy = self.center.x(), self.center.y()
            r = math.hypot(self.points[1].x() - cx, self.points[1].y() - cy)
            a1 = math.atan2(self.points[1].y() - cy, self.points[1].x() - cx)
            a2 = math.atan2(snapped.y() - cy, snapped.x() - cx)
            span = a2 - a1
            if span < 0:
                span += 2 * math.pi
            path = QPainterPath()
            path.moveTo(cx + r * math.cos(a1), cy + r * math.sin(a1))
            for i in range(1, 31):
                ang = a1 + span * i / 30
                path.lineTo(cx + r * math.cos(ang), cy + r * math.sin(ang))
            self.preview.setPath(path)

    def _clear_preview(self):
        if self.preview:
            self.overlay.scene().removeItem(self.preview)
            self.preview = None

    def on_finish(self):
        self._clear_preview()
        self.points = []
        self.center = None
