"""UI glue for parametric features: FeatureController (tree <-> FeatureManager <-> viewport), dialogs, extrude panel,
true-profile extraction from the active sketch, plane move/rotate, centre of mass."""
import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QTreeWidgetItem, QMessageBox, QInputDialog, QMenu, QGroupBox, QVBoxLayout, QDoubleSpinBox, QLabel)
from app.core.features.tree import FeatureTree, BuildContext, Feature, NEEDS_KERNEL
from app.core.features import profiles as PR, meshing as M
from app.ui.dialogs import PropertyDialog, F

PLANES = ["Front Plane", "Top Plane", "Right Plane"]
ICONS = {"extrude": "🧊", "revolve": "↻", "sweep": "〰", "loft": "◭", "rib": "▥", "hole": "◎", "linear_pattern": "▦", "circular_pattern": "✺",
         "mirror": "⇋"}
TITLES = {"extrude": "Boss-Extrude", "revolve": "Revolve", "sweep": "Sweep", "loft": "Loft", "rib": "Rib", "hole": "Hole Wizard",
          "linear_pattern": "Linear Pattern", "circular_pattern": "Circular Pattern", "mirror": "Mirror"}


def _sk_index(label):
    return int(str(label).replace("Sketch", "")) - 1


class _Ctx(BuildContext):
    def __init__(self, win):
        self.win = win

    def sketch(self, i):
        w = self.win
        if i < 0 or i >= len(w.sketches):
            return None
        sk = w.sketches[i]
        if w.active_sketch_plane and i == w.current_sketch_index:
            return {"plane": sk["plane"], "items": list(w.sketch_manager.entities)}
        return sk

    def to_world(self, plane):
        return self.win.viewport.plane_world_fn(plane)

    def plane_frame(self, plane):
        return self.win.viewport.plane_frame(plane)


