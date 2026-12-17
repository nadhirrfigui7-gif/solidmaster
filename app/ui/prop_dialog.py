"""Schema-driven property form dialog (used by sketch tools)."""
from PySide6.QtWidgets import (QDialog, QFormLayout, QLineEdit, QPlainTextEdit, QSpinBox, QDoubleSpinBox, QCheckBox, QComboBox,
                               QDialogButtonBox, QVBoxLayout, QLabel)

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
