"""Ribbon tabs + controllers for the engineering-suite workflows:
View (Mastercam-style), Assembly (CATIA-style), Machines, Toolpaths, Probing, Verify (Vericut-style), Macro Mill."""
import os
import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDialog, QHBoxLayout, QVBoxLayout, QListWidget, QListWidgetItem, QPushButton, QMessageBox, QInputDialog,
                               QFileDialog, QTreeWidgetItem)
from app.core.assembly.model import Assembly, MATE_TYPES, bbox_refs
from app.core.assembly import io as ASMIO
from app.core.cam.controller import CamController, op_schema
from app.core.cam import probing as PB
from app.core.cam.models import SCHEMAS, TITLES
from app.core.features import meshing as M
from app.ui import ribbon_kit as RK
from app.ui.dialogs import PropertyDialog, CrudDialog, F, DIALOG_QSS
from app.ui.macro_mill import MacroMillWorkspace

PALETTE = [(0.35, 0.55, 0.85, 1.0), (0.85, 0.55, 0.25, 1.0), (0.40, 0.70, 0.45, 1.0), (0.70, 0.45, 0.75, 1.0), (0.80, 0.70, 0.30, 1.0)]
SAMPLE = """%
O1000 (SOLIDMASTER DEMO - POCKET + DRILL)
G90 G17 G40 G49 G80 G21 G54
T1 M6
S4000 M3
G0 X-30 Y-20
G43 H1 Z5
G1 Z-3 F250
G1 X30 F600
G1 Y20
G1 X-30
G1 Y-20
G1 X-20 Y-10
G1 X20
G1 Y10
G1 X-20
G1 Y-10
G0 Z5
M5
T4 M6
S3000 M3
G0 X-15 Y0
G43 H4 Z10
G83 X-15 Y0 Z-12 R2 Q4 F250
X0
X15
G80
G0 Z50
M5
M30
%
"""


class ManagerDialog(QDialog):
    """generic list + action buttons (used for the operations manager and the assembly manager)"""
    def __init__(self, win, title, provider, actions):
        super().__init__(win)
        self.setWindowTitle(title)
        self.setStyleSheet(DIALOG_QSS)
        self.resize(560, 380)
        self.provider = provider
        row = QHBoxLayout(self)
        self.listw = QListWidget()
        row.addWidget(self.listw, 1)
        col = QVBoxLayout()
        for text, fn in actions:
            b = QPushButton(text)
            b.clicked.connect(lambda checked=False, f=fn: self._run(f))
            col.addWidget(b)
        close = QPushButton("Close")
        close.clicked.connect(self.accept)
        col.addStretch()
        col.addWidget(close)
        row.addLayout(col)
        self.refresh()

    def refresh(self):
        self.listw.clear()
        for label, key in self.provider():
            it = QListWidgetItem(label)
            it.setData(Qt.UserRole, key)
            self.listw.addItem(it)

    def _run(self, fn):
        it = self.listw.currentItem()
        fn(it.data(Qt.UserRole) if it else None)
        self.refresh()


# =============================================================== VIEW
def _normal_to(win):
    pl = win.active_sketch_plane or (win.sketches[-1]["plane"] if win.sketches else "Front Plane")
    win.viewport.look_at_plane(pl)


def _section(win, axis):
    if axis is None:
        win.viewport.set_section(None)
        return
    lo, hi = win.viewport.scene_bounds()
    mid = float((lo[axis] + hi[axis]) / 2)
    v, ok = QInputDialog.getDouble(win, "Section view", f"Cut plane position on {'XYZ'[axis]} (keeps lower side):", mid, -1e5, 1e5, 2)
    if ok:
        win.viewport.set_section(axis, v)


