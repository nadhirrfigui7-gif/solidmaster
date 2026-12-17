from PySide6.QtWidgets import QMenu, QGraphicsPathItem
from PySide6.QtGui import QPainterPath, QPen, QColor
from PySide6.QtCore import Qt
from .base_tool import BaseTool


class TrimTool(BaseTool):
    name = "Trim"

    def __init__(self, overlay, mode="pass_over"):
        super().__init__(overlay)
        self.mode = mode
        self.dragging = False
        self._trail_path = QPainterPath()
        self._trail_item = None
        self._last_pt = None

    def _ensure_trail(self):
        if self._trail_item is None:
            self._trail_item = QGraphicsPathItem()
            pen = QPen(QColor(220, 38, 38), 2, Qt.DashLine)
            self._trail_item.setPen(pen)
            self._trail_item.setZValue(1005)
            self.overlay.scene().addItem(self._trail_item)

    def _clear_trail(self):
        self._trail_path = QPainterPath()
        self._last_pt = None
        if self._trail_item is not None:
            if self._trail_item.scene():
                self.overlay.scene().removeItem(self._trail_item)
            self._trail_item = None

    def activate(self):
        self.dragging = False
        self._clear_trail()

    def _remove_at_scene_pos(self, scene_pos):
        g_item = self.overlay.scene().itemAt(scene_pos, self.overlay.transform())
        if not g_item or g_item is self._trail_item:
            return
        for idx, sk in enumerate(list(self.overlay.items)):
            if sk.g_item == g_item:
                if hasattr(self.overlay, "push_undo_snapshot"):
                    self.overlay.push_undo_snapshot("Trim Entity")
                if sk.g_item and sk.g_item.scene():
                    self.overlay.scene().removeItem(sk.g_item)
                self.overlay.items.pop(idx)
                break

    def on_click(self, snapped, screen_pos):
        scene_pos = self.overlay.mapToScene(screen_pos)
        if self.mode in ("pass_over", "delete"):
            self.dragging = True
            self._ensure_trail()
            self._trail_path.moveTo(scene_pos)
            self._last_pt = scene_pos
            self._trail_item.setPath(self._trail_path)
            self._remove_at_scene_pos(scene_pos)
            return

        menu = QMenu(self.overlay)
        act_pass = menu.addAction("Pass-Over Trim (Hover/Drag Cut)")
        act_del = menu.addAction("Delete Entity (Click)")
        act_clear_all = menu.addAction("Delete All in Sketch")
        chosen = menu.exec(self.overlay.mapToGlobal(screen_pos))

        if chosen == act_pass:
            self.mode = "pass_over"
            self.dragging = True
            self._remove_at_scene_pos(scene_pos)
        elif chosen == act_del:
            self.mode = "delete"
            self._remove_at_scene_pos(scene_pos)
        elif chosen == act_clear_all:
            self.overlay.clear_all()

    def on_move(self, snapped):
        if self.mode == "pass_over":
            self._ensure_trail()
            if self._last_pt is None:
                self._trail_path.moveTo(snapped)
            else:
                self._trail_path.lineTo(snapped)
            self._last_pt = snapped
            self._trail_item.setPath(self._trail_path)
            self._remove_at_scene_pos(snapped)
        elif self.mode == "power" and self.dragging:
            self._ensure_trail()
            if self._last_pt is None:
                self._trail_path.moveTo(snapped)
            else:
                self._trail_path.lineTo(snapped)
            self._last_pt = snapped
            self._trail_item.setPath(self._trail_path)
            self._remove_at_scene_pos(snapped)

    def on_finish(self):
        self.dragging = False
        self._clear_trail()
