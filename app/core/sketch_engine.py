from PySide6.QtWidgets import QWidget, QGraphicsView, QGraphicsScene
from PySide6.QtCore import Qt, QPointF
from PySide6.QtGui import QPen, QColor, QPainter, QBrush, QFont
import math

class SketchOverlay(QWidget):
    """طبقة الرسم التفاعلية فوق الـ Viewport"""
    
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setMouseTracking(True)
        
        # الحالة
        self.items = []
        self.active_tool = None
        self.tool_instance = None
        self.show_grid = True
        self.snap_enabled = True
        self.grid_size = 10
        self.temp_item = None
        self.start_point = None
        
        # Scene للرسم
        self.scene = QGraphicsScene(-5000, -5000, 10000, 10000)
        self.view = QGraphicsView(self.scene, self)
        self.view.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.view.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.view.setStyleSheet("background: transparent; border: none;")
        self.view.setRenderHint(QPainter.Antialiasing)
        
        layout = self.layout()
        if layout is None:
            from PySide6.QtWidgets import QVBoxLayout
            layout = QVBoxLayout(self)
            layout.setContentsMargins(0, 0, 0, 0)
            self.setLayout(layout)
        layout.addWidget(self.view)
        
        # رسم الأورجين والمحاور
        self._draw_origin()
    
    def _draw_origin(self):
        """رسم نقطة الأورجين والمحاور X, Y, Z"""
        # المحور X (أحمر)
        x_pen = QPen(QColor("#ff4d4d"), 2.5)
        self.scene.addLine(0, 0, 80, 0, x_pen)
        x_label = self.scene.addText("X", QFont("Segoe UI", 11, QFont.Bold))
        x_label.setDefaultTextColor(QColor("#ff4d4d"))
        x_label.setPos(85, -5)
        
        # المحور Y (أخضر)
        y_pen = QPen(QColor("#4dff88"), 2.5)
        self.scene.addLine(0, 0, 0, -80, y_pen)
        y_label = self.scene.addText("Y", QFont("Segoe UI", 11, QFont.Bold))
        y_label.setDefaultTextColor(QColor("#4dff88"))
        y_label.setPos(-20, -90)
        
        # المحور Z (أزرق)
        z_pen = QPen(QColor("#4d9fff"), 2.5)
        self.scene.addEllipse(-5, -5, 10, 10, z_pen, QBrush(QColor("#4d9fff")))
        z_label = self.scene.addText("Z", QFont("Segoe UI", 11, QFont.Bold))
        z_label.setDefaultTextColor(QColor("#4d9fff"))
        z_label.setPos(10, 10)
        
        # نقطة الأورجين الرئيسية
        origin_pen = QPen(QColor("#ffffff"), 3)
        origin_brush = QBrush(QColor("#ffcc00"))
        self.scene.addEllipse(-6, -6, 12, 12, origin_pen, origin_brush)
    
    def clear_all(self):
        """مسح جميع العناصر مع الحفاظ على الأورجين"""
        self.scene.clear()
        self.items.clear()
        self._draw_origin()
        self._draw_grid()
    
    def _draw_grid(self):
        """رسم الشبكة"""
        if self.show_grid:
            grid_pen = QPen(QColor(235, 235, 235, 100), 1)
            for x in range(-500, 501, self.grid_size):
                self.scene.addLine(x, -500, x, 500, grid_pen)
            for y in range(-500, 501, self.grid_size):
                self.scene.addLine(-500, y, 500, y, grid_pen)
    
    def toggle_grid(self):
        """تبديل عرض/إخفاء الشبكة"""
        self.show_grid = not self.show_grid
        self.clear_all()
        for item in self.items:
            self._redraw_item(item)
        return self.show_grid
    
    def toggle_snap(self):
        """تبديل الالتقاط التلقائي"""
        self.snap_enabled = not self.snap_enabled
        return self.snap_enabled
    
    def set_tool(self, tool_name):
        """تفعيل أداة رسم بالاسم"""
        if self.tool_instance:
            self.tool_instance.on_finish()
        
        from app.core.filaire.tools import TOOLS
        if tool_name in TOOLS:
            tool_class = TOOLS[tool_name]
            self.tool_instance = tool_class(self)
            self.active_tool = tool_name
            self.tool_instance.activate()
            print(f"✅ Tool activated: {tool_name}")
        else:
            print(f"❌ Tool not found: {tool_name}")
            self.active_tool = None
            self.tool_instance = None
    
    def set_active_tool(self, tool_instance):
        """تفعيل أداة رسم بالكائن"""
        if self.tool_instance:
            self.tool_instance.on_finish()
        self.tool_instance = tool_instance
        self.active_tool = tool_instance.name if tool_instance else None
        if tool_instance:
            tool_instance.activate()
    
    def finish_current_tool(self):
        """إنهاء الأداة النشطة"""
        if self.tool_instance:
            self.tool_instance.on_finish()
            self.tool_instance = None
            self.active_tool = None
        if self.temp_item:
            self.scene.removeItem(self.temp_item)
            self.temp_item = None
        self.start_point = None
    
    def _snap_to_point(self, pos: QPointF) -> QPointF:
        """الالتقاط التلقائي للنقاط - محسّن للدقة"""
        if not self.snap_enabled:
            return pos
        
        # 1. الالتقاط بالأورجين (0, 0) - أولوية قصوى
        origin_dist = math.hypot(pos.x(), pos.y())
        if origin_dist < 12.0:
            return QPointF(0, 0)
        
        # 2. البحث عن أقرب نقطة موجودة (Vertices)
        min_dist = 8.0
        closest = None
        for item in self.items:
            if hasattr(item, 'points'):
                for point in item.points:
                    px, py = point.x(), point.y()
                    dist = math.hypot(pos.x() - px, pos.y() - py)
                    if dist < min_dist:
                        min_dist = dist
                        closest = QPointF(px, py)
        
        if closest:
            return closest
        
        # 3. البحث عن أقرب منتصف خط
        for item in self.items:
            if item.type == "line" and len(item.points) >= 2:
                p1, p2 = item.points[0], item.points[1]
                mid_x = (p1.x() + p2.x()) / 2
                mid_y = (p1.y() + p2.y()) / 2
                dist = math.hypot(pos.x() - mid_x, pos.y() - mid_y)
                if dist < min_dist:
                    return QPointF(mid_x, mid_y)
        
        # 4. البحث عن أقرب مركز دائرة
        for item in self.items:
            if item.type == "circle" and len(item.points) >= 1:
                center = item.points[0]
                dist = math.hypot(pos.x() - center.x(), pos.y() - center.y())
                if dist < min_dist:
                    return center
        
        # 5. الالتقاط بالشبكة
        return QPointF(
            round(pos.x() / self.grid_size) * self.grid_size,
            round(pos.y() / self.grid_size) * self.grid_size
        )
    
    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton and self.tool_instance:
            scene_pos = self.view.mapToScene(event.pos())
            snapped = self._snap_to_point(scene_pos)
            print(f"🖱️ Click at: ({scene_pos.x():.1f}, {scene_pos.y():.1f}) -> Snapped: ({snapped.x():.1f}, {snapped.y():.1f})")
            self.tool_instance.on_click(snapped, event.pos())
        super().mousePressEvent(event)
    
    def mouseMoveEvent(self, event):
        if self.tool_instance:
            scene_pos = self.view.mapToScene(event.pos())
            snapped = self._snap_to_point(scene_pos)
            self.tool_instance.on_move(snapped)
        super().mouseMoveEvent(event)
    
    def add_line(self, p1: QPointF, p2: QPointF, color="#4fc1ff", width=2.5):
        """إضافة خط"""
        print(f"📏 Drawing line: ({p1.x():.1f}, {p1.y():.1f}) -> ({p2.x():.1f}, {p2.y():.1f})")
        pen = QPen(QColor(color), width)
        line = self.scene.addLine(p1.x(), p1.y(), p2.x(), p2.y(), pen)
        item = SketchItem("line", [p1, p2], line)
        self.items.append(item)
        
        # إضافة نقاط النهايات (Vertices)
        pt_brush = QBrush(QColor("#ffffff"))
        self.scene.addEllipse(p1.x() - 3, p1.y() - 3, 6, 6, pen, pt_brush)
        self.scene.addEllipse(p2.x() - 3, p2.y() - 3, 6, 6, pen, pt_brush)
        
        return item
    
    def add_circle(self, center: QPointF, radius: float, color="#4fc1ff", width=2.5):
        """إضافة دائرة"""
        print(f"⭕ Drawing circle: center=({center.x():.1f}, {center.y():.1f}), radius={radius:.1f}")
        pen = QPen(QColor(color), width)
        circle = self.scene.addEllipse(
            center.x() - radius, center.y() - radius,
            radius * 2, radius * 2, pen
        )
        item = SketchItem("circle", [center], circle, radius=radius)
        self.items.append(item)
        
        # إضافة نقطة المركز
        pt_brush = QBrush(QColor("#ffffff"))
        self.scene.addEllipse(center.x() - 3, center.y() - 3, 6, 6, pen, pt_brush)
        
        return item
    
    def add_rectangle(self, p1: QPointF, p2: QPointF, color="#4fc1ff", width=2.5):
        """إضافة مستطيل"""
        print(f"▭ Drawing rectangle: ({p1.x():.1f}, {p1.y():.1f}) -> ({p2.x():.1f}, {p2.y():.1f})")
        pen = QPen(QColor(color), width)
        x = min(p1.x(), p2.x())
        y = min(p1.y(), p2.y())
        w = abs(p2.x() - p1.x())
        h = abs(p2.y() - p1.y())
        rect = self.scene.addRect(x, y, w, h, pen)
        item = SketchItem("rectangle", [p1, p2], rect)
        self.items.append(item)
        
        # إضافة نقاط الزوايا الأربع
        pt_brush = QBrush(QColor("#ffffff"))
        corners = [
            QPointF(x, y), QPointF(x + w, y),
            QPointF(x + w, y + h), QPointF(x, y + h)
        ]
        for corner in corners:
            self.scene.addEllipse(corner.x() - 3, corner.y() - 3, 6, 6, pen, pt_brush)
        
        return item
    
    def _redraw_item(self, item):
        """إعادة رسم عنصر"""
        if item.type == "line" and len(item.points) >= 2:
            p1, p2 = item.points[0], item.points[1]
            pen = QPen(QColor("#4fc1ff"), 2.5)
            item.graphics_item = self.scene.addLine(p1.x(), p1.y(), p2.x(), p2.y(), pen)
            pt_brush = QBrush(QColor("#ffffff"))
            self.scene.addEllipse(p1.x() - 3, p1.y() - 3, 6, 6, pen, pt_brush)
            self.scene.addEllipse(p2.x() - 3, p2.y() - 3, 6, 6, pen, pt_brush)
        elif item.type == "circle" and len(item.points) >= 1:
            center = item.points[0]
            r = item.radius if item.radius else 10
            pen = QPen(QColor("#4fc1ff"), 2.5)
            item.graphics_item = self.scene.addEllipse(
                center.x() - r, center.y() - r, r * 2, r * 2, pen
            )
            pt_brush = QBrush(QColor("#ffffff"))
            self.scene.addEllipse(center.x() - 3, center.y() - 3, 6, 6, pen, pt_brush)
        elif item.type == "rectangle" and len(item.points) >= 2:
            p1, p2 = item.points[0], item.points[1]
            pen = QPen(QColor("#4fc1ff"), 2.5)
            x = min(p1.x(), p2.x())
            y = min(p1.y(), p2.y())
            w = abs(p2.x() - p1.x())
            h = abs(p2.y() - p1.y())
            item.graphics_item = self.scene.addRect(x, y, w, h, pen)
    
    def get_entity_at(self, point: QPointF):
        """الحصول على الكيان عند نقطة معينة"""
        for item in self.items:
            if item.type == "line" and len(item.points) >= 2:
                p1, p2 = item.points[0], item.points[1]
                dist = self._point_to_line_distance(point, p1, p2)
                if dist < 5.0:
                    return item
            elif item.type == "circle" and len(item.points) >= 1:
                center = item.points[0]
                r = item.radius if item.radius else 10
                dist = abs(math.hypot(point.x() - center.x(), point.y() - center.y()) - r)
                if dist < 5.0:
                    return item
            elif item.type == "rectangle" and len(item.points) >= 2:
                p1, p2 = item.points[0], item.points[1]
                x = min(p1.x(), p2.x())
                y = min(p1.y(), p2.y())
                w = abs(p2.x() - p1.x())
                h = abs(p2.y() - p1.y())
                if x - 5 <= point.x() <= x + w + 5 and y - 5 <= point.y() <= y + h + 5:
                    return item
        return None
    
    def _point_to_line_distance(self, p: QPointF, p1: QPointF, p2: QPointF) -> float:
        """حساب المسافة من نقطة إلى خط"""
        x, y = p.x(), p.y()
        x1, y1 = p1.x(), p1.y()
        x2, y2 = p2.x(), p2.y()
        
        A = x - x1
        B = y - y1
        C = x2 - x1
        D = y2 - y1
        
        dot = A * C + B * D
        len_sq = C * C + D * D
        param = -1
        
        if len_sq != 0:
            param = dot / len_sq
        
        if param < 0:
            xx, yy = x1, y1
        elif param > 1:
            xx, yy = x2, y2
        else:
            xx = x1 + param * C
            yy = y1 + param * D
        
        return math.hypot(x - xx, y - yy)
    
    def highlight_entity(self, item):
        """تمييز كيان محدد"""
        if hasattr(item, 'graphics_item') and item.graphics_item:
            pen = QPen(QColor("#ffcc00"), 3.5)
            item.graphics_item.setPen(pen)
    
    def update_preview(self, tool_type, entities, params):
        """تحديث المعاينة المؤقتة"""
        if self.temp_item:
            self.scene.removeItem(self.temp_item)
        
        pen = QPen(QColor("#ff9900"), 1.5, Qt.DashLine)
        
        if tool_type == "fillet" and len(entities) >= 2:
            pass
        elif tool_type == "offset" and entities:
            pass
        elif tool_type == "mirror" and entities:
            pass
        elif tool_type == "pattern" and entities:
            pass
    
    def remove_preview(self, item):
        """إزالة المعاينة"""
        if item and self.scene.items().__contains__(item):
            self.scene.removeItem(item)
    
    def rebuild_sketch(self):
        """إعادة بناء السكتش"""
        self.clear_all()
        for item in self.items:
            self._redraw_item(item)
    
    def status_callback(self, message):
        """عرض رسالة في شريط الحالة"""
        print(f"📢 Status: {message}")
        if self.parent() and hasattr(self.parent().parent(), 'status'):
            self.parent().parent().status.set_status(message)
    
    # دوال للأدوات المتقدمة (placeholder)
    def apply_fillet(self, entity1, entity2, radius):
        pass
    
    def apply_chamfer(self, entity1, entity2, distance):
        pass
    
    def apply_offset(self, entities, distance, is_copy):
        pass
    
    def apply_mirror(self, entities, axis, axis_point):
        pass
    
    def apply_pattern(self, entities, count, spacing, pattern_type, start, end):
        pass
    
    def apply_move(self, entities, dx, dy):
        pass
    
    def preview_move(self, entities, dx, dy):
        pass


class SketchItem:
    """يمثل عنصراً في السكتش"""
    def __init__(self, item_type, points, graphics_item=None, radius=None):
        self.type = item_type
        self.points = points
        self.graphics_item = graphics_item
        self.radius = radius
        self.is_construction = False
        self.is_defined = False