class FeatureController:
    def __init__(self, win):
        self.win, self.tree, self.ctx, self.nodes = win, FeatureTree(), _Ctx(win), {}

    # --------------------------------------------------------- sketch helpers
    def sketch_labels(self, need_profile=False):
        out = []
        for i in range(len(self.win.sketches)):
            sk = self.ctx.sketch(i)
            if not sk or not sk["items"]:
                continue
            if need_profile and not PR.extract_profiles(sk["items"])[0]:
                continue
            out.append(f"Sketch{i + 1}")
        return out

    def feature_labels(self):
        return [f.name for f in self.tree.features if f.kind not in ("fillet3d", "chamfer3d", "shell", "draft")]

    # ------------------------------------------------------------- schemas
    def schema(self, kind, cut_default=False):
        sk = self.sketch_labels()
        skp = self.sketch_labels(True) or sk
        feats = self.feature_labels()
        last = lambda L: L[-1] if L else ""
        cut = F("cut", "Cut (remove material)", "bool", cut_default)
        if kind == "extrude":
            return [F("sketch", "Sketch", "choice", last(skp), skp), F("end", "End condition", "choice", "Blind", ["Blind", "Through All", "Mid Plane"]),
                    F("depth", "Depth", "float", 20.0, (0.01, 1e5)), F("reverse", "Reverse direction", "bool", False),
                    F("draft", "Draft angle (deg)", "float", 0.0, (0, 45)), cut]
        if kind == "revolve":
            return [F("sketch", "Sketch (closed profile)", "choice", last(skp), skp),
                    F("axis", "Axis", "choice", "Auto", ["Auto", "Centerline", "X Axis", "Y Axis"]), F("angle", "Angle (deg)", "float", 360.0, (1, 360)), cut]
        if kind == "sweep":
            return [F("sketch", "Profile sketch", "choice", last(skp), skp), F("path_sketch", "Path sketch", "choice", sk[0] if sk else "", sk), cut]
        if kind == "loft":
            return [F("s1", "Profile 1", "choice", skp[0] if skp else "", skp), F("s2", "Profile 2", "choice", last(skp), skp),
                    F("s3", "Profile 3 (optional)", "choice", "(none)", ["(none)"] + skp), cut]
        if kind == "rib":
            return [F("sketch", "Sketch (open line)", "choice", last(sk), sk), F("thickness", "Thickness", "float", 3.0, (0.01, 1000)),
                    F("depth", "Height", "float", 10.0, (0.01, 1e5))]
        if kind == "hole":
            return [F("plane", "Plane", "choice", "Top Plane", PLANES), F("x", "X", "float", 0.0, (-1e5, 1e5)), F("y", "Y", "float", 0.0, (-1e5, 1e5)),
                    F("diameter", "Diameter", "float", 8.0, (0.01, 1e4)), F("depth", "Depth", "float", 10.0, (0.01, 1e5)), F("reverse", "Reverse (into -normal)", "bool", True)]
        if kind == "linear_pattern":
            return [F("target", "Feature to pattern", "choice", last(feats), feats), F("plane", "Direction reference plane", "choice", "Top Plane", PLANES),
                    F("direction", "Direction", "choice", "U", ["U", "V", "N"]), F("spacing", "Spacing", "float", 30.0, (0.01, 1e5)), F("count", "Instances", "int", 3, (2, 500))]
        if kind == "circular_pattern":
            return [F("target", "Feature to pattern", "choice", last(feats), feats), F("plane", "Axis: normal of plane", "choice", "Top Plane", PLANES),
                    F("cx", "Axis X offset", "float", 0.0, (-1e5, 1e5)), F("cy", "Axis Y offset", "float", 0.0, (-1e5, 1e5)),
                    F("count", "Instances", "int", 6, (2, 500)), F("angle", "Total angle", "float", 360.0, (1, 360))]
        if kind == "mirror":
            return [F("target", "Feature to mirror", "choice", last(feats), feats), F("plane", "Mirror plane", "choice", "Right Plane", PLANES)]
        return []

    def _to_params(self, kind, v):
        p = dict(v)
        for k in ("sketch", "path_sketch"):
            if k in p:
                p[k] = _sk_index(p[k])
        if kind == "loft":
            p["sketches"] = [_sk_index(v[k]) for k in ("s1", "s2", "s3") if v.get(k) and v[k] != "(none)"]
            for k in ("s1", "s2", "s3"):
                p.pop(k, None)
        if kind == "extrude":
            p["mid"] = v.get("end") == "Mid Plane"
        if "target" in p:
            f = next((x for x in self.tree.features if x.name == p["target"]), None)
            p["target"] = f.id if f else None
        return p

    def _from_params(self, kind, p):
        v = dict(p)
        for k in ("sketch", "path_sketch"):
            if k in v:
                v[k] = f"Sketch{v[k] + 1}"
        if kind == "loft":
            s = [f"Sketch{i + 1}" for i in v.get("sketches", [])] + ["(none)"] * 3
            v.update(s1=s[0], s2=s[1], s3=s[2])
        if "target" in v:
            f = self.tree.get(v["target"])
            v["target"] = f.name if f else ""
        return v

    # --------------------------------------------------------------- actions
    def create(self, kind, cut=False, title=None):
        w = self.win
        if kind in ("extrude", "revolve", "sweep", "loft", "rib") and not self.sketch_labels():
            QMessageBox.information(w, "Feature", "Draw and finish (Exit Sketch) a sketch first.")
            return None
        if kind in ("linear_pattern", "circular_pattern", "mirror") and not self.feature_labels():
            QMessageBox.information(w, "Feature", "Create a body feature first.")
            return None
        sc = self.schema(kind, cut)
        vals = PropertyDialog.ask(title or TITLES.get(kind, kind), sc, None, w)
        if vals is None:
            return None
        return self.add(kind, self._to_params(kind, vals))

    def add(self, kind, params):
        f = self.tree.add(kind, params)
        node = QTreeWidgetItem(self.win.part, [f"{ICONS.get(kind, '◆')} {f.name}"])
        node.setData(0, Qt.UserRole, ("feature", f.id))
        node.setToolTip(0, f.name)
        self.nodes[f.id] = node
        self.win.tree.expandAll()
        self.win.history_list.addItem(f"{f.name}")
        self.win.history_list.scrollToBottom()
        from app.ui.main_window import SimpleUndoCommand
        self.win.undo_stack.push(SimpleUndoCommand(f.name, on_undo=lambda fid=f.id: self.delete(fid, from_undo=True)))
        self.rebuild()
        return f

    def edit(self, fid):
        f = self.tree.get(fid)
        if not f:
            return
        sc = self.schema(f.kind, bool(f.params.get("cut")))
        vals = PropertyDialog.ask(f"Edit {f.name}", sc, self._from_params(f.kind, f.params), self.win)
        if vals is not None:
            f.params.update(self._to_params(f.kind, vals))
            self.rebuild()

    def delete(self, fid, from_undo=False):
        dead = self.tree.delete(fid)
        for d in dead:
            node = self.nodes.pop(d, None)
            if node is not None:
                self.win.part.removeChild(node)
        self.rebuild()

    def delete_last(self):
        if self.tree.features:
            self.delete(self.tree.features[-1].id)

    def suppress(self, fid):
        f = self.tree.get(fid)
        if f:
            f.suppressed = not f.suppressed
            self.rebuild()

    def rename(self, fid):
        f = self.tree.get(fid)
        if f:
            t, ok = QInputDialog.getText(self.win, "Rename feature", "Name:", text=f.name)
            if ok and t.strip():
                self.tree.rename(fid, t.strip())
                self.rebuild()

    def move(self, fid, delta):
        self.tree.move(fid, delta)
        order = [f.id for f in self.tree.features]
        part = self.win.part
        feat_items = [self.nodes[i] for i in order if i in self.nodes]
        for it in feat_items:
            part.removeChild(it)
        for it in feat_items:
            part.addChild(it)
        self.rebuild()

    def rebuild(self):
        w = self.win
        results = self.tree.rebuild(self.ctx)
        w.viewport.sync_features(results)
        for f in self.tree.features:
            node = self.nodes.get(f.id)
            if node is None:
                continue
            bad = f.status not in ("ok", "suppressed")
            node.setText(0, f"{ICONS.get(f.kind, '◆')} {f.name}" + ("   ⚠" if bad else "   (suppressed)" if f.suppressed else ""))
            node.setToolTip(0, f.name + ("" if f.status == "ok" else f"  -  {f.status}"))
        st = self.tree.stats()
        w.solid_bodies_node.setText(0, f"🧊 Solid Bodies({st['bodies']})")
        w.status_hint(f"Boss volume {st['boss_volume']:.1f} mm3 | cut volume {st['cut_volume']:.1f} mm3 (cuts are shown, not boolean-subtracted)")

    def preview(self, kind, params, rgba):
        f = Feature(0, kind, "preview", params)
        try:
            meshes = self.tree._build(f, self.ctx, {})
            self.win.viewport.set_preview_mesh(M.merge([m for m, _ in meshes]), rgba)
        except Exception as ex:
            self.win.viewport.set_preview_mesh(None, rgba)
            self.win.logic_badge.setToolTip(str(ex))

    def export(self):
        return self.tree.export()

    def load(self, data):
        for n in list(self.nodes.values()):
            self.win.part.removeChild(n)
        self.nodes.clear()
        self.tree.load(data)
        for f in self.tree.features:
            node = QTreeWidgetItem(self.win.part, [f"{ICONS.get(f.kind, '◆')} {f.name}"])
            node.setData(0, Qt.UserRole, ("feature", f.id))
            self.nodes[f.id] = node
        self.win.tree.expandAll()
        self.rebuild()

    def selected_id(self):
        it = self.win.tree.currentItem()
        d = it.data(0, Qt.UserRole) if it else None
        return d[1] if d and d[0] == "feature" else None


