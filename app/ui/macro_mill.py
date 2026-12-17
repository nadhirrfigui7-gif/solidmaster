"""Macro Mill / Verify workspace: G-code editor + synchronised 3-D machine, tool, stock (material removal), trail,
line-by-line stepping, collision list - Vericut/Macro-Mill style."""
import math
import numpy as np
import pyqtgraph as pg
import pyqtgraph.opengl as gl
from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QColor, QTextCursor, QTextFormat
from PySide6.QtWidgets import (QWidget, QHBoxLayout, QVBoxLayout, QPlainTextEdit, QTextEdit, QPushButton, QLabel, QSlider,
                               QListWidget, QListWidgetItem, QFileDialog, QCheckBox, QFrame, QSplitter, QMessageBox, QPlainTextEdit as _PT)
from app.core.gcode import prims as PM
from app.core.gcode.parser import arc_samples

QSS = """
QWidget { background: #f8fafc; color: #0f172a; font-size: 11px; }
QPlainTextEdit { background: #ffffff; font-family: Consolas, monospace; font-size: 12px; border: 1px solid #cbd5e1; }
QListWidget { background: #ffffff; border: 1px solid #cbd5e1; }
QPushButton { background: #e2e8f0; border: 1px solid #94a3b8; border-radius: 3px; padding: 4px 7px; font-weight: bold; }
QPushButton:hover { background: #dbeafe; border-color: #2563eb; }
QLabel#dro { font-family: Consolas, monospace; font-size: 12px; font-weight: bold; background: #0f172a; color: #4ade80; padding: 2px 6px; border-radius: 3px; }
QLabel#hdr { background: #e2e8f0; padding: 4px 6px; font-weight: bold; }
"""
LATHE_KINDS = ("Lathe", "Swiss-Type")


def _mesh_item(parts, color, translucent=False, shader="shaded"):
    v, f = PM.merge(parts) if isinstance(parts, list) else parts
    it = gl.GLMeshItem(vertexes=v, faces=f, smooth=False, shader=shader, color=color, drawEdges=False)
    it.setGLOptions("translucent" if translucent else "opaque")
    return it


