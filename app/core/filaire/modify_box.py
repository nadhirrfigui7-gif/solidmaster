from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLineEdit,
    QPushButton, QLabel, QCheckBox
)
from PySide6.QtCore import Qt, Signal, QPoint


class ModifyBox(QWidget):
    valueChanged = Signal(float)
    rebuildRequested = Signal(float)
    propertyChanged = Signal(str, bool)
    confirmed = Signal()
    cancelled = Signal()

    def __init__(self, label, initial_value, parent=None, props=None):
        super().__init__(parent)
        self.setWindowFlags(Qt.Tool | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_Hover, True)
        self._drag_offset = None
        self._idle_opacity = 0.35

        self.setStyleSheet("""
            QWidget { background: #f8fafc; border: 1px solid #2563eb; border-radius: 6px; }
            QLineEdit { background: #ffffff; border: 1px solid #cbd5e1; padding: 2px 5px; min-width: 70px; font-family: Consolas; font-size: 11px; color: #0f172a; }
            QPushButton { border: 1px solid #cbd5e1; padding: 2px 7px; border-radius: 4px; font-size: 11px; background: #e2e8f0; color: #0f172a; }
            QPushButton:hover { background: #cbd5e1; }
            QCheckBox { background: transparent; border: none; font-size: 10px; color: #1e293b; spacing: 3px; }
        """)

        root = QVBoxLayout(self)
        root.setContentsMargins(7, 5, 7, 5)
        root.setSpacing(4)

        top_row = QHBoxLayout()
        top_row.setSpacing(4)

        self.drag_handle = QLabel("⋮⋮")
        self.drag_handle.setToolTip("Drag to move box")
        self.drag_handle.setStyleSheet("background: transparent; border: none; color: #64748b; font-weight: bold; padding: 0 2px;")
        top_row.addWidget(self.drag_handle)

        lbl = QLabel(label)
        lbl.setStyleSheet("background: transparent; border: none; font-weight: bold; color: #0f172a; font-size: 11px;")
        top_row.addWidget(lbl)

        self.edit = QLineEdit(str(round(float(initial_value), 3)))
        self.edit.setFixedWidth(78)
        top_row.addWidget(self.edit)

        self.btn_ok = QPushButton("✓")
        self.btn_ok.setToolTip("Confirm")
        self.btn_ok.setStyleSheet("background: #16a34a; color: #ffffff; border: none; font-weight: bold;")
        self.btn_ok.clicked.connect(self._on_ok)
        top_row.addWidget(self.btn_ok)

        self.btn_rebuild = QPushButton("↻")
        self.btn_rebuild.setToolTip("Rebuild")
        self.btn_rebuild.setStyleSheet("background: #2563eb; color: #ffffff; border: none; font-weight: bold;")
        self.btn_rebuild.clicked.connect(self._on_rebuild)
        top_row.addWidget(self.btn_rebuild)

        self.btn_cancel = QPushButton("✗")
        self.btn_cancel.setToolTip("Cancel")
        self.btn_cancel.setStyleSheet("background: #dc2626; color: #ffffff; border: none; font-weight: bold;")
        self.btn_cancel.clicked.connect(self._on_cancel)
        top_row.addWidget(self.btn_cancel)

        root.addLayout(top_row)

        prop_row = QHBoxLayout()
        prop_row.setSpacing(6)
        active_props = props or ["Horizontal", "Vertical", "Tangent", "Construction"]
        for p_name in active_props:
            chk = QCheckBox(p_name)
            chk.toggled.connect(lambda checked, name=p_name: self.propertyChanged.emit(name, checked))
            prop_row.addWidget(chk)
        root.addLayout(prop_row)

        self.edit.returnPressed.connect(self._on_ok)
        self.edit.textChanged.connect(self._on_text_changed)
        self.setWindowOpacity(self._idle_opacity)

    def enterEvent(self, event):
        self.setWindowOpacity(1.0)
        super().enterEvent(event)

    def leaveEvent(self, event):
        if not self.edit.hasFocus():
            self.setWindowOpacity(self._idle_opacity)
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.setWindowOpacity(1.0)
            self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._drag_offset is not None and (event.buttons() & Qt.LeftButton):
            target_pos = event.globalPosition().toPoint() - self._drag_offset
            self.move(target_pos)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._drag_offset = None
        super().mouseReleaseEvent(event)

    def _parse_val(self):
        return float(self.edit.text().replace(",", "."))

    def _on_text_changed(self, text):
        try:
            self.valueChanged.emit(self._parse_val())
        except ValueError:
            pass

    def _on_rebuild(self):
        try:
            val = self._parse_val()
            self.valueChanged.emit(val)
            self.rebuildRequested.emit(val)
        except ValueError:
            pass

    def _on_ok(self):
        try:
            self.valueChanged.emit(self._parse_val())
        except ValueError:
            pass
        self.confirmed.emit()
        self.close()

    def _on_cancel(self):
        self.cancelled.emit()
        self.close()
