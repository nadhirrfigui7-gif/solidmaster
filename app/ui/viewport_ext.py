"""Extensions applied to ui.viewport.Viewport at start-up (monkey-patched by main_window_ext.apply_overrides):
rotated reference planes, plane-bound sketch sync for every entity type, true-profile extrusion preview,
parametric feature bodies with sharp-edge display, assembly bodies, section view, visibility toggles, zoom fit."""
import math
import numpy as np
import pyqtgraph as pg
import pyqtgraph.opengl as gl
from app.core.features import meshing as M
from app.core.sketch import geometry as G

PLANE_COLORS = {"Front Plane": (0.15, 0.45, 0.95), "Top Plane": (0.10, 0.72, 0.35), "Right Plane": (0.95, 0.45, 0.10)}
BASES = {
    "Front Plane": ((1, 0, 0), (0, 0, 1), (0, 1, 0)),
    "Top Plane": ((1, 0, 0), (0, 1, 0), (0, 0, 1)),
    "Right Plane": ((0, 1, 0), (0, 0, 1), (1, 0, 0)),
}


def _key(name):
    n = (name or "Front Plane").lower()
    return "Top Plane" if "top" in n else "Right Plane" if "right" in n else "Front Plane"


def euler_matrix(rx, ry, rz):
    rx, ry, rz = map(math.radians, (rx, ry, rz))
    cx, sx, cy, sy, cz, sz = math.cos(rx), math.sin(rx), math.cos(ry), math.sin(ry), math.cos(rz), math.sin(rz)
    mx = np.array([[1, 0, 0], [0, cx, -sx], [0, sx, cx]])
    my = np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]])
    mz = np.array([[cz, -sz, 0], [sz, cz, 0], [0, 0, 1]])
    return mz @ my @ mx


def feature_edges(v, f, ang=30.0):
    v = np.asarray(v, dtype=np.float64)
    f = np.asarray(f)
    if len(f) == 0:
        return np.zeros((0, 3), dtype=np.float32)
    tri = v[f]
    n = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    n /= (np.linalg.norm(n, axis=1, keepdims=True) + 1e-12)
    e = np.vstack([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]])
    fi = np.tile(np.arange(len(f)), 3)
    srt = np.sort(e, axis=1)
    keys = srt[:, 0].astype(np.int64) * (len(v) + 1) + srt[:, 1]
    order = np.argsort(keys, kind="stable")
    ks, fs, es = keys[order], fi[order], srt[order]
    pair = np.nonzero(ks[1:] == ks[:-1])[0]
    dots = (n[fs[pair]] * n[fs[pair + 1]]).sum(axis=1)
    sharp = pair[dots < math.cos(math.radians(ang))]
    inpair = np.zeros(len(ks), dtype=bool)
    inpair[pair] = True
    inpair[pair + 1] = True
    sel = np.concatenate([sharp, np.nonzero(~inpair)[0]])
    return v[es[sel]].reshape(-1, 3).astype(np.float32)


# ---------------------------------------------------------------- planes
def _plane_basis(self, plane_name):
    k = _key(plane_name)
    off = np.asarray(self._plane_offsets.get(k, np.zeros(3)), dtype=np.float32)
    u, v, n = [np.array(a, dtype=np.float32) for a in BASES[k]]
    ang = getattr(self, "_plane_rot", {}).get(k)
    if ang is not None and any(abs(a) > 1e-9 for a in ang):
        R = euler_matrix(*ang).astype(np.float32)
        u, v, n = R @ u, R @ v, R @ n
    return off, u, v, n


def rotate_plane(self, plane_name, rx, ry, rz, absolute=False):
    if not hasattr(self, "_plane_rot"):
        self._plane_rot = {}
    k = _key(plane_name)
    cur = np.asarray(self._plane_rot.get(k, [0.0, 0.0, 0.0]), dtype=float)
    self._plane_rot[k] = (np.array([rx, ry, rz], dtype=float) if absolute else cur + np.array([rx, ry, rz], dtype=float)).tolist()
    self._active_plane_name = k
    self._build_reference_planes()
    if getattr(self, "_last_sketches", None):
        self.sync_all_sketches(self._last_sketches)
    self.view.update()


def _build_reference_planes(self):
    for item in self._plane_items:
        try:
            self.view.removeItem(item)
        except Exception:
            pass
    self._plane_items.clear()
    half = 42.0
    alpha = 0.72 if self._plane_select_mode else 0.14
    faces = np.array([[0, 1, 2], [0, 2, 3]], dtype=np.int32)
    self._plane_specs = []
    for name in ("Front Plane", "Top Plane", "Right Plane"):
        off, u, v, _ = self._plane_basis(name)
        pts = np.array([off - half * u - half * v, off + half * u - half * v, off + half * u + half * v, off - half * u + half * v], dtype=np.float32)
        rgb = PLANE_COLORS[name]
        a = min(0.88, alpha + 0.10) if (self._active_plane_name == name and not self._plane_select_mode) else alpha
        rgba = (rgb[0], rgb[1], rgb[2], a)
        self._plane_specs.append((name, pts, rgba))
        m = gl.GLMeshItem(vertexes=pts, faces=faces, vertexColors=np.tile(np.array([rgba], dtype=np.float32), (4, 1)),
                          smooth=False, drawEdges=True, edgeColor=(rgb[0], rgb[1], rgb[2], 0.9))
        m.setGLOptions("translucent")
        m.setVisible(getattr(self, "_vis", {}).get("planes", True))
        self.view.addItem(m)
        self._plane_items.append(m)
    self._update_central_axis(getattr(self, "_dragging_plane", None) or getattr(self, "_active_plane_name", None))
    self.view.update()