def center_of_mass(results):
    tot, acc = 0.0, np.zeros(3)
    for r in results:
        if r.is_cut or r.mesh is None:
            continue
        v, f = r.mesh.verts.astype(float), r.mesh.faces
        a, b, c = v[f[:, 0]], v[f[:, 1]], v[f[:, 2]]
        vol = np.einsum("ij,ij->i", a, np.cross(b, c)) / 6.0
        tot += vol.sum()
        acc += (vol[:, None] * (a + b + c) / 4.0).sum(axis=0)
    return (acc / tot, abs(tot)) if abs(tot) > 1e-9 else (None, 0.0)


def plane_transform(win):
    sc = [F("plane", "Reference plane", "choice", win.active_sketch_plane or "Front Plane", PLANES),
          F("dx", "Move X", "float", 0.0, (-1e5, 1e5)), F("dy", "Move Y", "float", 0.0, (-1e5, 1e5)), F("dz", "Move Z", "float", 0.0, (-1e5, 1e5)),
          F("rx", "Rotate about X (deg)", "float", 0.0, (-360, 360)), F("ry", "Rotate about Y (deg)", "float", 0.0, (-360, 360)),
          F("rz", "Rotate about Z (deg)", "float", 0.0, (-360, 360)), F("reset", "Reset plane to default", "bool", False)]
    v = PropertyDialog.ask("Reference Plane - Move / Rotate", sc, None, win,
                           "Sketches and features bound to the plane follow it (parametric rebuild).")
    if not v:
        return
    vp = win.viewport
    if v["reset"]:
        vp._plane_offsets[v["plane"]] = np.zeros(3, dtype=np.float32)
        vp.rotate_plane(v["plane"], 0, 0, 0, absolute=True)
    else:
        if any(v[k] for k in ("dx", "dy", "dz")):
            vp.move_plane(v["plane"], v["dx"], v["dy"], v["dz"])
        if any(v[k] for k in ("rx", "ry", "rz")):
            vp.rotate_plane(v["plane"], v["rx"], v["ry"], v["rz"])
    vp.sync_all_sketches(win.sketches)
    win.features.rebuild()


