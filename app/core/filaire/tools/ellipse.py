from PySide6.QtWidgets import QGraphicsEllipseItem
from PySide6.QtCore import QRectF
from ..sketch_item import SketchItem
from .base_tool import BaseTool

class EllipseTool(BaseTool):
    name = "Ellipse"
    def __init__(self, overlay):
        super().__init__(overlay)
        self.start = None
        self.preview = None

    def activate(self):
        self.start = None
        self.preview = None

    def on_click(self, snapped, screen_pos):
        if self.start is None:
            self.start = snapped
            self.preview = QGraphicsEllipseItem()
            self.preview.setPen(self.overlay.pen)
            self.overlay.scene().addItem(self.preview)
        else:
            rect = QRectF(self.start, snapped).normalized()
            g_item = self.overlay.scene().addEllipse(rect, self.overlay.pen)
            sk = SketchItem("Ellipse", g_item, {"rect": rect})
            self.overlay.items.append(sk)
            self.overlay.show_modify_box("Width:", rect.width(), sk,
                lambda v: self._update(sk, v), screen_pos)
            self.overlay.finish_current_tool()

    def on_move(self, snapped):
        if self.preview and self.start:
            self.preview.setRect(QRectF(self.start, snapped).normalized())

    def on_finish(self):
        if self.preview:
            self.overlay.scene().removeItem(self.preview)
            self.preview = None
        self.start = None

    def _update(self, sk, new_w):
        r = sk.data["rect"]
        new_r = QRectF(r.x(), r.y(), new_w, r.height())
        sk.g_item.setRect(new_r)
        sk.data["rect"] = new_r