def build_view_page(win):
    vp = lambda: win.viewport
    views = [("Front", "Front"), ("Back", "Back"), ("Top", "Top"), ("Bottom", "Bottom"), ("Left", "Left"), ("Right", "Right"), ("Isometric", "Iso")]
    std = [RK.cmd_button(f"{v} view", lambda n=n: win._apply_cube_orientation(n), "fa6s.cube", "#1e40af", label=lab) for n, lab in views]
    g1 = RK.cmd_group("Standard Views", std, "◫")
    g2 = RK.cmd_group("Normal / Zoom", [
        RK.cmd_button("Normal To (sketch plane)", lambda: _normal_to(win), "fa6s.arrows-to-dot", "#0284c7", label="Normal"),
        RK.cmd_button("Zoom to Fit", lambda: vp().zoom_fit(), "fa6s.expand", "#0284c7", label="Fit"),
        RK.cmd_button("Zoom In", lambda: vp().zoom_by(0.8), "fa6s.magnifying-glass-plus", "#0284c7"),
        RK.cmd_button("Zoom Out", lambda: vp().zoom_by(1.25), "fa6s.magnifying-glass-minus", "#0284c7")], "⤢")
    styles = [(s, lambda s=s: vp().set_display_style(s)) for s in ("Shaded With Edges", "Shaded", "Hidden Lines Removed", "Hidden Lines Visible", "Wireframe")]
    g3 = RK.cmd_group("Display / Section", [
        RK.cmd_dropdown("Display Style", styles, "fa6s.circle-half-stroke", "#7e22ce", label="Style"),
        RK.cmd_dropdown("Section View", [("Section X…", lambda: _section(win, 0)), ("Section Y…", lambda: _section(win, 1)), ("Section Z…", lambda: _section(win, 2)),
                                          ("Section OFF", lambda: _section(win, None))], "fa6s.scissors", "#dc2626", label="Section")], "◐")
    vis = lambda k, label, init=True: (label, lambda v, k=k: vp().set_visibility(k, v), init)
    g4 = RK.cmd_group("Show / Hide", [
        RK.cmd_dropdown("Visibility", [vis("planes", "Planes"), vis("axes", "Axes / Origin"), vis("grid", "Grid"), vis("sketches", "Sketches"), vis("bodies", "Bodies")],
                        "fa6s.eye", "#15803d", label="Show"),
        RK.cmd_button("Move / Rotate reference planes", lambda: __import__("app.ui.feature_actions", fromlist=["x"]).plane_transform(win), "fa6s.up-down-left-right", "#ea580c", label="Planes"),
        RK.cmd_button("Save current camera as a saved view", win._save_current_view, "fa6s.camera", "#475569", label="Save View")], "👁")
    return RK.new_page([g1, g2, g3, g4])


# ============================================================ ASSEMBLY
def asm_refresh(win):
    asm = win.assembly
    asm.solve()
    items = [(m, PALETTE[i % len(PALETTE)]) for i, (c, m) in enumerate(asm.world_meshes())]
    win.viewport.sync_assembly(items)
    root = getattr(win, "asm_root", None)
    if root is None:
        root = QTreeWidgetItem(win.tree, ["⚙ Assembly1"])
        win.asm_root = root
    root.setText(0, f"⚙ {asm.name}")
    root.setData(0, Qt.UserRole, ("asm", 0))
    while root.childCount():
        root.removeChild(root.child(0))
    for c in asm.components:
        n = QTreeWidgetItem(root, [("🔒 " if c.fixed else "◩ ") + c.name + ("" if c.visible else "  (hidden)")])
        n.setData(0, Qt.UserRole, ("component", c.id))
    for m in asm.mates:
        a, b = asm.comp(m.a), asm.comp(m.b)
        n = QTreeWidgetItem(root, [f"⛓ {m.label()}  [{a.name} / {b.name}]" + ("" if m.status == "ok" else "  ⚠ conflict")])
        n.setData(0, Qt.UserRole, ("mate", m.id))
    win.tree.expandAll()


