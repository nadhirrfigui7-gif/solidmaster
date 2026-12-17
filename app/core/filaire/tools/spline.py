from PySide6.QtWidgets import QGraphicsPathItem
from PySide6.QtGui import QPainterPath
from ..sketch_item import SketchItem
from .base_tool import BaseTool

class SplineTool(BaseTool):
    name = "Spline"
    def __init__(self, overlay):
        super().__init__(overlay)
        self.points = []
        self.preview = None

    def activate(self):
        self.points = []
        self.preview = None

    def on_click(self, snapped, screen_pos):
        self.points.append(snapped)
        if self.preview is None:
            self.preview = QGraphicsPathItem()
            self.preview.setPen(self.overlay.pen)
            self.overlay.scene().addItem(self.preview)
        path = QPainterPath()
        path.moveTo(self.points[0])
        for p in self.points[1:]:
            path.lineTo(p)
        self.preview.setPath(path)

    def on_move(self, snapped):
        if self.preview and self.points:
            path = QPainterPath()
            path.moveTo(self.points[0])
            for p in self.points[1:]:
                path.lineTo(p)
            path.lineTo(snapped)
            self.preview.setPath(path)

    def on_finish(self):
        if len(self.points) >= 2 and self.preview:
            sk = SketchItem("Spline", self.preview, {"points": list(self.points)})
            self.overlay.items.append(sk)
        elif self.preview:
            self.overlay.scene().removeItem(self.preview)
        self.preview = None
        self.points = []
