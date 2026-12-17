"""Extrude Controller — يحول الرسم 2D إلى مجسم 3D."""
import math
import numpy as np
from app.core.features.profiles import extract_profiles, area
from app.core.features.meshing import extrude


class ExtrudeController:
    def __init__(self, viewport, sketch_manager):
        self.viewport = viewport
        self.sketch_manager = sketch_manager
        self.last_mesh = None
        self.last_depth = 0.0
        self.last_plane = "Front Plane"

    def to_world_factory(self, plane_name):
        """يرجع دالة تحول من 2D sketch (u,v) إلى 3D world (x,y,z) حسب المستوى."""
        if "Front" in plane_name:
            # Front Plane (XY): u->x, v->y, depth->z
            def tw(pts, z):
                pts = np.asarray(pts, dtype=np.float64)
                return np.column_stack([pts[:, 0], pts[:, 1], np.full(len(pts), float(z))])
            return tw
        if "Top" in plane_name:
            # Top Plane (XZ): u->x, v->z(->-y), depth->+y
            def tw(pts, z):
                pts = np.asarray(pts, dtype=np.float64)
                return np.column_stack([pts[:, 0], np.full(len(pts), float(z)), -pts[:, 1]])
            return tw
        if "Right" in plane_name:
            # Right Plane (YZ): u->y, v->z, depth->+x
            def tw(pts, z):
                pts = np.asarray(pts, dtype=np.float64)
                return np.column_stack([np.full(len(pts), float(z)), pts[:, 0], -pts[:, 1]])
            return tw
        # افتراضي: Front
        def tw(pts, z):
            pts = np.asarray(pts, dtype=np.float64)
            return np.column_stack([pts[:, 0], pts[:, 1], np.full(len(pts), float(z))])
        return tw

    def _sketch_items(self):
        """يرجع قائمة العناصر من SketchManager بالصيغة المتوقعة في profiles.py."""
        items = []
        for e in self.sketch_manager.entities:
            if e.get("is_construction"):
                continue
            t = e.get("type")
            if t == "line":
                items.append({
                    "type": "line",
                    "p1": e["p1"],
                    "p2": e["p2"],
                    "is_construction": False,
                })
            elif t == "circle":
                items.append({
                    "type": "circle",
                    "center": e["center"],
                    "radius": e["radius"],
                    "is_construction": False,
                })
        return items

    def extrude(self, depth=20.0, plane_name="Front Plane", mid_plane=False):
        """يبثق الـ sketch الحالي بالعمق المحدد. يرجع Mesh أو None عند الفشل."""
        items = self._sketch_items()
        if not items:
            return None, "No closed profile to extrude (sketch is empty)."

        try:
            profiles, _ = extract_profiles(items)
        except Exception as e:
            return None, f"Profile extraction failed: {e}"

        if not profiles:
            return None, "Sketch does not contain any closed profile."

        # حساب المساحة الكلية للتحقق
        try:
            total_area = sum(area(pr.outer) for pr in profiles)
        except Exception:
            total_area = 0.0
        if abs(total_area) < 1e-6:
            return None, "Closed profile has zero area."

        tw = self.to_world_factory(plane_name)
        try:
            mesh = extrude(profiles, tw, float(depth), mid_plane=mid_plane)
        except Exception as e:
            return None, f"Extrude mesh build failed: {e}"

        if mesh is None or len(mesh.faces) == 0:
            return None, "Extrude produced empty mesh."

        self.last_mesh = mesh
        self.last_depth = float(depth)
        self.last_plane = plane_name
        return mesh, None
