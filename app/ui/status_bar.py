from PySide6.QtWidgets import (
    QWidget, QHBoxLayout, QVBoxLayout, QLabel, QPushButton,
    QLineEdit, QTabBar, QInputDialog, QMenu, QMessageBox
)
from PySide6.QtCore import Qt, Signal

AXES = ("X", "Y", "Z", "A", "B", "C")

class AxisValueEdit(QLineEdit):
    valueCommitted = Signal(str, float)
    def __init__(self, axis):
        super().__init__()
        self.axis = axis
        self.setReadOnly(True)
        self.setAlignment(Qt.AlignCenter)
        self.setFixedWidth(65)
        self.setStyleSheet(
            "QLineEdit { background:#ffffff; border:1px solid #bbb;"
            " color:#222; border-radius:3px; padding:2px;"
            " font-family:Consolas; font-size:11px; }"
            "QLineEdit[editable='true'] { border-color:#1976d2; background:#fff; }"
        )
        self._raw_value = 0.0
        self.setText("+0.000")

    def update_display(self, value):
        self._raw_value = value
        sign = "+" if value >= 0 else "-"
        self.setText(f"{sign}{abs(value):.3f}")

    def mouseDoubleClickEvent(self, ev):
        self.setReadOnly(False)
        self.setProperty("editable", "true")
        self.style().unpolish(self); self.style().polish(self)
        self.selectAll(); self.setFocus()

    def keyPressEvent(self, ev):
        if ev.key() in (Qt.Key_Return, Qt.Key_Enter):
            try:
                self.valueCommitted.emit(self.axis, float(self.text().replace(",", ".")))
            except ValueError:
                pass
            self._finish_edit()
        elif ev.key() == Qt.Key_Escape:
            self._finish_edit()
        else:
            super().keyPressEvent(ev)

    def focusOutEvent(self, ev):
        self._finish_edit(); super().focusOutEvent(ev)

    def _finish_edit(self):
        self.setReadOnly(True)
        self.setProperty("editable", "false")
        self.style().unpolish(self); self.style().polish(self)
        self.update_display(self._raw_value)

class StatusBar(QWidget):
    zeroRequested     = Signal()
    axisManuallySet   = Signal(str, float)
    pointDeVueApplied = Signal(int)
    pointDeVueSaved   = Signal()
    pointDeVueRenamed = Signal(int, str)
    pointDeVueDeleted = Signal(int)

    def __init__(self):
        super().__init__()
        self.setFixedHeight(60)
        self.setStyleSheet("background:#f5f5f5; border-top:1px solid #ccc;")
        self._edits = {}
        root = QVBoxLayout(self)
        root.setContentsMargins(8, 4, 8, 4); root.setSpacing(2)

        row1 = QHBoxLayout(); row1.setSpacing(4)
        row1.addWidget(self._section_label("POS"))
        for ax in AXES:
            lbl = QLabel(f"{ax}:")
            lbl.setStyleSheet("color:#555; font-size:11px;")
            edit = AxisValueEdit(ax)
            edit.valueCommitted.connect(self.axisManuallySet.emit)
            self._edits[ax] = edit
            row1.addWidget(lbl); row1.addWidget(edit)
        row1.addSpacing(8)
        zero_btn = QPushButton("Zero Ref")
        zero_btn.setStyleSheet(
            "QPushButton{background:#f5f5f5;border:1px solid #bbb;"
            "border-radius:3px;padding:4px 8px;color:#333;font-size:11px;}"
            "QPushButton:hover{background:#e0e0e0;}"
        )
        zero_btn.clicked.connect(self.zeroRequested.emit)
        row1.addWidget(zero_btn); row1.addStretch()
        root.addLayout(row1)

        row2 = QHBoxLayout(); row2.setSpacing(4)
        row2.addWidget(self._section_label("VIEW"))
        self.tabs = QTabBar()
        self.tabs.setExpanding(False)
        self.tabs.setStyleSheet(
            "QTabBar::tab{background:#f5f5f5;border:1px solid #ccc;"
            "border-bottom:none;padding:3px 10px;color:#333;font-size:11px;}"
            "QTabBar::tab:selected{background:#ffffff;color:#000;font-weight:bold;}"
        )
        self.tabs.currentChanged.connect(self._on_tab_clicked)
        self.tabs.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tabs.customContextMenuRequested.connect(self._on_tab_context)
        row2.addWidget(self.tabs, stretch=1)
        add_btn = QPushButton("+")
        add_btn.setFixedWidth(25)
        add_btn.setStyleSheet(
            "QPushButton{background:#f5f5f5;border:1px solid #bbb;"
            "border-radius:3px;color:#333;font-weight:bold;}"
            "QPushButton:hover{background:#1976d2;color:white;}"
        )
        add_btn.clicked.connect(self.pointDeVueSaved.emit)
        row2.addWidget(add_btn)
        root.addLayout(row2)

    def _section_label(self, text):
        lbl = QLabel(text)
        lbl.setStyleSheet("color:#1976d2;font-weight:600;font-size:10px;")
        lbl.setFixedWidth(38)
        return lbl

    def update_axes(self, values):
        for ax, v in zip(AXES, values):
            self._edits[ax].update_display(v)

    def refresh_tabs(self, names):
        self.tabs.blockSignals(True)
        while self.tabs.count(): self.tabs.removeTab(0)
        for n in names: self.tabs.addTab(n)
        self.tabs.blockSignals(False)

    def _on_tab_clicked(self, index):
        if index >= 0: self.pointDeVueApplied.emit(index)

    def _on_tab_context(self, pos):
        index = self.tabs.tabAt(pos)
        if index < 0: return
        menu = QMenu(self)
        rename = menu.addAction("Rename...")
        delete = menu.addAction("Delete")
        chosen = menu.exec(self.tabs.mapToGlobal(pos))
        if chosen == rename:
            text, ok = QInputDialog.getText(self, "Rename", "New name:",
                                            text=self.tabs.tabText(index))
            if ok and text.strip():
                self.pointDeVueRenamed.emit(index, text.strip())
        elif chosen == delete:
            if QMessageBox.question(self, "Delete", "Delete this view?") == QMessageBox.Yes:
                self.pointDeVueDeleted.emit(index)
