from PySide6.QtWidgets import QGraphicsRectItem
from PySide6.QtCore import QPointF, QRectF
from ..sketch_item import SketchItem
from .base_tool import BaseTool


class RectangleTool(BaseTool):
    name = "Rectangle"

    def __init__(self, overlay, mode="corner"):
        super().__init__(overlay)
        self.mode = mode
        self.start = None
        self.preview = None

    def activate(self):
        self.start = None
        self.preview = None

    def _make_rect(self, pt):
        if self.mode == "center":
            dx = abs(pt.x() - self.start.x())
            dy = abs(pt.y() - self.start.y())
            return QRectF(self.start.x() - dx, self.start.y() - dy, dx * 2, dy * 2)
        return QRectF(self.start, pt).normalized()

    def on_click(self, snapped, screen_pos):
        if self.start is None:
            self.start = QPointF(snapped)
            self.preview = QGraphicsRectItem()
            self.preview.setPen(self.overlay.pen)
            self.overlay.scene().addItem(self.preview)
        else:
            rect = self._make_rect(snapped)
            if self.preview:
                self.overlay.scene().removeItem(self.preview)
                self.preview = None
            g_rect = self.overlay.scene().addRect(rect, self.overlay.pen)
            sk = SketchItem("Rect", g_rect, {"rect": rect})
            sk.handles = [rect.topLeft(), rect.topRight(), rect.bottomLeft(), rect.bottomRight()]
            self.overlay.items.append(sk)
            self.overlay.show_modify_box("Width:", rect.width(), sk, lambda v: self._update(sk, v), screen_pos)
            self.start = None
            self.overlay.finish_current_tool()

    def on_move(self, snapped):
        if self.preview and self.start is not None:
            self.preview.setRect(self._make_rect(snapped))

    def on_finish(self):
        if self.preview:
            self.overlay.scene().removeItem(self.preview)
            self.preview = None
        self.start = None

    def _update(self, sk, new_w):
        if new_w <= 0:
            return
        r = sk.data["rect"]
        new_r = QRectF(r.x(), r.y(), new_w, r.height())
        sk.g_item.setRect(new_r)
        sk.data["rect"] = new_r