def look_at_plane(self, plane_name):
    k = _key(plane_name)
    ang = getattr(self, "_plane_rot", {}).get(k)
    if ang is not None and any(abs(a) > 1e-9 for a in ang):
        _, _, _, n = self._plane_basis(k)
        n = -n if k == "Front Plane" else n
        el = math.degrees(math.asin(max(-1.0, min(1.0, float(n[2])))))
        az = math.degrees(math.atan2(float(n[1]), float(n[0])))
        self.view.setCameraPosition(elevation=max(-89.9, min(89.9, el)), azimuth=az)
    elif k == "Front Plane":
        self.view.setCameraPosition(elevation=0.0, azimuth=-90.0)
    elif k == "Top Plane":
        self.view.setCameraPosition(elevation=89.9, azimuth=-90.0)
    else:
        self.view.setCameraPosition(elevation=0.0, azimuth=0.0)
    self.view.update()


# ---------------------------------------------------------------- sketches
def _append_sketch_entities_to_plane(self, entities, plane_name):
    plane_key = plane_name if plane_name in self._plane_bound_meshes else "Front Plane"
    vis = getattr(self, "_vis", {}).get("sketches", True)
    for ent in entities or []:
        if ent.get("is_construction") or ent["type"] in ("text", "point"):
            continue
        pl = G.entity_polyline(ent)
        if len(pl) < 2:
            continue
        pts3 = self._transform_points_for_plane(np.asarray(pl, dtype=np.float32), plane_name, z_offset=0.05)
        item = gl.GLLinePlotItem(pos=pts3, color=(0.10, 0.35, 0.90, 1.0), width=3.0, antialias=True)
        item.setVisible(vis)
        self.view.addItem(item)
        self._sketch_3d_items.append(item)
        self._plane_bound_meshes[plane_key].append(item)


# ---------------------------------------------------------------- bodies
def _gl_mesh(verts, faces, rgba, translucent=False, edges=True, section=None):
    v = np.asarray(verts, dtype=np.float32)
    f = np.asarray(faces, dtype=np.int32)
    if section is not None and len(f):
        ax, pos = section
        keep = v[f][:, :, ax].mean(axis=1) <= pos
        f = f[keep]
    if len(f) == 0:
        return []
    items = []
    m = gl.GLMeshItem(vertexes=v, faces=f, smooth=False, shader="shaded", color=tuple(rgba), drawEdges=False)
    m.setGLOptions("translucent" if (translucent or rgba[3] < 0.99) else "opaque")
    items.append(m)
    if edges:
        seg = feature_edges(v, f)
        if len(seg):
            ln = gl.GLLinePlotItem(pos=seg, mode="lines", color=(0.05, 0.08, 0.15, 0.95), width=1.4, antialias=True)
            items.append(ln)
    return items


def _build_extrude_mesh(self, depth, plane_name, profile_xy, rgba, translucent):
    from app.core.features import profiles as PR
    profs = getattr(self, "_profiles", None)
    if not profs:
        if profile_xy is None or len(profile_xy) < 3:
            return None
        profs = [PR.Profile(profile_xy)]
    mesh = M.extrude(profs, lambda uv, n: self.plane_to_world(uv[:, 0], uv[:, 1], np.full(len(uv), float(n), dtype=np.float32), plane_name), abs(depth))
    if mesh is None:
        return None
    if depth < 0:
        _, _, _, n = self._plane_basis(plane_name)
        mesh = mesh.transformed(None, -n * abs(depth))
    it = gl.GLMeshItem(vertexes=mesh.verts, faces=mesh.faces, smooth=False, shader="shaded", color=tuple(rgba), drawEdges=False)
    it.setGLOptions("translucent" if translucent else "opaque")
    return it


def plane_world_fn(self, plane_name):
    return lambda uv, n: self.plane_to_world(np.asarray(uv)[:, 0], np.asarray(uv)[:, 1], np.full(len(uv), float(n), dtype=np.float32), plane_name)


def plane_frame(self, plane_name):
    off, u, v, n = self._plane_basis(plane_name)
    return off.astype(float), u.astype(float), v.astype(float), n.astype(float)


def set_preview_mesh(self, mesh, rgba=(0.92, 0.78, 0.20, 0.5)):
    self.clear_extrusion_preview()
    if mesh is None:
        return
    it = gl.GLMeshItem(vertexes=mesh.verts, faces=mesh.faces, smooth=False, shader="shaded", color=tuple(rgba), drawEdges=False)
    it.setGLOptions("translucent")
    self.view.addItem(it)
    self._preview_item = it
    self.view.update()


