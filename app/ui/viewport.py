from PySide6.QtWidgets import QWidget, QVBoxLayout
from PySide6.QtCore import Signal, Qt, QEvent
import pyqtgraph.opengl as gl
import numpy as np
import math


class Viewport(QWidget):
    planeClicked = Signal(str)
    cameraChanged = Signal(float, float, float, float, float, float)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._ref = (0.0, 0.0, 0.0, 0.0, 0.0, 0.0)
        self._locked = False
        self._3d_items = []
        self._last_sketches = []
        self._contour_items = []
        self._sketch_3d_items = []
        self._plane_items = []
        self._plane_specs = []
        self._plane_select_mode = False
        self._dragging_plane = None
        self._drag_start_hit = None
        self._drag_start_offset = None
        self._active_plane_name = None
        self._plane_offsets = {
            "Front Plane": np.array([0.0, 0.0, 0.0], dtype=np.float32),
            "Top Plane": np.array([0.0, 0.0, 0.0], dtype=np.float32),
            "Right Plane": np.array([0.0, 0.0, 0.0], dtype=np.float32),
        }
        self._plane_bound_meshes = {
            "Front Plane": [],
            "Top Plane": [],
            "Right Plane": [],
        }
        self._grid_visible = False
        self._preview_item = None
        self._display_style = "Shaded With Edges"

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.view = gl.GLViewWidget(self)
        self.view.setBackgroundColor("#f1f5f9")
        self.view.setCameraPosition(distance=180, elevation=25, azimuth=35)
        self.view.installEventFilter(self)
        layout.addWidget(self.view)

        self.grid = gl.GLGridItem()
        self.grid.setSize(200, 200, 1)
        self.grid.setSpacing(10, 10, 10)
        self.grid.setColor((148, 163, 184, 85))
        self.grid.setVisible(self._grid_visible)
        self.view.addItem(self.grid)

        self.axis_item = gl.GLAxisItem(glOptions="opaque")
        self.axis_item.setSize(50, 50, 50)
        self.view.addItem(self.axis_item)
        self._update_central_axis(getattr(self, '_dragging_plane', None) or getattr(self, '_active_plane_name', None))

        self._build_reference_planes()

        self._poll_timer = self.startTimer(60)
        self._last_cam = self._current_cam_tuple()

    def set_grid_visible(self, visible: bool):
        self._grid_visible = bool(visible)
        if hasattr(self, "grid") and self.grid is not None:
            self.grid.setVisible(self._grid_visible)
        self.view.update()


    def _update_central_axis(self, plane_name=None):
        import numpy as np
        from PySide6.QtGui import QMatrix4x4
        if not hasattr(self, "view") or self.view is None:
            return
        if not hasattr(self, "axis_item") or self.axis_item is None:
            self.axis_item = gl.GLAxisItem(glOptions="opaque")
            self.axis_item.setSize(45, 45, 45)
            self.view.addItem(self.axis_item)

        target_plane = plane_name or getattr(self, "_dragging_plane", None) or getattr(self, "_active_plane_name", None)
        if not hasattr(self, "_plane_offsets") or not isinstance(self._plane_offsets, dict):
            self._plane_offsets = {}

        if target_plane and hasattr(self, "_plane_basis"):
            off, u_ax, v_ax, n_ax = self._plane_basis(target_plane)
            off_arr = np.asarray(off, dtype=np.float64)
            u_arr = np.asarray(u_ax, dtype=np.float64)
            v_arr = np.asarray(v_ax, dtype=np.float64)
            n_arr = np.asarray(n_ax, dtype=np.float64)
            # ??? ???? ??????? ????? ????? ????? ????? (????????)
            rot_map = getattr(self, "_plane_rotations", {}) or {}
            angles = rot_map.get(target_plane)
            if angles is not None and len(angles) >= 3:
                rx, ry, rz = [np.radians(float(a)) for a in angles[:3]]
                cx, sx = np.cos(rx), np.sin(rx)
                cy, sy = np.cos(ry), np.sin(ry)
                cz, sz = np.cos(rz), np.sin(rz)
                mx = np.array([[1, 0, 0], [0, cx, -sx], [0, sx, cx]], dtype=np.float64)
                my = np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]], dtype=np.float64)
                mz = np.array([[cz, -sz, 0], [sz, cz, 0], [0, 0, 1]], dtype=np.float64)
                rmat = mz @ my @ mx
                u_arr = rmat @ u_arr
                v_arr = rmat @ v_arr
                n_arr = rmat @ n_arr
        else:
            ox = float(np.asarray(self._plane_offsets.get("Right Plane", [0.0, 0.0, 0.0]), dtype=np.float64)[0])
            oy = float(np.asarray(self._plane_offsets.get("Front Plane", [0.0, 0.0, 0.0]), dtype=np.float64)[1])
            oz = float(np.asarray(self._plane_offsets.get("Top Plane", [0.0, 0.0, 0.0]), dtype=np.float64)[2])
            off_arr = np.array([ox, oy, oz], dtype=np.float64)
            u_arr = np.array([1.0, 0.0, 0.0], dtype=np.float64)
            v_arr = np.array([0.0, 1.0, 0.0], dtype=np.float64)
            n_arr = np.array([0.0, 0.0, 1.0], dtype=np.float64)

        def _norm(vec):
            n = float(np.linalg.norm(vec))
            return vec / n if n > 1e-9 else vec

        u_arr = _norm(u_arr)
        v_arr = _norm(v_arr)
        n_arr = _norm(n_arr)

        mat4 = np.eye(4, dtype=np.float64)
        mat4[0:3, 0] = u_arr
        mat4[0:3, 1] = v_arr
        mat4[0:3, 2] = n_arr
        mat4[0:3, 3] = off_arr

        self.axis_item.resetTransform()
        qmat = QMatrix4x4(*mat4.flatten().tolist())
        self.axis_item.setTransform(qmat)
        self.axis_item.setVisible(True)
        self.view.update()

    def set_active_plane(self, plane_name):
        self._active_plane_name = plane_name
        self._build_reference_planes()
        self._update_central_axis(getattr(self, '_dragging_plane', None) or getattr(self, '_active_plane_name', None))

    def move_plane(self, plane_name: str, dx: float, dy: float, dz: float):
        import numpy as np
        if not hasattr(self, "_plane_offsets"):
            self._plane_offsets = {}
        key = plane_name if plane_name in self._plane_offsets else (plane_name or "Front Plane")
        cur = np.asarray(self._plane_offsets.get(key, [0.0, 0.0, 0.0]), dtype=np.float32)
        delta = np.array([float(dx), float(dy), float(dz)], dtype=np.float32)
        self._plane_offsets[key] = cur + delta
        self._active_plane_name = key
        if hasattr(self, "_build_reference_planes"):
            self._build_reference_planes()
        self._update_central_axis(key)
        if getattr(self, "_last_sketches", None):
            self.sync_all_sketches(self._last_sketches)
        if hasattr(self, "view") and self.view is not None:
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
        base_planes = [
            ("Front Plane", np.array([[-half, 0, -half], [half, 0, -half], [half, 0, half], [-half, 0, half]], dtype=np.float32), (0.15, 0.45, 0.95)),
            ("Top Plane", np.array([[-half, -half, 0], [half, -half, 0], [half, half, 0], [-half, half, 0]], dtype=np.float32), (0.10, 0.72, 0.35)),
            ("Right Plane", np.array([[0, -half, -half], [0, half, -half], [0, half, half], [0, -half, half]], dtype=np.float32), (0.95, 0.45, 0.10)),
        ]
        faces = np.array([[0, 1, 2], [0, 2, 3]], dtype=np.int32)
        self._plane_specs = []
        for name, pts, rgb in base_planes:
            off = self._plane_offsets.get(name, np.zeros(3, dtype=np.float32))
            shifted = pts + off
            a = min(0.88, alpha + 0.10) if (self._active_plane_name == name and not self._plane_select_mode) else alpha
            rgba = (rgb[0], rgb[1], rgb[2], a)
            self._plane_specs.append((name, shifted, rgba))
            colors = np.tile(np.array([rgba], dtype=np.float32), (4, 1))
            m = gl.GLMeshItem(
                vertexes=shifted,
                faces=faces,
                vertexColors=colors,
                smooth=False,
                drawEdges=True,
                edgeColor=(rgb[0], rgb[1], rgb[2], 0.9)
            )
            m.setGLOptions("translucent")
            self.view.addItem(m)
            self._plane_items.append(m)
        self._update_central_axis(getattr(self, '_dragging_plane', None) or getattr(self, '_active_plane_name', None))
        self.view.update()

    def set_planes_selection_mode(self, enabled: bool):
        self._plane_select_mode = bool(enabled)
        self._build_reference_planes()


    def _cursor_ray(self, pos):
        w = max(1, self.view.width())
        h = max(1, self.view.height())
        nx = (2.0 * pos.x() / w) - 1.0
        ny = 1.0 - (2.0 * pos.y() / h)

        az = np.radians(float(self.view.opts.get("azimuth", 35.0)))
        el = np.radians(float(self.view.opts.get("elevation", 25.0)))
        dist = float(self.view.opts.get("distance", 180.0))
        center = np.array(self.view.opts.get("center", [0.0, 0.0, 0.0]), dtype=np.float64)

        cam_dir = np.array([
            np.cos(el) * np.cos(az),
            np.cos(el) * np.sin(az),
            np.sin(el)
        ], dtype=np.float64)
        cam_pos = center + dist * cam_dir

        forward = -cam_dir
        world_up = np.array([0.0, 0.0, 1.0], dtype=np.float64)
        right = np.cross(forward, world_up)
        if np.linalg.norm(right) < 1e-6:
            right = np.array([1.0, 0.0, 0.0], dtype=np.float64)
        else:
            right /= np.linalg.norm(right)
        up = np.cross(right, forward)

        fov = np.radians(float(self.view.opts.get("fov", 60.0)))
        aspect = w / float(h)
        tan_half = np.tan(fov * 0.5)
        ray_dir = forward + nx * aspect * tan_half * right + ny * tan_half * up
        ray_dir /= np.linalg.norm(ray_dir)
        return cam_pos, ray_dir

    def _ray_intersect_plane(self, cam_pos, ray_dir, plane_point, plane_normal):
        denom = float(np.dot(ray_dir, plane_normal))
        if abs(denom) < 1e-6:
            return None
        t = float(np.dot(plane_point - cam_pos, plane_normal)) / denom
        if t <= 0.0:
            return None
        return cam_pos + t * ray_dir

    def _pick_plane(self, pos):
        w = max(1, self.view.width())
        h = max(1, self.view.height())
        nx = (2.0 * pos.x() / w) - 1.0
        ny = 1.0 - (2.0 * pos.y() / h)

        az = np.radians(float(self.view.opts.get("azimuth", 35.0)))
        el = np.radians(float(self.view.opts.get("elevation", 25.0)))
        dist = float(self.view.opts.get("distance", 180.0))
        center = np.array(self.view.opts.get("center", [0.0, 0.0, 0.0]), dtype=np.float64)

        cam_dir = np.array([
            np.cos(el) * np.cos(az),
            np.cos(el) * np.sin(az),
            np.sin(el)
        ], dtype=np.float64)
        cam_pos = center + dist * cam_dir

        forward = -cam_dir
        world_up = np.array([0.0, 0.0, 1.0], dtype=np.float64)
        right = np.cross(forward, world_up)
        if np.linalg.norm(right) < 1e-6:
            right = np.array([1.0, 0.0, 0.0], dtype=np.float64)
        else:
            right /= np.linalg.norm(right)
        up = np.cross(right, forward)

        fov = np.radians(float(self.view.opts.get("fov", 60.0)))
        aspect = w / float(h)
        tan_half = np.tan(fov * 0.5)
        ray_dir = forward + nx * aspect * tan_half * right + ny * tan_half * up
        ray_dir /= np.linalg.norm(ray_dir)

        half = 45.0
        candidates = [
            ("Front Plane", 1, 0, 2),
            ("Top Plane", 2, 0, 1),
            ("Right Plane", 0, 1, 2),
        ]
        best_plane = None
        best_t = float("inf")
        for name, axis_idx, b1, b2 in candidates:
            off = self._plane_offsets.get(name, np.zeros(3, dtype=np.float32))
            denom = ray_dir[axis_idx]
            if abs(denom) < 1e-5:
                continue
            t = (float(off[axis_idx]) - cam_pos[axis_idx]) / denom
            if t <= 0:
                continue
            hit = cam_pos + t * ray_dir
            if abs(hit[b1] - float(off[b1])) <= half and abs(hit[b2] - float(off[b2])) <= half:
                if t < best_t:
                    best_t = t
                    best_plane = name
        return best_plane

    def eventFilter(self, obj, event):
        if obj is self.view:
            etype = event.type()
            if etype == QEvent.MouseButtonPress and event.button() == Qt.LeftButton:
                if self._plane_select_mode:
                    plane = self._pick_plane(event.position())
                    if plane:
                        self.set_planes_selection_mode(False)
                        self.set_active_plane(plane)
                        self.planeClicked.emit(plane)
                        return True
                elif event.modifiers() & Qt.AltModifier:
                    plane = self._pick_plane(event.position())
                    if plane:
                        _, _, _, n_ax = self._plane_basis(plane)
                        off = self._plane_offsets.get(plane, np.zeros(3, dtype=np.float32)).astype(np.float64)
                        cam_pos, ray_dir = self._cursor_ray(event.position())
                        hit = self._ray_intersect_plane(cam_pos, ray_dir, off, n_ax.astype(np.float64))
                        if hit is not None:
                            self._dragging_plane = plane
                            self._drag_start_hit = hit
                            self._drag_start_offset = off.copy()
                            return True
            elif etype == QEvent.MouseMove and self._dragging_plane is not None:
                _, _, _, n_ax = self._plane_basis(self._dragging_plane)
                cam_pos, ray_dir = self._cursor_ray(event.position())
                hit = self._ray_intersect_plane(cam_pos, ray_dir, self._drag_start_hit, n_ax.astype(np.float64))
                if hit is not None:
                    delta = (hit - self._drag_start_hit).astype(np.float32)
                    self._plane_offsets[self._dragging_plane] = self._drag_start_offset.astype(np.float32) + delta
                    self._build_reference_planes()
                    self._update_central_axis(getattr(self, '_dragging_plane', None) or getattr(self, '_active_plane_name', None))
                    if self._last_sketches:
                        self.sync_all_sketches(self._last_sketches)
                    self.view.update()
                    return True
            elif etype == QEvent.MouseButtonRelease and event.button() == Qt.LeftButton:
                if self._dragging_plane is not None:
                    self._dragging_plane = None
                    self._drag_start_hit = None
                    self._drag_start_offset = None
                    return True
        return super().eventFilter(obj, event)

    def _current_cam_tuple(self):
        c = self.view.opts.get("center", [0.0, 0.0, 0.0])
        az = float(self.view.opts.get("azimuth", 0.0))
        el = float(self.view.opts.get("elevation", 0.0))
        return (float(c[0]), float(c[1]), float(c[2]), az, el, 0.0)

    def timerEvent(self, event):
        if event.timerId() == self._poll_timer:
            cur = self._current_cam_tuple()
            if cur != self._last_cam:
                self._last_cam = cur
                self.cameraChanged.emit(*cur)

    def lock_camera(self, locked: bool):
        self._locked = bool(locked)

    def set_reference_zero(self):
        self._ref = self._current_cam_tuple()
        self.cameraChanged.emit(0.0, 0.0, 0.0, 0.0, 0.0, 0.0)

    def set_axis_value(self, axis_index: int, value: float):
        c = list(self.view.opts.get("center", [0.0, 0.0, 0.0]))
        if 0 <= axis_index <= 2:
            c[axis_index] = float(value) + self._ref[axis_index]
            self.view.setCameraPosition(pos=c)
            self.view.update()

    def look_at_plane(self, plane_name: str):
        if "Front" in plane_name:
            self.view.setCameraPosition(elevation=0.0, azimuth=-90.0)
        elif "Top" in plane_name:
            self.view.setCameraPosition(elevation=89.9, azimuth=-90.0)
        elif "Right" in plane_name:
            self.view.setCameraPosition(elevation=0.0, azimuth=0.0)
        self.view.update()

    def set_display_style(self, style_name: str):
        self._display_style = style_name
        is_wire = "Wireframe" in style_name or "Hidden" in style_name
        show_edges = "Wireframe" in style_name or "Edges" in style_name or "Hidden" in style_name
        for mesh in self._3d_items:
            try:
                mesh.setGLOptions("translucent" if is_wire else "opaque")
                mesh.opts["drawEdges"] = show_edges
                mesh.update()
            except Exception:
                pass
        self.view.update()


    def _plane_basis(self, plane_name: str):
        pl = (plane_name or "Front Plane").lower()
        if "top" in pl:
            off = self._plane_offsets.get("Top Plane", np.zeros(3, dtype=np.float32))
            u_ax = np.array([1.0, 0.0, 0.0], dtype=np.float32)
            v_ax = np.array([0.0, 1.0, 0.0], dtype=np.float32)
            n_ax = np.array([0.0, 0.0, 1.0], dtype=np.float32)
        elif "right" in pl:
            off = self._plane_offsets.get("Right Plane", np.zeros(3, dtype=np.float32))
            u_ax = np.array([0.0, 1.0, 0.0], dtype=np.float32)
            v_ax = np.array([0.0, 0.0, 1.0], dtype=np.float32)
            n_ax = np.array([1.0, 0.0, 0.0], dtype=np.float32)
        else:
            off = self._plane_offsets.get("Front Plane", np.zeros(3, dtype=np.float32))
            u_ax = np.array([1.0, 0.0, 0.0], dtype=np.float32)
            v_ax = np.array([0.0, 0.0, 1.0], dtype=np.float32)
            n_ax = np.array([0.0, 1.0, 0.0], dtype=np.float32)
        return off, u_ax, v_ax, n_ax

    def plane_to_world(self, u, v, n=0.0, plane_name: str = "Front Plane"):
        off, u_ax, v_ax, n_ax = self._plane_basis(plane_name)
        u_arr = np.asarray(u, dtype=np.float32)
        v_arr = np.asarray(v, dtype=np.float32)
        n_arr = np.asarray(n, dtype=np.float32)
        return (
            off[None, :]
            + u_arr[:, None] * u_ax[None, :]
            + v_arr[:, None] * v_ax[None, :]
            + n_arr[:, None] * n_ax[None, :]
        )

    def _transform_points_for_plane(self, pts_xy, plane_name: str, z_offset: float = 0.0):
        arr = np.asarray(pts_xy, dtype=np.float32)
        if arr.ndim != 2 or arr.shape[0] == 0:
            return np.zeros((0, 3), dtype=np.float32)
        n_arr = np.full((arr.shape[0],), float(z_offset), dtype=np.float32)
        return self.plane_to_world(arr[:, 0], arr[:, 1], n_arr, plane_name=plane_name)


    def sync_all_sketches(self, sketches_list):
        self._last_sketches = list(sketches_list or [])
        for item in self._sketch_3d_items:
            try:
                self.view.removeItem(item)
            except Exception:
                pass
        self._sketch_3d_items.clear()
        for k in self._plane_bound_meshes:
            self._plane_bound_meshes[k].clear()

        for sk in self._last_sketches:
            pl_name = sk.get("plane") or "Front Plane"
            ents = sk.get("items") or []
            self._append_sketch_entities_to_plane(ents, pl_name)
        self.view.update()

    def _append_sketch_entities_to_plane(self, entities, plane_name: str):
        plane_key = plane_name if plane_name in self._plane_bound_meshes else "Front Plane"
        for ent in (entities or []):
            if ent.get("is_construction"):
                continue
            etype = ent.get("type")
            if etype == "line":
                p1, p2 = ent["p1"], ent["p2"]
                pts2 = np.array([[p1.x, p1.y], [p2.x, p2.y]], dtype=np.float32)
                pts3 = self._transform_points_for_plane(pts2, plane_name, z_offset=0.05)
                line_item = gl.GLLinePlotItem(pos=pts3, color=(0.10, 0.35, 0.90, 1.0), width=3.0, antialias=True)
                self.view.addItem(line_item)
                self._sketch_3d_items.append(line_item)
                self._plane_bound_meshes[plane_key].append(line_item)
            elif etype == "circle":
                c = ent["center"]
                r = float(ent.get("radius", 1.0))
                segs = 64
                ang = np.linspace(0, 2 * np.pi, segs + 1, dtype=np.float32)
                pts2 = np.column_stack([c.x + r * np.cos(ang), c.y + r * np.sin(ang)])
                pts3 = self._transform_points_for_plane(pts2, plane_name, z_offset=0.05)
                circle_item = gl.GLLinePlotItem(pos=pts3, color=(0.10, 0.35, 0.90, 1.0), width=3.0, antialias=True)
                self.view.addItem(circle_item)
                self._sketch_3d_items.append(circle_item)
                self._plane_bound_meshes[plane_key].append(circle_item)
            elif etype == "rect" or etype == "rectangle":
                p1, p2 = ent.get("p1"), ent.get("p2")
                if p1 is not None and p2 is not None:
                    pts2 = np.array([
                        [p1.x, p1.y], [p2.x, p1.y],
                        [p2.x, p2.y], [p1.x, p2.y], [p1.x, p1.y]
                    ], dtype=np.float32)
                    pts3 = self._transform_points_for_plane(pts2, plane_name, z_offset=0.05)
                    rect_item = gl.GLLinePlotItem(pos=pts3, color=(0.10, 0.35, 0.90, 1.0), width=3.0, antialias=True)
                    self.view.addItem(rect_item)
                    self._sketch_3d_items.append(rect_item)
                    self._plane_bound_meshes[plane_key].append(rect_item)

    def render_sketch_on_plane(self, entities, plane_name: str = "Front Plane"):
        """????? ???? ?????? ?????? ??? ???? ?????? ??????? ????? ??????? ???????."""
        for item in self._sketch_3d_items:
            try:
                self.view.removeItem(item)
            except Exception:
                pass
        self._sketch_3d_items.clear()

        plane_key = plane_name if plane_name in self._plane_bound_meshes else "Front Plane"
        for ent in (entities or []):
            etype = ent.get("type")
            if etype == "line":
                p1, p2 = ent["p1"], ent["p2"]
                pts2 = np.array([[p1.x, p1.y], [p2.x, p2.y]], dtype=np.float32)
                pts3 = self._transform_points_for_plane(pts2, plane_name, z_offset=0.05)
                line_item = gl.GLLinePlotItem(pos=pts3, color=(0.15, 0.39, 0.92, 1.0), width=2.5, antialias=True)
                self.view.addItem(line_item)
                self._sketch_3d_items.append(line_item)
                self._plane_bound_meshes[plane_key].append(line_item)
            elif etype == "circle":
                c = ent["center"]
                r = float(ent.get("radius", 1.0))
                segs = 48
                ang = np.linspace(0, 2 * np.pi, segs + 1, dtype=np.float32)
                pts2 = np.column_stack([c.x + r * np.cos(ang), c.y + r * np.sin(ang)])
                pts3 = self._transform_points_for_plane(pts2, plane_name, z_offset=0.05)
                circle_item = gl.GLLinePlotItem(pos=pts3, color=(0.15, 0.39, 0.92, 1.0), width=2.5, antialias=True)
                self.view.addItem(circle_item)
                self._sketch_3d_items.append(circle_item)
                self._plane_bound_meshes[plane_key].append(circle_item)
        self.view.update()

    def _build_extrude_mesh(self, depth: float, plane_name: str, profile_xy, rgba, translucent: bool):
        if profile_xy is not None and len(profile_xy) >= 3:
            base_xy = np.asarray(profile_xy, dtype=np.float32)
        else:
            return None

        bot_3d = self._transform_points_for_plane(base_xy, plane_name, z_offset=0.0)
        top_3d = self._transform_points_for_plane(base_xy, plane_name, z_offset=float(depth))
        n = bot_3d.shape[0]
        if n < 3:
            return None

        verts = np.vstack([bot_3d, top_3d])
        faces = []
        for i in range(n):
            nxt = (i + 1) % n
            b1, b2 = i, nxt
            t1, t2 = i + n, nxt + n
            faces.append([b1, b2, t2])
            faces.append([b1, t2, t1])

        bot_center = bot_3d.mean(axis=0, keepdims=True)
        top_center = top_3d.mean(axis=0, keepdims=True)
        idx_bc = verts.shape[0]
        verts = np.vstack([verts, bot_center])
        idx_tc = verts.shape[0]
        verts = np.vstack([verts, top_center])

        for i in range(n):
            nxt = (i + 1) % n
            faces.append([idx_bc, nxt, i])
            faces.append([idx_tc, i + n, nxt + n])

        faces_arr = np.asarray(faces, dtype=np.int32)
        v_colors = np.tile(np.asarray(rgba, dtype=np.float32), (verts.shape[0], 1))
        mesh = gl.GLMeshItem(
            vertexes=verts,
            faces=faces_arr,
            vertexColors=v_colors,
            smooth=False,
            drawEdges=True,
            edgeColor=(0.15, 0.35, 0.75, 0.9),
        )
        mesh.setGLOptions("translucent" if translucent else "opaque")
        return mesh

    def clear_extrusion_preview(self):
        if self._preview_item is not None:
            try:
                self.view.removeItem(self._preview_item)
            except Exception:
                pass
            self._preview_item = None
            self.view.update()

    def set_extrusion_preview(self, depth: float, plane_name: str = "Front Plane", profile_xy=None):
        self.clear_extrusion_preview()
        mesh = self._build_extrude_mesh(
            depth=depth,
            plane_name=plane_name,
            profile_xy=profile_xy,
            rgba=[0.92, 0.78, 0.20, 0.45],
            translucent=True,
        )
        if mesh is not None:
            self.view.addItem(mesh)
            self._preview_item = mesh
            self.view.update()

    def update_shaded_contours(self, contours_xy, plane_name: str = "Front Plane"):
        # ????? ???? ?????? ?????? ??? ??????? ???????
        for item in self._contour_items:
            try:
                self.view.removeItem(item)
            except Exception:
                pass
        self._contour_items.clear()
        self.view.update()

    def add_extrusion_preview(self, depth: float, plane_name: str = "Front Plane", profile_xy=None, is_cut: bool = False):
        self.clear_extrusion_preview()
        rgba = [0.88, 0.25, 0.25, 0.78] if is_cut else [0.45, 0.48, 0.56, 0.92]
        mesh = self._build_extrude_mesh(
            depth=depth,
            plane_name=plane_name,
            profile_xy=profile_xy,
            rgba=rgba,
            translucent=("Wireframe" in self._display_style or is_cut),
        )
        if mesh is not None:
            self.view.addItem(mesh)
            self._3d_items.append(mesh)
            plane_key = plane_name if plane_name in self._plane_bound_meshes else "Front Plane"
            self._plane_bound_meshes[plane_key].append(mesh)
            self.view.update()

    # ============ Extrude Support ============
    def set_extruded_mesh(self, mesh):
        """تحديث المجسم المعروض (من extrude_controller)."""
        self.extruded_mesh = mesh
        self._extrude_cache_id = id(mesh) if mesh else None
        self.update()

    def clear_extruded_mesh(self):
        self.extruded_mesh = None
        self._extrude_cache_id = None
        self.update()

