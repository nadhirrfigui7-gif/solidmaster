"""Reusable schema-driven dialogs: PropertyDialog (form from a field schema) and CrudDialog (Add/Edit/Duplicate/Delete lists)."""
from PySide6.QtWidgets import (QDialog, QFormLayout, QLineEdit, QPlainTextEdit, QSpinBox, QDoubleSpinBox, QCheckBox, QComboBox,
                               QDialogButtonBox, QVBoxLayout, QHBoxLayout, QListWidget, QPushButton, QLabel, QFileDialog,
                               QMessageBox, QListWidgetItem)
from PySide6.QtCore import Qt, Signal
from app.core.cam.models import SCHEMAS, TITLES, defaults

DIALOG_QSS = """
QDialog { background: #f8fafc; color: #0f172a; }
QLabel, QCheckBox { color: #0f172a; font-size: 11px; }
QLineEdit, QPlainTextEdit, QSpinBox, QDoubleSpinBox, QComboBox, QListWidget { background: #ffffff; color: #0f172a; border: 1px solid #cbd5e1; font-size: 11px; }
QPushButton { background: #e2e8f0; color: #0f172a; border: 1px solid #94a3b8; border-radius: 3px; padding: 4px 10px; font-size: 11px; }
QPushButton:hover { background: #dbeafe; border-color: #2563eb; }
"""


def F(key, label, typ="str", default="", extra=None):
    return dict(key=key, label=label, type=typ, default=default, extra=extra)


class PropertyDialog(QDialog):
    def __init__(self, title, schema, values=None, parent=None, hint=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setStyleSheet(DIALOG_QSS)
        self.setMinimumWidth(380)
        self.schema, self.widgets = schema, {}
        root = QVBoxLayout(self)
        if hint:
            lab = QLabel(hint)
            lab.setWordWrap(True)
            root.addWidget(lab)
        form = QFormLayout()
        vals = dict(values or {})
        for f in schema:
            v = vals.get(f["key"], f["default"])
            t, ex = f["type"], f.get("extra")
            if t == "bool":
                w = QCheckBox()
                w.setChecked(bool(v))
            elif t == "int":
                w = QSpinBox()
                w.setRange(int(ex[0]) if ex else -10**9, int(ex[1]) if ex else 10**9)
                w.setValue(int(v))
            elif t == "float":
                w = QDoubleSpinBox()
                w.setDecimals(3)
                w.setRange(float(ex[0]) if ex else -1e9, float(ex[1]) if ex else 1e9)
                w.setValue(float(v))
            elif t == "choice":
                w = QComboBox()
                w.addItems([str(o) for o in (ex or [])])
                i = w.findText(str(v))
                w.setCurrentIndex(max(0, i))
            elif t == "text":
                w = QPlainTextEdit(str(v))
                w.setMinimumHeight(70)
            else:
                w = QLineEdit(str(v))
            self.widgets[f["key"]] = w
            form.addRow(f["label"] + ":", w)
        root.addLayout(form)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        root.addWidget(bb)

    def values(self):
        out = {}
        for f in self.schema:
            w, t = self.widgets[f["key"]], f["type"]
            out[f["key"]] = (w.isChecked() if t == "bool" else w.value() if t in ("int", "float") else
                             w.currentText() if t == "choice" else w.toPlainText() if t == "text" else w.text())
        return out

    @staticmethod
    def ask(title, schema, values=None, parent=None, hint=None):
        d = PropertyDialog(title, schema, values, parent, hint)
        return d.values() if d.exec() == QDialog.Accepted else None


def record_label(coll, r):
    if coll == "tools":
        return f"T{r['number']:<3} {r['name']}   (D{r['diameter']:g}, {r['type']})"
    if coll == "machines":
        return f"{r['name']}   [{r['kind']}]"
    if coll == "offsets":
        return f"{r['code']}   X{r['x']:g} Y{r['y']:g} Z{r['z']:g}"
    if coll == "stocks":
        return f"{r['name']}   ({r['shape']} {r['dx']:g}x{r['dy']:g}x{r['dz']:g})"
    if coll == "posts":
        return f"{r['name']}   [{r['controller']}]"
    return r["name"]


class CrudDialog(QDialog):
    changed = Signal()

    def __init__(self, lib, coll, parent=None):
        super().__init__(parent)
        self.lib, self.coll = lib, coll
        self.setWindowTitle(TITLES[coll])
        self.setStyleSheet(DIALOG_QSS)
        self.resize(640, 420)
        row = QHBoxLayout(self)
        self.listw = QListWidget()
        self.listw.itemDoubleClicked.connect(lambda _: self.edit())
        row.addWidget(self.listw, 1)
        col = QVBoxLayout()
        for text, slot in (("Add", self.add), ("Edit", self.edit), ("Duplicate", self.duplicate), ("Delete", self.delete),
                           ("Set Active", self.set_active), ("Import...", self.import_), ("Export...", self.export), ("Close", self.accept)):
            b = QPushButton(text)
            b.clicked.connect(slot)
            col.addWidget(b)
        col.addStretch()
        row.addLayout(col)
        self.refresh()

    def refresh(self):
        self.listw.clear()
        act = self.lib.active.get(self.coll)
        for r in self.lib.list(self.coll):
            it = QListWidgetItem(("★ " if r["id"] == act else "   ") + record_label(self.coll, r))
            it.setData(Qt.UserRole, r["id"])
            self.listw.addItem(it)

    def _sel(self):
        it = self.listw.currentItem()
        return it.data(Qt.UserRole) if it else None

    def add(self):
        vals = PropertyDialog.ask("Add " + TITLES[self.coll], SCHEMAS[self.coll], defaults(self.coll), self)
        if vals is not None:
            self.lib.add(self.coll, vals)
            self.refresh()
            self.changed.emit()

    def edit(self):
        rid = self._sel()
        r = self.lib.get(self.coll, rid) if rid else None
        if r:
            vals = PropertyDialog.ask("Edit " + TITLES[self.coll], SCHEMAS[self.coll], r, self)
            if vals is not None:
                self.lib.update(self.coll, rid, **vals)
                self.refresh()
                self.changed.emit()

    def duplicate(self):
        rid = self._sel()
        if rid and self.lib.duplicate(self.coll, rid):
            self.refresh()
            self.changed.emit()

    def delete(self):
        rid = self._sel()
        if rid is None:
            return
        if QMessageBox.question(self, "Delete", "Delete the selected record?") == QMessageBox.Yes:
            if not self.lib.delete(self.coll, rid):
                QMessageBox.information(self, "Delete", "At least one record must remain.")
            self.refresh()
            self.changed.emit()

    def set_active(self):
        rid = self._sel()
        if rid:
            self.lib.set_active(self.coll, rid)
            self.refresh()
            self.changed.emit()

    def import_(self):
        path, _ = QFileDialog.getOpenFileName(self, "Import library", "", "JSON (*.json)")
        if path:
            try:
                self.lib.import_file(path)
                self.refresh()
                self.changed.emit()
            except Exception as e:
                QMessageBox.warning(self, "Import failed", str(e))

    def export(self):
        path, _ = QFileDialog.getSaveFileName(self, "Export library", "cam_library.json", "JSON (*.json)")
        if path:
            self.lib.export_file(path)
