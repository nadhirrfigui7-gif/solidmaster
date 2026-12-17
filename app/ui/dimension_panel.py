"""SolidWorks-style dimension UI: Modify box, 'Dimension' PropertyManager (Value / Leaders / Other tabs) and the ribbon icon."""
from PySide6.QtCore import Qt, QSize, QPointF
from PySide6.QtGui import QIcon, QPixmap, QPainter, QPen, QColor, QBrush, QPolygonF, QFont
from PySide6.QtWidgets import (QWidget, QFrame, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QToolButton, QCheckBox, QComboBox, QDoubleSpinBox,
                               QLineEdit, QPlainTextEdit, QTabWidget, QScrollArea, QInputDialog, QFileDialog, QSizePolicy, QButtonGroup)
from app.core.sketch import dimtext as DT
from app.core.sketch.dimstyles import DimStyleStore, STYLE_KEYS
from app.core.actions.sketch_actions import DIM_DEFAULTS

PREC_LABELS = ["Document (.12)", "0 (none)", ".1", ".12", ".123", ".1234", ".12345", ".123456", ".1234567", ".12345678"]
TOL_NEEDS = {"Bilateral": ("upper", "lower"), "Limit": ("upper", "lower"), "Symmetric": ("upper",), "Fit with tolerance": ("upper", "lower"),
             "Fit tolerance only": ("upper", "lower")}
QSS = """
QWidget { background: #f8fafc; color: #0f172a; font-size: 11px; }
QToolButton#sec { background: #dbe4f0; border: none; border-bottom: 1px solid #b6c4d8; text-align: left; padding: 3px 4px; font-weight: bold; }
QCheckBox#secchk { background: #dbe4f0; padding: 3px 4px; font-weight: bold; }
QLineEdit, QPlainTextEdit, QDoubleSpinBox, QComboBox { background: #ffffff; border: 1px solid #b6c4d8; padding: 1px 3px; }
QPushButton { background: #eef2f7; border: 1px solid #b6c4d8; border-radius: 2px; padding: 2px 5px; }
QPushButton:hover { background: #dbeafe; border-color: #2563eb; }
QPushButton:checked { background: #bfdbfe; border-color: #1d4ed8; }
QTabBar::tab { padding: 3px 9px; border: 1px solid #b6c4d8; border-bottom: none; background: #eef2f7; }
QTabBar::tab:selected { background: #ffffff; font-weight: bold; }
"""


def make_dimension_icon():
    """crisp painted 'Smart Dimension' icon (extension lines, dimension line with arrow heads, value)"""
    icon = QIcon()
    for px in (16, 20, 24, 32, 48):
        pm = QPixmap(px, px)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        k = px / 32.0
        blue, dark = QColor("#1d4ed8"), QColor("#0f172a")
        p.setPen(QPen(dark, max(1.0, 1.6 * k)))
        p.drawLine(QPointF(5 * k, 12 * k), QPointF(5 * k, 29 * k))
        p.drawLine(QPointF(27 * k, 12 * k), QPointF(27 * k, 29 * k))
        p.setPen(QPen(blue, max(1.0, 1.8 * k)))
        p.drawLine(QPointF(5 * k, 21 * k), QPointF(27 * k, 21 * k))
        p.setBrush(QBrush(blue))
        p.drawPolygon(QPolygonF([QPointF(5 * k, 21 * k), QPointF(11 * k, 18 * k), QPointF(11 * k, 24 * k)]))
        p.drawPolygon(QPolygonF([QPointF(27 * k, 21 * k), QPointF(21 * k, 18 * k), QPointF(21 * k, 24 * k)]))
        f = QFont("Segoe UI")
        f.setPixelSize(max(6, int(11 * k)))
        f.setBold(True)
        p.setFont(f)
        p.setPen(dark)
        p.drawText(int(8 * k), int(1 * k), int(16 * k), int(14 * k), Qt.AlignCenter, "D")
        p.end()
        icon.addPixmap(pm)
    return icon