def asm_insert_part(win):
    res = [r for r in win.features.tree.results if not r.is_cut and r.mesh is not None]
    mesh = M.merge([r.mesh for r in res])
    if mesh is None:
        QMessageBox.information(win, "Insert component", "The part has no solid bodies yet. Create a Boss-Extrude (or other body) first.")
        return
    n = sum(1 for c in win.assembly.components if c.name.startswith("Part")) + 1
    lo, hi = mesh.bbox()
    # store the part re-centred on its own origin frame (keeps mates predictable)
    win.assembly.insert("Part", mesh, position=(float(hi[0] - lo[0]) * 1.4 * (len(win.assembly.components)), 0, 0) if win.assembly.components else (0, 0, 0))
    asm_refresh(win)


def asm_insert_stl(win):
    path, _ = QFileDialog.getOpenFileName(win, "Insert component (STL)", "", "STL (*.stl);;All files (*)")
    if not path:
        return
    try:
        mesh = ASMIO.load_stl(path)
    except Exception as ex:
        QMessageBox.warning(win, "STL", str(ex))
        return
    lo, hi = mesh.bbox()
    off = float(hi[0] - lo[0]) * 1.4 * len(win.assembly.components)
    win.assembly.insert(os.path.splitext(os.path.basename(path))[0], mesh, position=(off, 0, 0))
    asm_refresh(win)


def _mate_schema(win, kind):
    asm = win.assembly
    names = [c.name for c in asm.components]
    refs = list(asm.components[0].refs.keys()) if asm.components else []
    return [F("type", "Mate type", "choice", kind, MATE_TYPES), F("a", "Component A", "choice", names[0], names), F("ref_a", "Reference A", "choice", "Top face (+Z)", refs),
            F("b", "Component B (moves)", "choice", names[-1], names), F("ref_b", "Reference B", "choice", "Bottom face (-Z)", refs),
            F("value", "Distance / Offset / Angle value", "float", 0.0, (-1e5, 1e5)), F("flip", "Flip alignment", "bool", False)]


def asm_add_mate(win, kind="Coincident", mate=None):
    asm = win.assembly
    if len(asm.components) < 2:
        QMessageBox.information(win, "Mate", "Insert at least two components first.")
        return
    sc = _mate_schema(win, kind)
    init = None
    if mate:
        init = dict(type=mate.type, a=asm.comp(mate.a).name, ref_a=mate.ref_a, b=asm.comp(mate.b).name, ref_b=mate.ref_b, value=mate.value, flip=mate.flip)
    v = PropertyDialog.ask("Edit Mate" if mate else "Add Mate", sc, init, win, "Faces/axes are the bounding-box faces and centre axes of each component.")
    if not v:
        return
    a = next(c for c in asm.components if c.name == v["a"])
    b = next(c for c in asm.components if c.name == v["b"])
    try:
        if mate:
            asm.edit_mate(mate.id, type=v["type"], a=a.id, ref_a=v["ref_a"], b=b.id, ref_b=v["ref_b"], value=v["value"], flip=v["flip"])
        else:
            asm.add_mate(v["type"], a.id, v["ref_a"], b.id, v["ref_b"], v["value"], v["flip"])
    except ValueError as ex:
        QMessageBox.warning(win, "Mate", str(ex))
    asm_refresh(win)


def asm_move(win, cid):
    c = win.assembly.comp(cid)
    if not c:
        return
    sc = [F("x", "X", "float", float(c.t[0]), (-1e6, 1e6)), F("y", "Y", "float", float(c.t[1]), (-1e6, 1e6)), F("z", "Z", "float", float(c.t[2]), (-1e6, 1e6)),
          F("rx", "Rot X", "float", 0.0, (-360, 360)), F("ry", "Rot Y", "float", 0.0, (-360, 360)), F("rz", "Rot Z", "float", 0.0, (-360, 360))]
    v = PropertyDialog.ask(f"Move / Rotate {c.name}", sc, None, win, "Mates are re-solved afterwards; fixed components ignore mates.")
    if v:
        win.assembly.move_component(cid, (v["x"], v["y"], v["z"]), (v["rx"], v["ry"], v["rz"]))
        asm_refresh(win)


