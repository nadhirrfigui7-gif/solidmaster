from PySide6.QtWidgets import QGraphicsLineItem
from PySide6.QtCore import QPointF
from ..sketch_item import SketchItem
from ..utils.geometry import distance
from ..modify_box import ModifyBox
from .base_tool import BaseTool

class LineTool(BaseTool):
    name = "Line"
    def __init__(self, overlay):
        super().__init__(overlay)
        self.start_point = None
        self.preview = None

    def activate(self):
        self.start_point = None
        self.preview = None

    def on_click(self, snapped, screen_pos):
        if self.start_point is None:
            self.start_point = snapped
            self.preview = QGraphicsLineItem()
            self.preview.setPen(self.overlay.pen)
            self.overlay.scene().addItem(self.preview)
        else:
            line = QGraphicsLineItem(self.start_point.x(), self.start_point.y(),
                                     snapped.x(), snapped.y())
            line.setPen(self.overlay.pen)
            self.overlay.scene().addItem(line)
            length = distance(self.start_point, snapped)
            sk = SketchItem("Line", line, {"p1": QPointF(self.start_point), "p2": QPointF(snapped)})
            sk.handles = [QPointF(self.start_point), QPointF(snapped)]
            self.overlay.items.append(sk)
            self.overlay.show_modify_box("Length:", length, sk,
                lambda v: self._update(sk, v), screen_pos)
            self.start_point = snapped  # سلسلة تلقائية

    def on_move(self, snapped):
        if self.preview and self.start_point:
            self.preview.setLine(self.start_point.x(), self.start_point.y(),
                                 snapped.x(), snapped.y())

    def on_finish(self):
        if self.preview:
            self.overlay.scene().removeItem(self.preview)
            self.preview = None
        self.start_point = None

    def _update(self, sk, new_len):
        p1 = sk.data["p1"]; p2 = sk.data["p2"]
        old = distance(p1, p2)
        if old < 1e-9: return
        s = new_len / old
        new_p2 = QPointF(p1.x() + (p2.x()-p1.x())*s, p1.y() + (p2.y()-p1.y())*s)
        sk.g_item.setLine(p1.x(), p1.y(), new_p2.x(), new_p2.y())
        sk.data["p2"] = new_p2
        sk.handles = [p1, new_p2]