def handle_feature(win, name):
    """returns True when the request was fully handled here"""
    ctl = win.features
    n = name.lower()
    if n in ("extrude boss", "extrude cut"):
        open_extrude(win, name)
    elif n.startswith("revolve"):
        ctl.create("revolve", "cut" in n, "Revolved Cut" if "cut" in n else "Revolved Boss/Base")
    elif n.startswith("sweep"):
        ctl.create("sweep", "cut" in n, "Swept Cut" if "cut" in n else "Swept Boss/Base")
    elif n.startswith("loft"):
        ctl.create("loft", "cut" in n, "Lofted Cut" if "cut" in n else "Lofted Boss/Base")
    elif n == "rib":
        ctl.create("rib")
    elif n == "hole wizard":
        ctl.create("hole")
    elif n == "linear pattern":
        ctl.create("linear_pattern")
    elif n == "circular pattern":
        ctl.create("circular_pattern")
    elif n == "mirror feature":
        ctl.create("mirror")
    elif n in ("ref plane", "plane"):
        plane_transform(win)
    elif n in ("ref axis", "coord system"):
        pl, ok = QInputDialog.getItem(win, "Reference geometry", "Show axes triad at plane:", PLANES, 0, False)
        if ok:
            win.viewport.set_active_plane(pl)
            win.history_list.addItem(f"{'Axis' if n == 'ref axis' else 'Coordinate System'} @ {pl}")
    elif n == "center of mass":
        c, vol = center_of_mass(win.features.tree.results)
        QMessageBox.information(win, "Center of Mass", "No solid bodies yet." if c is None else
                                f"Centre of mass: X {c[0]:.3f}  Y {c[1]:.3f}  Z {c[2]:.3f}\nVolume: {vol:.2f} mm3")
    elif n in ("3d fillet", "3d chamfer", "shell"):
        QMessageBox.information(win, name, f"{name} on arbitrary solids needs a B-rep kernel (OpenCASCADE / CadQuery), which is not bundled yet.\n\n"
                                "Available now: sketch Fillet/Chamfer (2D) before extruding, and the Draft angle in the Extrude panel.")
    elif n == "draft":
        QMessageBox.information(win, "Draft", "Use 'Draft angle' in the Boss-Extrude panel. Face drafts on existing solids need a B-rep kernel.")
    else:
        return False
    return True


# ---------------------------------------------------------------- extrude panel
def open_extrude(win, name):
    ctl = win.features
    valid = [i for i in range(len(win.sketches)) if PR.extract_profiles((ctl.ctx.sketch(i) or {"items": []})["items"])[0]]
    if not valid:
        QMessageBox.information(win, name, "No closed sketch profile found. Finish a sketch with a closed contour first.")
        return
    win._pending_feature_name = name
    win._ext_sketch_map = valid
    win._ext_reverse = False
    win.list_contours.blockSignals(True)
    win.list_contours.clear()
    for i in valid:
        win.list_contours.addItem(f"Sketch{i + 1}-Contour<1>")
    win.list_contours.setCurrentRow(len(valid) - 1)
    win.list_contours.blockSignals(False)
    win.left_stack.setCurrentIndex(3)
    win.extrude_confirm_bar.show()
    win._position_viewport_overlays()
    win._apply_cube_orientation("Isometric")
    update_extrude_preview(win)


