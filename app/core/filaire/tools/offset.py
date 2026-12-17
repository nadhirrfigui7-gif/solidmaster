from PySide6.QtWidgets import QInputDialog
from PySide6.QtCore import QPointF, QRectF
from ..sketch_item import SketchItem
from .base_tool import BaseTool


class OffsetTool(BaseTool):
    name = "Offset"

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
        offset_val, ok = QInputDialog.getDouble(self.overlay, "Offset Entities", "Offset Distance (mm):", 10.0, -10000.0, 10000.0, 2)
        if not ok:
            return
        if sk.type == "Line":
            p1 = sk.data["p1"]
            p2 = sk.data["p2"]
            np1 = QPointF(p1.x() + offset_val, p1.y() + offset_val)
            np2 = QPointF(p2.x() + offset_val, p2.y() + offset_val)
            line = self.overlay.scene().addLine(np1.x(), np1.y(), np2.x(), np2.y(), self.overlay.pen)
            n_sk = SketchItem("Line", line, {"p1": np1, "p2": np2})
            n_sk.handles = [np1, np2]
            self.overlay.items.append(n_sk)
        elif sk.type == "Circle":
            c = sk.data["center"]
            nr = max(0.5, sk.data["radius"] + offset_val)
            rect = QRectF(c.x() - nr, c.y() - nr, nr * 2, nr * 2)
            circ = self.overlay.scene().addEllipse(rect, self.overlay.pen)
            n_sk = SketchItem("Circle", circ, {"center": QPointF(c), "radius": nr})
            n_sk.handles = [rect.topLeft(), rect.topRight(), rect.bottomLeft(), rect.bottomRight()]
            self.overlay.items.append(n_sk)

    def on_move(self, snapped):
        pass

    def on_finish(self):
        pass