class Section(QWidget):
    def __init__(self, title, with_check=False, expanded=True, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 2)
        lay.setSpacing(0)
        self.check = None
        if with_check:
            self.check = QCheckBox(title)
            self.check.setObjectName("secchk")
            self.check.toggled.connect(self._show)
            lay.addWidget(self.check)
        else:
            self.header = QToolButton()
            self.header.setObjectName("sec")
            self.header.setText(title)
            self.header.setCheckable(True)
            self.header.setChecked(expanded)
            self.header.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
            self.header.setArrowType(Qt.DownArrow if expanded else Qt.RightArrow)
            self.header.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            self.header.toggled.connect(self._show)
            lay.addWidget(self.header)
        self.body = QWidget()
        self.box = QVBoxLayout(self.body)
        self.box.setContentsMargins(6, 4, 4, 4)
        self.box.setSpacing(3)
        lay.addWidget(self.body)
        self.body.setVisible(expanded if not with_check else False)

    def _show(self, on):
        self.body.setVisible(bool(on))
        if self.check is None:
            self.header.setArrowType(Qt.DownArrow if on else Qt.RightArrow)

    def row(self, *widgets):
        h = QHBoxLayout()
        h.setSpacing(3)
        for w in widgets:
            h.addWidget(w)
        self.box.addLayout(h)
        return h

    def add(self, w):
        self.box.addWidget(w)
        return w


class ModifyDimensionPopup(QFrame):
    """the small 'Modify' box that appears when a dimension is placed / double-clicked"""
    def __init__(self, win, parent):
        super().__init__(parent)
        self.win, self.did = win, None
        self.setStyleSheet("QFrame#mod { background: #ffffff; border: 1px solid #64748b; border-radius: 3px; } QLabel { font-size: 10px; color: #334155; background: transparent; }"
                           "QPushButton { border: 1px solid #94a3b8; border-radius: 2px; background: #f1f5f9; font-weight: bold; min-width: 22px; max-width: 22px; min-height: 20px; }"
                           "QPushButton:hover { background: #dbeafe; }")
        self.setObjectName("mod")
        v = QVBoxLayout(self)
        v.setContentsMargins(6, 4, 6, 6)
        v.setSpacing(3)
        v.addWidget(QLabel("Modify"))
        self.lbl = QLabel("D1@Sketch1")
        v.addWidget(self.lbl)
        row = QHBoxLayout()
        row.setSpacing(2)
        self.b_ok, self.b_no, self.b_re, self.b_ref = QPushButton("✓"), QPushButton("✕"), QPushButton("↻"), QPushButton("⊘")
        self.b_ok.setStyleSheet("color: #15803d;")
        self.b_no.setStyleSheet("color: #b91c1c;")
        for b, tip in ((self.b_ok, "OK - apply value"), (self.b_no, "Cancel - keep the current value"), (self.b_re, "Rebuild - apply and keep the box open"),
                       (self.b_ref, "Reference dimension (driven by geometry)")):
            b.setToolTip(tip)
            row.addWidget(b)
        self.b_ref.setCheckable(True)
        v.addLayout(row)
        self.spin = QDoubleSpinBox()
        self.spin.setRange(0.0001, 1e6)
        self.spin.setKeyboardTracking(False)
        v.addWidget(self.spin)
        self.b_ok.clicked.connect(self._ok)
        self.b_no.clicked.connect(self.hide)
        self.b_re.clicked.connect(self._rebuild)
        self.b_ref.clicked.connect(self._driven)
        self.spin.editingFinished.connect(lambda: None)
        self.hide()

    def open(self, did, x, y):
        m = self.win.sketch_manager
        d = m.find_dimension(did)
        if d is None:
            return
        self.did = did
        val = m.dim_current(d)
        prec = d["precision"] if d["precision"] not in (None, "Document") else self.win.sketch_overlay.doc_precision
        self.lbl.setText(d["name"])
        self.spin.setDecimals(max(2, int(prec)))
        self.spin.setSuffix("°" if d["kind"] == "angle" else " mm")
        self.spin.setValue(val)
        self.spin.setEnabled(not d["driven"] and not d.get("readonly"))
        self.b_ref.setChecked(bool(d["driven"]))
        par = self.parentWidget()
        self.adjustSize()
        self.move(max(6, min(par.width() - self.width() - 6, x + 16)), max(6, min(par.height() - self.height() - 6, y - 30)))
        self.show()
        self.raise_()
        self.spin.setFocus()
        self.spin.selectAll()

    def _apply(self):
        m = self.win.sketch_manager
        d = m.find_dimension(self.did)
        if d is None or d["driven"] or d.get("readonly"):
            return False
        v = self.spin.value()
        if abs(v - m.dim_current(d)) > 1e-9:
            m.set_dimension_value(self.did, v)
            self.win.sketch_overlay.historyRecorded.emit("Modify Dimension")
            self.win.sketch_overlay.validate_sketch_logic()
            self.win.dimension_panel.load(self.did)
            return True
        return False

    def _ok(self):
        self._apply()
        self.hide()
        self.win.sketch_overlay.setFocus()

    def _rebuild(self):
        self._apply()
        self.spin.setValue(self.win.sketch_manager.dim_current(self.win.sketch_manager.find_dimension(self.did)))

    def _driven(self):
        m = self.win.sketch_manager
        m.begin_dim_edit()
        m.update_dimension(self.did, driven=self.b_ref.isChecked())
        self.win.sketch_overlay.historyRecorded.emit("Reference Dimension")
        self.win.dimension_panel.load(self.did)
        self.open(self.did, self.x(), self.y() + 30)