def sync_features(self, results):
    """results: list of features.tree.Result"""
    self._feature_results = list(results or [])
    self._rebuild_feature_items()


def _rebuild_feature_items(self):
    for it in getattr(self, "_feature_items", []):
        try:
            self.view.removeItem(it)
        except Exception:
            pass
    self._feature_items = []
    style = getattr(self, "_display_style", "Shaded With Edges")
    edges = "Edges" in style or "Wireframe" in style or "Hidden" in style
    sec = getattr(self, "_section", None)
    vis = getattr(self, "_vis", {}).get("bodies", True)
    for r in getattr(self, "_feature_results", []):
        if r.mesh is None:
            continue
        rgba = r.rgba
        if "Wireframe" in style:
            rgba = (rgba[0], rgba[1], rgba[2], 0.25)
        for it in _gl_mesh(r.mesh.verts, r.mesh.faces, rgba, translucent=r.is_cut, edges=edges, section=sec):
            it.setVisible(vis)
            self.view.addItem(it)
            self._feature_items.append(it)
    self.view.update()


def set_display_style(self, style_name):
    self._display_style = style_name
    self._rebuild_feature_items()
    self._rebuild_assembly_items()


def set_section(self, axis=None, pos=0.0):
    """axis: 0/1/2 or None (off). Keeps faces whose centroid is on the low side of `pos`."""
    self._section = None if axis is None else (int(axis), float(pos))
    self._rebuild_feature_items()
    self._rebuild_assembly_items()


def sync_assembly(self, items):
    """items: list of (Mesh, rgba)"""
    self._assembly_data = list(items or [])
    self._rebuild_assembly_items()


def _rebuild_assembly_items(self):
    for it in getattr(self, "_asm_items", []):
        try:
            self.view.removeItem(it)
        except Exception:
            pass
    self._asm_items = []
    sec = getattr(self, "_section", None)
    for mesh, rgba in getattr(self, "_assembly_data", []):
        for it in _gl_mesh(mesh.verts, mesh.faces, rgba, edges=True, section=sec):
            self.view.addItem(it)
            self._asm_items.append(it)
    self.view.update()


def set_visibility(self, kind, flag):
    if not hasattr(self, "_vis"):
        self._vis = {}
    self._vis[kind] = bool(flag)
    groups = {"planes": getattr(self, "_plane_items", []), "sketches": getattr(self, "_sketch_3d_items", []),
              "bodies": getattr(self, "_feature_items", []) + getattr(self, "_3d_items", []) + getattr(self, "_asm_items", []),
              "axes": [self.axis_item] if getattr(self, "axis_item", None) is not None else [],
              "grid": [self.grid] if getattr(self, "grid", None) is not None else []}
    for it in groups.get(kind, []):
        try:
            it.setVisible(bool(flag))
        except Exception:
            pass
    self.view.update()


def scene_bounds(self):
    pts = []
    for r in getattr(self, "_feature_results", []):
        if r.mesh is not None:
            lo, hi = r.mesh.bbox()
            pts += [lo, hi]
    for mesh, _ in getattr(self, "_assembly_data", []):
        lo, hi = mesh.bbox()
        pts += [lo, hi]
    for m in getattr(self, "_3d_items", []):
        try:
            v = m.opts["meshdata"].vertexes() if m.opts.get("meshdata") is not None else None
            if v is not None:
                pts += [v.min(axis=0), v.max(axis=0)]
        except Exception:
            pass
    if not pts:
        return np.array([-50.0, -50.0, -50.0]), np.array([50.0, 50.0, 50.0])
    a = np.vstack(pts).astype(float)
    return a.min(axis=0), a.max(axis=0)


def zoom_fit(self):
    lo, hi = self.scene_bounds()
    c = (lo + hi) / 2
    size = float(np.linalg.norm(hi - lo)) or 100.0
    self.view.setCameraPosition(pos=pg.Vector(float(c[0]), float(c[1]), float(c[2])), distance=max(40.0, size * 1.6))
    self.view.update()


def camera_px_per_mm(self):
    d = float(self.view.opts.get("distance", 180.0))
    fov = math.radians(float(self.view.opts.get("fov", 60.0)))
    return max(0.05, self.view.height() / (2.0 * d * math.tan(fov / 2.0)))


def zoom_by(self, factor):
    d = float(self.view.opts.get("distance", 180.0)) * float(factor)
    self.view.setCameraPosition(distance=max(8.0, min(5000.0, d)))
    self.view.update()


def apply(Viewport):
    for fn in (_plane_basis, rotate_plane, _build_reference_planes, look_at_plane, _append_sketch_entities_to_plane,
               _build_extrude_mesh, set_preview_mesh, plane_world_fn, plane_frame, sync_features, _rebuild_feature_items, set_display_style,
               set_section, sync_assembly, _rebuild_assembly_items, set_visibility, scene_bounds, zoom_fit, camera_px_per_mm, zoom_by):
        setattr(Viewport, fn.__name__, fn)