def asm_manager(win):
    asm = win.assembly

    def provider():
        return [(f"[Part] {'(fixed) ' if c.fixed else ''}{c.name}", ("c", c.id)) for c in asm.components] + \
               [(f"[Mate] {m.label()}  {asm.comp(m.a).name} / {asm.comp(m.b).name}  - {m.status}", ("m", m.id)) for m in asm.mates]

    def edit(k):
        if k and k[0] == "m":
            asm_add_mate(win, mate=next(m for m in asm.mates if m.id == k[1]))
        elif k:
            asm_move(win, k[1])

    def delete(k):
        if not k:
            return
        asm.delete_component(k[1]) if k[0] == "c" else asm.delete_mate(k[1])
        asm_refresh(win)

    def fix(k):
        if k and k[0] == "c":
            c = asm.comp(k[1])
            asm.set_fixed(k[1], not c.fixed)
            asm_refresh(win)

    def hide(k):
        if k and k[0] == "c":
            c = asm.comp(k[1])
            c.visible = not c.visible
            asm_refresh(win)

    def suppress(k):
        if k and k[0] == "m":
            m = next(x for x in asm.mates if x.id == k[1])
            m.suppressed = not m.suppressed
            asm_refresh(win)

    ManagerDialog(win, "Assembly Manager", provider, [("Add Mate…", lambda k: asm_add_mate(win)), ("Edit…", edit), ("Delete", delete),
                                                      ("Fix / Float", fix), ("Show / Hide", hide), ("Suppress Mate", suppress)]).exec()


def asm_tree_menu(win, item, global_pos):
    from PySide6.QtWidgets import QMenu
    kind, key = item.data(0, Qt.UserRole)
    asm = win.assembly
    menu = QMenu(win.tree)
    if kind == "component":
        acts = {menu.addAction("✥ Move / Rotate…"): lambda: asm_move(win, key), menu.addAction("🔒 Fix / Float"): lambda: (asm.set_fixed(key, not asm.comp(key).fixed), asm_refresh(win)),
                menu.addAction("👁 Show / Hide"): lambda: (setattr(asm.comp(key), "visible", not asm.comp(key).visible), asm_refresh(win)),
                menu.addAction("⛓ Add Mate…"): lambda: asm_add_mate(win), menu.addAction("🗑 Delete"): lambda: (asm.delete_component(key), asm_refresh(win))}
    elif kind == "mate":
        m = next((x for x in asm.mates if x.id == key), None)
        acts = {menu.addAction("✎ Edit Mate…"): lambda: asm_add_mate(win, mate=m), menu.addAction("⏸ Suppress / Unsuppress"): lambda: (setattr(m, "suppressed", not m.suppressed), asm_refresh(win)),
                menu.addAction("🗑 Delete"): lambda: (asm.delete_mate(key), asm_refresh(win))}
    else:
        acts = {menu.addAction("＋ Insert current Part"): lambda: asm_insert_part(win), menu.addAction("＋ Insert STL…"): lambda: asm_insert_stl(win),
                menu.addAction("⛓ Add Mate…"): lambda: asm_add_mate(win), menu.addAction("☰ Assembly Manager…"): lambda: asm_manager(win)}
    chosen = menu.exec(global_pos)
    if chosen in acts:
        acts[chosen]()