def extrude_params(win):
    row = max(0, win.list_contours.currentRow())
    cond = win.combo_ext_cond.currentText()
    return dict(sketch=win._ext_sketch_map[min(row, len(win._ext_sketch_map) - 1)], end="Through All" if cond == "Through All" else "Blind",
                mid=cond == "Mid Plane", depth=float(win.spin_ext_depth.value()), reverse=bool(win._ext_reverse),
                draft=float(win.spin_ext_draft.value()) if hasattr(win, "spin_ext_draft") else 0.0, cut="Cut" in (win._pending_feature_name or ""))


def update_extrude_preview(win):
    if not getattr(win, "_ext_sketch_map", None):
        return
    p = extrude_params(win)
    win.features.preview("extrude", p, (0.88, 0.25, 0.25, 0.45) if p["cut"] else (0.92, 0.78, 0.20, 0.50))


def confirm_extrude(win):
    if not getattr(win, "_ext_sketch_map", None):
        return
    win.viewport.clear_extrusion_preview()
    win.features.add("extrude", extrude_params(win))
    win.extrude_confirm_bar.hide()
    win.left_stack.setCurrentIndex(0)
    win._ext_sketch_map = None


def cancel_extrude(win):
    win.viewport.clear_extrusion_preview()
    win.extrude_confirm_bar.hide()
    win.left_stack.setCurrentIndex(0)
    win._ext_sketch_map = None


def reverse_extrude(win):
    win._ext_reverse = not getattr(win, "_ext_reverse", False)
    update_extrude_preview(win)


def install_extrude_ui(win):
    """adds the draft-angle field to the existing Boss-Extrude panel and wires live preview"""
    grp = QGroupBox("⧉ Draft")
    grp.setStyleSheet("QGroupBox { font-size: 9px; font-weight: bold; border: 1px solid #cbd5e1; border-radius: 3px; margin-top: 6px; padding-top: 8px; }")
    lay = QVBoxLayout(grp)
    lay.setContentsMargins(4, 2, 4, 4)
    win.spin_ext_draft = QDoubleSpinBox()
    win.spin_ext_draft.setRange(0.0, 45.0)
    win.spin_ext_draft.setSuffix(" deg")
    win.spin_ext_draft.setStyleSheet("font-size: 10px; background: #e0f2fe;")
    win.spin_ext_draft.valueChanged.connect(lambda _: update_extrude_preview(win))
    lay.addWidget(win.spin_ext_draft)
    pl = win.extrude_page.layout()
    pl.insertWidget(max(0, pl.count() - 1), grp)
    win.list_contours.currentRowChanged.connect(lambda _: update_extrude_preview(win))


# ----------------------------------------------------- profile extraction overrides
def _active_entities(win):
    if win.active_sketch_plane or not win.sketches:
        return list(win.sketch_manager.entities)
    return list(win.sketches[-1].get("items") or [])


def extract_sketch_profile_xy(win):
    profs, _ = PR.extract_profiles(_active_entities(win))
    win.viewport._profiles = profs
    if not profs:
        return None
    big = max(profs, key=lambda p: abs(PR.area(p.outer)))
    return [list(p) for p in big.outer]


def refresh_shaded_contours(win):
    prof = extract_sketch_profile_xy(win)
    if prof:
        win._last_profile_xy = prof
    win.viewport.update_shaded_contours([prof] if prof else [], plane_name=win.active_sketch_plane or "Front Plane")


def apply_offset_value(win, offset_val):
    if not win.active_sketch_plane:
        return
    sign = -1.0 if win._offset_reverse else 1.0
    ids = win.sketch_overlay.target_ids()
    if win.sketch_manager.offset_ids(ids, sign * float(offset_val)):
        win.sketch_overlay.created("offset", f"Offset {sign * offset_val:+.1f}")