class DimensionPanel(QWidget):
    """'Dimension' PropertyManager. Edits apply live to the selected dimension; one undo step per editing session."""
    def __init__(self, win):
        super().__init__()
        self.win, self.did, self._loading, self._edit_open = win, None, False, False
        self.store = DimStyleStore()
        self.reg = []
        self.setStyleSheet(QSS)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        head = QHBoxLayout()
        head.setContentsMargins(4, 3, 4, 3)
        t = QLabel("📐 Dimension")
        t.setStyleSheet("font-weight: bold; font-size: 12px;")
        self.b_ok = QPushButton("✓")
        self.b_ok.setStyleSheet("color: #15803d; font-weight: bold; font-size: 14px;")
        self.b_ok.setToolTip("OK")
        self.b_ok.clicked.connect(self.close_panel)
        head.addWidget(t, 1)
        head.addWidget(self.b_ok)
        root.addLayout(head)
        self.msg = QLabel("Set the properties of the selected dimension(s), or select one or more entities and then a text location to create a new dimension.")
        self.msg.setWordWrap(True)
        self.msg.setStyleSheet("background: #fef9c3; border: 1px solid #fde047; padding: 4px; margin: 3px;")
        root.addWidget(self.msg)
        self.tabs = QTabWidget()
        root.addWidget(self.tabs, 1)
        self.tabs.addTab(self._scroll(self._build_value()), "Value")
        self.tabs.addTab(self._scroll(self._build_leaders()), "Leaders")
        self.tabs.addTab(self._scroll(self._build_other()), "Other")
        self.show_idle()

    # --------------------------------------------------------------- helpers
    def _scroll(self, w):
        sa = QScrollArea()
        sa.setWidgetResizable(True)
        sa.setFrameShape(QFrame.NoFrame)
        sa.setWidget(w)
        return sa

    def _page(self):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(2)
        return w, v

    def _combo(self, items):
        c = QComboBox()
        c.addItems(items)
        return c

    def _spin(self, lo, hi, dec=2, suffix=""):
        s = QDoubleSpinBox()
        s.setRange(lo, hi)
        s.setDecimals(dec)
        s.setSuffix(suffix)
        s.setKeyboardTracking(False)
        return s

    def _reg(self, key, w, kind):
        self.reg.append((key, w, kind))
        sig = {"combo": lambda: w.currentIndexChanged, "prec": lambda: w.currentIndexChanged, "check": lambda: w.toggled,
               "spin": lambda: w.valueChanged, "line": lambda: w.editingFinished, "text": lambda: w.textChanged}[kind]()
        sig.connect(lambda *a, k=key, w=w, kd=kind: self._edited(k, w, kd))
        return w

    @staticmethod
    def _get(w, kind):
        return {"combo": lambda: w.currentText(), "prec": lambda: (None if w.currentIndex() == 0 else w.currentIndex() - 1),
                "check": lambda: w.isChecked(), "spin": lambda: w.value(), "line": lambda: w.text(), "text": lambda: w.toPlainText()}[kind]()

    @staticmethod
    def _set(w, kind, v):
        if kind in ("combo",):
            i = w.findText(str(v))
            w.setCurrentIndex(max(0, i))
        elif kind == "prec":
            w.setCurrentIndex(0 if v in (None, "Document") else int(v) + 1)
        elif kind == "check":
            w.setChecked(bool(v))
        elif kind == "spin":
            w.setValue(float(v))
        elif kind == "line":
            w.setText(str(v))
        else:
            w.setPlainText(str(v))

    # --------------------------------------------------------------- tabs
    def _build_value(self):
        w, v = self._page()
        # Style
        s = Section("Style")
        icons = [("⚙", "Apply the default attributes to the selected dimension", self._style_default), ("＋", "Add or update style", self._style_add),
                 ("🗑", "Delete style", self._style_delete), ("💾", "Save style to file", self._style_save), ("📂", "Load style from file", self._style_load)]
        btns = []
        for txt, tip, fn in icons:
            b = QPushButton(txt)
            b.setToolTip(tip)
            b.clicked.connect(fn)
            btns.append(b)
        s.row(*btns, QWidget())
        self.cmb_style = self._combo(["<NONE>"])
        self.cmb_style.currentIndexChanged.connect(self._style_picked)
        s.add(self.cmb_style)
        v.addWidget(s)
        # Tolerance / precision
        s = Section("Tolerance/Precision")
        self.cmb_tol = self._reg("tol_type", self._combo(DT.TOL_TYPES), "combo")
        s.add(self.cmb_tol)
        self.cmb_prec = self._reg("precision", self._combo(PREC_LABELS), "prec")
        s.add(self.cmb_prec)
        self.row_up = self._spin(-1e4, 1e4, 4, " mm")
        self.row_lo = self._spin(-1e4, 1e4, 4, " mm")
        self.lbl_up, self.lbl_lo = QLabel("Upper +:"), QLabel("Lower -:")
        self.ed_fit = QLineEdit()
        self.ed_fit.setPlaceholderText("Fit, e.g. H7")
        self.cmb_tprec = self._combo(PREC_LABELS)
        self._reg("tol_upper", self.row_up, "spin")
        self._reg("tol_lower", self.row_lo, "spin")
        self._reg("fit", self.ed_fit, "line")
        self._reg("tol_precision", self.cmb_tprec, "prec")
        self.tol_widgets = [self.lbl_up, self.row_up, self.lbl_lo, self.row_lo, self.ed_fit, self.cmb_tprec]
        s.row(self.lbl_up, self.row_up)
        s.row(self.lbl_lo, self.row_lo)
        s.add(self.ed_fit)
        s.add(self.cmb_tprec)
        v.addWidget(s)
        # Primary value
        s = Section("Primary Value")
        self.ed_name = QLineEdit()
        self.ed_name.editingFinished.connect(lambda: self._edited("name", self.ed_name, "line"))
        s.add(self.ed_name)
        self.spin_val = self._spin(0.0001, 1e6, 4, " mm")
        self.spin_val.valueChanged.connect(self._value_edited)
        s.add(self.spin_val)
        v.addWidget(s)
        # Dimension text
        s = Section("Dimension Text")
        self.txt1 = self._reg("text", QPlainTextEdit(), "text")
        self.txt2 = self._reg("text2", QPlainTextEdit(), "text")
        for t in (self.txt1, self.txt2):
            t.setFixedHeight(40)
        self.txt1.setToolTip("Use <DIM> for the measured value. Add any prefix/suffix text around it.")
        self.txt2.setToolTip("Second line of text (shown under the dimension)")
        self.chk_par = self._reg("parens", QCheckBox("( ) Parentheses"), "check")
        s.add(self.txt1)
        s.add(self.chk_par)
        s.add(self.txt2)
        self.btn_pos = {}
        grp = QButtonGroup(self)
        row1 = []
        for key, txt, tip in (("inline", "⊟ On line", "Text in the dimension line"), ("above", "⊤ Above", "Text above the dimension line")):
            b = QPushButton(txt)
            b.setCheckable(True)
            b.setToolTip(tip)
            grp.addButton(b)
            b.clicked.connect(lambda _=False, k=key: self._edited("text_pos", k, "raw"))
            self.btn_pos[key] = b
            row1.append(b)
        s.row(*row1)
        self.btn_al = {}
        grp2 = QButtonGroup(self)
        row2 = []
        for key, txt in (("left", "⇤ Left"), ("center", "⇔ Center"), ("right", "⇥ Right")):
            b = QPushButton(txt)
            b.setCheckable(True)
            grp2.addButton(b)
            b.clicked.connect(lambda _=False, k=key: self._edited("align", k, "raw"))
            self.btn_al[key] = b
            row2.append(b)
        s.row(*row2)
        sym = []
        for ch, tip in DT.SYMBOLS:
            b = QPushButton(ch)
            b.setToolTip(tip)
            b.setFixedWidth(26)
            b.clicked.connect(lambda _=False, c=ch: self._insert_symbol(c))
            sym.append(b)
        s.row(*sym)
        self.chk_up = self._reg("uppercase", QCheckBox("All uppercase"), "check")
        s.add(self.chk_up)
        v.addWidget(s)
        # Dual dimension
        s = Section("Dual Dimension", with_check=True)
        self.sec_dual = s
        s.check.toggled.connect(lambda on: self._edited("dual", on, "raw"))
        s.add(self._reg("dual_precision", self._combo(["0", "1", "2", "3", "4", "5", "6"]), "combo"))
        s.add(self._reg("dual_units", self._combo(["inch", "mm", "cm", "m"]), "combo"))
        s.add(self._reg("inward", QCheckBox("Inward rounding"), "check"))
        s.add(self._reg("split", QCheckBox("Split"), "check"))
        v.addWidget(s)
        v.addStretch()
        return w

    def _build_leaders(self):
        w, v = self._page()
        s = Section("Witness/Leader Display")
        self.btn_ap = {}
        grp = QButtonGroup(self)
        row = []
        for key, txt in (("Outside", "◀ ▶ Outside"), ("Inside", "▶ ◀ Inside"), ("Smart", "◈ Smart")):
            b = QPushButton(txt)
            b.setCheckable(True)
            grp.addButton(b)
            b.clicked.connect(lambda _=False, k=key: self._edited("arrow_place", k, "raw"))
            self.btn_ap[key] = b
            row.append(b)
        s.row(*row)
        s.add(self._reg("arrow_style", self._combo(DT.ARROW_STYLES), "combo"))
        s.add(self._reg("doc_bend", QCheckBox("Use document bend length"), "check"))
        s.add(self._reg("bend_len", self._spin(0.5, 200, 2, " mm"), "spin"))
        v.addWidget(s)
        s = Section("Leader/Dimension Line Style")
        s.add(self._reg("doc_line", QCheckBox("Use document display"), "check"))
        s.add(self._reg("line_style", self._combo(DT.LINE_STYLES), "combo"))
        s.add(self._reg("line_w", self._spin(0.3, 6, 1, " px"), "spin"))
        v.addWidget(s)
        s = Section("Extension Line Style")
        s.add(self._reg("ext_same", QCheckBox("Same as leader style"), "check"))
        s.add(self._reg("doc_ext", QCheckBox("Use document display"), "check"))
        s.add(self._reg("ext_style", self._combo(DT.LINE_STYLES), "combo"))
        s.add(self._reg("ext_w", self._spin(0.3, 6, 1, " px"), "spin"))
        v.addWidget(s)
        s = Section("Custom Text Position", expanded=False)
        s.add(self._reg("custom_pos", QCheckBox("Custom text position"), "check"))
        s.add(self._reg("text_dx", self._spin(-500, 500, 2, " mm"), "spin"))
        s.add(self._reg("text_dy", self._spin(-500, 500, 2, " mm"), "spin"))
        v.addWidget(s)
        v.addStretch()
        return w

    def _build_other(self):
        w, v = self._page()
        s = Section("Override Units", with_check=True)
        self.sec_units = s
        s.check.toggled.connect(lambda on: self._edited("override_units", on, "raw"))
        s.add(self._reg("units", self._combo(["mm", "cm", "m", "inch"]), "combo"))
        v.addWidget(s)
        s = Section("Text Fonts")
        s.add(self._reg("font_doc", QCheckBox("Use document font"), "check"))
        s.add(self._reg("font_size", self._spin(6, 32, 0, " pt"), "spin"))
        v.addWidget(s)
        s = Section("Options")
        s.add(self._reg("readonly", QCheckBox("Read only"), "check"))
        self.chk_driven = s.add(self._reg("driven", QCheckBox("Driven (reference dimension)"), "check"))
        v.addWidget(s)
        v.addStretch()
        return w

    # ------------------------------------------------------------ state
    def show_idle(self):
        self.commit()
        self.did = None
        self.tabs.setEnabled(False)
        self.msg.show()

    def close_panel(self):
        self.commit()
        self.win.sketch_overlay.clear_selection()
        self.win.sketch_overlay.finish_current_tool() if self.win.sketch_overlay.tool_name else self.win._switch_left_tab(0)

    def commit(self):
        if self._edit_open:
            self._edit_open = False
            self.win.sketch_overlay.historyRecorded.emit("Edit Dimension")

    def on_selected(self, did):
        if did is None or did < 0:
            if not self.win.sketch_overlay.tool_name:
                self.show_idle()
            return
        self.load(did)
        self.win.left_stack.setCurrentWidget(self)

    def load(self, did):
        self.commit()
        d = self.win.sketch_manager.find_dimension(did)
        if d is None:
            self.show_idle()
            return
        self.did, self._loading = did, True
        self.msg.hide()
        self.tabs.setEnabled(True)
        for key, w, kind in self.reg:
            self._set(w, kind, d.get(key, DIM_DEFAULTS.get(key)))
        self.ed_name.setText(d["name"])
        self.spin_val.setSuffix("°" if d["kind"] == "angle" else " mm")
        self.spin_val.setValue(self.win.sketch_manager.dim_current(d))
        for k, b in self.btn_pos.items():
            b.setChecked(d["text_pos"] == k)
        for k, b in self.btn_al.items():
            b.setChecked(d["align"] == k)
        for k, b in self.btn_ap.items():
            b.setChecked(d["arrow_place"] == k)
        self.sec_dual.check.setChecked(bool(d["dual"]))
        self.sec_units.check.setChecked(bool(d["override_units"]))
        self._fill_styles(d.get("style", ""))
        self._loading = False
        self._visibility(d)

    def _visibility(self, d):
        tt = d["tol_type"]
        need = TOL_NEEDS.get(tt, ())
        self.lbl_up.setVisible("upper" in need)
        self.row_up.setVisible("upper" in need)
        self.lbl_lo.setVisible("lower" in need)
        self.row_lo.setVisible("lower" in need)
        self.ed_fit.setVisible(tt in ("Fit", "Fit with tolerance"))
        self.cmb_tprec.setVisible(bool(need))
        self.lbl_up.setText("Upper ±:" if tt == "Symmetric" else "Upper +:")
        driven = bool(d["driven"])
        self.spin_val.setEnabled(not driven and not d.get("readonly"))
        for k in ("bend_len",):
            for key, w, kind in self.reg:
                if key == k:
                    w.setEnabled(not d["doc_bend"])
                if key in ("line_style", "line_w"):
                    w.setEnabled(not d["doc_line"])
                if key in ("ext_style", "ext_w"):
                    w.setEnabled(not d["ext_same"] and not d["doc_ext"])
                if key in ("text_dx", "text_dy"):
                    w.setEnabled(bool(d["custom_pos"]))
                if key == "units":
                    w.setEnabled(bool(d["override_units"]))
                if key == "font_size":
                    w.setEnabled(not d["font_doc"])

    # --------------------------------------------------------------- edits
    def _edited(self, key, w, kind):
        if self._loading or self.did is None:
            return
        val = w if kind == "raw" else self._get(w, kind)
        if key in ("dual_precision",):
            val = int(val)
        self._apply(**{key: val})

    def _apply(self, **props):
        m = self.win.sketch_manager
        if not self._edit_open:
            m.begin_dim_edit()
            self._edit_open = True
        d = m.update_dimension(self.did, **props)
        self.win.sketch_overlay.redraw()
        if d is not None:
            self._visibility(d)

    def _value_edited(self, v):
        if self._loading or self.did is None:
            return
        self._apply(value=float(v))
        d = self.win.sketch_manager.find_dimension(self.did)
        if d is not None:
            self.win.sketch_overlay.validate_sketch_logic()

    def _insert_symbol(self, ch):
        t = self.txt2 if self.txt2.hasFocus() else self.txt1
        t.insertPlainText(ch)

    # --------------------------------------------------------------- styles
    def _fill_styles(self, current):
        self.cmb_style.blockSignals(True)
        self.cmb_style.clear()
        self.cmb_style.addItems(["<NONE>"] + self.store.names())
        i = self.cmb_style.findText(current) if current else 0
        self.cmb_style.setCurrentIndex(max(0, i))
        self.cmb_style.blockSignals(False)

    def _style_picked(self, i):
        if self._loading or self.did is None or i <= 0:
            return
        name = self.cmb_style.currentText()
        self._apply(style=name, **self.store.props(name))
        self.load(self.did)

    def _style_default(self):
        if self.did is not None:
            self._apply(style="", **{k: DIM_DEFAULTS[k] for k in STYLE_KEYS})
            self.load(self.did)

    def _style_add(self):
        d = self.win.sketch_manager.find_dimension(self.did) if self.did else None
        if d is None:
            return
        name, ok = QInputDialog.getText(self, "Dimension style", "Style name:", text=d.get("style") or "")
        if ok and name.strip():
            self.store.add_or_update(name.strip(), d)
            self._apply(style=name.strip())
            self._fill_styles(name.strip())

    def _style_delete(self):
        if self.cmb_style.currentIndex() > 0:
            self.store.delete(self.cmb_style.currentText())
            self._apply(style="")
            self._fill_styles("")

    def _style_save(self):
        if self.cmb_style.currentIndex() > 0:
            path, _ = QFileDialog.getSaveFileName(self, "Save dimension style", self.cmb_style.currentText() + ".json", "JSON (*.json)")
            if path:
                self.store.export_file(path, self.cmb_style.currentText())

    def _style_load(self):
        path, _ = QFileDialog.getOpenFileName(self, "Load dimension style", "", "JSON (*.json)")
        if path:
            self.store.import_file(path)
            self._fill_styles(self.cmb_style.currentText())
