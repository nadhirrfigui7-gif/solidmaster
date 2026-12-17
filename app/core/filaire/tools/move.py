from PySide6.QtCore import QPointF
from .base_tool import BaseTool


class MoveTool(BaseTool):
    name = "Move"

    def __init__(self, overlay, mode="move"):
        super().__init__(overlay)
        self.mode = mode
        self.base_pt = None
        self.target_sk = None

    def activate(self):
        self.base_pt = None
        self.target_sk = None

    def on_click(self, snapped, screen_pos):
        if self.target_sk is None:
            scene_pos = self.overlay.mapToScene(screen_pos)
            g_item = self.overlay.scene().itemAt(scene_pos, self.overlay.transform())
            self.target_sk = next((x for x in self.overlay.items if x.g_item == g_item), None)
            if self.target_sk:
                self.base_pt = snapped
        else:
            dx = snapped.x() - self.base_pt.x()
            dy = snapped.y() - self.base_pt.y()
            if self.target_sk.type == "Line":
                p1 = self.target_sk.data["p1"]
                p2 = self.target_sk.data["p2"]
                np1 = QPointF(p1.x() + dx, p1.y() + dy)
                np2 = QPointF(p2.x() + dx, p2.y() + dy)
                self.target_sk.g_item.setLine(np1.x(), np1.y(), np2.x(), np2.y())
                self.target_sk.data["p1"] = np1
                self.target_sk.data["p2"] = np2
                self.target_sk.handles = [np1, np2]
            self.target_sk = None
            self.base_pt = None

    def on_move(self, snapped):
        pass

    def on_finish(self):
        self.target_sk = None
        self.base_pt = None
