from PySide6.QtWidgets import QGraphicsLineItem, QInputDialog
from PySide6.QtCore import QPointF
from ..sketch_item import SketchItem
from .base_tool import BaseTool


class ChamferTool(BaseTool):
    name = "Chamfer"

    def __init__(self, overlay):
        super().__init__(overlay)
        self.first_line = None

    def activate(self):
        self.first_line = None

    def on_click(self, snapped, screen_pos):
        scene_pos = self.overlay.mapToScene(screen_pos)
        g_item = self.overlay.scene().itemAt(scene_pos, self.overlay.transform())
        sk = next((x for x in self.overlay.items if x.g_item == g_item and x.type == "Line"), None)
        if not sk:
            return
        if self.first_line is None:
            self.first_line = sk
        elif sk is not self.first_line:
            d, ok = QInputDialog.getDouble(self.overlay, "Sketch Chamfer", "Distance (mm):", 5.0, 0.1, 10000.0, 2)
            if ok:
                p_start = QPointF(snapped.x() - d, snapped.y())
                p_end = QPointF(snapped.x(), snapped.y() - d)
                ch_line = self.overlay.scene().addLine(p_start.x(), p_start.y(), p_end.x(), p_end.y(), self.overlay.pen)
                new_sk = SketchItem("Chamfer", ch_line, {"p1": p_start, "p2": p_end, "distance": d})
                new_sk.handles = [p_start, p_end]
                self.overlay.items.append(new_sk)
            self.first_line = None

    def on_move(self, snapped):
        pass

    def on_finish(self):
        self.first_line = None
