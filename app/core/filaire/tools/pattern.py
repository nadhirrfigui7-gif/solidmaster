from PySide6.QtWidgets import QInputDialog
from PySide6.QtCore import QPointF
from ..sketch_item import SketchItem
from .base_tool import BaseTool


class PatternTool(BaseTool):
    name = "Pattern"

    def __init__(self, overlay, mode="linear"):
        super().__init__(overlay)
        self.mode = mode

    def activate(self):
        pass

    def on_click(self, snapped, screen_pos):
        scene_pos = self.overlay.mapToScene(screen_pos)
        g_item = self.overlay.scene().itemAt(scene_pos, self.overlay.transform())
        sk = next((x for x in self.overlay.items if x.g_item == g_item and x.type == "Line"), None)
        if not sk:
            return
        count, ok = QInputDialog.getInt(self.overlay, "Pattern", "Number of copies:", 3, 1, 100, 1)
        if not ok:
            return
        dx, ok2 = QInputDialog.getDouble(self.overlay, "Pattern", "Step X (mm):", 20.0, -10000.0, 10000.0, 2)
        if not ok2:
            return
        p1 = sk.data["p1"]
        p2 = sk.data["p2"]
        for i in range(1, count + 1):
            np1 = QPointF(p1.x() + dx * i, p1.y())
            np2 = QPointF(p2.x() + dx * i, p2.y())
            line = self.overlay.scene().addLine(np1.x(), np1.y(), np2.x(), np2.y(), self.overlay.pen)
            n_sk = SketchItem("Line", line, {"p1": np1, "p2": np2})
            n_sk.handles = [np1, np2]
            self.overlay.items.append(n_sk)

    def on_move(self, snapped):
        pass

    def on_finish(self):
        pass
