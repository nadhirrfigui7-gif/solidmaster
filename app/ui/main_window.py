from app.core.filaire.sketch_overlay import SketchOverlay

from PySide6.QtWidgets import (
    QMainWindow, QWidget, QHBoxLayout, QVBoxLayout, QLabel,
    QPushButton, QSplitter, QTreeWidget, QTreeWidgetItem,
    QStyle, QTabWidget, QToolBar, QGroupBox, QSizePolicy,
    QStackedLayout, QToolButton, QMenu, QFrame,
    QComboBox, QDoubleSpinBox, QColorDialog, QFormLayout, QListWidget,
    QDockWidget, QInputDialog, QCheckBox
)
from PySide6.QtCore import Qt, QSize, QPoint, QPointF, QRectF
from PySide6.QtGui import (
    QAction, QKeySequence, QUndoStack, QUndoCommand, QShortcut,
    QPainter, QPen, QColor, QPolygonF, QBrush
)
import qtawesome as qta
import math

from app.ui.viewport import Viewport
from app.ui.extrude_controller import ExtrudeController
from app.ui.cam_controller import CamController
from app.ui.status_bar import StatusBar
from app.core.filaire.tools import TOOLS


class SimpleUndoCommand(QUndoCommand):
    def __init__(self, text, on_undo=None):
        super().__init__(text)
        self._on_undo = on_undo

    def undo(self):
        if callable(self._on_undo):
            self._on_undo()
        super().undo()


class IsometricViewCube(QWidget):
    """مكعب عرض ثلاثي الأبعاد حقيقي بمنظور أيزومتري قابل للنقر والتحويم."""
    def __init__(self, on_select_view, parent=None):
        super().__init__(parent)
        self.on_select_view = on_select_view
        self.setFixedSize(104, 108)
        self.setMouseTracking(True)
        self.setCursor(Qt.PointingHandCursor)
        self._hover_zone = None
        self._active_view = "Isometric"
        self._polys = {}
        self._hotspots = []

    def _compute_geometry(self):
        cx, cy = 52.0, 56.0
        r = 28.0
        # زوايا أيزومترية للمكعب
        def pt(dx, dy, dz):
            # dx: يمين/يسار، dy: عمق، dz: أعلى/أسفل
            sx = cx + (dx - dy) * math.cos(math.radians(30)) * (r / 30.0)
            sy = cy + (dx + dy) * math.sin(math.radians(30)) * (r / 30.0) - dz * (r / 30.0)
            return QPointF(sx, sy)

        p_top_b = pt(-15, -15, 15)
        p_top_r = pt(15, -15, 15)
        p_top_f = pt(15, 15, 15)
        p_top_l = pt(-15, 15, 15)

        p_bot_r = pt(15, -15, -15)
        p_bot_f = pt(15, 15, -15)
        p_bot_l = pt(-15, 15, -15)

        self._polys = {
            "Top": QPolygonF([p_top_b, p_top_r, p_top_f, p_top_l]),
            "Front": QPolygonF([p_top_l, p_top_f, p_bot_f, p_bot_l]),
            "Right": QPolygonF([p_top_f, p_top_r, p_bot_r, p_bot_f]),
        }

        def centroid(poly):
            xs = [p.x() for p in poly]
            ys = [p.y() for p in poly]
            return QPointF(sum(xs) / len(xs), sum(ys) / len(ys))

        c_top = centroid(self._polys["Top"])
        c_front = centroid(self._polys["Front"])
        c_right = centroid(self._polys["Right"])
        c_iso = QPointF(p_top_r.x() + 6, p_top_r.y() - 6)
        c_left = QPointF(p_top_l.x() - 10, (p_top_l.y() + p_bot_l.y()) / 2.0)
        c_bot = QPointF(p_bot_f.x() - 8, p_bot_f.y() + 10)
        c_back = QPointF(p_top_b.x() - 8, p_top_b.y() - 8)

        self._hotspots = [
            ("Top", "TOP", c_top, 11.0),
            ("Front", "FRONT", c_front, 11.0),
            ("Right", "RIGHT", c_right, 11.0),
            ("Isometric", "ISO", c_iso, 9.5),
            ("Left", "L", c_left, 8.5),
            ("Bottom", "BOT", c_bot, 8.5),
            ("Back", "BK", c_back, 8.5),
        ]

    def _hit_test(self, pos: QPointF):
        self._compute_geometry()
        for key, _lbl, center, rad in self._hotspots:
            if math.hypot(pos.x() - center.x(), pos.y() - center.y()) <= rad:
                return key
        for key in ("Top", "Front", "Right"):
            if self._polys[key].containsPoint(pos, Qt.OddEvenFill):
                return key
        return None

    def mouseMoveEvent(self, event):
        zone = self._hit_test(event.position())
        if zone != self._hover_zone:
            self._hover_zone = zone
            self.setToolTip(f"View: {zone}" if zone else "3D View Cube (Click face/edge/corner)")
            self.update()
        super().mouseMoveEvent(event)

    def leaveEvent(self, event):
        self._hover_zone = None
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            if event.modifiers() & Qt.ShiftModifier or event.modifiers() & Qt.AltModifier:
                self._triad_drag_active = True
                self._triad_drag_offset = event.position().toPoint()
                self._triad_user_moved = True
                return
            ax = self._hit_axis(event.position())
            if ax:
                self.selected_axis = ax
                if callable(self.on_select_axis):
                    self.on_select_axis(ax)
                self.update()
            # ?????? ?????? ??????? ??? ????? ?? ????? ????? ?? ???? ???????
            self._triad_drag_active = True
            self._triad_drag_offset = event.position().toPoint()
            self._triad_user_moved = True
            return
        elif event.button() == Qt.RightButton:
            self._open_context_menu(event.position().toPoint())
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._triad_drag_active and self._triad_drag_offset is not None and self.parentWidget() is not None:
            parent_w = self.parentWidget().width()
            parent_h = self.parentWidget().height()
            delta = event.position().toPoint() - self._triad_drag_offset
            nx = max(6, min(parent_w - self.width() - 6, self.x() + delta.x()))
            ny = max(6, min(parent_h - self.height() - 6, self.y() + delta.y()))
            self.move(int(nx), int(ny))
            self.raise_()
            return
        ax = self._hit_axis(event.position())
        if ax != self.hover_axis:
            self.hover_axis = ax
            self.setToolTip(f"{ax} (Drag to move | Right-click for actions)" if ax else "Drag to move axes triad")
            self.update()
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton and self._triad_drag_active:
            self._triad_drag_active = False
            self._triad_drag_offset = None
            return
        super().mouseReleaseEvent(event)

    def paintEvent(self, event):
        self._compute_geometry()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)

        # خلفية خفيفة شفافة
        p.setPen(QPen(QColor(148, 163, 184, 150), 1))
        p.setBrush(QBrush(QColor(255, 255, 255, 195)))
        p.drawRoundedRect(QRectF(2, 2, self.width() - 4, self.height() - 4), 6, 6)

        face_colors = {
            "Top": (QColor(219, 234, 254, 220), QColor(147, 197, 253, 240)),
            "Front": (QColor(226, 232, 240, 220), QColor(147, 197, 253, 240)),
            "Right": (QColor(203, 213, 225, 220), QColor(147, 197, 253, 240)),
        }

        for face_key in ("Top", "Front", "Right"):
            poly = self._polys[face_key]
            base_c, hover_c = face_colors[face_key]
            is_hi = (self._hover_zone == face_key or self._active_view == face_key)
            p.setBrush(QBrush(hover_c if is_hi else base_c))
            p.setPen(QPen(QColor(37, 99, 235) if is_hi else QColor(51, 65, 85), 2 if is_hi else 1.4))
            p.drawPolygon(poly)

        # نقاط الحواف والزوايا (Isometric, Left, Bottom, Back)
        p.setFont(self.font())
        f = p.font()
        f.setPointSize(max(1, 7))
        f.setBold(True)
        p.setFont(f)

        for key, lbl, center, rad in self._hotspots:
            is_hi = (self._hover_zone == key or self._active_view == key)
            if key in ("Top", "Front", "Right"):
                p.setPen(QPen(QColor(29, 78, 216) if is_hi else QColor(15, 23, 42), 1))
                rect = QRectF(center.x() - 18, center.y() - 7, 36, 14)
                p.drawText(rect, Qt.AlignCenter, lbl)
            else:
                p.setPen(QPen(QColor(234, 88, 12) if is_hi else QColor(71, 85, 105), 1.4))
                p.setBrush(QBrush(QColor(254, 215, 170) if is_hi else QColor(248, 250, 252)))
                p.drawEllipse(center, 4.5, 4.5)
                p.setPen(QPen(QColor(234, 88, 12) if is_hi else QColor(51, 65, 85), 1))
                p.drawText(QRectF(center.x() - 16, center.y() - 14, 32, 10), Qt.AlignCenter, lbl)


class AxesTriadOverlay(QWidget):
    """محاور وإحداثيات تفاعلية مع مؤشر الماوس وقائمة إجراءات متعددة."""
    def __init__(self, on_select_axis=None, on_action_request=None, parent=None):
        super().__init__(parent)
        self.on_select_axis = on_select_axis
        self.on_action_request = on_action_request
        self.selected_axis = "Origin"
        self.hover_axis = None
        self._triad_drag_active = False
        self._triad_drag_offset = None
        self._triad_user_moved = False
        self.setFixedSize(112, 104)
        self.setMouseTracking(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setContextMenuPolicy(Qt.CustomContextMenu)
        self.customContextMenuRequested.connect(self._open_context_menu)
        self.setStyleSheet("background: transparent;")

    def _hit_axis(self, pos: QPointF):
        cx, cy, r = 42.0, 64.0, 26.0
        if math.hypot(pos.x() - (cx + r), pos.y() - cy) <= 13.0:
            return "X Axis"
        if math.hypot(pos.x() - cx, pos.y() - (cy - r)) <= 13.0:
            return "Y Axis"
        if math.hypot(pos.x() - cx, pos.y() - cy) <= 10.0:
            return "Origin"
        if math.hypot(pos.x() - (cx - 14), pos.y() - (cy + 16)) <= 13.0:
            return "Z Axis"
        return None

    def _open_context_menu(self, pos: QPoint):
        ax = self._hit_axis(QPointF(pos)) or self.selected_axis or "Origin"
        menu = QMenu(self)
        act_sel = menu.addAction(f"⌖ Use '{ax}' As Dimension Ref")
        act_dim = menu.addAction(f"📐 Set Dimension From {ax}")
        act_zero = menu.addAction("◎ Snap Origin To Center (0,0)")
        act_iso = menu.addAction("◈ Isometric View")
        chosen = menu.exec(self.mapToGlobal(pos))
        if chosen == act_sel and callable(self.on_select_axis):
            self.selected_axis = ax
            self.update()
            self.on_select_axis(ax)
        elif chosen == act_dim and callable(self.on_action_request):
            self.on_action_request("dim_from_axis", ax)
        elif chosen == act_zero and callable(self.on_action_request):
            self.on_action_request("snap_origin", ax)
        elif chosen == act_iso and callable(self.on_action_request):
            self.on_action_request("iso_view", ax)

    def mouseMoveEvent(self, event):
        ax = self._hit_axis(event.position())
        if ax != self.hover_axis:
            self.hover_axis = ax
            if ax:
                self.setToolTip(f"{ax}: Click to select ref | Right-click for more actions")
            else:
                self.setToolTip("Axes Triad: Click X/Y/Z/Origin or Right-click for actions")
            self.update()
        super().mouseMoveEvent(event)

    def leaveEvent(self, event):
        self.hover_axis = None
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            ax = self._hit_axis(event.position())
            if ax:
                self.selected_axis = ax
                self.update()
                if callable(self.on_select_axis):
                    self.on_select_axis(ax)
                event.accept()
                return
        super().mousePressEvent(event)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        cx, cy, r = 42.0, 64.0, 26.0

        def col_for(name, default_col):
            if self.hover_axis == name:
                return QColor(245, 158, 11)
            if self.selected_axis == name:
                return QColor(234, 88, 12)
            return default_col

        # Z Axis
        p.setPen(QPen(col_for("Z Axis", QColor(37, 99, 235)), 3.2 if self.selected_axis == "Z Axis" or self.hover_axis == "Z Axis" else 2.0))
        p.drawLine(QPointF(cx, cy), QPointF(cx - 14, cy + 16))
        p.drawText(QPointF(cx - 26, cy + 26), "Z")

        # X Axis
        p.setPen(QPen(col_for("X Axis", QColor(220, 38, 38)), 3.2 if self.selected_axis == "X Axis" or self.hover_axis == "X Axis" else 2.0))
        p.drawLine(QPointF(cx, cy), QPointF(cx + r, cy))
        p.drawText(QPointF(cx + r + 4, cy + 4), "X")

        # Y Axis
        p.setPen(QPen(col_for("Y Axis", QColor(22, 163, 74)), 3.2 if self.selected_axis == "Y Axis" or self.hover_axis == "Y Axis" else 2.0))
        p.drawLine(QPointF(cx, cy), QPointF(cx, cy - r))
        p.drawText(QPointF(cx - 4, cy - r - 4), "Y")

        # Origin node
        p.setPen(QPen(QColor(15, 23, 42), 2))
        p.setBrush(QBrush(QColor(250, 204, 21) if self.selected_axis == "Origin" or self.hover_axis == "Origin" else QColor(255, 255, 255)))
        p.drawEllipse(QPointF(cx, cy), 4.5, 4.5)

        # مؤشر ماوس صغير أنيق بجانب المحاور للدلالة على التفاعل والربط
        mx, my = cx + 38.0, cy - 28.0
        cursor_poly = QPolygonF([
            QPointF(mx, my),
            QPointF(mx, my + 12),
            QPointF(mx + 3.5, my + 9.2),
            QPointF(mx + 6.5, my + 14),
            QPointF(mx + 8.5, my + 12.8),
            QPointF(mx + 5.5, my + 8.0),
            QPointF(mx + 9.5, my + 8.0),
        ])
        p.setPen(QPen(QColor(15, 23, 42), 1.2))
        p.setBrush(QBrush(QColor(255, 255, 255, 235)))
        p.drawPolygon(cursor_poly)


class PlaneHighlightOverlay(QWidget):
    def __init__(self, on_click_plane=None, parent=None):
        super().__init__(parent)
        self.on_click_plane = on_click_plane
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.setStyleSheet("background: transparent;")
        self.plane_name = None

    def set_plane(self, plane_name, interactive=False):
        self.plane_name = plane_name
        self.setAttribute(Qt.WA_TransparentForMouseEvents, not interactive or not bool(plane_name))
        self.setCursor(Qt.PointingHandCursor if (interactive and plane_name) else Qt.ArrowCursor)
        self.setVisible(bool(plane_name))
        self.update()

    def mousePressEvent(self, event):
        if self.plane_name and callable(self.on_click_plane) and event.button() == Qt.LeftButton:
            self.on_click_plane(self.plane_name)
            event.accept()
            return
        super().mousePressEvent(event)

    def paintEvent(self, event):
        if not self.plane_name:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        cx, cy = w // 2, h // 2
        half = min(w, h) // 4

        pts = [
            QPointF(cx - half + 25, cy - half / 2.0),
            QPointF(cx + half + 45, cy - half / 2.0 - 20),
            QPointF(cx + half - 25, cy + half / 2.0 + 15),
            QPointF(cx - half - 45, cy + half / 2.0 + 35),
        ]
        p.setPen(QPen(QColor(234, 88, 12), 2))
        p.setBrush(QColor(251, 146, 60, 42))
        p.drawPolygon(pts)
        p.setPen(QPen(QColor(154, 52, 18), 1))
        p.drawText(QPointF(cx - half - 40, cy - half / 2.0 - 26), f"Click to Sketch: {self.plane_name}")


class ExtrudeConfirmBar(QFrame):
    def __init__(self, on_confirm, on_cancel, parent=None):
        super().__init__(parent)
        self.setStyleSheet("""
            QFrame {
                background: rgba(255, 255, 255, 240);
                border: 1px solid #94a3b8;
                border-radius: 4px;
            }
        """)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(4, 2, 4, 2)
        lay.setSpacing(4)
        b_ok = QPushButton("✓")
        b_ok.setToolTip("Confirm Extrude")
        b_ok.setFixedSize(24, 24)
        b_ok.setStyleSheet("background: #dcfce7; color: #166534; font-weight: bold; border: 1px solid #86efac; border-radius: 3px;")
        b_ok.clicked.connect(on_confirm)

        b_no = QPushButton("✕")
        b_no.setToolTip("Cancel Extrude")
        b_no.setFixedSize(24, 24)
        b_no.setStyleSheet("background: #fee2e2; color: #991b1b; font-weight: bold; border: 1px solid #fca5a5; border-radius: 3px;")
        b_no.clicked.connect(on_cancel)

        lay.addWidget(b_ok)
        lay.addWidget(b_no)


class TopHeadsUpToolbar(QFrame):
    def __init__(self, on_view, on_style, on_zoom_fit, parent=None):
        super().__init__(parent)
        self.setStyleSheet("""
            QFrame {
                background: rgba(255, 255, 255, 232);
                border: 1px solid #cbd5e1;
                border-radius: 4px;
            }
            QPushButton {
                background: transparent;
                border: 1px solid transparent;
                border-radius: 2px;
                padding: 2px 5px;
                font-size: 9px;
                font-weight: bold;
                color: #1e293b;
            }
            QPushButton:hover {
                background: #dbeafe;
                border: 1px solid #93c5fd;
            }
        """)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(4, 2, 4, 2)
        lay.setSpacing(2)

        b_norm = QPushButton("⊥ Normal")
        b_norm.setToolTip("Normal To")
        b_norm.clicked.connect(lambda: on_view("Front"))

        b_iso = QPushButton("◈ Iso")
        b_iso.setToolTip("Isometric")
        b_iso.clicked.connect(lambda: on_view("Isometric"))

        b_fit = QPushButton("⤢ Fit")
        b_fit.setToolTip("Zoom Fit")
        b_fit.clicked.connect(on_zoom_fit)

        b_style = QPushButton("◐ Style ▾")
        b_style.setToolTip("Display Style")
        m_style = QMenu(b_style)
        for st_name in ("Shaded With Edges", "Shaded", "Hidden Lines Removed", "Hidden Lines Visible", "Wireframe"):
            act = m_style.addAction(st_name)
            act.triggered.connect(lambda checked=False, s=st_name: on_style(s))
        b_style.setMenu(m_style)

        for b in (b_norm, b_iso, b_fit, b_style):
            lay.addWidget(b)


class ModifyDimPopup(QFrame):
    def __init__(self, on_apply_value, parent=None):
        super().__init__(parent)
        self.on_apply_value = on_apply_value
        self.setStyleSheet("""
            QFrame {
                background: #ffffff;
                border: 1px solid #64748b;
                border-radius: 4px;
            }
            QLabel {
                font-size: 9px;
                font-weight: bold;
                color: #334155;
            }
        """)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 4, 6, 4)
        lay.setSpacing(3)

        top = QHBoxLayout()
        lbl = QLabel("📐 Dim")
        lbl.setToolTip("Modify Dimension")
        top.addWidget(lbl)
        btn_ok = QPushButton("✓")
        btn_ok.setToolTip("Apply Value")
        btn_ok.setFixedSize(18, 18)
        btn_ok.setStyleSheet("background: #dcfce7; color: #166534; font-weight: bold; border: 1px solid #86efac; border-radius: 2px;")
        btn_ok.clicked.connect(self._accept_val)
        btn_x = QPushButton("✕")
        btn_x.setToolTip("Close")
        btn_x.setFixedSize(18, 18)
        btn_x.setStyleSheet("background: #fee2e2; color: #991b1b; font-weight: bold; border: 1px solid #fca5a5; border-radius: 2px;")
        btn_x.clicked.connect(self.hide)
        top.addStretch()
        top.addWidget(btn_ok)
        top.addWidget(btn_x)
        lay.addLayout(top)

        self.spin_mod = QDoubleSpinBox()
        self.spin_mod.setToolTip("Dimension Value")
        self.spin_mod.setRange(-10000.0, 10000.0)
        self.spin_mod.setDecimals(2)
        self.spin_mod.setValue(60.0)
        self.spin_mod.setStyleSheet("font-size: 10px; font-weight: bold;")
        lay.addWidget(self.spin_mod)

    def set_value(self, val):
        self.spin_mod.blockSignals(True)
        self.spin_mod.setValue(float(val))
        self.spin_mod.blockSignals(False)

    def _accept_val(self):
        self.on_apply_value(self.spin_mod.value())
        self.hide()


