import math
from PySide6.QtCore import QPointF
from .utils.geometry import is_horizontal, is_vertical


class SnapEngine:
    def __init__(self, grid_size=10):
        self.grid_size = grid_size
        self.snap_to_grid = True

    def toggle_snap(self):
        self.snap_to_grid = not self.snap_to_grid
        return self.snap_to_grid

    def _collect_endpoints(self, items):
        endpoints = []
        for sk in items:
            if sk.g_item is not None and not sk.g_item.isVisible():
                continue
            if sk.type == "Line":
                endpoints.extend([QPointF(sk.data["p1"]), QPointF(sk.data["p2"])])
            elif sk.type == "Rect":
                r = sk.data["rect"]
                endpoints.extend([r.topLeft(), r.topRight(), r.bottomLeft(), r.bottomRight()])
            elif sk.type in ("Triangle", "Polygon"):
                endpoints.extend([QPointF(p) for p in sk.data.get("points", sk.handles)])
            elif sk.handles:
                endpoints.extend([QPointF(h) for h in sk.handles])
        return endpoints

    def _collect_junctions(self, endpoints, tol=1.5):
        junctions = []
        for i in range(len(endpoints)):
            for j in range(i + 1, len(endpoints)):
                if math.hypot(endpoints[i].x() - endpoints[j].x(), endpoints[i].y() - endpoints[j].y()) <= tol:
                    mid = QPointF(
                        (endpoints[i].x() + endpoints[j].x()) * 0.5,
                        (endpoints[i].y() + endpoints[j].y()) * 0.5
                    )
                    junctions.append(mid)
        return junctions

    def _collect_midpoints_and_edges(self, items):
        midpoints = []
        edges = []
        for sk in items:
            if sk.g_item is not None and not sk.g_item.isVisible():
                continue
            if sk.type == "Line":
                p1, p2 = sk.data["p1"], sk.data["p2"]
                midpoints.append(QPointF((p1.x() + p2.x()) * 0.5, (p1.y() + p2.y()) * 0.5))
                edges.append((p1, p2))
        return midpoints, edges

    def _closest_pt_on_segment(self, p, a, b):
        vx, vy = b.x() - a.x(), b.y() - a.y()
        denom = vx * vx + vy * vy
        if denom < 1e-9:
            return None
        t = ((p.x() - a.x()) * vx + (p.y() - a.y()) * vy) / denom
        if 0.0 <= t <= 1.0:
            return QPointF(a.x() + t * vx, a.y() + t * vy)
        return None

    def detect_snap(self, pos, items, tolerance=10.0):
        """
        يرجع (point, snap_kind) عند الاقتراب من عنصر/نقطة:
        - "junction": نقطة التقاء/تقاطع بين أطراف أو عناصر (أولوية قصوى)
        - "endpoint": نقطة طرف أو زاوية شكل
        - "midpoint": نقطة منتصف
        - "edge": نقطة على حافة/خط مرسوم
        - "grid": نقطة شبكة فقط إذا كان snap_to_grid مفعلاً وقريباً جداً
        - None: إذا ابتعدت الفأرة عن كل العناصر فلا تظهر نقطة التقاء عائمة
        """
        endpoints = self._collect_endpoints(items)
        junctions = self._collect_junctions(endpoints)
        midpoints, edges = self._collect_midpoints_and_edges(items)

        # 1. نقاط الالتقاء والتقاطع (مختلفة وواضحة)
        for jpt in junctions:
            if math.hypot(jpt.x() - pos.x(), jpt.y() - pos.y()) <= tolerance:
                return jpt, "junction"

        # 2. نقاط الأطراف والزوايا
        best_ep = None
        best_d = tolerance
        for ep in endpoints:
            d = math.hypot(ep.x() - pos.x(), ep.y() - pos.y())
            if d < best_d:
                best_d = d
                best_ep = ep
        if best_ep is not None:
            return best_ep, "endpoint"

        # 3. نقطة الأصل (0, 0) كطرف مرجعي
        if math.hypot(pos.x(), pos.y()) <= tolerance:
            return QPointF(0.0, 0.0), "endpoint"

        # 4. نقاط المنتصف
        for mp in midpoints:
            if math.hypot(mp.x() - pos.x(), mp.y() - pos.y()) <= tolerance:
                return mp, "midpoint"

        # 5. أي نقطة على حافة أو خط مرسوم عند وضع الفأرة عليه
        for a, b in edges:
            proj = self._closest_pt_on_segment(pos, a, b)
            if proj is not None and math.hypot(proj.x() - pos.x(), proj.y() - pos.y()) <= tolerance:
                return proj, "edge"

        # 6. التقاط الشبكة عند تفعيله فقط
        if self.snap_to_grid:
            g = self.grid_size
            gp = QPointF(round(pos.x() / g) * g, round(pos.y() / g) * g)
            if math.hypot(gp.x() - pos.x(), gp.y() - pos.y()) <= tolerance * 0.65:
                return gp, "grid"

        return None, None

    def snap(self, pos, items, tolerance=10.0):
        pt, kind = self.detect_snap(pos, items, tolerance)
        if pt is not None:
            return pt
        if self.snap_to_grid:
            g = self.grid_size
            return QPointF(round(pos.x() / g) * g, round(pos.y() / g) * g)
        return pos

    def infer_direction(self, start, end):
        if is_horizontal(start, end):
            return "H"
        if is_vertical(start, end):
            return "V"
        return None