def build_assembly_page(win):
    g1 = RK.cmd_group("Components", [
        RK.cmd_button("Insert current part as component", lambda: asm_insert_part(win), "fa6s.cube", "#2563eb", label="Insert Part"),
        RK.cmd_button("Insert component from STL", lambda: asm_insert_stl(win), "fa6s.file-import", "#2563eb", label="Insert STL")], "📦")
    mates = [(f"{t} mate…", lambda t=t: asm_add_mate(win, t)) for t in MATE_TYPES]
    g2 = RK.cmd_group("Mates", [RK.cmd_dropdown("Add Mate", mates, "fa6s.link", "#7e22ce", label="Mate")], "⛓")
    g3 = RK.cmd_group("Manage", [
        RK.cmd_button("Assembly manager (add / edit / delete)", lambda: asm_manager(win), "fa6s.list-check", "#15803d", label="Manager"),
        RK.cmd_button("Re-solve mates", lambda: asm_refresh(win), "fa6s.rotate", "#0284c7", label="Solve"),
        RK.cmd_button("Zoom to assembly", lambda: win.viewport.zoom_fit(), "fa6s.expand", "#0284c7", label="Fit")], "☰")
    return RK.new_page([g1, g2, g3])


# ================================================================= CAM
def cam_changed(win):
    ws = win.workspace
    ws._dirty = True


def manage(win, coll):
    d = CrudDialog(win.cam.lib, coll, win)
    d.changed.connect(lambda: cam_changed(win))
    d.exec()


def picker(win, coll, tip, icon, color, label):
    def acts():
        lib = win.cam.lib
        out = []
        for r in lib.list(coll):
            name = r.get("name") or r.get("code")
            out.append((f"{'T%d ' % r['number'] if coll == 'tools' else ''}{name}", (lambda rid=r["id"]: (lib.set_active(coll, rid), cam_changed(win))), r["id"] == lib.active.get(coll)))
        out += [None, (f"Manage {TITLES[coll]}…", lambda: manage(win, coll))]
        return out
    return RK.cmd_dropdown(tip, [(f"Manage {TITLES[coll]}…", lambda: manage(win, coll))], icon, color, label=label, on_show=acts)


def sketch_labels(win):
    return win.features.sketch_labels() if hasattr(win, "features") else []


def add_toolpath(win, kind):
    cam = win.cam
    labels = cam.tool_labels()
    if not labels:
        QMessageBox.information(win, "Toolpath", "Add a cutting tool first (Machines > Tools).")
        return
    sk = sketch_labels(win)
    if kind in ("contour", "pocket", "drill") and not sk:
        QMessageBox.information(win, "Toolpath", "Draw and finish a sketch first (closed profile for Contour/Pocket, circles for Drill).")
        return
    v = PropertyDialog.ask(f"{kind.title()} toolpath", op_schema(kind, labels, sk), None, win, "Toolpaths stay associated with the sketch: edit the sketch and re-post.")
    if v:
        cam.add_op(kind, v, name=kind.title())
        post_program(win, show=False)


def edit_op(win, oid):
    cam = win.cam
    o = cam.get_op(oid)
    if not o:
        return
    if o["kind"] == "probe":
        kind = o["params"]["cycle"]
        v = PropertyDialog.ask(f"Edit probing - {kind}", PB.KINDS[kind], o["params"], win)
        if v:
            o["params"].update(v)
    else:
        v = PropertyDialog.ask(f"Edit {o['kind']}", op_schema(o["kind"], cam.tool_labels(), sketch_labels(win)), o["params"], win)
        if v:
            o["params"].update(v)


def ops_manager(win):
    cam = win.cam
    prov = lambda: [(f"{i + 1}. {o['name']}  -  {o['params'].get('cycle') or o['params'].get('tool', '')}  {o['params'].get('sketch', '')}", o["id"]) for i, o in enumerate(cam.ops)]

    def act(fn):
        return lambda k: (fn(k) if k is not None else None, post_program(win, show=False))

    ManagerDialog(win, "Operations Manager (toolpaths & probing)", prov, [
        ("Edit…", act(lambda k: edit_op(win, k))), ("Delete", act(cam.delete_op)), ("Move Up", act(lambda k: cam.move_op(k, -1))),
        ("Move Down", act(lambda k: cam.move_op(k, 1))), ("Regenerate + Post", lambda k: post_program(win, show=False))]).exec()


