"""Small ribbon widget factory (same look as the existing ribbon) used by all new tabs. Buttons are plain commands:
they never stay 'checked' unless created with checkable=True."""
from PySide6.QtCore import Qt, QSize
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QPushButton, QToolButton, QMenu, QGroupBox, QVBoxLayout, QHBoxLayout, QLabel, QSizePolicy
try:
    import qtawesome as qta
except Exception:  # icons are optional
    qta = None

BTN_QSS = """
QPushButton { background: transparent; border: 1px solid transparent; border-radius: 3px; padding: 3px 6px; font-size: 10px; font-weight: bold; color: #1e293b; }
QPushButton:hover { background: #dbeafe; border: 1px solid #93c5fd; }
QPushButton:pressed, QPushButton:checked { background: #0ea5e9; border: 1px solid #0369a1; color: #ffffff; }
"""
TB_QSS = """
QToolButton { background: transparent; border: 1px solid transparent; border-radius: 3px; padding: 3px 4px; font-size: 10px; font-weight: bold; color: #1e293b; }
QToolButton:hover { background: #dbeafe; border: 1px solid #93c5fd; }
QToolButton::menu-button { width: 12px; }
QToolButton:checked { background: #2563eb; color: #ffffff; }
"""


def _icon(name, color):
    if qta is None or not name:
        return None
    try:
        return qta.icon(name, color=color)
    except Exception:
        return None


def cmd_button(tooltip, callback, icon=None, color="#2563eb", label="", checkable=False):
    b = QPushButton(label)
    b.setToolTip(tooltip)
    ic = _icon(icon, color)
    if ic is not None:
        b.setIcon(ic)
        b.setIconSize(QSize(18, 18))
    elif not label:
        b.setText(tooltip[:3])
    b.setStyleSheet(BTN_QSS)
    b.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
    b.setMinimumHeight(32)
    b.setCheckable(checkable)
    if checkable:
        b.toggled.connect(lambda v: callback(v))
    else:
        b.clicked.connect(lambda checked=False: callback())
    return b


def cmd_dropdown(tooltip, actions, icon=None, color="#2563eb", label="", checkable_items=False, on_show=None):
    """actions: [(text, callback)] ; clicking the main part runs the first action. on_show() may return fresh actions."""
    tb = QToolButton()
    tb.setToolTip(tooltip)
    tb.setText(label)
    ic = _icon(icon, color)
    if ic is not None:
        tb.setIcon(ic)
        tb.setIconSize(QSize(18, 18))
        tb.setToolButtonStyle(Qt.ToolButtonTextBesideIcon if label else Qt.ToolButtonIconOnly)
    elif not label:
        tb.setText(tooltip[:3])
    tb.setPopupMode(QToolButton.MenuButtonPopup)
    tb.setStyleSheet(TB_QSS)
    tb.setMinimumHeight(32)
    menu = QMenu(tb)

    def fill(acts):
        menu.clear()
        for item in acts:
            if item is None:
                menu.addSeparator()
                continue
            text, cb = item[0], item[1]
            act = QAction(text, menu)
            if checkable_items or (len(item) > 2 and item[2] is not None):
                act.setCheckable(True)
                if len(item) > 2 and item[2] is not None:
                    act.setChecked(bool(item[2]))
                act.toggled.connect(lambda v, c=cb: c(v))
            else:
                act.triggered.connect(lambda checked=False, c=cb: c())
            menu.addAction(act)

    fill(actions)
    if on_show:
        menu.aboutToShow.connect(lambda: fill(on_show()))
    tb.setMenu(menu)
    first = next((a for a in actions if a and not (len(a) > 2 and a[2] is not None)), None)
    if first:
        tb.clicked.connect(lambda checked=False: first[1]())
    return tb


def cmd_group(title, widgets, symbol=""):
    g = QGroupBox()
    g.setToolTip(title)
    g.setStyleSheet("QGroupBox { border: none; border-right: 1px solid #cbd5e1; margin: 0px; padding: 0px; background: transparent; }")
    lay = QVBoxLayout(g)
    lay.setContentsMargins(3, 2, 3, 2)
    lay.setSpacing(2)
    row = QHBoxLayout()
    row.setSpacing(2)
    for w in widgets:
        row.addWidget(w)
    lay.addLayout(row)
    lbl = QLabel(f"{symbol} {title}".strip())
    lbl.setAlignment(Qt.AlignCenter)
    lbl.setStyleSheet("color: #475569; font-size: 9px; font-weight: bold; background: transparent;")
    lay.addWidget(lbl)
    return g


def new_page(groups):
    from PySide6.QtWidgets import QWidget
    page = QWidget()
    page.setStyleSheet("background: #f8fafc;")
    lay = QHBoxLayout(page)
    lay.setContentsMargins(2, 2, 2, 2)
    lay.setSpacing(2)
    for g in groups:
        lay.addWidget(g)
    lay.addStretch()
    return page


def add_groups_to_page(page, groups, at_end=True):
    lay = page.layout()
    pos = max(0, lay.count() - 1) if at_end else 0
    for i, g in enumerate(groups):
        lay.insertWidget(pos + i, g)