class SketchQuickPopup(QFrame):
    def __init__(self, on_dim, on_constr, on_delete, on_props, parent=None):
        super().__init__(parent)
        self.setStyleSheet("""
            QFrame {
                background: rgba(255, 255, 255, 240);
                border: 1px solid #94a3b8;
                border-radius: 4px;
            }
            QPushButton {
                background: #f8fafc;
                border: 1px solid #cbd5e1;
                border-radius: 3px;
                padding: 2px 5px;
                font-size: 9px;
                font-weight: bold;
                color: #0f172a;
            }
            QPushButton:hover {
                background: #dbeafe;
                border: 1px solid #2563eb;
                color: #1d4ed8;
            }
        """)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(4, 2, 4, 2)
        lay.setSpacing(3)

        b_dim = QPushButton("📐 Dim")
        b_dim.setToolTip("Modify Dimension")
        b_dim.clicked.connect(on_dim)

        b_con = QPushButton("┄ Constr")
        b_con.setToolTip("Construction / Style")
        b_con.clicked.connect(on_constr)

        b_props = QPushButton("⚙ Props")
        b_props.setToolTip("Sketch Properties")
        b_props.clicked.connect(on_props)

        b_del = QPushButton("🗑 Del")
        b_del.setToolTip("Delete Entity")
        b_del.setStyleSheet("QPushButton { color: #dc2626; } QPushButton:hover { background: #fee2e2; border-color: #dc2626; }")
        b_del.clicked.connect(on_delete)

        for b in (b_dim, b_con, b_props, b_del):
            lay.addWidget(b)


class PlanePickerBar(QFrame):
    def __init__(self, on_pick_plane, on_hover_plane, parent=None):
        super().__init__(parent)
        self.on_pick_plane = on_pick_plane
        self.on_hover_plane = on_hover_plane
        self.setStyleSheet("""
            QFrame {
                background: rgba(248, 250, 252, 235);
                border: 1px solid #0284c7;
                border-radius: 5px;
            }
            QLabel {
                font-size: 10px;
                font-weight: bold;
                color: #0c4a6e;
                background: transparent;
            }
            QPushButton {
                background: #e0f2fe;
                border: 1px solid #0284c7;
                border-radius: 3px;
                padding: 3px 8px;
                font-size: 10px;
                font-weight: bold;
                color: #0369a1;
            }
            QPushButton:hover {
                background: #ea580c;
                border: 1px solid #ea580c;
                color: #ffffff;
            }
        """)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(8, 4, 8, 4)
        lay.setSpacing(6)
        lbl = QLabel("⊞ Plane:")
        lbl.setToolTip("Select Sketch Plane")
        lay.addWidget(lbl)
        plane_icons = [
            ("Front Plane", "⬜", "#2563eb"),
            ("Top Plane", "▭", "#16a34a"),
            ("Right Plane", "▯", "#ea580c"),
        ]
        for plane, sym, col in plane_icons:
            b = QPushButton(f"{sym} {plane}")
            b.setToolTip(plane)
            b.setStyleSheet(f"background: #f8fafc; border: 1px solid {col}; border-radius: 3px; padding: 3px 8px; font-size: 10px; font-weight: bold; color: {col};")
            b.setMouseTracking(True)
            b.enterEvent = lambda ev, pl=plane: self.on_hover_plane(pl)
            b.leaveEvent = lambda ev: self.on_hover_plane(None)
            b.clicked.connect(lambda checked=False, pl=plane: self.on_pick_plane(pl))
            lay.addWidget(b)


def make_compact_button(tooltip, callback, icon_name, color="#2563eb", checkable=True, label_text=""):
    btn = QPushButton(label_text)
    btn.setToolTip(tooltip)
    try:
        btn.setIcon(qta.icon(icon_name, color=color))
        btn.setIconSize(QSize(18, 18))
    except Exception:
        if not label_text:
            btn.setText(tooltip[:2])
    btn.setStyleSheet("""
        QPushButton {
            background: transparent; border: 1px solid transparent;
            border-radius: 3px; padding: 3px 5px; font-size: 10px; font-weight: bold; color: #1e293b;
        }
        QPushButton:hover { background: #dbeafe; border: 1px solid #93c5fd; }
        QPushButton:pressed, QPushButton:checked {
            background: #0ea5e9; border: 2px solid #0369a1; color: #ffffff;
        }
    """)
    btn.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
    btn.setMinimumHeight(32)
    btn.setCheckable(True)

    def _wrapped_click(checked=False):
        parent_win = btn.window()
        if hasattr(parent_win, "_toggle_or_activate_button"):
            parent_win._toggle_or_activate_button(btn, callback)
        else:
            callback()

    btn.clicked.connect(_wrapped_click)
    return btn


def make_compact_dropdown(tooltip, icon_name, actions, color="#2563eb", default_tooltip=None):
    tb = QToolButton()
    tb.setText("")
    tb.setToolTip(default_tooltip or tooltip)
    tb.setToolButtonStyle(Qt.ToolButtonIconOnly)
    tb.setPopupMode(QToolButton.MenuButtonPopup)
    tb.setCheckable(True)
    try:
        tb.setIcon(qta.icon(icon_name, color=color))
        tb.setIconSize(QSize(18, 18))
    except Exception:
        pass
    tb.setStyleSheet("""
        QToolButton {
            background: transparent; border: 1px solid transparent;
            border-radius: 3px; padding: 3px;
        }
        QToolButton:hover { background: #dbeafe; border: 1px solid #93c5fd; }
        QToolButton:checked {
            background: #2563eb; border: 1px solid #1d4ed8;
        }
    """)
    tb.setFixedSize(42, 32)

    tb._current_callback = actions[0][1] if actions else None
    tb._current_name = actions[0][0] if actions else tooltip

    sym_rules = [
        ("centerline", "--"),
        ("midpoint", "-|-"),
        ("line", "/"),
        ("point", "*"),
        ("perimeter", "(o)"),
        ("diameter", "<>"),
        ("circle", "O"),
        ("center rectangle", "[+]"),
        ("parallelogram", "/_/"),
        ("rectangle", "[]"),
        ("equilateral", "TRI"),
        ("right triangle", "|_"),
        ("triangle", "^"),
        ("inscribed", "(H)"),
        ("circumscribed", "[H]"),
        ("polygon", "H"),
        ("arc", ")"),
        ("ellipse", "0"),
        ("oblong", "(-)"),
        ("slot", "(-)"),
        ("spline", "~"),
        ("trim", "X"),
        ("extend", "->"),
        ("delete", "-"),
        ("fillet", "c"),
        ("chamfer", "/|"),
        ("offset", "++"),
        ("mirror", "<|>"),
        ("pattern", "::"),
        ("move", "+"),
        ("copy", "2x"),
        ("rotate", "@"),
        ("scale", "^v"),
        ("dimension", "#"),
        ("extrude", "E"),
        ("revolve", "R"),
    ]

    def _get_sym(label_str):
        low = str(label_str).lower()
        for key, sym in sym_rules:
            if key in low:
                return sym
        return ">"

    menu = QMenu(tb)
    for act_text, act_cb in actions:
        sym = _get_sym(act_text)
        act = QAction(f"[{sym}]  {act_text}", menu)
        act.setToolTip(act_text)
        act.setCheckable(True)
        act.setChecked(act_text == tb._current_name)

        def _make_trig(lbl, cb_fn, action_obj):
            def _run(checked=False):
                for a in menu.actions():
                    a.setChecked(a is action_obj)
                tb._current_name = lbl
                tb._current_callback = cb_fn
                tb.setToolTip(lbl)
                win = tb.window()
                if hasattr(win, "_activate_tool_widget"):
                    win._activate_tool_widget(tb, cb_fn)
                else:
                    tb.setChecked(True)
                    if callable(cb_fn):
                        cb_fn()
            return _run

        act.triggered.connect(_make_trig(act_text, act_cb, act))
        menu.addAction(act)

    tb.setMenu(menu)

    def _on_btn_click(checked=False):
        win = tb.window()
        if hasattr(win, "_toggle_or_activate_button"):
            win._toggle_or_activate_button(tb, tb._current_callback)
        else:
            tb.setChecked(True)
            if callable(tb._current_callback):
                tb._current_callback()

    tb.clicked.connect(_on_btn_click)
    return tb


