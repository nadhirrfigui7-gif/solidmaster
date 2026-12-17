from PySide6.QtWidgets import QGraphicsPathItem, QInputDialog
from PySide6.QtGui import QPainterPath
from PySide6.QtCore import QPointF
from ..sketch_item import SketchItem
from ..utils.geometry import distance
from .base_tool import BaseTool
import math


class FilletTool(BaseTool):
    name = "Fillet"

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
            r, ok = QInputDialog.getDouble(self.overlay, "Sketch Fillet", "Radius (mm):", 10.0, 0.1, 10000.0, 2)
            if ok:
                path = QPainterPath()
                path.moveTo(self.first_line.data["p1"])
                path.lineTo(snapped)
                path.lineTo(sk.data["p2"])
                arc_item = self.overlay.scene().addPath(path, self.overlay.pen)
                new_sk = SketchItem("Fillet", arc_item, {"radius": r, "center": QPointF(snapped)})
                new_sk.handles = [QPointF(snapped)]
                self.overlay.items.append(new_sk)
            self.first_line = None

    def on_move(self, snapped):
        pass

    def on_finish(self):
        self.first_line = None
