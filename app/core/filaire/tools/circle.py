from PySide6.QtWidgets import QGraphicsEllipseItem
from PySide6.QtCore import QPointF, QRectF
from ..sketch_item import SketchItem
from ..utils.geometry import distance
from .base_tool import BaseTool

class CircleTool(BaseTool):
    name = "Circle"
    def __init__(self, overlay):
        super().__init__(overlay)
        self.center = None
        self.preview = None

    def activate(self):
        self.center = None
        self.preview = None

    def on_click(self, snapped, screen_pos):
        if self.center is None:
            self.center = snapped
            self.preview = QGraphicsEllipseItem()
            self.preview.setPen(self.overlay.pen)
            self.overlay.scene().addItem(self.preview)
        else:
            r = distance(self.center, snapped)
            rect = QRectF(self.center.x() - r, self.center.y() - r, r*2, r*2)
            circle = self.overlay.scene().addEllipse(rect, self.overlay.pen)
            sk = SketchItem("Circle", circle, {"center": QPointF(self.center), "radius": r})
            sk.handles = [rect.topLeft(), rect.topRight(), rect.bottomLeft(), rect.bottomRight()]
            self.overlay.items.append(sk)
            self.overlay.show_modify_box("Radius:", r, sk,
                lambda v: self._update(sk, v), screen_pos)
            self.overlay.finish_current_tool()

    def on_move(self, snapped):
        if self.preview and self.center:
            r = distance(self.center, snapped)
            self.preview.setRect(QRectF(self.center.x() - r, self.center.y() - r, r*2, r*2))

    def on_finish(self):
        if self.preview:
            self.overlay.scene().removeItem(self.preview)
            self.preview = None
        self.center = None

    def _update(self, sk, new_r):
        c = sk.data["center"]
        sk.g_item.setRect(QRectF(c.x() - new_r, c.y() - new_r, new_r*2, new_r*2))
        sk.data["radius"] = new_r