def post_program(win, show=True):
    cam = win.cam
    if not cam.ops:
        win.status_hint("No operations to post")
        return
    text = cam.post_text(os.path.splitext(os.path.basename(getattr(win, "current_file", None) or "SOLIDMASTER"))[0].upper())
    if cam.messages:
        QMessageBox.warning(win, "Post", "Some operations were skipped:\n- " + "\n- ".join(cam.messages))
    win.workspace.load_text(text)
    win.status_hint(f"G-code posted: {len(text.splitlines())} lines ({cam.post()['name']})")
    if show:
        goto_tab(win, "Macro Mill")


def add_probe(win, kind):
    v = PropertyDialog.ask(f"Probing cycle - {kind}", PB.KINDS[kind], PB.defaults(kind), win,
                           "Generates a Fanuc Macro-B cycle (G31 skip). Simulation uses a virtual feature built from the nominal size plus the 'Simulation' error fields.")
    if v:
        win.cam.add_probe(kind, v)
        post_program(win, show=False)


def goto_tab(win, tooltip):
    for i in range(win.ribbon.count()):
        if win.ribbon.tabToolTip(i) == tooltip:
            win.ribbon.setCurrentIndex(i)
            return


def save_posted(win):
    if not win.cam.ops and not win.workspace.editor.toPlainText().strip():
        return
    win.workspace.save_file()


def build_machine_page(win):
    lib_btn = lambda coll, tip, icon, color, label: RK.cmd_button(tip, lambda: manage(win, coll), icon, color, label=label)
    g1 = RK.cmd_group("Machine", [picker(win, "machines", "Active machine (mill / turn / mill-turn / multi-axis / Swiss)", "fa6s.industry", "#1e40af", "Machine"),
                                  lib_btn("machines", "Manage machines (add / edit / delete)", "fa6s.gears", "#1e40af", "Machines…")], "⚙")
    g2 = RK.cmd_group("Post / Tools", [picker(win, "posts", "Active post processor", "fa6s.file-code", "#7e22ce", "Post"), lib_btn("posts", "Manage post processors", "fa6s.file-pen", "#7e22ce", "Posts…"),
                                       picker(win, "tools", "Active cutting tool", "fa6s.screwdriver-wrench", "#15803d", "Tool"), lib_btn("tools", "Manage cutting tools", "fa6s.toolbox", "#15803d", "Tools…")], "🛠")
    g3 = RK.cmd_group("Setup", [picker(win, "stocks", "Active stock", "fa6s.cube", "#0284c7", "Stock"), lib_btn("stocks", "Stock setups", "fa6s.pen-ruler", "#0284c7", "Stock…"),
                                picker(win, "offsets", "Active work offset (G54-G59)", "fa6s.crosshairs", "#ea580c", "Offset"), lib_btn("offsets", "Work offsets G54-G59", "fa6s.location-crosshairs", "#ea580c", "Offsets…")], "⌖")
    g4 = RK.cmd_group("Analysis", [picker(win, "analysis", "Active analysis / verification setup", "fa6s.magnifying-glass-chart", "#dc2626", "Analysis"),
                                   lib_btn("analysis", "Analysis / verification setups", "fa6s.clipboard-check", "#dc2626", "Setups…")], "✔")
    return RK.new_page([g1, g2, g3, g4])


