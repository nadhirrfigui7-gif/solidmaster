from PySide6.QtCore import QPointF
from ..sketch_item import SketchItem
from .base_tool import BaseTool


class MirrorTool(BaseTool):
    name = "Mirror"

    def __init__(self, overlay):
        super().__init__(overlay)

    def activate(self):
        pass

    def on_click(self, snapped, screen_pos):
        scene_pos = self.overlay.mapToScene(screen_pos)
        g_item = self.overlay.scene().itemAt(scene_pos, self.overlay.transform())
        sk = next((x for x in self.overlay.items if x.g_item == g_item), None)
        if not sk:
            return
        axis_x = snapped.x()
        if sk.type == "Line":
            p1 = sk.data["p1"]
            p2 = sk.data["p2"]
            mp1 = QPointF(2 * axis_x - p1.x(), p1.y())
            mp2 = QPointF(2 * axis_x - p2.x(), p2.y())
            line = self.overlay.scene().addLine(mp1.x(), mp1.y(), mp2.x(), mp2.y(), self.overlay.pen)
            n_sk = SketchItem("Line", line, {"p1": mp1, "p2": mp2})
            n_sk.handles = [mp1, mp2]
            self.overlay.items.append(n_sk)

    def on_move(self, snapped):
        pass

    def on_finish(self):
        pass
