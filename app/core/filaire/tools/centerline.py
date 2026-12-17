from PySide6.QtWidgets import QGraphicsLineItem
from PySide6.QtGui import QPen, QColor
from PySide6.QtCore import Qt, QPointF
from ..sketch_item import SketchItem
from .base_tool import BaseTool

class CenterlineTool(BaseTool):
    name = "Centerline"
    def __init__(self, overlay):
        super().__init__(overlay)
        self.start = None
        self.preview = None
        self.pen_dash = QPen(QColor(150, 150, 150), 1, Qt.DashLine)

    def activate(self):
        self.start = None
        self.preview = None

    def on_click(self, snapped, screen_pos):
        if self.start is None:
            self.start = snapped
            self.preview = QGraphicsLineItem()
            self.preview.setPen(self.pen_dash)
            self.overlay.scene().addItem(self.preview)
        else:
            line = QGraphicsLineItem(self.start.x(), self.start.y(), snapped.x(), snapped.y())
            line.setPen(self.pen_dash)
            self.overlay.scene().addItem(line)
            sk = SketchItem("Centerline", line, {"p1": QPointF(self.start), "p2": QPointF(snapped)})
            sk.handles = [QPointF(self.start), QPointF(snapped)]
            self.overlay.items.append(sk)
            self.overlay.finish_current_tool()

    def on_move(self, snapped):
        if self.preview and self.start:
            self.preview.setLine(self.start.x(), self.start.y(), snapped.x(), snapped.y())

    def on_finish(self):
        if self.preview:
            self.overlay.scene().removeItem(self.preview)
            self.preview = None
        self.start = None