def build_toolpath_page(win):
    tp = [(f"{k.title()}…", lambda k=k: add_toolpath(win, k)) for k in ("contour", "pocket", "drill", "face")]
    g1 = RK.cmd_group("2D Toolpaths", [RK.cmd_dropdown("2D toolpaths", tp, "fa6s.route", "#1e40af", label="Toolpath"),
                                       RK.cmd_button("Contour", lambda: add_toolpath(win, "contour"), "fa6s.vector-square", "#1e40af", label="Contour"),
                                       RK.cmd_button("Pocket", lambda: add_toolpath(win, "pocket"), "fa6s.square", "#1e40af", label="Pocket"),
                                       RK.cmd_button("Drill", lambda: add_toolpath(win, "drill"), "fa6s.circle-dot", "#1e40af", label="Drill"),
                                       RK.cmd_button("Face", lambda: add_toolpath(win, "face"), "fa6s.layer-group", "#1e40af", label="Face")], "〰")
    g2 = RK.cmd_group("Manage", [RK.cmd_button("Operations manager (edit / delete / reorder)", lambda: ops_manager(win), "fa6s.list-check", "#15803d", label="Operations"),
                                 RK.cmd_button("Post: generate G-code and open in Macro Mill", lambda: post_program(win, True), "fa6s.file-code", "#7e22ce", label="Post"),
                                 RK.cmd_button("Save G-code file", lambda: save_posted(win), "fa6s.floppy-disk", "#475569", label="Save NC")], "☰")
    return RK.new_page([g1, g2])


def build_probe_page(win):
    cyc = [(f"{k}…", lambda k=k: add_probe(win, k)) for k in PB.KINDS]
    g1 = RK.cmd_group("Probe Cycles", [RK.cmd_dropdown("Probing cycles", cyc, "fa6s.bullseye", "#dc2626", label="Probe"),
                                       RK.cmd_button("Bore / Boss", lambda: add_probe(win, "Bore"), "fa6s.circle-notch", "#dc2626", label="Bore"),
                                       RK.cmd_button("Boss", lambda: add_probe(win, "Boss"), "fa6s.circle", "#dc2626", label="Boss"),
                                       RK.cmd_button("Web", lambda: add_probe(win, "Web (X)"), "fa6s.grip-lines-vertical", "#dc2626", label="Web"),
                                       RK.cmd_button("Pocket", lambda: add_probe(win, "Pocket (X)"), "fa6s.square-full", "#dc2626", label="Pocket"),
                                       RK.cmd_button("Surface / datum Z", lambda: add_probe(win, "Surface Z"), "fa6s.arrows-down-to-line", "#dc2626", label="Surface Z")], "⌖")
    g2 = RK.cmd_group("Inspection", [RK.cmd_button("Probe tool & inspection library", lambda: manage(win, "tools"), "fa6s.toolbox", "#15803d", label="Probe tool"),
                                     RK.cmd_button("Operations (edit probing parameters)", lambda: ops_manager(win), "fa6s.list-check", "#15803d", label="Edit cycles"),
                                     RK.cmd_button("Post + simulate probing", lambda: (post_program(win, False), goto_tab(win, "Verify")), "fa6s.play", "#7e22ce", label="Simulate")], "✔")
    return RK.new_page([g1, g2])


def _ensure_program(win):
    ws = win.workspace
    if not ws.editor.toPlainText().strip():
        if win.cam.ops:
            post_program(win, show=False)
        else:
            ws.load_text(SAMPLE)


def build_verify_page(win):
    ws = win.workspace
    g1 = RK.cmd_group("Simulate", [RK.cmd_button("Run full verification", lambda: (_ensure_program(win), ws.verify_all()), "fa6s.shield-halved", "#dc2626", label="Verify"),
                                   RK.cmd_button("Run / pause animation", lambda: (_ensure_program(win), ws.toggle_play()), "fa6s.play", "#15803d", label="Play"),
                                   RK.cmd_button("Reset", lambda: ws.reset(), "fa6s.backward-fast", "#475569", label="Reset")], "▶")
    g2 = RK.cmd_group("Setup", [RK.cmd_button("Analysis setups (collision, limits, resolution)", lambda: manage(win, "analysis"), "fa6s.clipboard-check", "#dc2626", label="Analysis…"),
                                RK.cmd_button("Stock setups", lambda: manage(win, "stocks"), "fa6s.cube", "#0284c7", label="Stock…"),
                                RK.cmd_button("Work offsets", lambda: manage(win, "offsets"), "fa6s.crosshairs", "#ea580c", label="Offsets…")], "⚙")
    g3 = RK.cmd_group("Results", [RK.cmd_button("Verification report", lambda: (_ensure_program(win), ws.show_report()), "fa6s.file-lines", "#7e22ce", label="Report"),
                                  RK.cmd_button("Import G-code from file", lambda: ws.open_file(), "fa6s.file-import", "#2563eb", label="Load NC")], "📄")
    return RK.new_page([g1, g2, g3])