class MacroMillWorkspace(QWidget):
    changed = Signal()

    def __init__(self, cam, parent=None):
        super().__init__(parent)
        self.cam = cam
        self.setStyleSheet(QSS)
        self.prog = self.sim = None
        self._dirty = True
        self._trail_n = 0
        self._rapid, self._feed = [], []
        self._frame = 0
        self._items_static, self._items_tool, self._items_rot = [], [], []
        self._timer = QTimer(self)
        self._timer.setInterval(30)
        self._timer.timeout.connect(self._tick)
        self._show = {"trail": True, "stock": True, "machine": True, "path": True}

        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        split = QSplitter(Qt.Horizontal)
        root.addWidget(split)

        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(4, 4, 4, 4)
        lv.setSpacing(3)
        self.hdr = QLabel("Macro Mill")
        self.hdr.setObjectName("hdr")
        lv.addWidget(self.hdr)
        self.editor = QPlainTextEdit()
        self.editor.setLineWrapMode(QPlainTextEdit.NoWrap)
        self.editor.textChanged.connect(lambda: setattr(self, "_dirty", True))
        lv.addWidget(self.editor, 3)

        row = QHBoxLayout()
        row.setSpacing(2)
        for text, tip, slot in (("⏮", "Reset", self.reset), ("◀", "Step back", self.step_back), ("▶", "Run / Pause", self.toggle_play),
                                ("⏭", "Step (one block)", self.step_fwd), ("⏩", "Run to end", self.run_end), ("→|", "Run to cursor line", self.run_to_cursor)):
            b = QPushButton(text)
            b.setToolTip(tip)
            b.clicked.connect(slot)
            row.addWidget(b)
        lv.addLayout(row)
        sp = QHBoxLayout()
        sp.addWidget(QLabel("Speed"))
        self.speed = QSlider(Qt.Horizontal)
        self.speed.setRange(1, 200)
        self.speed.setValue(4)
        sp.addWidget(self.speed, 1)
        self.lbl_prog = QLabel("0 / 0")
        sp.addWidget(self.lbl_prog)
        lv.addLayout(sp)

        self.dro = {}
        grid = QHBoxLayout()
        for ax in "XYZ":
            col = QVBoxLayout()
            col.addWidget(QLabel(ax))
            l = QLabel("+0.000")
            l.setObjectName("dro")
            self.dro[ax] = l
            col.addWidget(l)
            grid.addLayout(col)
        lv.addLayout(grid)
        grid2 = QHBoxLayout()
        for ax in "ABC":
            col = QVBoxLayout()
            col.addWidget(QLabel(ax))
            l = QLabel("+0.000")
            l.setObjectName("dro")
            self.dro[ax] = l
            col.addWidget(l)
            grid2.addLayout(col)
        lv.addLayout(grid2)
        self.lbl_state = QLabel("T- S0 F0 G54")
        self.lbl_state.setObjectName("dro")
        lv.addWidget(self.lbl_state)

        tg = QHBoxLayout()
        for key, text in (("machine", "Machine"), ("stock", "Stock"), ("trail", "Trail"), ("path", "Full path")):
            c = QCheckBox(text)
            c.setChecked(True)
            c.toggled.connect(lambda v, k=key: self._set_show(k, v))
            tg.addWidget(c)
        lv.addLayout(tg)

        lv.addWidget(QLabel("Verification issues (click to jump)"))
        self.issues = QListWidget()
        self.issues.itemClicked.connect(self._goto_issue)
        lv.addWidget(self.issues, 2)
        b2 = QHBoxLayout()
        for text, slot in (("Open G-code…", self.open_file), ("Save G-code…", self.save_file), ("Verify all", self.verify_all), ("Report…", self.show_report)):
            b = QPushButton(text)
            b.clicked.connect(slot)
            b2.addWidget(b)
        lv.addLayout(b2)
        split.addWidget(left)

        self.view = gl.GLViewWidget()
        self.view.setBackgroundColor("#dfe6ee")
        self.view.setCameraPosition(distance=420, elevation=28, azimuth=-55)
        split.addWidget(self.view)
        split.setSizes([360, 900])
        self._build_static()

    # ------------------------------------------------------------ scene
    def _clear(self, items):
        for it in items:
            try:
                self.view.removeItem(it)
            except Exception:
                pass
        items.clear()

    def _add(self, it, bucket, rot=False):
        self.view.addItem(it)
        bucket.append(it)
        if rot:
            self._items_rot.append(it)
        return it

    def _build_static(self):
        g = gl.GLGridItem()
        g.setSize(600, 600)
        g.setSpacing(20, 20)
        g.setColor((120, 135, 155, 60))
        self.view.addItem(g)
        ax = gl.GLAxisItem()
        ax.setSize(40, 40, 40)
        self.view.addItem(ax)
        self.trail_rapid = gl.GLLinePlotItem(mode="lines", color=(0.85, 0.15, 0.15, 0.9), width=1.0)
        self.trail_feed = gl.GLLinePlotItem(mode="lines", color=(0.05, 0.45, 0.85, 1.0), width=2.0)
        self.full_path = gl.GLLinePlotItem(mode="lines", color=(0.35, 0.40, 0.55, 0.35), width=1.0)
        for it in (self.full_path, self.trail_rapid, self.trail_feed):
            self.view.addItem(it)
        self.stock_item = None

    def _tool_dict(self, n):
        return self.cam.lib.tools_by_number().get(n) or {"diameter": 10.0, "type": "Flat End Mill", "flute_length": 25.0, "stickout": 40.0, "holder_dia": 40.0}

    def _build_machine(self):
        self._clear(self._items_static)
        self._items_rot.clear()
        m, s = self.cam.machine(), self.cam.lib.current("stocks")
        self.lathe = m["kind"] in LATHE_KINDS
        cx, cy = s["x0"] + s["dx"] / 2, s["y0"] + s["dy"] / 2
        tx, ty = max(m.get("table_x", 600), s["dx"] + 80), max(m.get("table_y", 400), s["dy"] + 80)
        if not self.lathe:
            table = _mesh_item([PM.box(cx, cy, s["z0"] - 12, tx, ty, 24)], (0.55, 0.60, 0.68, 1.0))
            self._add(table, self._items_static, rot=True)
            col = _mesh_item([PM.box(cx, cy + ty / 2 + 70, s["z0"] + 150, tx * 0.7, 90, 420)], (0.30, 0.34, 0.42, 1.0))
            self._add(col, self._items_static)
            base = _mesh_item([PM.box(cx, cy + ty * 0.1, s["z0"] - 60, tx * 1.3, ty * 1.6, 70)], (0.22, 0.25, 0.32, 1.0))
            self._add(base, self._items_static)
            rail = _mesh_item([PM.box(cx, cy + ty / 2 + 15, s["z0"] + 180, tx * 0.9, 25, 30)], (0.45, 0.50, 0.58, 1.0))
            self._add(rail, self._items_static)
        else:
            r = max(s["dx"], s["dy"]) / 2
            ch = _mesh_item([PM.cylinder(0, 0, -r * 1.6 - 120, -r * 1.6, r * 1.8)], (0.35, 0.38, 0.45, 1.0))
            ch.rotate(90, 0, 1, 0)
            self._add(ch, self._items_static)
            st = _mesh_item([PM.cylinder(0, 0, s["z0"], s["z0"] + s["dz"], r, 40)], (0.70, 0.78, 0.88, 0.45), translucent=True)
            st.rotate(90, 0, 1, 0)
            self._add(st, self._items_static)
        self._build_tool(1)
        self.view.setCameraPosition(pos=pg.Vector(cx, cy, s["z0"] + s["dz"] / 2), distance=max(300, 2.2 * max(tx, ty)))

    def _build_tool(self, number):
        self._clear(self._items_tool)
        t = self._tool_dict(number)
        d, fl = float(t.get("diameter", 10.0)), float(t.get("flute_length", 25.0))
        stick = float(t.get("stickout", 0) or 0) or fl + 5
        hr = (float(t.get("holder_dia", 0) or 0) / 2) or 20.0
        if self.lathe:
            body = _mesh_item([PM.box(0, 0, 0, 10, 10, 10), PM.box(-20, 0, 0, 40, 14, 14)], (0.95, 0.75, 0.10, 1.0))
            self.tool_body = self._add(body, self._items_tool)
            self.holder_body = self._add(_mesh_item([PM.box(-60, 0, 0, 80, 18, 18)], (0.25, 0.28, 0.35, 1.0)), self._items_tool)
        else:
            tool_parts = [PM.cylinder(0, 0, 0, fl, d / 2)]
            if t.get("type") == "Ball End Mill":
                tool_parts.append(PM.sphere(0, 0, d / 2, d / 2, 8))
            if t.get("type") == "Probe":
                tool_parts = [PM.cylinder(0, 0, d / 2, stick * 0.8, 2.0), PM.sphere(0, 0, d / 2, d / 2, 8)]
            self.tool_body = self._add(_mesh_item(tool_parts, (0.95, 0.75, 0.10, 1.0)), self._items_tool)
            hold = [PM.cylinder(0, 0, stick, stick + 25, hr * 0.55, 28, r_top=hr), PM.cylinder(0, 0, stick + 25, stick + 55, hr, 28)]
            head = [PM.box(0, 0, stick + 120, hr * 2 + 50, hr * 2 + 50, 130), PM.box(0, 38, stick + 120, hr * 2 + 30, 50, 130)]
            self.holder_body = self._add(_mesh_item(hold, (0.25, 0.28, 0.35, 1.0)), self._items_tool)
            self._add(_mesh_item(head, (0.12, 0.38, 0.62, 1.0)), self._items_tool)
        self._tool_number = number

    # ------------------------------------------------------------- program
    def load_text(self, text, header=None):
        self.editor.setPlainText(text)
        self._dirty = True
        if header:
            self.hdr.setText(header)
        self.rebuild()

    def rebuild(self):
        self._timer.stop()
        text = self.editor.toPlainText()
        self.prog, self.sim = self.cam.build_simulation(text)
        self._dirty = False
        m = self.cam.machine()
        self.hdr.setText(f"Macro Mill  |  {m['name']}  |  post: {self.cam.post()['name']}  |  stock: {self.cam.lib.current('stocks')['name']}")
        self._build_machine()
        self._build_stock()
        self._trail_n, self._rapid, self._feed = 0, [], []
        self.trail_rapid.setData(pos=np.zeros((0, 3), dtype=np.float32))
        self.trail_feed.setData(pos=np.zeros((0, 3), dtype=np.float32))
        pts = []
        for s in self.prog.steps:
            if s.kind in ("rapid", "feed", "probe"):
                pts += [self._map(s.p0[:3]), self._map(s.p1[:3])]
            elif s.kind == "arc":
                sm = arc_samples(s, 16)
                for a, b in zip(sm[:-1], sm[1:]):
                    pts += [self._map(a), self._map(b)]
        self.full_path.setData(pos=np.asarray(pts, dtype=np.float32) if pts else np.zeros((0, 3), dtype=np.float32))
        self.full_path.setVisible(self._show["path"])
        self.issues.clear()
        for ln, lvl, msg in self.prog.issues:
            it = QListWidgetItem(f"[{lvl}] L{ln}: {msg}")
            it.setData(Qt.UserRole, ("line", ln))
            it.setForeground(QColor("#b91c1c" if lvl == "error" else "#b45309"))
            self.issues.addItem(it)
        self.refresh(full=True)
        self.changed.emit()

    def _build_stock(self):
        if self.stock_item is not None:
            try:
                self.view.removeItem(self.stock_item)
            except Exception:
                pass
            self.stock_item = None
        if self.lathe:
            return
        v, f, c = self.sim.stock_mesh()
        self.stock_item = gl.GLMeshItem(vertexes=v, faces=f, vertexColors=c, smooth=False, drawEdges=False)
        self.stock_item.setVisible(self._show["stock"])
        self.view.addItem(self.stock_item)
        self._items_rot.append(self.stock_item)

    # ------------------------------------------------------------ transforms
    def _rot(self):
        if self.lathe or not self.sim or not self.sim.cur:
            return np.eye(3), (0, 0, 0), 0.0, 0.0
        a, b = float(self.sim.cur.p1[3] or 0), float(self.sim.cur.p1[4] or 0)
        s = self.sim
        piv = (s.x0 + s.dx / 2, s.y0 + s.dy / 2, s.z0 + s.dz / 2)
        return PM.rot_xy(a, b), piv, a, b

    def _map(self, p):
        if self.lathe:
            return (float(p[2]), float(p[1]), float(p[0]) / (2.0 if self.cam.machine().get("diameter_mode", True) else 1.0))
        return (float(p[0]), float(p[1]), float(p[2]))

    def _apply_rot(self):
        R, piv, a, b = self._rot()
        for it in self._items_rot + [self.trail_rapid, self.trail_feed, self.full_path]:
            it.resetTransform()
            if a or b:
                it.translate(*piv)
                it.rotate(a, 1, 0, 0)
                it.rotate(b, 0, 1, 0)
                it.translate(-piv[0], -piv[1], -piv[2])
        return R, piv

    # ----------------------------------------------------------------- refresh
    def refresh(self, full=False):
        sim = self.sim
        if sim is None:
            return
        cur = sim.cur
        if cur is not None and cur.tool != getattr(self, "_tool_number", None) and cur.tool:
            self._build_tool(cur.tool)
        R, piv = self._apply_rot()
        p = np.asarray(sim.tool_pos[:3], dtype=float)
        pm = piv + R @ (p - piv) if not self.lathe else np.asarray(self._map(p))
        for it in self._items_tool:
            it.resetTransform()
            it.translate(float(pm[0]), float(pm[1]), float(pm[2]))
        crash = any(i.step_index == sim.idx - 1 and i.level == "error" for i in sim.issues)
        self.tool_body.setColor((0.95, 0.15, 0.15, 1.0) if crash else (0.95, 0.75, 0.10, 1.0))
        # trail (incremental; rebuilt when the simulation went backwards)
        if len(sim.trail) < self._trail_n:
            self._rapid, self._feed, self._trail_n = [], [], 0
        for a, b, kind, ln in sim.trail[self._trail_n:]:
            (self._rapid if kind == "rapid" else self._feed).extend([self._map(a), self._map(b)])
        self._trail_n = len(sim.trail)
        empty = np.zeros((0, 3), dtype=np.float32)
        self.trail_rapid.setData(pos=np.asarray(self._rapid, dtype=np.float32) if self._rapid else empty)
        self.trail_feed.setData(pos=np.asarray(self._feed, dtype=np.float32) if self._feed else empty)
        self.trail_rapid.setVisible(self._show["trail"])
        self.trail_feed.setVisible(self._show["trail"])
        self._frame += 1
        if self.stock_item is not None and (full or self._frame % 4 == 0 or not self._timer.isActive()):
            v, f, c = sim.stock_mesh()
            self.stock_item.setMeshData(vertexes=v, faces=f, vertexColors=c)
        for ax, v in zip("XYZABC", (cur.p1 if cur else sim.tool_pos)):
            self.dro[ax].setText(f"{v:+.3f}")
        if cur:
            self.lbl_state.setText(f"T{cur.tool} S{cur.rpm:g} F{cur.feed or 0:g} {cur.wcs}  [{cur.kind}]")
            self._highlight(cur.line)
        self.lbl_prog.setText(f"{sim.idx} / {len(sim.prog.steps)}")
        known = {self.issues.item(i).text() for i in range(self.issues.count())}
        for iss in sim.issues:
            txt = f"[{iss.level}] L{iss.line}: {iss.msg}"
            if txt not in known:
                it = QListWidgetItem(txt)
                it.setData(Qt.UserRole, ("step", iss.step_index))
                it.setForeground(QColor("#b91c1c" if iss.level == "error" else "#b45309"))
                self.issues.addItem(it)
        self.view.update()

    def _highlight(self, line):
        doc = self.editor.document()
        blk = doc.findBlockByLineNumber(max(0, line - 1))
        sel = QTextEdit.ExtraSelection()
        sel.format.setBackground(QColor("#fde68a"))
        sel.format.setProperty(QTextFormat.FullWidthSelection, True)
        sel.cursor = QTextCursor(blk)
        self.editor.setExtraSelections([sel])
        cur = QTextCursor(blk)
        self.editor.blockSignals(True)
        self.editor.setTextCursor(cur)
        self.editor.centerCursor()
        self.editor.blockSignals(False)

    def _set_show(self, key, v):
        self._show[key] = v
        if key == "machine":
            for it in self._items_static + self._items_tool:
                it.setVisible(v)
        elif key == "stock" and self.stock_item is not None:
            self.stock_item.setVisible(v)
        elif key == "path":
            self.full_path.setVisible(v)
        else:
            self.refresh()

    # --------------------------------------------------------------- playback
    def _ensure(self):
        if self._dirty or self.sim is None:
            self.rebuild()

    def toggle_play(self):
        self._ensure()
        if self._timer.isActive():
            self._timer.stop()
        else:
            if self.sim.done:
                self.reset()
            self._timer.start()

    def play(self):
        self._ensure()
        if not self._timer.isActive():
            self.toggle_play()

    def pause(self):
        self._timer.stop()

    def _tick(self):
        if not self.sim.step(self.speed.value()):
            self._timer.stop()
            self.refresh(full=True)
            self._finished()
            return
        self.refresh()

    def _finished(self):
        r = self.sim.report()
        self.hdr.setText(f"Finished - removed {r['removed_volume']:.0f} mm3, errors {r['errors']}, warnings {r['warnings']}")

    def step_fwd(self):
        self._ensure()
        self._timer.stop()
        self.sim.step(1)
        self.refresh(full=True)

    def step_back(self):
        self._ensure()
        self._timer.stop()
        self.sim.run_to(self.sim.idx - 1)
        self.refresh(full=True)

    def reset(self):
        self._ensure()
        self._timer.stop()
        self.sim.reset()
        self.issues.clear()
        for ln, lvl, msg in self.prog.issues:
            self.issues.addItem(QListWidgetItem(f"[{lvl}] L{ln}: {msg}"))
        self._trail_n, self._rapid, self._feed = 0, [], []
        self.refresh(full=True)

    def run_end(self):
        self._ensure()
        self._timer.stop()
        self.sim.run_all()
        self.refresh(full=True)
        self._finished()

    def run_to_cursor(self):
        self._ensure()
        ln = self.editor.textCursor().blockNumber() + 1
        idx = next((i for i, s in enumerate(self.sim.prog.steps) if s.line >= ln), len(self.sim.prog.steps))
        self._timer.stop()
        self.sim.run_to(idx + 1)
        self.refresh(full=True)

    def _goto_issue(self, item):
        kind, val = item.data(Qt.UserRole) or (None, None)
        self._ensure()
        if kind == "step":
            self.sim.run_to(val + 1)
            self.refresh(full=True)
        elif kind == "line":
            self._highlight(val)

    def verify_all(self):
        self.run_end()
        self.show_report()

    def show_report(self):
        self._ensure()
        QMessageBox.information(self, "Verification report", self.sim.report_text())

    def open_file(self):
        path, _ = QFileDialog.getOpenFileName(self, "Open G-code", "", "G-code (*.nc *.txt *.tap *.mpf *.gcode *.ngc);;All files (*)")
        if path:
            self.load_text(open(path, "r", encoding="utf-8", errors="replace").read())

    def save_file(self):
        ext = self.cam.post().get("ext", ".nc")
        path, _ = QFileDialog.getSaveFileName(self, "Save G-code", "program" + ext, "G-code (*" + ext + ");;All files (*)")
        if path:
            open(path, "w", encoding="utf-8").write(self.editor.toPlainText())
