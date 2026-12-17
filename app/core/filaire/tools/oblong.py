from PySide6.QtWidgets import QGraphicsPathItem
from PySide6.QtCore import QRectF
from PySide6.QtGui import QPainterPath
from ..sketch_item import SketchItem
from .base_tool import BaseTool

class OblongTool(BaseTool):
    name = "Oblong"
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
            self.preview = QGraphicsPathItem()
            self.preview.setPen(self.overlay.pen)
            self.overlay.scene().addItem(self.preview)
        else:
            rect = QRectF(self.start, snapped).normalized()
            path = QPainterPath()
            r = min(rect.width(), rect.height()) / 2
            path.addRoundedRect(rect, r, r)
            g_item = self.overlay.scene().addPath(path, self.overlay.pen)
            sk = SketchItem("Oblong", g_item, {"rect": rect})
            self.overlay.items.append(sk)
            self.overlay.show_modify_box("Length:", rect.width(), sk,
                lambda v: self._update(sk, v), screen_pos)
            self.overlay.finish_current_tool()

    def on_move(self, snapped):
        if self.preview and self.start:
            rect = QRectF(self.start, snapped).normalized()
            path = QPainterPath()
            r = min(rect.width(), rect.height()) / 2
            path.addRoundedRect(rect, r, r)
            self.preview.setPath(path)

    def on_finish(self):
        if self.preview:
            self.overlay.scene().removeItem(self.preview)
            self.preview = None
        self.start = None

    def _update(self, sk, new_len):
        r = sk.data["rect"]
        new_r = QRectF(r.x(), r.y(), new_len, r.height())
        path = QPainterPath()
        rr = min(new_r.width(), new_r.height()) / 2
        path.addRoundedRect(new_r, rr, rr)
        sk.g_item.setPath(path)
        sk.data["rect"] = new_r
