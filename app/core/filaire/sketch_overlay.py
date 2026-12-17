from PySide6.QtWidgets import QGraphicsView, QGraphicsScene, QGraphicsItem
from PySide6.QtCore import Qt, QPointF, Signal
from PySide6.QtGui import QPen, QColor, QPainter, QFont
import math


class SketchItem:
    def __init__(self, item_type, data, color="#2563eb", width=2.0, style="Solid"):
        self.type = item_type
        self.data = dict(data)
        self.color = color
        self.width = float(width)
        self.style = style
        self.g_item = None
        self.label_item = None
        self.has_dim = False
        self.status = "missing_dim"  # ok | missing_dim | overlap | illogical


class SketchOverlay(QGraphicsView):
    toolActivated = Signal(str)
    toolDeactivated = Signal()
    entityCreated = Signal(object)
    historyRecorded = Signal(str)
    logicStatusChanged = Signal(str, str)  # level: ok|warn|error , message

    def __init__(self, parent=None):
        super().__init__(parent)
        self._scene = QGraphicsScene(self)
        self.setScene(self._scene)
        self.setRenderHint(QPainter.Antialiasing)
        self.setFrameShape(QGraphicsView.NoFrame)
        self.setStyleSheet("background: transparent;")
        self.setViewportUpdateMode(QGraphicsView.FullViewportUpdate)
        self.setMouseTracking(True)

        self.show_grid = True
        self.snap_grid = True
        self.grid_step = 20.0
        self.items = []
        self._snapshots = []
        self.current_tool = None
        self.ref_origin = QPointF(0.0, 0.0)
        self._origin_set = False
        self.pen = QPen(QColor("#2563eb"), 2.0)
        self.manager = None
        self._pending_modify_box = None
        self.for_construction = False
        self._dim_color = "#0f172a"
        self._dim_line_style = "Solid"
        self._dim_decimals = 2

    # ---- manager wiring -------------------------------------------------
    def bind_manager(self, manager):
        self.manager = manager
        try:
            manager.subscribe(self._on_manager_changed)
        except Exception:
            pass

    def _on_manager_changed(self, entities):
        try:
            self.rebuild_sketch(entities)
        except Exception:
            pass

    def set_for_construction(self, enabled: bool):
        self.for_construction = bool(enabled)

    def set_dimension_style(self, color=None, line_style=None, decimals=None):
        if color:
            self._dim_color = color
        if line_style:
            self._dim_line_style = line_style
        if decimals is not None:
            self._dim_decimals = int(decimals)

    def push_undo_snapshot(self, label="Snapshot"):
        self._save_snapshot()

    def show_modify_box(self, label, initial_value, target_sk, on_change_cb, screen_pos=None):
        from .modify_box import ModifyBox
        box = ModifyBox(label, initial_value, parent=self,
                        props=["Horizontal", "Vertical", "Tangent", "Construction"])
        box.valueChanged.connect(lambda v: on_change_cb(target_sk, v))
        box.confirmed.connect(lambda: self._modify_box_confirmed(box, target_sk, on_change_cb))
        box.cancelled.connect(lambda: self._modify_box_cancelled(box))
        self._pending_modify_box = box
        box.show()
        try:
            box.raise_()
            box.activateWindow()
        except Exception:
            pass
        return box

    def _modify_box_confirmed(self, box, target_sk, on_change_cb):
        try:
            val = float(box.edit.text().replace(",", "."))
        except ValueError:
            val = float(box.edit.text())
        on_change_cb(target_sk, val)
        self.validate_sketch_logic()
        self.viewport().update()
        self._pending_modify_box = None

    def _modify_box_cancelled(self, box):
        self._pending_modify_box = None

    def rebuild_sketch(self, entities=None):
        self._clear_graphics_only()
        self.items.clear()
        ents = entities if entities is not None else (self.manager.entities if self.manager else [])
        for ent in ents:
            et = ent.get("type")
            color = ent.get("color", "#2563eb")
            width = float(ent.get("width", 2.0))
            style = ent.get("style", "Solid")
            data = {}
            if et == "line":
                data = {"p1": QPointF(float(ent["p1"].x), float(ent["p1"].y)),
                        "p2": QPointF(float(ent["p2"].x), float(ent["p2"].y))}
            elif et == "circle":
                data = {"center": QPointF(float(ent["center"].x), float(ent["center"].y)),
                        "radius": float(ent.get("radius", 10.0))}
            sk = SketchItem(et, data, color=color, width=width, style=style)
            sk.has_dim = ent.get("has_dim", False)
            sk.status = ent.get("status", "ok")
            self._rebuild_graphic(sk)
            self.items.append(sk)
        self.validate_sketch_logic()
        self.viewport().update()

        self._scene.setSceneRect(-800, -600, 1600, 1200)
        self.centerOn(0, 0)

    def _ensure_center_origin(self):
        if not self._origin_set:
            rect = self.viewport().rect()
            if rect.width() > 20 and rect.height() > 20:
                self.ref_origin = self.mapToScene(rect.center())
                self._origin_set = True

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._ensure_center_origin()
        self.viewport().update()

    def snap_point(self, pt: QPointF) -> QPointF:
        self._ensure_center_origin()
        if not self.snap_grid:
            return pt
        dx = pt.x() - self.ref_origin.x()
        dy = pt.y() - self.ref_origin.y()
        sx = self.ref_origin.x() + round(dx / self.grid_step) * self.grid_step
        sy = self.ref_origin.y() + round(dy / self.grid_step) * self.grid_step
        return QPointF(sx, sy)

    def _style_to_pen_style(self, style_name: str) -> Qt.PenStyle:
        mapping = {
            "Solid": Qt.SolidLine,
            "Dash": Qt.DashLine,
            "Dot": Qt.DotLine,
            "DashDot": Qt.DashDotLine,
        }
        return mapping.get(style_name, Qt.SolidLine)

    def _save_snapshot(self):
        snap = []
        for it in self.items:
            copied_data = {}
            for k, v in it.data.items():
                if isinstance(v, QPointF):
                    copied_data[k] = QPointF(v)
                elif isinstance(v, list):
                    copied_data[k] = [QPointF(p) if isinstance(p, QPointF) else p for p in v]
                else:
                    copied_data[k] = v
            snap.append({
                "type": it.type,
                "data": copied_data,
                "color": it.color,
                "width": it.width,
                "style": it.style,
                "has_dim": it.has_dim,
            })
        self._snapshots.append(snap)

    def undo_last_snapshot(self) -> bool:
        if not self._snapshots:
            return False
        snap = self._snapshots.pop()
        self._clear_graphics_only()
        self.items.clear()
        for entry in snap:
            sk = SketchItem(entry["type"], entry["data"], entry["color"], entry["width"], entry["style"])
            sk.has_dim = entry.get("has_dim", False)
            self._rebuild_graphic(sk)
            self.items.append(sk)
        self.validate_sketch_logic()
        self.viewport().update()
        return True

    def _clear_graphics_only(self):
        for sk in self.items:
            if sk.g_item is not None and sk.g_item.scene() is not None:
                self._scene.removeItem(sk.g_item)
            if sk.label_item is not None and sk.label_item.scene() is not None:
                self._scene.removeItem(sk.label_item)

    def clear_all(self):
        self._clear_graphics_only()
        self.items.clear()
        self.validate_sketch_logic()
        self.viewport().update()

    def toggle_grid(self) -> bool:
        self.show_grid = not self.show_grid
        self.viewport().update()
        return self.show_grid

    def toggle_snap(self) -> bool:
        self.snap_grid = not self.snap_grid
        return self.snap_grid

    def set_tool(self, tool):
        if self.current_tool is not None:
            try:
                self.current_tool.on_deactivate()
            except Exception:
                pass
        # Accept either a tool instance or a tool name string.
        if isinstance(tool, str):
            from .tools import TOOLS
            cls = TOOLS.get(tool)
            if cls is None:
                print(f"❌ Tool not found: {tool}")
                self.current_tool = None
                self.toolDeactivated.emit()
                return
            try:
                tool = cls(self)
            except Exception as e:
                print(f"❌ Failed to instantiate tool {tool}: {e}")
                self.current_tool = None
                self.toolDeactivated.emit()
                return
        self.current_tool = tool
        if tool is not None:
            tool_name = getattr(tool, "name", tool.__class__.__name__)
            self.toolActivated.emit(tool_name)
            try:
                tool.on_activate()
            except Exception:
                pass

    def finish_current_tool(self):
        if self.current_tool is not None:
            try:
                self.current_tool.on_finish()
            except Exception:
                pass
            self.current_tool = None
        self.toolDeactivated.emit()
        self.viewport().update()

    def delete_selected(self):
        removed = False
        for sk in list(self.items):
            if sk.g_item is not None and sk.g_item.isSelected():
                self._save_snapshot()
                if sk.g_item.scene() is not None:
                    self._scene.removeItem(sk.g_item)
                if sk.label_item is not None and sk.label_item.scene() is not None:
                    self._scene.removeItem(sk.label_item)
                self.items.remove(sk)
                removed = True
        if not removed and self.items:
            self._save_snapshot()
            sk = self.items.pop()
            if sk.g_item is not None and sk.g_item.scene() is not None:
                self._scene.removeItem(sk.g_item)
            if sk.label_item is not None and sk.label_item.scene() is not None:
                self._scene.removeItem(sk.label_item)
            removed = True
        if removed:
            self.validate_sketch_logic()
            self.historyRecorded.emit("Delete Entity")
            self.viewport().update()

    def _ref_metric_text(self, sk: SketchItem) -> str:
        self._ensure_center_origin()
        ox, oy = self.ref_origin.x(), self.ref_origin.y()
        d = sk.data
        if sk.type == "Line" and "p1" in d and "p2" in d:
            p1, p2 = d["p1"], d["p2"]
            ln = math.hypot(p2.x() - p1.x(), p2.y() - p1.y())
            ref_d = math.hypot(((p1.x() + p2.x()) * 0.5) - ox, ((p1.y() + p2.y()) * 0.5) - oy)
            return f"L={ln:.1f} | R0={ref_d:.1f}"
        if "radius" in d and "center" in d:
            r = float(d["radius"])
            c = d["center"]
            ref_d = math.hypot(c.x() - ox, c.y() - oy)
            return f"Ø={r*2:.1f} | R0={ref_d:.1f}"
        if "p1" in d and "p2" in d:
            p1, p2 = d["p1"], d["p2"]
            w = abs(p2.x() - p1.x())
            h = abs(p2.y() - p1.y())
            return f"{w:.1f}×{h:.1f}"
        return sk.type

    def add_sketch_entity(self, item_type: str, data: dict, color="#2563eb", width=2.0, style="Solid", label="Sketch Entity"):
        self._save_snapshot()
        sk = SketchItem(item_type, data, color=color, width=width, style=style)
        self._rebuild_graphic(sk)
        self.items.append(sk)
        self.validate_sketch_logic()
        self.entityCreated.emit(sk)
        self.historyRecorded.emit(label)
        self.viewport().update()
        return sk

    def _rebuild_graphic(self, sk: SketchItem):
        if sk.g_item is not None and sk.g_item.scene() is not None:
            self._scene.removeItem(sk.g_item)
        if sk.label_item is not None and sk.label_item.scene() is not None:
            self._scene.removeItem(sk.label_item)

        color_map = {
            "ok": "#16a34a",
            "missing_dim": "#d97706",
            "overlap": "#dc2626",
            "illogical": "#9333ea",
        }
        active_hex = color_map.get(sk.status, sk.color)
        pen = QPen(QColor(active_hex), sk.width, self._style_to_pen_style(sk.style))
        pen.setCapStyle(Qt.RoundCap)
        pen.setJoinStyle(Qt.RoundJoin)

        d = sk.data
        g = None
        if sk.type == "Line" and "p1" in d and "p2" in d:
            g = self._scene.addLine(d["p1"].x(), d["p1"].y(), d["p2"].x(), d["p2"].y(), pen)
        elif "radius" in d and "center" in d:
            r = float(d["radius"])
            c = d["center"]
            g = self._scene.addEllipse(c.x() - r, c.y() - r, r * 2.0, r * 2.0, pen)
        elif "p1" in d and "p2" in d:
            p1, p2 = d["p1"], d["p2"]
            x, y = min(p1.x(), p2.x()), min(p1.y(), p2.y())
            w, h = abs(p2.x() - p1.x()), abs(p2.y() - p1.y())
            g = self._scene.addRect(x, y, max(1.0, w), max(1.0, h), pen)
        elif "points" in d and len(d["points"]) >= 2:
            pts = d["points"]
            for idx in range(len(pts) - 1):
                seg = self._scene.addLine(pts[idx].x(), pts[idx].y(), pts[idx + 1].x(), pts[idx + 1].y(), pen)
                seg.setFlag(QGraphicsItem.ItemIsSelectable, True)
            g = self._scene.addLine(pts[-1].x(), pts[-1].y(), pts[0].x(), pts[0].y(), pen)

        if g is not None:
            g.setFlag(QGraphicsItem.ItemIsSelectable, True)
            sk.g_item = g

        txt = self._scene.addText(self._ref_metric_text(sk), QFont("Segoe UI", 8, QFont.Bold))
        txt.setDefaultTextColor(QColor(active_hex))
        if "p1" in d:
            txt.setPos(d["p1"].x() + 4, d["p1"].y() - 16)
        elif "center" in d:
            txt.setPos(d["center"].x() + 4, d["center"].y() - 16)
        sk.label_item = txt

    def _segments_intersect(self, a: QPointF, b: QPointF, c: QPointF, d: QPointF) -> bool:
        def ccw(p1, p2, p3):
            return (p3.y() - p1.y()) * (p2.x() - p1.x()) > (p2.y() - p1.y()) * (p3.x() - p1.x())
        if a == c or a == d or b == c or b == d:
            return False
        return (ccw(a, c, d) != ccw(b, c, d)) and (ccw(a, b, c) != ccw(a, b, d))

    def validate_sketch_logic(self) -> bool:
        if not self.items:
            self.logicStatusChanged.emit("ok", "Ref Ready")
            return True

        for sk in self.items:
            sk.status = "ok"

        illogical_msg = None
        overlap_msg = None
        missing_msg = None

        for i, sk in enumerate(self.items):
            d = sk.data
            if "radius" in d and float(d["radius"]) <= 0.5:
                sk.status = "illogical"
                illogical_msg = "Illogical Radius (<=0)"
            elif sk.type == "Line" and "p1" in d and "p2" in d:
                if math.hypot(d["p2"].x() - d["p1"].x(), d["p2"].y() - d["p1"].y()) < 1.0:
                    sk.status = "illogical"
                    illogical_msg = "Zero-Length Line"

            if sk.type == "Line" and "p1" in d and "p2" in d:
                for j, other in enumerate(self.items):
                    if i == j:
                        continue
                    od = other.data
                    if other.type == "Line" and "p1" in od and "p2" in od:
                        if self._segments_intersect(d["p1"], d["p2"], od["p1"], od["p2"]):
                            sk.status = "overlap"
                            other.status = "overlap"
                            overlap_msg = "Intersection / Extra Line Blocks Extrude"

            if not sk.has_dim and sk.status == "ok":
                sk.status = "missing_dim"
                missing_msg = "Missing Dimension (Amber)"

        for sk in self.items:
            self._rebuild_graphic(sk)

        if illogical_msg:
            self.logicStatusChanged.emit("error", illogical_msg)
            return False
        if overlap_msg:
            self.logicStatusChanged.emit("error", overlap_msg)
            return False
        if missing_msg:
            self.logicStatusChanged.emit("warn", missing_msg)
            return True
        self.logicStatusChanged.emit("ok", "Valid Contour (Green)")
        return True

    def apply_style_properties(self, color, width, style, coords=None):
        self._selected_color = color
        updated = False
        for sk in self.items:
            if sk.g_item is not None and sk.g_item.isSelected():
                sk.color = color
                sk.width = float(width)
                sk.style = style
                sk.has_dim = True
                if coords and sk.type == "Line" and "p1" in sk.data and "p2" in sk.data:
                    sk.data["p1"] = QPointF(coords[0], coords[1])
                    sk.data["p2"] = QPointF(coords[2], coords[3])
                updated = True
        if not updated and self.items:
            sk = self.items[-1]
            sk.color = color
            sk.width = float(width)
            sk.style = style
            sk.has_dim = True
        self.validate_sketch_logic()
        self.viewport().update()

    def drawBackground(self, painter: QPainter, rect):
        super().drawBackground(painter, rect)
        self._ensure_center_origin()
        painter.save()
        if self.show_grid:
            pen = QPen(QColor(148, 163, 184, 65), 1)
            painter.setPen(pen)
            step = self.grid_step
            ox, oy = self.ref_origin.x(), self.ref_origin.y()
            left = math.floor((rect.left() - ox) / step) * step + ox
            top = math.floor((rect.top() - oy) / step) * step + oy
            x = left
            while x <= rect.right():
                painter.drawLine(QPointF(x, rect.top()), QPointF(x, rect.bottom()))
                x += step
            y = top
            while y <= rect.bottom():
                painter.drawLine(QPointF(rect.left(), y), QPointF(rect.right(), y))
                y += step

        # رسم نقطة المرجع الرئيسية (Ref Origin) وخطوط المحاور المرجعية
        ox, oy = self.ref_origin.x(), self.ref_origin.y()
        painter.setPen(QPen(QColor(220, 38, 38, 140), 1, Qt.DashLine))
        painter.drawLine(QPointF(ox - 60, oy), QPointF(ox + 60, oy))
        painter.setPen(QPen(QColor(22, 163, 74, 140), 1, Qt.DashLine))
        painter.drawLine(QPointF(ox, oy - 60), QPointF(ox, oy + 60))
        painter.setPen(QPen(QColor(37, 99, 235), 2))
        painter.setBrush(QColor(250, 204, 21))
        painter.drawEllipse(QPointF(ox, oy), 5, 5)
        painter.restore()

    def mousePressEvent(self, event):
        pt = self.mapToScene(event.pos())
        if event.button() == Qt.LeftButton and (event.modifiers() & Qt.ShiftModifier):
            self.ref_origin = self.snap_point(pt)
            self._origin_set = True
            self.validate_sketch_logic()
            self.viewport().update()
            return
        if self.current_tool is not None and hasattr(self.current_tool, "mousePressEvent"):
            self.current_tool.mousePressEvent(event)
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self.current_tool is not None and hasattr(self.current_tool, "mouseMoveEvent"):
            self.current_tool.mouseMoveEvent(event)
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if self.current_tool is not None and hasattr(self.current_tool, "mouseReleaseEvent"):
            self.current_tool.mouseReleaseEvent(event)
            return
        super().mouseReleaseEvent(event)