def make_ribbon_group(symbol_icon, tooltip_text, buttons):
    group = QGroupBox()
    group.setToolTip(tooltip_text)
    group.setStyleSheet("QGroupBox { border: none; border-right: 1px solid #cbd5e1; margin: 0px; padding: 0px; background: transparent; }")
    layout = QVBoxLayout(group)
    layout.setContentsMargins(3, 2, 3, 2)
    layout.setSpacing(2)
    btn_row = QHBoxLayout()
    btn_row.setSpacing(2)
    for btn in buttons:
        btn_row.addWidget(btn)
    layout.addLayout(btn_row)
    lbl = QLabel(f"{symbol_icon} {tooltip_text}")
    lbl.setToolTip(tooltip_text)
    lbl.setAlignment(Qt.AlignCenter)
    lbl.setStyleSheet("color: #475569; font-size: 9px; font-weight: bold; background: transparent;")
    layout.addWidget(lbl)
    return group


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("SolidMaster CAO/CFAO")
        self.resize(1500, 950)
        self.current_file = None
        self.undo_stack = QUndoStack(self)
        if hasattr(self, 'viewport') and hasattr(self.viewport, 'sync_all_sketches'):
            self.viewport.sync_all_sketches(self.sketches)
        self.active_sketch_plane = None
        self.sketches = []
        self.current_sketch_index = -1
        self._points_de_vue = []
        self._tool_buttons = []
        self._selected_color = "#2563eb"
        self._selected_ref_axis = "Origin"
        self._orbit_last_pos = None
        self._pan_last_pos = None
        self._drag_sketch_last_pos = None
        self._panel_width = 195
        self._panel_side = "left"
        self._float_dock = None
        self._tool_active = False
        self._pinned = {1: False, 2: False}
        self._units = "MMGS"
        self._last_profile_xy = None
        self._offset_reverse = False
        self._pending_feature_name = None
        self._extrude_count = 0
        self._exiting_sketch_intentionally = False
        self._preferred_return_tab = "Features"

        central = QWidget()
        central.setStyleSheet("background: #f1f5f9;")
        outer = QVBoxLayout(central)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # ========== Quick Access Bar ==========
        self.quick_bar = QToolBar("Quick Access")
        self.quick_bar.setMovable(False)
        self.quick_bar.setIconSize(QSize(16, 16))
        self.quick_bar.setStyleSheet(
            "QToolBar { background: #e2e8f0; border-bottom: 1px solid #cbd5e1; padding: 2px; spacing: 3px; }"
            "QToolButton { padding: 3px; border-radius: 3px; }"
            "QToolButton:hover { background: #cbd5e1; }"
        )
        self.addToolBar(Qt.TopToolBarArea, self.quick_bar)
        self._add_quick("New", self.new_file, QKeySequence.New, "fa6s.file")
        self._add_quick("Open", self.open_file, QKeySequence.Open, "fa6s.folder-open")
        self._add_quick("Save", self.save_file, QKeySequence.Save, "fa6s.floppy-disk")
        self.quick_bar.addSeparator()

        act_undo = QAction(qta.icon("fa6s.rotate-left", color="#1e293b"), "", self)
        act_undo.setToolTip("Undo")
        act_undo.setShortcut(QKeySequence.Undo)
        act_undo.triggered.connect(self._perform_undo)
        self.quick_bar.addAction(act_undo)

        self.undo_label = QLabel("0/0")
        self.undo_label.setToolTip("Undo / Redo")
        self.undo_label.setStyleSheet("color:#334155;font-size:10px;padding:0 6px;")
        self.quick_bar.addWidget(self.undo_label)
        self.undo_stack.indexChanged.connect(self._update_undo_label)
        self.undo_stack.cleanChanged.connect(self._update_undo_label)
        self.quick_bar.addSeparator()

        self.grid_btn = QAction(qta.icon("fa6s.border-all", color="#2563eb"), "", self)
        self.grid_btn.setToolTip("Grid")
        self.grid_btn.setCheckable(True)
        self.grid_btn.setChecked(True)
        self.grid_btn.triggered.connect(self._toggle_grid)
        self.quick_bar.addAction(self.grid_btn)

        self.snap_btn = QAction(qta.icon("fa6s.magnet", color="#2563eb"), "", self)
        self.snap_btn.setToolTip("Snap")
        self.snap_btn.setCheckable(True)
        self.snap_btn.setChecked(True)
        self.snap_btn.triggered.connect(self._toggle_snap)
        self.quick_bar.addAction(self.snap_btn)

        self.logic_badge = QLabel("● Ref: Origin")
        self.logic_badge.setToolTip("Active Reference & Sketch Status")
        self.logic_badge.setStyleSheet("color: #16a34a; font-size: 10px; font-weight: bold; padding: 0 6px;")
        self.quick_bar.addWidget(self.logic_badge)

        # ========== Ribbon ==========
        self.ribbon = QTabWidget()
        self.ribbon.setStyleSheet("""
            QTabWidget::pane { border-top: 1px solid #cbd5e1; background: #f8fafc; }
            QTabBar::tab { background: #e2e8f0; border: 1px solid #cbd5e1; border-bottom: none;
                padding: 5px 14px; font-size: 11px; color: #1e293b;
                border-top-left-radius: 4px; border-top-right-radius: 4px; margin-right: 2px; }
            QTabBar::tab:selected { background: #ffffff; font-weight: bold; color: #1d4ed8; border-bottom: 2px solid #2563eb; }
        """)

        self._build_home_tab()
        self._build_sketch_tab()
        self._build_features_tab()

        tab_symbols = [
            ("View", "👁 View"),
            ("Transform", "✥ Transform"),
            ("Machines", "⚙ Machines"),
            ("Probing", "⌖ Probing"),
            ("Macros", "⌘ Macros"),
        ]
        for tab_name, sym_lbl in tab_symbols:
            page = QWidget()
            page.setStyleSheet("background: #f8fafc;")
            l = QHBoxLayout(page)
            l.setContentsMargins(4, 4, 4, 4)
            lbl_p = QLabel(sym_lbl)
            lbl_p.setToolTip(tab_name)
            lbl_p.setStyleSheet("font-size: 11px; color: #475569;")
            l.addWidget(lbl_p)
            l.addStretch()
            idx = self.ribbon.addTab(page, sym_lbl)
            self.ribbon.setTabToolTip(idx, tab_name)

        self.ribbon.currentChanged.connect(self.on_tab_changed)
        outer.addWidget(self.ribbon)

        # ========== Panel & Viewport ==========
        self.main_splitter = QSplitter(Qt.Horizontal)
        self.side_panel = QWidget()
        self.side_panel.setMinimumWidth(120)
        self.side_panel.setStyleSheet("background: #f8fafc;")
        left_layout = QVBoxLayout(self.side_panel)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.setSpacing(0)

        ctrl_bar = QFrame()
        ctrl_bar.setStyleSheet("QFrame { background: #e2e8f0; border-bottom: 1px solid #cbd5e1; }")
        cb_layout = QHBoxLayout(ctrl_bar)
        cb_layout.setContentsMargins(2, 1, 2, 1)
        cb_layout.setSpacing(2)

        def mk_ctrl(sym, tip, slot, w=20):
            b = QPushButton(sym)
            b.setToolTip(tip)
            b.setFixedSize(w, 18)
            b.setStyleSheet("font-size: 10px; font-weight: bold; padding: 0; background: #f8fafc; border: 1px solid #cbd5e1; border-radius: 2px; color: #0f172a;")
            b.clicked.connect(slot)
            return b

        cb_layout.addWidget(mk_ctrl("−", "Narrow Panel", lambda: self.resize_side_panel(-25)))
        cb_layout.addWidget(mk_ctrl("+", "Widen Panel", lambda: self.resize_side_panel(25)))
        cb_layout.addWidget(mk_ctrl("◫", "Min Width", lambda: self.set_side_panel_width(120)))
        cb_layout.addStretch()
        cb_layout.addWidget(mk_ctrl("⇄", "Swap Side", self.swap_panel_side))
        cb_layout.addWidget(mk_ctrl("❐", "Float Panel", self.toggle_float_panel))
        left_layout.addWidget(ctrl_bar)

        self.left_stack = QStackedLayout()

        # Index 0: Feat Tree
        feat_container = QWidget()
        feat_v = QVBoxLayout(feat_container)
        feat_v.setContentsMargins(0, 0, 0, 0)
        feat_v.setSpacing(0)

        lbl_feat = QLabel("🌳 FeatureManager")
        lbl_feat.setToolTip("FeatureManager")
        lbl_feat.setStyleSheet("background:#e2e8f0; color:#0f172a; padding:3px 6px; font-weight:bold; font-size:10px; border-bottom:1px solid #cbd5e1;")
        feat_v.addWidget(lbl_feat)

        self.sketch_prompt = QLabel("⊞ Select Plane")
        self.sketch_prompt.setToolTip("Click a plane in tree or viewport")
        self.sketch_prompt.setAlignment(Qt.AlignCenter)
        self.sketch_prompt.setStyleSheet("""
            background: #fef08a; color: #0f172a; padding: 8px 12px;
            font-size: 13px; font-weight: bold; border-radius: 6px;
            border: 2px solid #0284c7;
        """)
        self.sketch_prompt.setText("Select a Sketch Plane"); self.sketch_prompt.adjustSize(); _h = getattr(self, "viewport", None); _w = _h.width() if _h is not None and _h.width() > 50 else self.width(); self.sketch_prompt.move(max(12, _w - self.sketch_prompt.width() - 14), 12)
        self.sketch_prompt.hide()
        feat_v.addWidget(self.sketch_prompt)

        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setMouseTracking(True)
        self.tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._show_tree_context_menu)
        self.tree.setStyleSheet("QTreeWidget { border: none; background: #f8fafc; color: #1e293b; font-size: 11px; }")
        self.tree.itemClicked.connect(self.on_tree_clicked)
        self.tree.itemDoubleClicked.connect(self.on_tree_double_clicked)
        self.tree.itemEntered.connect(self._on_tree_item_entered)

        self.part = QTreeWidgetItem(self.tree, ["◉ Part1"])
        self.part.setToolTip(0, "Part1")
        self.solid_bodies_node = QTreeWidgetItem(self.part, ["🧊 Solid Bodies(0)"])
        self.solid_bodies_node.setToolTip(0, "Solid Bodies")
        self.fp = QTreeWidgetItem(self.part, ["⬜ Front Plane"])
        self.fp.setToolTip(0, "Front Plane")
        self.tp = QTreeWidgetItem(self.part, ["▭ Top Plane"])
        self.tp.setToolTip(0, "Top Plane")
        self.rp = QTreeWidgetItem(self.part, ["▯ Right Plane"])
        self.rp.setToolTip(0, "Right Plane")
        self.orig_node = QTreeWidgetItem(self.part, ["⌖ Origin"])
        self.orig_node.setToolTip(0, "Origin")
        self.x_axis_node = QTreeWidgetItem(self.orig_node, ["⎯ X Axis"])
        self.x_axis_node.setToolTip(0, "X Axis")
        self.y_axis_node = QTreeWidgetItem(self.orig_node, ["│ Y Axis"])
        self.y_axis_node.setToolTip(0, "Y Axis")
        icon = self.style().standardIcon(QStyle.StandardPixmap.SP_FileIcon)
        self.fp.setIcon(0, icon)
        self.tp.setIcon(0, icon)
        self.rp.setIcon(0, icon)
        self.tree.expandAll()
        feat_v.addWidget(self.tree)

        self.left_stack.addWidget(feat_container)

        # Index 1: Props SK + Dimension Tabs
        self.prop_page = QWidget()
        self.prop_page.setStyleSheet("background: #eff6ff;")
        pp_layout = QVBoxLayout(self.prop_page)
        pp_layout.setContentsMargins(5, 5, 5, 5)
        pp_layout.setSpacing(4)

        hdr_row = QHBoxLayout()
        hdr_row.setSpacing(2)
        self.prop_header = QLabel("⚙ Props SK")
        self.prop_header.setToolTip("Props SK")
        self.prop_header.setStyleSheet("font-size: 10px; font-weight: bold; color: #1e3a8a; background: #dbeafe; padding: 3px 6px; border-radius: 3px;")
        self.btn_pin_props = QPushButton("📌")
        self.btn_pin_props.setToolTip("Pin Props SK")
        self.btn_pin_props.setCheckable(True)
        self.btn_pin_props.setStyleSheet("font-size: 10px; padding: 2px 5px; background: #ffffff; border: 1px solid #93c5fd; border-radius: 3px;")
        self.btn_pin_props.clicked.connect(lambda: self._toggle_pin(1))
        hdr_row.addWidget(self.prop_header, stretch=1)
        hdr_row.addWidget(self.btn_pin_props)
        pp_layout.addLayout(hdr_row)

        self.lbl_def_status = QLabel("● Ref: Origin")
        self.lbl_def_status.setToolTip("Selected Reference Axis / Origin")
        self.lbl_def_status.setStyleSheet("font-size: 9px; font-weight: bold; color: #166534; background: #dcfce7; padding: 2px 5px; border-radius: 2px;")
        pp_layout.addWidget(self.lbl_def_status)

        self.dim_subtabs = QTabWidget()
        self.dim_subtabs.setStyleSheet("QTabBar::tab { font-size: 9px; padding: 2px 6px; }")

        tab_val = QWidget()
        form = QFormLayout(tab_val)
        form.setContentsMargins(2, 4, 2, 2)
        form.setSpacing(3)

        self.combo_ref_axis = QComboBox()
        self.combo_ref_axis.setToolTip("Select Reference Axis for Dimension")
        self.combo_ref_axis.addItems(["Origin", "X Axis", "Y Axis", "Selected Entity"])
        self.combo_ref_axis.setStyleSheet("font-size: 9px; background: #ffffff;")
        self.combo_ref_axis.currentTextChanged.connect(self._on_ref_axis_changed)
        form.addRow("⌖ Ref:", self.combo_ref_axis)

        self.spin_dim_val = QDoubleSpinBox()
        self.spin_dim_val.setToolTip("Dimension Value")
        self.spin_dim_val.setRange(-10000.0, 10000.0)
        self.spin_dim_val.setDecimals(2)
        self.spin_dim_val.setValue(60.0)
        self.spin_dim_val.setStyleSheet("font-size: 10px; font-weight: bold; color: #1d4ed8;")
        self.spin_dim_val.valueChanged.connect(self._on_direct_dim_changed)
        form.addRow("📐 Dim:", self.spin_dim_val)

        self.spin_offset_dist = QDoubleSpinBox()
        self.spin_offset_dist.setToolTip("Offset Distance")
        self.spin_offset_dist.setRange(0.1, 2000.0)
        self.spin_offset_dist.setDecimals(2)
        self.spin_offset_dist.setValue(10.0)
        form.addRow("❐ Offset:", self.spin_offset_dist)

        self.chk_reverse = QCheckBox("⇄ Reverse")
        self.chk_reverse.setToolTip("Reverse")
        self.chk_reverse.setStyleSheet("font-size: 9px;")
        self.chk_reverse.toggled.connect(lambda ch: setattr(self, "_offset_reverse", ch))
        form.addRow("", self.chk_reverse)

        self.btn_color = QPushButton("🎨 Color")
        self.btn_color.setToolTip("Color")
        self.btn_color.setStyleSheet("background: #2563eb; color: #ffffff; padding: 2px 5px; border-radius: 3px; font-size: 9px;")
        self.btn_color.clicked.connect(self._pick_color)
        form.addRow("🎨 Col:", self.btn_color)

        self.spin_width = QDoubleSpinBox()
        self.spin_width.setToolTip("Line Width")
        self.spin_width.setRange(0.5, 25.0)
        self.spin_width.setSingleStep(0.5)
        self.spin_width.setValue(2.0)
        self.spin_width.valueChanged.connect(self._sync_properties)
        form.addRow("⎯ W:", self.spin_width)

        self.combo_style = QComboBox()
        self.combo_style.setToolTip("Line Style")
        self.combo_style.addItems(["Solid", "Dash", "Dot", "DashDot"])
        self.combo_style.currentTextChanged.connect(self._sync_properties)
        form.addRow("┄ Type:", self.combo_style)

        coords_grid = QVBoxLayout()
        coords_grid.setSpacing(2)
        row1 = QHBoxLayout()
        row2 = QHBoxLayout()
        self.spin_x1 = QDoubleSpinBox()
        self.spin_y1 = QDoubleSpinBox()
        self.spin_x2 = QDoubleSpinBox()
        self.spin_y2 = QDoubleSpinBox()
        for sp, tip in ((self.spin_x1, "X1"), (self.spin_y1, "Y1"), (self.spin_x2, "X2"), (self.spin_y2, "Y2")):
            sp.setToolTip(tip)
            sp.setRange(-10000.0, 10000.0)
            sp.setDecimals(1)
            sp.setStyleSheet("font-size: 9px;")
            sp.valueChanged.connect(self._sync_properties)
        row1.addWidget(self.spin_x1)
        row1.addWidget(self.spin_y1)
        row2.addWidget(self.spin_x2)
        row2.addWidget(self.spin_y2)
        coords_grid.addLayout(row1)
        coords_grid.addLayout(row2)
        form.addRow("⌖ XY:", coords_grid)

        tab_leaders = QWidget()
        ll = QVBoxLayout(tab_leaders)
        ll.setSpacing(3)
        c1 = QCheckBox("⤢ Leader Arrows")
        c1.setToolTip("Show Leader Arrows")
        c1.setChecked(True)
        c2 = QCheckBox("◈ Doc Style")
        c2.setToolTip("Document Display")
        b_leader_dim = QPushButton("📐 Ref Dim")
        b_leader_dim.setToolTip("Dimension From Selected Axis")
        b_leader_dim.setStyleSheet("font-size: 9px; padding: 2px 4px; background: #dbeafe; border: 1px solid #93c5fd; border-radius: 2px;")
        b_leader_dim.clicked.connect(self._prompt_direct_dimension)
        b_leader_offset = QPushButton("❐ Offset")
        b_leader_offset.setToolTip("Apply Offset")
        b_leader_offset.setStyleSheet("font-size: 9px; padding: 2px 4px; background: #e0f2fe; border: 1px solid #7dd3fc; border-radius: 2px;")
        b_leader_offset.clicked.connect(lambda: self._apply_offset_value(self.spin_offset_dist.value()))
        ll.addWidget(c1)
        ll.addWidget(c2)
        ll.addWidget(b_leader_dim)
        ll.addWidget(b_leader_offset)
        ll.addStretch()

        tab_other = QWidget()
        ol = QVBoxLayout(tab_other)
        ol.setSpacing(3)
        c3 = QCheckBox("📐 Units")
        c3.setToolTip("Observe Units")
        c3.setChecked(True)
        c4 = QCheckBox("🔒 Lock")
        c4.setToolTip("Read-only")
        b_center0 = QPushButton("◎ Origin (0,0)")
        b_center0.setToolTip("Snap Origin To Center")
        b_center0.setStyleSheet("font-size: 9px; padding: 2px 4px; background: #dcfce7; border: 1px solid #86efac; border-radius: 2px;")
        b_center0.clicked.connect(lambda: self._handle_axes_action("snap_origin", self._selected_ref_axis))
        ol.addWidget(c3)
        ol.addWidget(c4)
        ol.addWidget(b_center0)
        ol.addStretch()

        idx_v = self.dim_subtabs.addTab(tab_val, "📏 Value")
        self.dim_subtabs.setTabToolTip(idx_v, "Value")
        idx_l = self.dim_subtabs.addTab(tab_leaders, "⤢ Leaders")
        self.dim_subtabs.setTabToolTip(idx_l, "Leaders")
        idx_o = self.dim_subtabs.addTab(tab_other, "⋯ Other")
        self.dim_subtabs.setTabToolTip(idx_o, "Other")
        pp_layout.addWidget(self.dim_subtabs)

        btn_bar = QHBoxLayout()
        btn_apply = QPushButton("✓ Apply")
        btn_apply.setToolTip("Apply")
        btn_apply.setStyleSheet("background: #2563eb; color: #ffffff; border: none; border-radius: 3px; padding: 3px 6px; font-size: 9px; font-weight: bold;")
        btn_apply.clicked.connect(self._sync_properties)
        btn_to_feat = QPushButton("🌳 Feat")
        btn_to_feat.setToolTip("FeatureManager")
        btn_to_feat.setStyleSheet("background: #e2e8f0; color: #0f172a; border: 1px solid #cbd5e1; border-radius: 3px; padding: 3px 6px; font-size: 9px;")
        btn_to_feat.clicked.connect(lambda: self._switch_left_tab(0))
        btn_bar.addWidget(btn_apply)
        btn_bar.addWidget(btn_to_feat)
        pp_layout.addLayout(btn_bar)
        pp_layout.addStretch()

        self.left_stack.addWidget(self.prop_page)

        # Index 2: History
        self.history_page = QWidget()
        self.history_page.setStyleSheet("background: #f8fafc;")
        hp_layout = QVBoxLayout(self.history_page)
        hp_layout.setContentsMargins(4, 4, 4, 4)
        hp_layout.setSpacing(3)

        hist_hdr = QHBoxLayout()
        hist_hdr.setSpacing(2)
        lbl_h = QLabel("🕒 History")
        lbl_h.setToolTip("History")
        lbl_h.setStyleSheet("font-size: 10px; font-weight: bold; color: #1e293b;")
        self.btn_pin_hist = QPushButton("📌")
        self.btn_pin_hist.setToolTip("Pin History")
        self.btn_pin_hist.setCheckable(True)
        self.btn_pin_hist.setStyleSheet("font-size: 10px; padding: 2px 5px; background: #ffffff; border: 1px solid #cbd5e1; border-radius: 3px;")
        self.btn_pin_hist.clicked.connect(lambda: self._toggle_pin(2))
        hist_hdr.addWidget(lbl_h, stretch=1)
        hist_hdr.addWidget(self.btn_pin_hist)
        hp_layout.addLayout(hist_hdr)

        self.history_list = QListWidget()
        self.history_list.setToolTip("History")
        self.history_list.setStyleSheet("background: #ffffff; border: 1px solid #cbd5e1; font-size: 10px; color: #0f172a;")
        hp_layout.addWidget(self.history_list)
        self.left_stack.addWidget(self.history_page)

        # Index 3: Boss-Extrude PropertyManager
        self.extrude_page = QWidget()
        self.extrude_page.setStyleSheet("background: #f8fafc;")
        ep_layout = QVBoxLayout(self.extrude_page)
        ep_layout.setContentsMargins(5, 5, 5, 5)
        ep_layout.setSpacing(4)

        ep_hdr = QHBoxLayout()
        lbl_ep = QLabel("🧊 Boss-Extrude")
        lbl_ep.setToolTip("Boss-Extrude")
        lbl_ep.setStyleSheet("font-size: 10px; font-weight: bold; color: #0f172a; background: #e2e8f0; padding: 4px 6px; border-radius: 3px;")
        b_ep_ok = QPushButton("✓")
        b_ep_ok.setToolTip("Confirm Extrude")
        b_ep_ok.setFixedSize(22, 22)
        b_ep_ok.setStyleSheet("background: #dcfce7; color: #166534; font-weight: bold; border: 1px solid #86efac; border-radius: 3px;")
        b_ep_ok.clicked.connect(self._confirm_extrude_panel)
        b_ep_no = QPushButton("✕")
        b_ep_no.setToolTip("Cancel Extrude")
        b_ep_no.setFixedSize(22, 22)
        b_ep_no.setStyleSheet("background: #fee2e2; color: #991b1b; font-weight: bold; border: 1px solid #fca5a5; border-radius: 3px;")
        b_ep_no.clicked.connect(self._cancel_extrude_panel)
        ep_hdr.addWidget(lbl_ep, stretch=1)
        ep_hdr.addWidget(b_ep_ok)
        ep_hdr.addWidget(b_ep_no)
        ep_layout.addLayout(ep_hdr)

        grp_from = QGroupBox("↱ From")
        grp_from.setToolTip("From")
        grp_from.setStyleSheet("QGroupBox { font-size: 9px; font-weight: bold; border: 1px solid #cbd5e1; border-radius: 3px; margin-top: 6px; padding-top: 8px; }")
        fl_from = QVBoxLayout(grp_from)
        fl_from.setContentsMargins(4, 2, 4, 4)
        self.combo_ext_from = QComboBox()
        self.combo_ext_from.setToolTip("From")
        self.combo_ext_from.addItems(["Sketch Plane", "Surface/Face/Plane", "Vertex", "Offset"])
        self.combo_ext_from.setStyleSheet("font-size: 9px; background: #ffffff;")
        fl_from.addWidget(self.combo_ext_from)
        ep_layout.addWidget(grp_from)

        grp_d1 = QGroupBox("⇕ Direction 1")
        grp_d1.setToolTip("Direction 1")
        grp_d1.setStyleSheet("QGroupBox { font-size: 9px; font-weight: bold; border: 1px solid #cbd5e1; border-radius: 3px; margin-top: 6px; padding-top: 8px; }")
        fl_d1 = QVBoxLayout(grp_d1)
        fl_d1.setContentsMargins(4, 2, 4, 4)
        fl_d1.setSpacing(4)

        self.combo_ext_cond = QComboBox()
        self.combo_ext_cond.setToolTip("Direction Condition")
        self.combo_ext_cond.addItems(["Blind", "Through All", "Up to Next", "Up to Vertex", "Up to Surface", "Offset from Surface", "Up to Body", "Mid Plane"])
        self.combo_ext_cond.setStyleSheet("font-size: 9px; background: #ffffff;")
        self.combo_ext_cond.currentTextChanged.connect(lambda _: self._update_extrude_preview())
        fl_d1.addWidget(self.combo_ext_cond)

        d1_row = QHBoxLayout()
        self.btn_ext_rev = QPushButton("⇄")
        self.btn_ext_rev.setToolTip("Reverse Direction")
        self.btn_ext_rev.setFixedSize(24, 24)
        self.btn_ext_rev.clicked.connect(self._reverse_extrude_dir)
        self.spin_ext_depth = QDoubleSpinBox()
        self.spin_ext_depth.setToolTip("Depth")
        self.spin_ext_depth.setRange(0.1, 10000.0)
        self.spin_ext_depth.setDecimals(2)
        self.spin_ext_depth.setValue(40.0)
        self.spin_ext_depth.setStyleSheet("font-size: 10px; font-weight: bold; background: #e0f2fe;")
        self.spin_ext_depth.valueChanged.connect(lambda _: self._update_extrude_preview())
        d1_row.addWidget(self.btn_ext_rev)
        d1_row.addWidget(self.spin_ext_depth)
        fl_d1.addLayout(d1_row)
        ep_layout.addWidget(grp_d1)

        grp_cont = QGroupBox("⬭ Selected Contours")
        grp_cont.setToolTip("Selected Contours")
        grp_cont.setStyleSheet("QGroupBox { font-size: 9px; font-weight: bold; border: 1px solid #cbd5e1; border-radius: 3px; margin-top: 6px; padding-top: 8px; }")
        fl_cont = QVBoxLayout(grp_cont)
        fl_cont.setContentsMargins(4, 2, 4, 4)
        self.list_contours = QListWidget()
        self.list_contours.setToolTip("Selected Contours")
        self.list_contours.setMaximumHeight(54)
        self.list_contours.setStyleSheet("font-size: 9px; background: #ffffff;")
        self.list_contours.addItem("Sketch1-Contour<1>")
        self.list_contours.setCurrentRow(0)
        fl_cont.addWidget(self.list_contours)
        ep_layout.addWidget(grp_cont)

        ep_layout.addStretch()
        self.left_stack.addWidget(self.extrude_page)

        left_layout.addLayout(self.left_stack, stretch=1)

        self.bottom_tabs_bar = QFrame()
        self.bottom_tabs_bar.setStyleSheet("QFrame { background: #e2e8f0; border-top: 1px solid #cbd5e1; }")
        self.bottom_tabs_layout = QHBoxLayout(self.bottom_tabs_bar)
        self.bottom_tabs_layout.setContentsMargins(2, 2, 2, 2)
        self.bottom_tabs_layout.setSpacing(2)

        self.btn_tab_feat = QPushButton("🌳 Feat")
        self.btn_tab_feat.setToolTip("FeatureManager")
        self.btn_tab_feat.setCheckable(True)
        self.btn_tab_feat.setChecked(True)
        self.btn_tab_feat.setStyleSheet("font-size: 9px; padding: 2px 5px; background: #ffffff; border: 1px solid #2563eb; border-radius: 3px; color: #0f172a; font-weight: bold;")
        self.btn_tab_feat.clicked.connect(lambda: self._switch_left_tab(0))

        self.btn_tab_props = QPushButton("⚙ Props SK")
        self.btn_tab_props.setToolTip("Props SK")
        self.btn_tab_props.setCheckable(True)
        self.btn_tab_props.setStyleSheet("font-size: 9px; padding: 2px 5px; background: #f8fafc; border: 1px solid #cbd5e1; border-radius: 3px; color: #1e293b;")
        self.btn_tab_props.clicked.connect(lambda: self._switch_left_tab(1))
        self.btn_tab_props.hide()

        self.btn_tab_hist = QPushButton("🕒 History")
        self.btn_tab_hist.setToolTip("History")
        self.btn_tab_hist.setCheckable(True)
        self.btn_tab_hist.setStyleSheet("font-size: 9px; padding: 2px 5px; background: #f8fafc; border: 1px solid #cbd5e1; border-radius: 3px; color: #1e293b;")
        self.btn_tab_hist.clicked.connect(lambda: self._switch_left_tab(2))
        self.btn_tab_hist.hide()

        self.bottom_tabs_layout.addWidget(self.btn_tab_feat)
        self.bottom_tabs_layout.addWidget(self.btn_tab_props)
        self.bottom_tabs_layout.addWidget(self.btn_tab_hist)
        self.bottom_tabs_layout.addStretch()

        left_layout.addWidget(self.bottom_tabs_bar)

        # ========== Viewport + Overlays ==========
        self.view_container = QWidget()
        self.stack = QStackedLayout(self.view_container)

        # 1) Create Viewport FIRST
        self.viewport = Viewport()

        # 2) Add to stack
        self.stack.addWidget(self.viewport)

        # 3) Plane highlight overlay (uses self.viewport.view - now safe)
        self.plane_highlight = PlaneHighlightOverlay(on_click_plane=self._on_plane_clicked_in_viewport, parent=self.viewport.view)
        self.plane_highlight.hide()

        # 4) Sketch manager + overlay
        from app.core.actions.sketch_actions import SketchManager
        self.sketch_manager = SketchManager()
        # ========== Extrude Controller ==========
        self.extrude_controller = ExtrudeController(self.viewport, self.sketch_manager)
        self.cam_controller = CamController(self.viewport, self.sketch_manager)
        self.sketch_overlay = SketchOverlay()
        self.sketch_overlay.bind_manager(self.sketch_manager)
        self.sketch_overlay.hide()
        self.sketch_overlay.setParent(self.viewport.view)
        self.sketch_overlay.resize(self.viewport.view.size())
        self.sketch_overlay.setAttribute(Qt.WA_TransparentForMouseEvents, True)

        # 5) Events
        self.viewport.view.installEventFilter(self)
        self.viewport.view.setContextMenuPolicy(Qt.CustomContextMenu)
        self.viewport.view.customContextMenuRequested.connect(self._show_viewport_context_menu)

        # 6) Safe binding of planeClicked (may not exist yet)
        try:
            self.viewport.planeClicked.connect(self.start_sketch)
        except AttributeError:
            pass

        self.heads_up_bar = TopHeadsUpToolbar(
            on_view=self._apply_cube_orientation,
            on_style=self.viewport.set_display_style,
            on_zoom_fit=lambda: self._apply_cube_orientation("Isometric"),
            parent=self.viewport.view
        )
        self.extrude_confirm_bar = ExtrudeConfirmBar(
            on_confirm=self._confirm_extrude_panel,
            on_cancel=self._cancel_extrude_panel,
            parent=self.viewport.view
        )
        self.extrude_confirm_bar.hide()

        self.view_cube = IsometricViewCube(self._apply_cube_orientation, self.viewport.view)
        self.axes_triad = AxesTriadOverlay(
            on_select_axis=self._on_ref_axis_changed,
            on_action_request=self._handle_axes_action,
            parent=self.viewport.view
        )
        self.axes_triad.hide()
        self.plane_picker = PlanePickerBar(self.start_sketch, lambda pl: self.plane_highlight.set_plane(None, interactive=False), self.viewport.view)
        self.plane_picker.hide()

        self.modify_popup = ModifyDimPopup(self._on_direct_dim_changed, self.viewport.view)
        self.modify_popup.hide()

        self.quick_popup = SketchQuickPopup(
            on_dim=self._prompt_direct_dimension,
            on_constr=self._toggle_construction_style,
            on_delete=self._delete_selected_items,
            on_props=lambda: self._switch_left_tab(1),
            parent=self.viewport.view
        )
        self.quick_popup.hide()
        self._position_viewport_overlays()

        self.sketch_overlay.toolActivated.connect(self._on_tool_activated)
        self.sketch_overlay.toolDeactivated.connect(self._on_tool_deactivated)
        self.sketch_overlay.entityCreated.connect(self._on_entity_created)
        self.sketch_overlay.historyRecorded.connect(self._on_history_recorded)
        self.sketch_overlay.logicStatusChanged.connect(self._on_logic_status_changed)

        self.main_splitter.addWidget(self.side_panel)
        self.main_splitter.addWidget(self.view_container)
        self.main_splitter.setStretchFactor(0, 0)
        self.main_splitter.setStretchFactor(1, 1)
        self.main_splitter.setSizes([self._panel_width, max(600, self.width() - self._panel_width)])
        outer.addWidget(self.main_splitter, stretch=1)

        # ========== Bottom Bar + MMGS ==========
        bottom_bar = QFrame()
        bottom_bar.setStyleSheet("QFrame { background: #e2e8f0; border-top: 1px solid #cbd5e1; }")
        bb_layout = QHBoxLayout(bottom_bar)
        bb_layout.setContentsMargins(0, 0, 4, 0)
        bb_layout.setSpacing(4)

        self.status = StatusBar()
        bb_layout.addWidget(self.status, stretch=1)

        self.btn_units = QToolButton()
        self.btn_units.setText(f"📐 {self._units}")
        self.btn_units.setToolTip(self._units)
        self.btn_units.setStyleSheet("font-size: 9px; font-weight: bold; padding: 2px 6px; background: #f8fafc; border: 1px solid #94a3b8; border-radius: 3px; color: #0f172a;")
        units_menu = QMenu(self.btn_units)
        for u_name in ("MMGS", "IPS", "MKS"):
            act_u = units_menu.addAction(u_name)
            act_u.triggered.connect(lambda checked=False, u=u_name: self._set_units(u))
        self.btn_units.setMenu(units_menu)
        self.btn_units.setPopupMode(QToolButton.MenuButtonPopup)
        self.btn_units.clicked.connect(lambda: self._set_units("IPS" if self._units == "MMGS" else "MMGS"))
        bb_layout.addWidget(self.btn_units)

        outer.addWidget(bottom_bar)
        self.setCentralWidget(central)

        self.status.zeroRequested.connect(self.viewport.set_reference_zero)
        self.status.axisManuallySet.connect(self.viewport.set_axis_value)
        self.viewport.cameraChanged.connect(self._on_camera_changed)
        self.status.pointDeVueSaved.connect(self._save_current_view)
        self.status.pointDeVueApplied.connect(self._apply_view)
        self.status.pointDeVueRenamed.connect(self._rename_view)
        self.status.pointDeVueDeleted.connect(self._delete_view)
        self.status.refresh_tabs([])

        QShortcut(QKeySequence(Qt.Key_Escape), self, activated=self.cancel_drawing)
        QShortcut(QKeySequence(Qt.Key_Return), self, activated=self.confirm_drawing)

    def _handle_axes_action(self, action_key, axis_name):
        if action_key == "dim_from_axis":
            self._on_ref_axis_changed(axis_name)
            self._prompt_direct_dimension()
        elif action_key == "snap_origin":
            self._on_ref_axis_changed("Origin")
            self.viewport.set_reference_zero()
            self.spin_x1.blockSignals(True)
            self.spin_y1.blockSignals(True)
            self.spin_x1.setValue(0.0)
            self.spin_y1.setValue(0.0)
            self.spin_x1.blockSignals(False)
            self.spin_y1.blockSignals(False)
            self._sync_properties()
            self._refresh_shaded_contours()
        elif action_key == "iso_view":
            self._apply_cube_orientation("Isometric")

    def _on_plane_clicked_in_viewport(self, plane_name):
        if plane_name:
            self.start_sketch(plane_name)

    def _on_ref_axis_changed(self, axis_name):
        self._selected_ref_axis = axis_name
        self.axes_triad.selected_axis = axis_name
        self.axes_triad.update()
        idx = self.combo_ref_axis.findText(axis_name)
        if idx >= 0 and self.combo_ref_axis.currentIndex() != idx:
            self.combo_ref_axis.blockSignals(True)
            self.combo_ref_axis.setCurrentIndex(idx)
            self.combo_ref_axis.blockSignals(False)
        self.lbl_def_status.setText(f"● Ref: {axis_name}")
        self.logic_badge.setText(f"● Ref: {axis_name}")
        self._on_direct_dim_changed(self.spin_dim_val.value())

    def _on_logic_status_changed(self, level: str, message: str):
        self.logic_badge.setToolTip(message)
        self.lbl_def_status.setToolTip(message)
        if level == "ok":
            self.logic_badge.setText(f"● {self._selected_ref_axis}")
            self.logic_badge.setStyleSheet("color: #16a34a; font-size: 10px; font-weight: bold; padding: 0 6px;")
            self.lbl_def_status.setText(f"✓ {self._selected_ref_axis}")
            self.lbl_def_status.setStyleSheet("font-size: 9px; font-weight: bold; color: #166534; background: #dcfce7; padding: 2px 5px; border-radius: 2px;")
        elif level == "warn":
            self.logic_badge.setText("◐ Dim!")
            self.logic_badge.setStyleSheet("color: #d97706; font-size: 10px; font-weight: bold; padding: 0 6px;")
            self.lbl_def_status.setText("📐 Dim!")
            self.lbl_def_status.setStyleSheet("font-size: 9px; font-weight: bold; color: #b45309; background: #fef3c7; padding: 2px 5px; border-radius: 2px;")
        else:
            self.logic_badge.setText("⚠ Err!")
            self.logic_badge.setStyleSheet("color: #dc2626; font-size: 10px; font-weight: bold; padding: 0 6px;")
            self.lbl_def_status.setText("⚠ Err!")
            self.lbl_def_status.setStyleSheet("font-size: 9px; font-weight: bold; color: #991b1b; background: #fee2e2; padding: 2px 5px; border-radius: 2px;")

    def _reverse_extrude_dir(self):
        self.spin_ext_depth.blockSignals(True)
        self.spin_ext_depth.setValue(max(0.1, self.spin_ext_depth.value()))
        self.spin_ext_depth.blockSignals(False)
        self._offset_reverse = not self._offset_reverse
        self._update_extrude_preview()

    def _update_extrude_preview(self):
        depth = float(self.spin_ext_depth.value())
        if self._offset_reverse:
            depth = -depth
        if self.combo_ext_cond.currentText() == "Mid Plane":
            depth = depth * 0.5
        plane = self.sketches[-1].get("plane", "Front Plane") if self.sketches else "Front Plane"
        self.viewport.set_extrusion_preview(depth=depth, plane_name=plane, profile_xy=(self._last_profile_xy or (self._extract_sketch_profile_xy() if hasattr(self, '_extract_sketch_profile_xy') else None)))

    def _open_extrude_panel(self, feat_name="Extrude Boss"):
        if not self.sketch_overlay.validate_sketch_logic():
            self.logic_badge.setToolTip("Blocked: Fix Sketch Logic First")
            return
        self._pending_feature_name = feat_name
        self.list_contours.clear()
        sk_count = max(1, len(self.sketches))
        for i in range(sk_count):
            self.list_contours.addItem(f"Sketch{i + 1}-Contour<1>")
        self.list_contours.setCurrentRow(self.list_contours.count() - 1)
        self.left_stack.setCurrentIndex(3)
        self.extrude_confirm_bar.show()
        self._position_viewport_overlays()
        self._apply_cube_orientation("Isometric")
        self._update_extrude_preview()

    def _confirm_extrude_panel(self):
        if not self.sketch_overlay.validate_sketch_logic():
            return
        feat_name = self._pending_feature_name or "Extrude Boss"
        depth = float(self.spin_ext_depth.value())
        if self._offset_reverse:
            depth = -depth
        is_cut = "Cut" in feat_name
        plane = self.sketches[-1].get("plane", "Front Plane") if self.sketches else "Front Plane"
        self.viewport.add_extrusion_preview(
            depth if not is_cut else -abs(depth),
            plane_name=plane,
            profile_xy=(self._last_profile_xy or (self._extract_sketch_profile_xy() if hasattr(self, '_extract_sketch_profile_xy') else None)),
            is_cut=is_cut,
        )
        self._extrude_count += 1
        self.solid_bodies_node.setText(f"🧊 Solid Bodies({self._extrude_count})")
        ext_node = QTreeWidgetItem(self.part, [f"🧊 Boss-Extrude{self._extrude_count}"])
        ext_node.setToolTip(0, f"Boss-Extrude{self._extrude_count}")
        ext_node.setIcon(0, self.style().standardIcon(QStyle.StandardPixmap.SP_DirIcon))
        self.tree.expandAll()
        self.history_list.addItem(f"{feat_name}{self._extrude_count} ({depth:.1f})")
        self.history_list.scrollToBottom()
        self.undo_stack.push(SimpleUndoCommand(f"{feat_name}{self._extrude_count}"))
        self.extrude_confirm_bar.hide()
        self.left_stack.setCurrentIndex(0)

    def _cancel_extrude_panel(self):
        self.viewport.clear_extrusion_preview()
        self.extrude_confirm_bar.hide()
        self.left_stack.setCurrentIndex(0)

    def _show_tree_context_menu(self, pos: QPoint):
        item = self.tree.itemAt(pos)
        if not item:
            return
        name = item.toolTip(0) or item.text(0)
        menu = QMenu(self.tree)
        if name.startswith("Sketch"):
            idx = self._sketch_index_from_name(name)
            act_edit = menu.addAction("✎ Edit Sketch")
            act_plane = menu.addAction("⊞ Edit Plane")
            act_norm = menu.addAction("⊥ Normal To")
            act_del = menu.addAction("🗑 Delete")
            chosen = menu.exec(self.tree.mapToGlobal(pos))
            if chosen == act_edit and idx >= 0:
                self.edit_sketch(idx)
            elif chosen == act_plane and idx >= 0:
                new_pl, ok = QInputDialog.getItem(self, "Plane", "Plane:", ["Front Plane", "Top Plane", "Right Plane"], 0, False)
                if ok and new_pl:
                    self.sketches[idx]["plane"] = new_pl
                    self.viewport.look_at_plane(new_pl)
            elif chosen == act_norm and idx >= 0:
                self.viewport.look_at_plane(self.sketches[idx].get("plane", "Front Plane"))
            elif chosen == act_del and idx >= 0:
                self.part.removeChild(item)
                self.sketches.pop(idx)
        elif "Axis" in name or name == "Origin":
            act_ref = menu.addAction(f"⌖ Set Ref: {name}")
            act_dim = menu.addAction("📐 Dimension From Ref")
            chosen = menu.exec(self.tree.mapToGlobal(pos))
            if chosen == act_ref:
                self._on_ref_axis_changed(name)
                self._switch_left_tab(1)
            elif chosen == act_dim:
                self._on_ref_axis_changed(name)
                self._prompt_direct_dimension()
        elif "Plane" in name:
            act_norm = menu.addAction("⊥ Normal To")
            act_sk = menu.addAction("✎ Sketch")
            chosen = menu.exec(self.tree.mapToGlobal(pos))
            if chosen == act_norm:
                self.viewport.look_at_plane(name)
            elif chosen == act_sk:
                self.ribbon.setCurrentIndex(1)
                self.start_sketch(name)

    def _prompt_direct_dimension(self):
        if not self.active_sketch_plane and self.ribbon.tabToolTip(self.ribbon.currentIndex()) == "Sketch":
            self.sketch_prompt.show()
            self.plane_picker.hide()
            self._position_viewport_overlays()
            return
        self._tool_active = True
        self._refresh_transient_tabs_visibility()
        self._switch_left_tab(1)
        pos = self.viewport.view.mapFromGlobal(self.cursor().pos())
        self.modify_popup.set_value(self.spin_dim_val.value())
        self.modify_popup.move(
            max(10, min(self.viewport.view.width() - self.modify_popup.width() - 10, pos.x() + 14)),
            max(10, min(self.viewport.view.height() - self.modify_popup.height() - 10, pos.y() - 28))
        )
        self.modify_popup.show()

    def _on_direct_dim_changed(self, new_val: float):
        self.spin_dim_val.blockSignals(True)
        self.spin_dim_val.setValue(float(new_val))
        self.spin_dim_val.blockSignals(False)

        ref = self._selected_ref_axis
        x1, y1 = self.spin_x1.value(), self.spin_y1.value()
        if ref == "Origin":
            x1, y1 = 0.0, 0.0
        elif ref == "X Axis":
            y1 = 0.0
        elif ref == "Y Axis":
            x1 = 0.0

        dx = self.spin_x2.value() - x1
        dy = self.spin_y2.value() - y1
        length = math.hypot(dx, dy)
        if length <= 1e-6:
            ux, uy = (0.0, 1.0) if ref == "X Axis" else (1.0, 0.0)
        else:
            ux, uy = dx / length, dy / length

        nx2 = x1 + ux * float(new_val)
        ny2 = y1 + uy * float(new_val)

        self.spin_x1.blockSignals(True)
        self.spin_y1.blockSignals(True)
        self.spin_x2.blockSignals(True)
        self.spin_y2.blockSignals(True)
        self.spin_x1.setValue(x1)
        self.spin_y1.setValue(y1)
        self.spin_x2.setValue(nx2)
        self.spin_y2.setValue(ny2)
        self.spin_x1.blockSignals(False)
        self.spin_y1.blockSignals(False)
        self.spin_x2.blockSignals(False)
        self.spin_y2.blockSignals(False)
        self._sync_properties()
        self._refresh_shaded_contours()

    def _apply_offset_value(self, offset_val: float):
        sign = -1.0 if self._offset_reverse else 1.0
        val = sign * float(offset_val)
        self.spin_offset_dist.setValue(abs(val))
        if self._last_profile_xy and len(self._last_profile_xy) >= 3:
            pts = self._last_profile_xy
            cx = sum(p[0] for p in pts) / len(pts)
            cy = sum(p[1] for p in pts) / len(pts)
            shifted = []
            for px, py in pts:
                vx, vy = px - cx, py - cy
                d = math.hypot(vx, vy) or 1.0
                shifted.append((px + (vx / d) * val, py + (vy / d) * val))
            self.viewport.update_shaded_contours([pts, shifted], plane_name=self.active_sketch_plane or "Front Plane")
            self.history_list.addItem(f"Offset ({val:+.1f})")
            self.history_list.scrollToBottom()

    def _refresh_shaded_contours(self):
        entities = getattr(self.sketch_manager, "entities", []) if hasattr(self, "sketch_manager") else []
        contours = []
        pts = []
        for ent in entities:
            if ent.get("type") == "line":
                p1, p2 = ent["p1"], ent["p2"]
                pts.append((float(p1.x), float(p1.y)))
                pts.append((float(p2.x), float(p2.y)))
            elif ent.get("type") == "circle":
                c = ent["center"]
                r = float(ent["radius"])
                cx, cy = float(c.x), float(c.y)
                circle_pts = [
                    (cx + r * math.cos(2 * math.pi * k / 28), cy + r * math.sin(2 * math.pi * k / 28))
                    for k in range(28)
                ]
                contours.append(circle_pts)

        if len(pts) >= 4:
            xs = [p[0] for p in pts]
            ys = [p[1] for p in pts]
            contours.append([(min(xs), min(ys)), (max(xs), min(ys)), (max(xs), max(ys)), (min(xs), max(ys))])

        if contours:
            self._last_profile_xy = contours[-1]
        plane = self.active_sketch_plane or "Front Plane"
        self.viewport.update_shaded_contours(contours, plane_name=plane)

    def _on_tree_item_entered(self, item, column):
        name = item.toolTip(0) or item.text(0)
        if self.ribbon.tabToolTip(self.ribbon.currentIndex()) == "Sketch" and not self.active_sketch_plane:
            if "Plane" in name:
                self.plane_highlight.set_plane(None, interactive=False)
                return
        self.plane_highlight.set_plane(None, interactive=False)

    def _toggle_construction_style(self):
        cur = self.combo_style.currentText()
        self.combo_style.setCurrentText("Dash" if cur == "Solid" else "Solid")
        self._sync_properties()

    def _set_units(self, u_name):
        self._units = u_name
        self.btn_units.setText(f"📐 {u_name}")
        self.btn_units.setToolTip(u_name)

    def _position_viewport_overlays(self):
        vw = self.viewport.view.width()
        vh = self.viewport.view.height()
        self.plane_highlight.resize(vw, vh)
        self.heads_up_bar.move(max(12, (vw - self.heads_up_bar.width()) // 2), 6)
        self.extrude_confirm_bar.move(max(12, vw - self.extrude_confirm_bar.width() - 12), 6)
        self.view_cube.move(max(8, vw - self.view_cube.width() - 12), 34)
        self.axes_triad.hide()
        self.plane_picker.move(max(12, (vw - self.plane_picker.width()) // 2), 38)

    def _apply_cube_orientation(self, view_name):
        self.view_cube._active_view = view_name
        self.view_cube.update()
        if view_name in ("Front", "Top", "Right"):
            self.viewport.look_at_plane(view_name)
        elif hasattr(self.viewport.view, "setCameraPosition"):
            presets = {
                "Isometric": (35.264, 45.0),
                "Trimetric": (28.0, 38.0),
                "Dimetric": (20.0, 50.0),
                "Left": (0.0, -90.0),
                "Back": (0.0, 180.0),
                "Bottom": (-90.0, 0.0),
            }
            el, az = presets.get(view_name, (35.264, 45.0))
            self.viewport.view.setCameraPosition(elevation=el, azimuth=az)

    def _show_viewport_context_menu(self, pos: QPoint):
        menu = QMenu(self.viewport.view)
        act_fit = menu.addAction("⤢ Zoom Fit")
        act_iso = menu.addAction("◈ Isometric")
        act_front = menu.addAction("⊥ Front")
        act_top = menu.addAction("▲ Top")
        act_right = menu.addAction("▶ Right")
        chosen = menu.exec(self.viewport.view.mapToGlobal(pos))
        if chosen in (act_fit, act_iso):
            self._apply_cube_orientation("Isometric")
        elif chosen == act_front:
            self._apply_cube_orientation("Front")
        elif chosen == act_top:
            self._apply_cube_orientation("Top")
        elif chosen == act_right:
            self._apply_cube_orientation("Right")

    def _build_features_tab(self):
        feat_page = QWidget()
        feat_page.setStyleSheet("background: #f8fafc;")
        fl = QHBoxLayout(feat_page)
        fl.setContentsMargins(2, 2, 2, 2)
        fl.setSpacing(2)

        fl.addWidget(make_ribbon_group("🧊", "Boss / Base", [
            make_compact_button("Extruded Boss/Base", self._do_extrude, "fa6s.cube", "#2563eb", label_text="Extrude"),
            make_compact_button("Revolved Boss/Base", lambda: self._open_extrude_panel("Revolve Boss"), "fa6s.arrows-rotate", "#2563eb", label_text="Revolve"),
        ]))

        btn_cut = make_compact_dropdown("Extruded Cut", "fa6s.scissors", [
            ("Extruded Cut", lambda: self._open_extrude_panel("Extrude Cut")),
            ("Hole Wizard", lambda: self._open_extrude_panel("Hole Wizard")),
            ("Revolved Cut", lambda: self._open_extrude_panel("Revolve Cut")),
            ("Swept Cut", lambda: self._open_extrude_panel("Sweep Cut")),
            ("Lofted Cut", lambda: self._open_extrude_panel("Loft Cut")),
            ("Boundary Cut", lambda: self._open_extrude_panel("Boundary Cut")),
        ], "#dc2626")

        btn_dress = make_compact_dropdown("Fillet / Chamfer", "fa6s.circle-half-stroke", [
            ("3D Fillet", lambda: self._open_extrude_panel("3D Fillet")),
            ("3D Chamfer", lambda: self._open_extrude_panel("3D Chamfer")),
        ], "#7e22ce")

        btn_pat = make_compact_dropdown("Patterns", "fa6s.table-cells", [
            ("Linear Pattern", lambda: self._open_extrude_panel("Linear Pattern")),
            ("Circular Pattern", lambda: self._open_extrude_panel("Circular Pattern")),
            ("Curve Driven Pattern", lambda: self._open_extrude_panel("Curve Driven Pattern")),
            ("Fill Pattern", lambda: self._open_extrude_panel("Fill Pattern")),
        ], "#15803d")

        btn_ref = make_compact_dropdown("Reference Geometry", "fa6s.compass-drafting", [
            ("Plane", lambda: self._open_extrude_panel("Ref Plane")),
            ("Axis", lambda: self._open_extrude_panel("Ref Axis")),
            ("Coordinate System", lambda: self._open_extrude_panel("Coord System")),
            ("Center of Mass", lambda: self._open_extrude_panel("Center of Mass")),
        ], "#0284c7")

        fl.addWidget(make_ribbon_group("✂", "Cut & Features", [
            btn_cut,
            btn_dress,
            btn_pat,
            make_compact_button("Rib", lambda: self._open_extrude_panel("Rib"), "fa6s.bars-staggered", "#475569"),
            make_compact_button("Draft", lambda: self._open_extrude_panel("Draft"), "fa6s.angles-right", "#475569"),
            make_compact_button("Shell", lambda: self._open_extrude_panel("Shell"), "fa6s.box-open", "#475569"),
            make_compact_button("Mirror", lambda: self._open_extrude_panel("Mirror Feature"), "fa6s.left-right", "#15803d"),
            make_compact_button("Wrap", lambda: self._open_extrude_panel("Wrap"), "fa6s.circle-nodes", "#0284c7"),
            make_compact_button("Intersect", lambda: self._open_extrude_panel("Intersect"), "fa6s.object-group", "#0284c7"),
            btn_ref,
        ]))
        fl.addStretch()
        idx_f = self.ribbon.addTab(feat_page, "🧊 Features")
        self.ribbon.setTabToolTip(idx_f, "Features")

    def _toggle_pin(self, tab_idx):
        self._pinned[tab_idx] = not self._pinned.get(tab_idx, False)
        pin_state = self._pinned[tab_idx]
        if tab_idx == 1:
            self.btn_pin_props.setChecked(pin_state)
        elif tab_idx == 2:
            self.btn_pin_hist.setChecked(pin_state)
        self._refresh_transient_tabs_visibility()

    def _refresh_transient_tabs_visibility(self):
        show_props = self._tool_active or self._pinned.get(1, False)
        show_hist = self._tool_active or self._pinned.get(2, False)

        self.btn_tab_props.setVisible(show_props)
        self.btn_tab_hist.setVisible(show_hist)

        cur_idx = self.left_stack.currentIndex()
        if cur_idx == 1 and not show_props:
            self._switch_left_tab(2 if show_hist else 0)
        elif cur_idx == 2 and not show_hist:
            self._switch_left_tab(1 if show_props else 0)

    def set_side_panel_width(self, width):
        self._panel_width = max(120, min(500, int(width)))
        if self._float_dock is not None:
            self._float_dock.resize(self._panel_width, self._float_dock.height())
            return
        total = max(400, self.main_splitter.width())
        if self._panel_side == "left":
            self.main_splitter.setSizes([self._panel_width, max(250, total - self._panel_width)])
        else:
            self.main_splitter.setSizes([max(250, total - self._panel_width), self._panel_width])

    def resize_side_panel(self, delta):
        cur = self.side_panel.width() if self._float_dock is None else self._float_dock.width()
        self.set_side_panel_width((cur or self._panel_width) + delta)

    def swap_panel_side(self):
        if self._float_dock is not None:
            return
        self._panel_side = "right" if self._panel_side == "left" else "left"
        self.main_splitter.widget(0).setParent(None)
        self.main_splitter.widget(0).setParent(None)
        if self._panel_side == "left":
            self.main_splitter.addWidget(self.side_panel)
            self.main_splitter.addWidget(self.view_container)
        else:
            self.main_splitter.addWidget(self.view_container)
            self.main_splitter.addWidget(self.side_panel)
        self.set_side_panel_width(self._panel_width)

    def toggle_float_panel(self):
        if self._float_dock is None:
            dock = QDockWidget("◫ Panel", self)
            dock.setToolTip("Panel")
            dock.setAllowedAreas(Qt.LeftDockWidgetArea | Qt.RightDockWidgetArea)
            dock.setFeatures(QDockWidget.DockWidgetMovable | QDockWidget.DockWidgetFloatable | QDockWidget.DockWidgetClosable)
            self.side_panel.setParent(dock)
            dock.setWidget(self.side_panel)
            dock.setFloating(True)
            dock.resize(self._panel_width, 520)
            dock.move(self.geometry().x() + 40, self.geometry().y() + 140)
            dock.show()
            dock.visibilityChanged.connect(lambda vis: self._on_dock_visibility(vis))
            self._float_dock = dock
        else:
            dock = self._float_dock
            self._float_dock = None
            dock.setWidget(None)
            dock.close()
            dock.deleteLater()
            self.side_panel.setParent(None)
            if self._panel_side == "left":
                self.main_splitter.insertWidget(0, self.side_panel)
            else:
                self.main_splitter.insertWidget(1, self.side_panel)
            self.side_panel.show()
            self.set_side_panel_width(self._panel_width)

    def _on_dock_visibility(self, visible):
        if not visible and self._float_dock is not None:
            self.toggle_float_panel()

    def _switch_left_tab(self, idx):
        self.left_stack.setCurrentIndex(idx)
        for btn, b_idx in ((self.btn_tab_feat, 0), (self.btn_tab_props, 1), (self.btn_tab_hist, 2)):
            active = (b_idx == idx)
            btn.setChecked(active)
            btn.setStyleSheet(
                "font-size: 9px; padding: 2px 5px; border-radius: 3px; color: #0f172a; " +
                ("background: #ffffff; border: 1px solid #2563eb; font-weight: bold;" if active else "background: #f8fafc; border: 1px solid #cbd5e1;")
            )

    def _on_history_recorded(self, label):
        self.history_list.addItem(label)
        self.history_list.scrollToBottom()
        self.undo_stack.push(SimpleUndoCommand(label, on_undo=self.sketch_overlay.undo_last_snapshot))
        self._refresh_shaded_contours()

    def _perform_undo(self):
        if self.sketch_overlay.undo_last_snapshot():
            if self.undo_stack.canUndo():
                self.undo_stack.undo()
            if self.history_list.count() > 0:
                self.history_list.takeItem(self.history_list.count() - 1)
            self._refresh_shaded_contours()
        elif self.undo_stack.canUndo():
            self.undo_stack.undo()

    def _pick_color(self):
        chosen = QColorDialog.getColor(self._selected_color, self, "Color")
        if chosen.isValid():
            self._selected_color = chosen.name()
            self.btn_color.setStyleSheet(f"background: {self._selected_color}; color: #ffffff; padding: 2px 5px; border-radius: 3px; font-size: 9px;")
            self._sync_properties()

    def _on_entity_created(self, sk):
        entities = getattr(self.sketch_manager, "entities", []) if hasattr(self, "sketch_manager") else []
        last_ent = entities[-1] if entities else None
        if last_ent and last_ent.get("type") == "line":
            p1, p2 = last_ent["p1"], last_ent["p2"]
            dist = math.hypot(p2.x - p1.x, p2.y - p1.y)
            self.spin_dim_val.blockSignals(True)
            self.spin_dim_val.setValue(round(dist, 2))
            self.spin_dim_val.blockSignals(False)
            for sp, val in ((self.spin_x1, p1.x), (self.spin_y1, p1.y), (self.spin_x2, p2.x), (self.spin_y2, p2.y)):
                sp.blockSignals(True)
                sp.setValue(val)
                sp.blockSignals(False)
        elif last_ent and last_ent.get("type") == "circle":
            r = float(last_ent["radius"])
            self.spin_dim_val.blockSignals(True)
            self.spin_dim_val.setValue(round(r * 2.0, 2))
            self.spin_dim_val.blockSignals(False)

        self._refresh_shaded_contours()
        pos = self.viewport.view.mapFromGlobal(self.cursor().pos())
        self.quick_popup.move(
            max(8, min(self.viewport.view.width() - self.quick_popup.width() - 8, pos.x() + 12)),
            max(8, min(self.viewport.view.height() - self.quick_popup.height() - 8, pos.y() - 32))
        )
        self.quick_popup.hide()

    def _sync_properties(self):
        coords = (self.spin_x1.value(), self.spin_y1.value(), self.spin_x2.value(), self.spin_y2.value())
        if hasattr(self.sketch_overlay, "apply_style_properties"):
            self.sketch_overlay.apply_style_properties(
                self._selected_color,
                self.spin_width.value(),
                self.combo_style.currentText(),
                coords=coords
            )

    def _register_tool_btn(self, btn):
        self._tool_buttons.append(btn)
        return btn


    def _activate_tool_widget(self, widget, cb):
        self._active_tool_widget = widget
        for b in getattr(self, "_tool_buttons", []):
            if b is not widget and hasattr(b, "setChecked"):
                b.blockSignals(True)
                b.setChecked(False)
                b.blockSignals(False)
        if hasattr(widget, "setChecked"):
            widget.blockSignals(True)
            widget.setChecked(True)
            widget.blockSignals(False)
        if callable(cb):
            cb()

    def _toggle_or_activate_button(self, widget, cb):
        if getattr(self, "_active_tool_widget", None) is widget and widget.isChecked():
            self._deactivate_all_tool_buttons()
            if hasattr(self, "sketch_overlay"):
                self.sketch_overlay.finish_current_tool()
            return
        self._activate_tool_widget(widget, cb)

    def _deactivate_all_tool_buttons(self):
        self._active_tool_widget = None
        for b in getattr(self, "_tool_buttons", []):
            if hasattr(b, "setChecked"):
                b.blockSignals(True)
                b.setChecked(False)
                b.blockSignals(False)

    def _uncheck_other_tools(self, active_btn=None):
        for b in self._tool_buttons:
            if b is not active_btn and b.isCheckable():
                b.setChecked(False)

    def _build_home_tab(self):
        home_page = QWidget()
        home_page.setStyleSheet("background: #f8fafc;")
        hl = QHBoxLayout(home_page)
        hl.setContentsMargins(2, 2, 2, 2)
        hl.setSpacing(2)
        hl.addWidget(make_ribbon_group("📋", "Clipboard", [
            make_compact_button("Paste", lambda: self.on_action("Paste"), "fa6s.paste", "#2563eb"),
            make_compact_button("Cut", lambda: self.on_action("Cut"), "fa6s.scissors", "#dc2626"),
            make_compact_button("Copy", lambda: self.on_action("Copy"), "fa6s.copy", "#2563eb"),
        ]))
        hl.addWidget(make_ribbon_group("◈", "Attributes", [
            make_compact_button("Layer", lambda: self.on_action("Layer"), "fa6s.layer-group", "#475569"),
            make_compact_button("3D Mode", lambda: self._apply_cube_orientation("Isometric"), "fa6s.cube", "#1e40af"),
        ]))
        hl.addWidget(make_ribbon_group("🗑", "Delete", [
            make_compact_button("Delete Selected", self._delete_selected_items, "fa6s.trash", "#dc2626"),
        ]))
        hl.addStretch()
        idx_h = self.ribbon.addTab(home_page, "🏠 Home")
        self.ribbon.setTabToolTip(idx_h, "Home")

    def _build_sketch_tab(self):
        sketch_page = QWidget()
        sketch_page.setStyleSheet("background: #f8fafc;")
        sl = QHBoxLayout(sketch_page)
        sl.setContentsMargins(2, 2, 2, 2)
        sl.setSpacing(2)

        self.exit_sketch_btn = make_compact_button(
            "Exit Sketch", self.exit_sketch,
            "fa6s.arrow-right-from-bracket", "#dc2626", label_text="Exit Sketch"
        )
        self.exit_sketch_group = make_ribbon_group("⎋", "Exit Sketch", [self.exit_sketch_btn])
        self.exit_sketch_group.setVisible(False)
        sl.addWidget(self.exit_sketch_group)

        btn_dim = self._register_tool_btn(make_compact_dropdown("Smart Dimension", "fa6s.ruler-combined", [
            ("Smart Dimension", self._prompt_direct_dimension),
            ("Horizontal Dimension", lambda: (self._on_ref_axis_changed("Y Axis"), self._prompt_direct_dimension())),
            ("Vertical Dimension", lambda: (self._on_ref_axis_changed("X Axis"), self._prompt_direct_dimension())),
        ], "#1e40af"))
        sl.addWidget(make_ribbon_group("📐", "Dim", [btn_dim]))

        btn_line = self._register_tool_btn(make_compact_dropdown("Line", "fa6s.slash", [
            ("Line", lambda: self.start_drawing("Line")),
            ("Centerline", lambda: self.start_drawing("Centerline")),
            ("Midpoint Line", lambda: self.start_drawing("Midpoint Line")),
            ("Point", lambda: self.start_drawing("Point")),
        ], "#2563eb"))
        sl.addWidget(make_ribbon_group("╱", "Line", [btn_line]))

        btn_circ = self._register_tool_btn(make_compact_dropdown("Circle", "fa6s.circle", [
            ("Circle (Center)", lambda: self.start_drawing("Circle")),
            ("Perimeter Circle (3-Point)", lambda: self.start_drawing("Perimeter Circle")),
            ("Diameter Circle", lambda: self.start_drawing("Diameter Circle")),
        ], "#2563eb"))
        sl.addWidget(make_ribbon_group("○", "Circle", [btn_circ]))

        btn_rect = self._register_tool_btn(make_compact_dropdown("Corner Rectangle", "fa6s.square", [
            ("Corner Rectangle", lambda: self.start_drawing("Rectangle")),
            ("Center Rectangle", lambda: self.start_drawing("Center Rectangle")),
            ("Parallelogram", lambda: self.start_drawing("Parallelogram")),
        ], "#2563eb"))
        sl.addWidget(make_ribbon_group("□", "Rect", [btn_rect]))

        btn_tri = self._register_tool_btn(make_compact_dropdown("3-Point Triangle", "fa6s.play", [
            ("3-Point Triangle", lambda: self.start_drawing("3-Point Triangle")),
            ("Equilateral Triangle", lambda: self.start_drawing("Equilateral")),
            ("Right Triangle", lambda: self.start_drawing("Right Triangle")),
        ], "#2563eb"))
        sl.addWidget(make_ribbon_group("△", "Tri", [btn_tri]))

        btn_poly = self._register_tool_btn(make_compact_dropdown("Polygon", "fa6s.draw-polygon", [
            ("Hexagon (6-Sided)", lambda: self.start_drawing("Polygon")),
            ("Inscribed Polygon", lambda: self.start_drawing("Inscribed Polygon")),
            ("Circumscribed Polygon", lambda: self.start_drawing("Circumscribed Polygon")),
        ], "#2563eb"))
        sl.addWidget(make_ribbon_group("⬡", "Poly", [btn_poly]))

        btn_arc = self._register_tool_btn(make_compact_dropdown("3-Point Arc", "fa6s.circle-notch", [
            ("3-Point Arc", lambda: self.start_drawing("3-Point Arc")),
            ("Centerpoint Arc", lambda: self.start_drawing("Centerpoint Arc")),
            ("Tangent Arc", lambda: self.start_drawing("Tangent Arc")),
        ], "#2563eb"))
        sl.addWidget(make_ribbon_group("⌒", "Arc", [btn_arc]))

        btn_ellipse = self._register_tool_btn(make_compact_dropdown("Ellipse", "fa6s.egg", [
            ("Ellipse", lambda: self.start_drawing("Ellipse")),
            ("Wide Ellipse", lambda: self.start_drawing("Wide Ellipse")),
            ("Tall Ellipse", lambda: self.start_drawing("Tall Ellipse")),
        ], "#2563eb"))

        btn_oblong = self._register_tool_btn(make_compact_dropdown("Oblong / Slot", "fa6s.capsule", [
            ("Straight Slot", lambda: self.start_drawing("Oblong")),
            ("Wide Slot", lambda: self.start_drawing("Wide Slot")),
            ("Compact Slot", lambda: self.start_drawing("Compact Slot")),
        ], "#2563eb"))

        btn_spline = self._register_tool_btn(make_compact_dropdown("Spline", "fa6s.wave-square", [
            ("Control Spline", lambda: self.start_drawing("Spline")),
            ("Smooth Spline", lambda: self.start_drawing("Smooth Spline")),
            ("Closed Spline", lambda: self.start_drawing("Closed Spline")),
        ], "#2563eb"))
        sl.addWidget(make_ribbon_group("〰", "Curves", [btn_ellipse, btn_oblong, btn_spline]))

        btn_trim = self._register_tool_btn(make_compact_dropdown("Trim / Delete", "fa6s.scissors", [
            ("Pass-Over Trim (Hover/Drag)", lambda: self.start_drawing("Trim")),
            ("Extend Entities", lambda: self.start_drawing("Extend")),
            ("Delete Entity (Click)", lambda: self.start_drawing("Delete Entity")),
            ("Delete All", lambda: self.sketch_overlay.clear_all()),
        ], "#7e22ce"))

        btn_fillet = self._register_tool_btn(make_compact_dropdown("Sketch Fillet", "fa6s.circle-half-stroke", [
            ("Fillet (Custom)", lambda: self.start_drawing("Fillet")),
            ("Fillet R10", lambda: self.start_drawing("Fillet R10")),
            ("Fillet R20", lambda: self.start_drawing("Fillet R20")),
        ], "#7e22ce"))

        btn_chamfer = self._register_tool_btn(make_compact_dropdown("Sketch Chamfer", "fa6s.cut", [
            ("Chamfer (Custom)", lambda: self.start_drawing("Chamfer")),
            ("Chamfer D5", lambda: self.start_drawing("Chamfer D5")),
            ("Chamfer D10", lambda: self.start_drawing("Chamfer D10")),
        ], "#7e22ce"))

        btn_offset = self._register_tool_btn(make_compact_dropdown("Offset Entities", "fa6s.copy", [
            ("Offset Entities", lambda: self._apply_offset_value(self.spin_offset_dist.value())),
            ("Offset +10", lambda: self._apply_offset_value(10.0)),
            ("Offset -10", lambda: self._apply_offset_value(-10.0)),
            ("Offset (Sketch Tool)", lambda: self.start_drawing("Offset")),
        ], "#7e22ce"))
        sl.addWidget(make_ribbon_group("✂", "Edit", [btn_trim, btn_fillet, btn_chamfer, btn_offset]))

        btn_mirror = self._register_tool_btn(make_compact_dropdown("Mirror Entities", "fa6s.left-right", [
            ("Mirror Entities", lambda: self.start_drawing("Mirror")),
            ("Mirror Axis X", lambda: self.start_drawing("Mirror X")),
            ("Mirror Axis Y", lambda: self.start_drawing("Mirror Y")),
        ], "#15803d"))

        btn_pattern = self._register_tool_btn(make_compact_dropdown("Pattern", "fa6s.table-cells", [
            ("Linear Pattern", lambda: self.start_drawing("Pattern")),
            ("Circular Pattern", lambda: self.start_drawing("Circular Pattern")),
            ("Grid Pattern", lambda: self.start_drawing("Grid Pattern")),
        ], "#15803d"))

        btn_move = self._register_tool_btn(make_compact_dropdown("Transform", "fa6s.arrows-up-down-left-right", [
            ("Move Entities", lambda: self.start_drawing("Move")),
            ("Copy Entities", lambda: self.start_drawing("Copy Entities")),
            ("Rotate Entities", lambda: self.start_drawing("Rotate Entities")),
            ("Scale Entities", lambda: self.start_drawing("Scale Entities")),
        ], "#15803d"))

        btn_text = self._register_tool_btn(make_compact_button("Text", lambda: self.start_drawing("Text"), "fa6s.font", "#7e22ce", True))
        sl.addWidget(make_ribbon_group("✥", "Xform", [btn_mirror, btn_pattern, btn_move, btn_text]))

        # أدوات إضافية مباشرة (More Tools)
        sl.addWidget(make_ribbon_group("➕", "More", [
            make_compact_button("Point", lambda: self.start_drawing("Point"), "fa6s.location-dot", "#0284c7"),
            make_compact_button("Rotate", lambda: self.start_drawing("Rotate Entities"), "fa6s.rotate", "#15803d"),
            make_compact_button("Scale", lambda: self.start_drawing("Scale Entities"), "fa6s.up-right-and-down-left-from-center", "#15803d"),
        ]))

        sl.addStretch()
        idx_s = self.ribbon.addTab(sketch_page, "✎ Sketch")
        self.ribbon.setTabToolTip(idx_s, "Sketch")

    def _on_tool_activated(self, tool_name):
        if tool_name:
            self._tool_active = True
            self._refresh_transient_tabs_visibility()
            self.prop_header.setText(f"⚙ {tool_name}")
            self.prop_header.setToolTip(f"Props SK - {tool_name}")
            self._switch_left_tab(1)
            self._sync_properties()



    def _extract_sketch_profile_xy(self):
        """Return a clean ordered 2D contour (list of [x, y]) from the active sketch,
        or None if there isn't enough geometry to extrude. The contour is left open;
        the mesh builder closes it by wrapping the last point back to the first."""
        pts = []
        ents = []
        if hasattr(self, "sketch_manager") and getattr(self.sketch_manager, "entities", None):
            ents = list(self.sketch_manager.entities)
        elif hasattr(self, "sketches") and isinstance(self.sketches, list) and self.sketches:
            ents = list(self.sketches[-1].get("items") or [])

        def _emit(pt):
            x, y = float(pt.x), float(pt.y)
            if not pts or abs(pts[-1][0] - x) > 1e-4 or abs(pts[-1][1] - y) > 1e-4:
                pts.append([x, y])

        for ent in ents:
            if ent.get("is_construction"):
                continue
            et = ent.get("type")
            if et == "line":
                p1, p2 = ent["p1"], ent["p2"]
                if not pts:
                    _emit(p1)
                _emit(p2)
            elif et == "circle":
                c = ent["center"]
                r = float(ent.get("radius", 10.0))
                if r > 0.5:
                    circ = []
                    for k in range(48):
                        ang = 2.0 * math.pi * k / 48.0
                        circ.append([float(c.x) + r * math.cos(ang), float(c.y) + r * math.sin(ang)])
                    return circ
            elif et in ("rect", "rectangle"):
                p1, p2 = ent.get("p1"), ent.get("p2")
                if p1 is not None and p2 is not None:
                    return [
                        [float(p1.x), float(p1.y)],
                        [float(p2.x), float(p1.y)],
                        [float(p2.x), float(p2.y)],
                        [float(p1.x), float(p2.y)],
                    ]

        return pts if len(pts) >= 3 else None

    def _on_construction_toggled(self, checked: bool):
        if hasattr(self, "sketch_overlay"):
            self.sketch_overlay.set_for_construction(bool(checked))

    def _on_dim_style_changed(self):
        if not hasattr(self, "sketch_overlay"):
            return
        col = self.cmb_dim_color.currentData() if hasattr(self, "cmb_dim_color") else "#0f172a"
        st = self.cmb_dim_line_style.currentText() if hasattr(self, "cmb_dim_line_style") else "Solid"
        dec = self.spin_dim_decimals.value() if hasattr(self, "spin_dim_decimals") else 2
        self.sketch_overlay.set_dimension_style(color=col, line_style=st, decimals=dec)

    def _on_plane_move_apply(self):
        if not hasattr(self, "viewport"):
            return
        pl = self.current_sketch_plane or "Front Plane"
        dx = self.spin_plane_dx.value() if hasattr(self, "spin_plane_dx") else 0.0
        dy = self.spin_plane_dy.value() if hasattr(self, "spin_plane_dy") else 0.0
        dz = self.spin_plane_dz.value() if hasattr(self, "spin_plane_dz") else 0.0
        self.viewport.move_plane(pl, dx, dy, dz)
        if hasattr(self.viewport, "sync_all_sketches"):
            self.viewport.sync_all_sketches(getattr(self, "sketches", []))
        if hasattr(self, "spin_plane_dx"):
            for sp in (self.spin_plane_dx, self.spin_plane_dy, self.spin_plane_dz):
                sp.blockSignals(True)
                sp.setValue(0.0)
                sp.blockSignals(False)

    def _on_tool_deactivated(self):
        self._deactivate_all_tool_buttons()
        self._tool_active = False
        if hasattr(self, 'dim_panel') and self.dim_panel:
            self.dim_panel.hide()
        if hasattr(self, 'sketch_overlay') and hasattr(self.sketch_overlay, 'line_floating_bar'):
            self.sketch_overlay.line_floating_bar.hide()
        self.quick_popup.hide()
        self.modify_popup.hide()
        self._refresh_transient_tabs_visibility()
        self._uncheck_other_tools(None)

    def _ensure_tool_on_overlay(self, tool_name):
        if not self.active_sketch_plane:
            self.start_sketch("Front Plane")
        self.sketch_overlay.setAttribute(Qt.WA_TransparentForMouseEvents, False)
        self.sketch_overlay.show()
        self.sketch_overlay.raise_()
        self.sketch_overlay.resize(self.viewport.view.size())
        self.sketch_overlay.setFocus()

        self.sketch_overlay.set_tool(tool_name)
        self._on_tool_activated(tool_name)
    def eventFilter(self, obj, event):
        if obj is self.viewport.view:
            if event.type() == 14:
                self.sketch_overlay.resize(self.viewport.view.size())
                self._position_viewport_overlays()
            elif not self.active_sketch_plane:
                if event.type() == 2:
                    if event.modifiers() & Qt.ShiftModifier or event.button() == Qt.RightButton:
                        self._pan_last_pos = event.position().toPoint()
                    else:
                        self._orbit_last_pos = event.position().toPoint()
                elif event.type() == 5:
                    cur = event.position().toPoint()
                    if self._pan_last_pos is not None:
                        dx = cur.x() - self._pan_last_pos.x()
                        dy = cur.y() - self._pan_last_pos.y()
                        self._pan_last_pos = cur
                        if hasattr(self.viewport.view, "pan"):
                            self.viewport.view.pan(-dx * 0.1, dy * 0.1, 0)
                    elif self._orbit_last_pos is not None:
                        dx = cur.x() - self._orbit_last_pos.x()
                        dy = cur.y() - self._orbit_last_pos.y()
                        self._orbit_last_pos = cur
                        if hasattr(self.viewport.view, "orbit"):
                            self.viewport.view.orbit(dx * 0.5, dy * 0.5)
                        elif hasattr(self.viewport.view, "opts"):
                            az = self.viewport.view.opts.get("azimuth", 0) - dx * 0.5
                            el = max(-89.0, min(89.0, self.viewport.view.opts.get("elevation", 20) + dy * 0.5))
                            self.viewport.view.setCameraPosition(azimuth=az, elevation=el)
                elif event.type() == 3:
                    self._orbit_last_pos = None
                    self._pan_last_pos = None
        return super().eventFilter(obj, event)

    def on_tab_changed(self, index):
        tab_name = self.ribbon.tabToolTip(index)
        if self.active_sketch_plane and not self._exiting_sketch_intentionally and tab_name != "Sketch":
            self._preferred_return_tab = tab_name
            self.ribbon.blockSignals(True)
            for i in range(self.ribbon.count()):
                if self.ribbon.tabToolTip(i) == "Sketch":
                    self.ribbon.setCurrentIndex(i)
                    break
            self.ribbon.blockSignals(False)
            self.logic_badge.setToolTip("Use Exit Sketch")
            return

        if tab_name == "Sketch":
            if not self.active_sketch_plane:
                self.sketch_prompt.show()
                self.plane_picker.hide()
                self.plane_highlight.set_plane(None, interactive=False)
                if hasattr(self.viewport, 'set_planes_selection_mode'): self.viewport.set_planes_selection_mode(True)
                self._position_viewport_overlays()
                self.exit_sketch_group.setVisible(False)
                self.sketch_overlay.hide()
                self.sketch_overlay.setAttribute(Qt.WA_TransparentForMouseEvents, True)
            else:
                self.sketch_prompt.hide()
                self.plane_picker.hide()
                self.plane_highlight.set_plane(None, interactive=False)
                self.exit_sketch_group.setVisible(True)
                self.sketch_overlay.show()
                self.sketch_overlay.setAttribute(Qt.WA_TransparentForMouseEvents, False)
        else:
            self.plane_picker.hide()
            self.plane_highlight.set_plane(None, interactive=False)
            self.sketch_prompt.hide()
            if hasattr(self.viewport, 'set_planes_selection_mode'): self.viewport.set_planes_selection_mode(False)
            self.sketch_overlay.setAttribute(Qt.WA_TransparentForMouseEvents, True)
            if self.sketches:
                self.sketch_overlay.show()
            else:
                self.sketch_overlay.hide()

    def on_tree_clicked(self, item, column):
        name = item.toolTip(0) or item.text(0)
        if "Axis" in name or name == "Origin":
            self._on_ref_axis_changed(name)
            return
        if self.ribbon.tabToolTip(self.ribbon.currentIndex()) == "Sketch" and not self.active_sketch_plane:
            if "Plane" in name:
                self.start_sketch(name)

    def on_tree_double_clicked(self, item, column):
        name = item.toolTip(0) or item.text(0)
        if name.startswith("Sketch"):
            idx = self._sketch_index_from_name(name)
            if idx >= 0:
                self.edit_sketch(idx)

    def _sketch_index_from_name(self, name):
        try:
            clean = name.replace("✎", "").replace("Sketch", "").strip()
            return int(clean) - 1
        except Exception:
            return -1

    def start_sketch(self, plane_name):
        self.active_sketch_plane = plane_name
        if hasattr(self, 'viewport') and hasattr(self.viewport, 'set_active_plane'):
            self.viewport.set_active_plane(plane_name)
        self.sketch_prompt.hide()
        self.plane_picker.hide()
        self.plane_highlight.set_plane(None, interactive=False)
        self.tree.setStyleSheet("QTreeWidget { background: #f8fafc; border: 2px solid #16a34a; color: #1e293b; font-size: 11px; }")
        self.exit_sketch_group.setVisible(True)

        if "Front" in plane_name:
            self.viewport.look_at_plane("Front")
        elif "Top" in plane_name:
            self.viewport.look_at_plane("Top")
        elif "Right" in plane_name:
            self.viewport.look_at_plane("Right")

        self.viewport.set_reference_zero()
        self.viewport.lock_camera(True)
        self.sketch_overlay.setAttribute(Qt.WA_TransparentForMouseEvents, False)
        self.sketch_overlay.show()
        self.sketch_overlay.raise_()
        self.sketch_overlay.resize(self.viewport.view.size())
        self.sketch_overlay.resize(self.viewport.view.size())
        self.sketch_overlay.setFocus()

        self.sketches.append({"plane": plane_name, "items": []})
        self.current_sketch_index = len(self.sketches) - 1
        self.sketch_overlay.clear_all()
        self._ensure_tool_on_overlay("Line")

    def exit_sketch(self):
        self.sketch_overlay.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        if not self.active_sketch_plane:
            return
        self._exiting_sketch_intentionally = True
        self.sketch_overlay.finish_current_tool()
        self.sketch_overlay.validate_sketch_logic()
        self._refresh_shaded_contours()
        self.plane_picker.hide()
        self.plane_highlight.set_plane(None, interactive=False)
        self.quick_popup.hide()
        self.modify_popup.hide()

        if self.current_sketch_index >= 0:
            ents = list(getattr(self.sketch_manager, "entities", []))
            self.sketches[self.current_sketch_index]["items"] = ents
            if hasattr(self, "_extract_sketch_profile_xy"):
                prof = self._extract_sketch_profile_xy()
                if prof:
                    self._last_profile_xy = prof
            sketch_name = f"Sketch{len(self.sketches)}"
            existing = [self.part.child(i).toolTip(0) for i in range(self.part.childCount())]
            if sketch_name not in existing:
                sk_item = QTreeWidgetItem(self.part, [f"✎ {sketch_name}"])
                sk_item.setToolTip(0, sketch_name)
                icon = self.style().standardIcon(QStyle.StandardPixmap.SP_FileDialogDetailedView)
                sk_item.setIcon(0, icon)
                self.tree.expandAll()

        self.active_sketch_plane = None
        self._tool_active = False
        self._refresh_transient_tabs_visibility()
        self._switch_left_tab(0)
        self.tree.setStyleSheet("QTreeWidget { border: none; background: #f8fafc; color: #1e293b; font-size: 11px; }")
        self.exit_sketch_group.setVisible(False)
        self.viewport.lock_camera(False)
        self.sketch_overlay.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.sketch_overlay.show()

        target = self._preferred_return_tab if self._preferred_return_tab in ("Features", "Home") else "Features"
        for i in range(self.ribbon.count()):
            if self.ribbon.tabToolTip(i) == target:
                self.ribbon.setCurrentIndex(i)
                break
        self._exiting_sketch_intentionally = False

        if hasattr(self, "axes_triad") and self.axes_triad is not None:
            self.axes_triad.show()
            self.axes_triad.raise_()
        if hasattr(self, "_position_viewport_overlays"):
            self._position_viewport_overlays()

    def edit_sketch(self, idx):
        if idx < 0 or idx >= len(self.sketches):
            return
        sketch = self.sketches[idx]
        self.active_sketch_plane = sketch["plane"]
        self.current_sketch_index = idx
        for i in range(self.ribbon.count()):
            if self.ribbon.tabToolTip(i) == "Sketch":
                self.ribbon.setCurrentIndex(i)
                break
        self.sketch_prompt.hide()
        self.plane_picker.hide()
        self.plane_highlight.set_plane(None, interactive=False)
        self.exit_sketch_group.setVisible(True)
        self.sketch_overlay.clear_all()

        if hasattr(self, "sketch_manager"):
            self.sketch_manager.entities = list(sketch["items"])
            self.sketch_overlay.rebuild_sketch()

        self.sketch_overlay.validate_sketch_logic()
        self.sketch_overlay.setAttribute(Qt.WA_TransparentForMouseEvents, False)
        self.sketch_overlay.show()
        self.sketch_overlay.raise_()
        self.sketch_overlay.resize(self.viewport.view.size())
        self.sketch_overlay.resize(self.viewport.view.size())

        if "Front" in sketch["plane"]:
            self.viewport.look_at_plane("Front")
        elif "Top" in sketch["plane"]:
            self.viewport.look_at_plane("Top")
        elif "Right" in sketch["plane"]:
            self.viewport.look_at_plane("Right")

        self.viewport.lock_camera(True)

    def _toggle_grid(self, checked):
        state = self.sketch_overlay.toggle_grid()
        self.grid_btn.setChecked(state)
        self.grid_btn.setIcon(qta.icon("fa6s.border-all", color="#2563eb" if state else "#475569"))

    def _toggle_snap(self, checked):
        state = self.sketch_overlay.toggle_snap()
        self.snap_btn.setChecked(state)
        self.snap_btn.setIcon(qta.icon("fa6s.magnet", color="#2563eb" if state else "#475569"))

    def start_drawing(self, tool_name):
        self._ensure_tool_on_overlay(tool_name)
    def _delete_selected_items(self):
        if hasattr(self, "sketch_overlay"):
            self.sketch_overlay.delete_selected()
            self._refresh_shaded_contours()

    def cancel_drawing(self):
        self.sketch_overlay.finish_current_tool()

    def confirm_drawing(self):
        self.sketch_overlay.finish_current_tool()

    def _add_quick(self, tooltip, slot, shortcut=None, icon_name=None):
        act = QAction("", self)
        if icon_name:
            try:
                act.setIcon(qta.icon(icon_name, color="#1e293b"))
            except Exception:
                pass
        act.setToolTip(tooltip)
        if shortcut:
            act.setShortcut(shortcut)
        act.triggered.connect(slot)
        self.quick_bar.addAction(act)

    def _update_undo_label(self):
        idx = self.undo_stack.index()
        total = self.undo_stack.count()
        star = "*" if not self.undo_stack.isClean() else ""
        self.undo_label.setText(f"{idx}{star}/{total}")

    def on_action(self, name):
        pass

    def _on_camera_changed(self, x, y, z, a, b, c):
        rx, ry, rz, ra, rb, rc = self.viewport._ref
        self.status.update_axes((x - rx, y - ry, z - rz, a - ra, b - rb, c - rc))

    def new_file(self):
        pass

    def open_file(self):
        pass

    def save_file(self):
        pass

    def _save_current_view(self):
        opts = self.viewport.view.opts
        self._points_de_vue.append({
            "name": f"View-{len(self._points_de_vue) + 1}",
            "state": {
                "distance": opts['distance'],
                "elevation": opts['elevation'],
                "azimuth": opts['azimuth'],
                "center": list(opts['center'])
            }
        })
        self.status.refresh_tabs([p["name"] for p in self._points_de_vue])

    def _apply_view(self, index):
        if 0 <= index < len(self._points_de_vue):
            s = self._points_de_vue[index]["state"]
            self.viewport.view.setCameraPosition(
                distance=s["distance"],
                elevation=s["elevation"],
                azimuth=s["azimuth"],
                pos=s["center"]
            )
            self.viewport.view.update()

    def _rename_view(self, index, new_name):
        if 0 <= index < len(self._points_de_vue):
            self._points_de_vue[index]["name"] = new_name
            self.status.refresh_tabs([p["name"] for p in self._points_de_vue])

    def _delete_view(self, index):
        if 0 <= index < len(self._points_de_vue):
            self._points_de_vue.pop(index)
            self.status.refresh_tabs([p["name"] for p in self._points_de_vue])

    # ============ EXTRUDE ACTION ============
    def _do_extrude(self):
        """يُستدعى من زر Extrude في تبويب Features."""
        if not self.viewport.active_plane:
            self.status.showMessage("⚠️ ابدأ Sketch أولاً وارسم profile مغلق.")
            return
        depth, ok = QInputDialog.getDouble(
            self, "Boss-Extrude", "Depth (mm):", 20.0, 0.1, 5000.0, 2
        )
        if not ok:
            return
        mesh, err = self.extrude_controller.extrude(
            depth=depth, plane_name=self.viewport.active_plane, mid_plane=False
        )
        if err:
            self.status.showMessage(f"❌ Extrude failed: {err}")
            return
        self.viewport.set_extruded_mesh(mesh)
        self.status.showMessage(
            f"✅ Extruded {len(mesh.faces)} faces, depth={depth}mm on {self.viewport.active_plane}"
        )
        # سجل في FeatureManager
        try:
            self.doc.add_feature("Boss-Extrude", f"Extrude{len(self.doc.features)+1}", {"Depth": depth})
        except Exception:
            pass

    # ============ CAM ACTIONS ============
    def _do_contour(self):
        depth, ok = QInputDialog.getDouble(self, "Contour", "Depth (mm):", 5.0, 0.1, 500.0, 2)
        if not ok: return
        op, err = self.cam_controller.contour(depth=depth, side="Outside", climb=True)
        if err:
            self.status.showMessage(f"❌ Contour: {err}")
            return
        self.sketch_overlay.set_toolpath_preview(self.cam_controller.last_toolpath)
        self._show_gcode_dialog()

    def _do_pocket(self):
        depth, ok = QInputDialog.getDouble(self, "Pocket", "Depth (mm):", 5.0, 0.1, 500.0, 2)
        if not ok: return
        op, err = self.cam_controller.pocket(depth=depth, stepover=0.5)
        if err:
            self.status.showMessage(f"❌ Pocket: {err}")
            return
        self.sketch_overlay.set_toolpath_preview(self.cam_controller.last_toolpath)
        self._show_gcode_dialog()

    def _do_drill(self):
        depth, ok = QInputDialog.getDouble(self, "Drill", "Depth (mm):", 10.0, 0.1, 500.0, 2)
        if not ok: return
        op, err = self.cam_controller.drill(depth=depth, peck=0.0)
        if err:
            self.status.showMessage(f"❌ Drill: {err}")
            return
        self.sketch_overlay.set_toolpath_preview(self.cam_controller.last_toolpath)
        self._show_gcode_dialog()

    def _show_gcode_dialog(self):
        gcode = self.cam_controller.last_gcode
        if not gcode:
            self.status.showMessage("No G-Code generated.")
            return
        try:
            from app.ui.gcode_dialog import GCodeDialog
            GCodeDialog(self, gcode, "PART_01.nc").exec()
        except Exception:
            # fallback: معاينة نصية بسيطة
            self.status.showMessage(f"✅ G-Code ready ({len(gcode.splitlines())} lines)")
            print(gcode)

# === SOLIDMASTER_MEASURE_MAINWINDOW_WIRING ===
from typing import Any as _MWAny, Optional as _MWOpt
from PySide6.QtCore import QEvent as _MWQEvent, QObject as _MWQObject, Qt as _MWQt
from PySide6.QtWidgets import QWidget as _MWQWidget

from app.core.sketch.dimension_engine import DimensionEngine, LengthUnit
from app.ui.sketch_overlay import MeasureTabBar, attach_measure_overlay
from app.ui.sketch_tools import MeasureToolController


class _MeasureCanvasEventFilter(_MWQObject):
    def __init__(
        self,
        controller: MeasureToolController,
        target_widget: _MWQWidget,
        redraw_fn,
        parent: _MWOpt[_MWQObject] = None,
    ):
        super().__init__(parent)
        self.controller = controller
        self.target_widget = target_widget
        self.redraw_fn = redraw_fn

    def _to_scene_xy(self, event: _MWAny) -> tuple[float, float]:
        try:
            pos = event.position()
            x, y = float(pos.x()), float(pos.y())
        except Exception:
            x, y = float(event.x()), float(event.y())

        if hasattr(self.target_widget, "mapToScene"):
            try:
                sp = self.target_widget.mapToScene(int(x), int(y))
                return float(sp.x()), float(sp.y())
            except Exception:
                pass
        return x, y

    def _nearest_dimension_id(self, pt: tuple[float, float], tol: float = 12.0) -> _MWOpt[str]:
        best_id: _MWOpt[str] = None
        best_dist = tol
        for rec in self.controller.engine.dimensions:
            pos = rec.label_pos or rec.ref_point or rec.anchor_point
            if pos is None:
                continue
            d = ((pos[0] - pt[0]) ** 2 + (pos[1] - pt[1]) ** 2) ** 0.5
            if d <= best_dist:
                best_dist = d
                best_id = rec.dim_id
        return best_id

    def eventFilter(self, watched: _MWQObject, event: _MWQEvent) -> bool:
        etype = event.type()
        if etype == _MWQEvent.Type.MouseButtonPress and event.button() == _MWQt.MouseButton.LeftButton:
            pt = self._to_scene_xy(event)
            hit_dim = self._nearest_dimension_id(pt)
            if hit_dim is not None:
                updated = self.controller.edit_dimension(hit_dim, parent_widget=self.target_widget)
                if updated is not None:
                    self.redraw_fn()
                return True

            created = self.controller.on_canvas_click(
                pt=pt,
                entity_id=None,
                parent_widget=self.target_widget,
                prompt_dialog=True,
            )
            if created is not None:
                self.redraw_fn()
            return False

        if etype == _MWQEvent.Type.MouseButtonDblClick and event.button() == _MWQt.MouseButton.LeftButton:
            pt = self._to_scene_xy(event)
            hit_dim = self._nearest_dimension_id(pt, tol=18.0)
            if hit_dim is not None:
                updated = self.controller.edit_dimension(hit_dim, parent_widget=self.target_widget)
                if updated is not None:
                    self.redraw_fn()
                return True

        return super().eventFilter(watched, event)


def _find_sketch_target_widget(main_win: _MWAny) -> _MWOpt[_MWQWidget]:
    for attr in (
        "sketch_overlay",
        "overlay",
        "sketch_view",
        "graphics_view",
        "canvas",
        "viewport_3d",
        "view_3d",
    ):
        cand = getattr(main_win, attr, None)
        if isinstance(cand, _MWQWidget):
            return cand
    return main_win if isinstance(main_win, _MWQWidget) else None


def _find_sketch_manager(main_win: _MWAny) -> _MWAny:
    for attr in ("sketch_manager", "sketch", "active_sketch", "sketch_actions"):
        cand = getattr(main_win, attr, None)
        if cand is not None:
            return cand
    return None


def _trigger_redraw(main_win: _MWAny) -> None:
    for fn_name in (
        "redraw_sketch",
        "refresh_sketch",
        "update_sketch_view",
        "refresh_scene",
        "redraw",
        "update",
    ):
        fn = getattr(main_win, fn_name, None)
        if callable(fn):
            try:
                fn()
            except Exception:
                pass
    target = _find_sketch_target_widget(main_win)
    if target is not None and hasattr(target, "viewport") and callable(target.viewport):
        try:
            target.viewport().update()
        except Exception:
            pass
    if target is not None:
        try:
            target.update()
        except Exception:
            pass


def attach_measure_system_to_main_window(main_win: _MWAny) -> _MWOpt[MeasureTabBar]:
    if getattr(main_win, "_measure_system_attached", False):
        return getattr(main_win, "_measure_tab_bar", None)

    target_widget = _find_sketch_target_widget(main_win)
    if target_widget is None:
        return None

    sketch_mgr = _find_sketch_manager(main_win)
    engine = DimensionEngine(sketch_manager=sketch_mgr, base_unit=LengthUnit.MM)
    controller = MeasureToolController(engine=engine, parent=main_win)

    def _on_redraw() -> None:
        _trigger_redraw(main_win)

    bar = attach_measure_overlay(
        overlay_widget=target_widget,
        controller=controller,
        redraw_callback=_on_redraw,
    )

    event_filter = _MeasureCanvasEventFilter(
        controller=controller,
        target_widget=target_widget,
        redraw_fn=_on_redraw,
        parent=main_win,
    )
    target_widget.installEventFilter(event_filter)
    if hasattr(target_widget, "viewport") and callable(target_widget.viewport):
        try:
            target_widget.viewport().installEventFilter(event_filter)
        except Exception:
            pass

    main_win._dimension_engine = engine
    main_win._measure_controller = controller
    main_win._measure_tab_bar = bar
    main_win._measure_event_filter = event_filter
    main_win._measure_system_attached = True
    return bar

# === SOLIDMASTER_KEEP_ONLY_SKETCH_PATCH ===
from typing import Any as _SKAny
from PySide6.QtWidgets import QAbstractButton as _SKQAbstractButton, QTabBar as _SKQTabBar, QToolBar as _SKQToolBar, QWidget as _SKQWidget


def _is_sketch_related(widget: _SKAny) -> bool:
    tokens = ("sketch", "esquisse", "اسكتش", "رسم")
    parts: list[str] = []
    for attr in ("objectName", "text", "toolTip", "accessibleName", "windowTitle"):
        fn = getattr(widget, attr, None)
        if callable(fn):
            try:
                val = fn()
                if val:
                    parts.append(str(val))
            except Exception:
                pass
    hay = " ".join(parts).lower()
    return any(tok in hay for tok in tokens)


def keep_only_sketch_ui(root_widget: _SKQWidget) -> None:
    """
    يخفي/يزيل جميع الأزرار والأيقونات والتبويبات غير المرتبطة بـ Sketch
    مع الإبقاء على عناصر Sketch ظاهرة وفعّالة.
    """
    if root_widget is None:
        return

    # 1) تصفية أشرطة الأدوات (QToolBar)
    for tb in root_widget.findChildren(_SKQToolBar):
        for act in tb.actions():
            text = (act.text() or "").lower()
            tip = (act.toolTip() or "").lower()
            if act.isSeparator():
                act.setVisible(False)
                continue
            is_sk = ("sketch" in text) or ("sketch" in tip) or ("esquisse" in text) or ("اسكتش" in text)
            act.setVisible(is_sk)
            btn = tb.widgetForAction(act)
            if isinstance(btn, _SKQWidget):
                btn.setVisible(is_sk)

    # 2) تصفية أشرطة التبويبات (QTabBar)
    for tab_bar in root_widget.findChildren(_SKQTabBar):
        for idx in range(tab_bar.count()):
            t = (tab_bar.tabText(idx) or "").lower()
            tip = (tab_bar.tabToolTip(idx) or "").lower()
            is_sk = ("sketch" in t) or ("sketch" in tip) or ("esquisse" in t) or ("اسكتش" in t)
            if not is_sk:
                tab_bar.setTabVisible(idx, False)
            else:
                tab_bar.setTabVisible(idx, True)
                tab_bar.setCurrentIndex(idx)

    # 3) تصفية الأزرار والأيقونات الفرعية خارج حاويات Sketch
    for btn in root_widget.findChildren(_SKQAbstractButton):
        parent = btn.parentWidget()
        if isinstance(parent, _SKQToolBar):
            continue
        if _is_sketch_related(btn):
            btn.setVisible(True)
        else:
            # إخفاء الأيقونات والأزرار الأخرى فقط إذا لم تكن داخل عنصر يحمل اسم Sketch صريح
            anc = parent
            inside_sketch = False
            while anc is not None and anc is not root_widget:
                if _is_sketch_related(anc):
                    inside_sketch = True
                    break
                anc = anc.parentWidget()
            if not inside_sketch:
                btn.setVisible(False)