def build_macro_page(win):
    ws = win.workspace
    g1 = RK.cmd_group("Program", [RK.cmd_button("Open G-code / macro", lambda: ws.open_file(), "fa6s.folder-open", "#2563eb", label="Open"),
                                  RK.cmd_button("Save G-code", lambda: ws.save_file(), "fa6s.floppy-disk", "#475569", label="Save"),
                                  RK.cmd_button("Post current toolpaths here", lambda: post_program(win, False), "fa6s.file-code", "#7e22ce", label="Post"),
                                  RK.cmd_button("Re-parse editor text", lambda: ws.rebuild(), "fa6s.rotate", "#0284c7", label="Parse")], "📄")
    g2 = RK.cmd_group("Step / Run", [RK.cmd_button("Reset", lambda: ws.reset(), "fa6s.backward-fast", "#475569", label="⏮"),
                                     RK.cmd_button("Step back (one block)", lambda: ws.step_back(), "fa6s.backward-step", "#475569", label="◀"),
                                     RK.cmd_button("Run / pause", lambda: ws.toggle_play(), "fa6s.play", "#15803d", label="▶"),
                                     RK.cmd_button("Step forward (one block)", lambda: ws.step_fwd(), "fa6s.forward-step", "#475569", label="⏭"),
                                     RK.cmd_button("Run to cursor line", lambda: ws.run_to_cursor(), "fa6s.arrow-right-to-bracket", "#0284c7", label="→|"),
                                     RK.cmd_button("Run to end", lambda: ws.run_end(), "fa6s.forward-fast", "#dc2626", label="⏩")], "▶")
    g3 = RK.cmd_group("Machine", [picker(win, "machines", "Active machine", "fa6s.industry", "#1e40af", "Machine"), picker(win, "tools", "Tool library", "fa6s.toolbox", "#15803d", "Tools")], "⚙")
    return RK.new_page([g1, g2, g3])


# ================================================================ install
def install_workflow_tabs(win):
    win.cam = CamController()
    win.cam.sketch_provider = lambda i: win.features.ctx.sketch(i)
    win.assembly = Assembly()
    win.asm_root = None
    win.workspace = MacroMillWorkspace(win.cam)
    pages = [("View", "👁 View", build_view_page), ("Assembly", "⛓ Assembly", build_assembly_page), ("Machines", "⚙ Machines", build_machine_page),
             ("Toolpaths", "〰 Toolpaths", build_toolpath_page), ("Probing", "⌖ Probing", build_probe_page), ("Verify", "🛡 Verify", build_verify_page),
             ("Macro Mill", "⌘ Macro Mill", build_macro_page)]
    for tip, label, builder in pages:
        try:
            idx = win.ribbon.addTab(builder(win), label)
        except Exception as ex:  # one broken page must never break start-up
            import traceback
            traceback.print_exc()
            from PySide6.QtWidgets import QWidget
            idx = win.ribbon.addTab(QWidget(), label)
        win.ribbon.setTabToolTip(idx, tip)


def attach_workflow_workspaces(win):
    win.stack.addWidget(win.workspace)


def on_workflow_tab_changed(win, tab_name):
    if win.active_sketch_plane:
        return
    ws = win.workspace
    if tab_name in ("Verify", "Macro Mill"):
        _ensure_program(win)
        win.stack.setCurrentWidget(ws)
    else:
        ws.pause()
        win.stack.setCurrentWidget(win.viewport)
