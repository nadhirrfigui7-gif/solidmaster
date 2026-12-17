from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
import math
from typing import Any, Callable, Dict, List, Optional, Tuple


class MeasureTabMode(str, Enum):
    SMART = "smart"
    HORIZONTAL = "horizontal"
    VERTICAL = "vertical"
    ORDINATE = "ordinate"
    SYMMETRIC_DIAMETER = "symmetric_diameter"
    PATH = "path"
    CHAIN = "chain"


class LengthUnit(str, Enum):
    MM = "mm"
    CM = "cm"
    IN = "in"


UNIT_TO_MM: Dict[str, float] = {
    LengthUnit.MM.value: 1.0,
    LengthUnit.CM.value: 10.0,
    LengthUnit.IN.value: 25.4,
}


@dataclass
class DimensionRecord:
    dim_id: str
    mode: MeasureTabMode
    value_mm: float
    display_unit: LengthUnit = LengthUnit.MM
    entity_ids: List[str] = field(default_factory=list)
    anchor_point: Optional[Tuple[float, float]] = None
    ref_point: Optional[Tuple[float, float]] = None
    axis_points: Optional[Tuple[Tuple[float, float], Tuple[float, float]]] = None
    label_pos: Optional[Tuple[float, float]] = None
    driven: bool = False

    def display_value(self, unit: Optional[LengthUnit] = None) -> float:
        target = unit or self.display_unit
        factor = UNIT_TO_MM.get(target.value, 1.0)
        return round(self.value_mm / factor, 4)


class DimensionEngine:
    """
    يدير تبويبات القياس وتطبيق القيم على عناصر الاسكتش
    وتحديث الرسم مباشرة عند تعديل القيمة أو الوحدة.
    """

    def __init__(self, sketch_manager: Any = None, base_unit: LengthUnit = LengthUnit.MM):
        self.sketch = sketch_manager
        self.base_unit = base_unit
        self.active_mode: MeasureTabMode = MeasureTabMode.SMART
        self.active_unit: LengthUnit = base_unit
        self.dimensions: List[DimensionRecord] = []
        self.reference_point: Optional[Tuple[float, float]] = None
        self.reference_entity_id: Optional[str] = None
        self.axis_line: Optional[Tuple[Tuple[float, float], Tuple[float, float]]] = None
        self.chain_points: List[Tuple[float, float]] = []
        self.selected_entities: List[str] = []
        self._id_counter: int = 0
        self._listeners: List[Callable[[List[DimensionRecord]], None]] = []

    def subscribe(self, cb: Callable[[List[DimensionRecord]], None]) -> None:
        if cb not in self._listeners:
            self._listeners.append(cb)

    def _notify(self) -> None:
        for cb in list(self._listeners):
            try:
                cb(list(self.dimensions))
            except Exception:
                pass

    def set_mode(self, mode: str | MeasureTabMode) -> MeasureTabMode:
        m = MeasureTabMode(mode) if isinstance(mode, str) else mode
        self.active_mode = m
        self.reset_sequence()
        return self.active_mode

    def set_unit(self, unit: str | LengthUnit) -> LengthUnit:
        u = LengthUnit(unit) if isinstance(unit, str) else unit
        self.active_unit = u
        self._notify()
        return self.active_unit

    def reset_sequence(self) -> None:
        self.reference_point = None
        self.reference_entity_id = None
        self.axis_line = None
        self.chain_points.clear()
        self.selected_entities.clear()

    def to_mm(self, value: float, unit: Optional[LengthUnit] = None) -> float:
        u = unit or self.active_unit
        return float(value) * UNIT_TO_MM.get(u.value, 1.0)

    def from_mm(self, value_mm: float, unit: Optional[LengthUnit] = None) -> float:
        u = unit or self.active_unit
        return float(value_mm) / UNIT_TO_MM.get(u.value, 1.0)

    def _next_id(self) -> str:
        self._id_counter += 1
        return f"dim_{self._id_counter}"

    def _entities(self) -> List[Any]:
        if self.sketch is None:
            return []
        for attr in ("entities", "items", "elements", "primitives", "shapes"):
            val = getattr(self.sketch, attr, None)
            if isinstance(val, dict):
                return list(val.values())
            if isinstance(val, (list, tuple)):
                return list(val)
        return []

    @staticmethod
    def _entity_id(ent: Any) -> str:
        if isinstance(ent, dict):
            return str(ent.get("id") or ent.get("name") or id(ent))
        return str(getattr(ent, "id", None) or getattr(ent, "name", None) or id(ent))

    @staticmethod
    def _entity_type(ent: Any) -> str:
        raw = ent.get("type") if isinstance(ent, dict) else getattr(ent, "type", getattr(ent, "kind", ""))
        return str(raw or "").lower()

    def _find_entity(self, entity_id: str) -> Any:
        for ent in self._entities():
            if self._entity_id(ent) == entity_id:
                return ent
        return None

    @staticmethod
    def _get_pt(ent: Any, keys: Tuple[str, ...]) -> Optional[Tuple[float, float]]:
        for k in keys:
            val = ent.get(k) if isinstance(ent, dict) else getattr(ent, k, None)
            if val is not None:
                if hasattr(val, "x") and hasattr(val, "y"):
                    return (float(val.x), float(val.y))
                if isinstance(val, (list, tuple)) and len(val) >= 2:
                    return (float(val[0]), float(val[1]))
        return None

    @staticmethod
    def _set_pt(ent: Any, keys: Tuple[str, ...], pt: Tuple[float, float]) -> bool:
        x, y = float(pt[0]), float(pt[1])
        for k in keys:
            if isinstance(ent, dict) and k in ent:
                cur = ent[k]
                if isinstance(cur, (list, tuple)):
                    ent[k] = [x, y]
                elif hasattr(cur, "x") and hasattr(cur, "y"):
                    cur.x, cur.y = x, y
                else:
                    ent[k] = (x, y)
                return True
            if hasattr(ent, k):
                cur = getattr(ent, k)
                if cur is not None and hasattr(cur, "x") and hasattr(cur, "y"):
                    cur.x, cur.y = x, y
                elif isinstance(cur, list) and len(cur) >= 2:
                    setattr(ent, k, [x, y])
                else:
                    setattr(ent, k, (x, y))
                return True
        return False

    def compute_measured_mm(
        self,
        p1: Tuple[float, float],
        p2: Tuple[float, float],
        mode: Optional[MeasureTabMode] = None,
    ) -> float:
        m = mode or self.active_mode
        dx = p2[0] - p1[0]
        dy = p2[1] - p1[1]
        if m == MeasureTabMode.HORIZONTAL:
            return abs(dx)
        if m == MeasureTabMode.VERTICAL:
            return abs(dy)
        if m == MeasureTabMode.SYMMETRIC_DIAMETER:
            if self.axis_line is not None:
                ax1, ax2 = self.axis_line
                vx, vy = ax2[0] - ax1[0], ax2[1] - ax1[1]
                norm = math.hypot(vx, vy)
                if norm > 1e-9:
                    perp = abs(vy * (p2[0] - ax1[0]) - vx * (p2[1] - ax1[1])) / norm
                    return 2.0 * perp
            return 2.0 * abs(dy)
        return math.hypot(dx, dy)

    def create_dimension(
        self,
        value_display: float,
        p1: Tuple[float, float],
        p2: Tuple[float, float],
        entity_ids: Optional[List[str]] = None,
        unit: Optional[LengthUnit] = None,
        mode: Optional[MeasureTabMode] = None,
        label_pos: Optional[Tuple[float, float]] = None,
    ) -> DimensionRecord:
        u = unit or self.active_unit
        m = mode or self.active_mode
        val_mm = self.to_mm(value_display, u)
        if m == MeasureTabMode.ORDINATE and self.reference_point is None:
            self.reference_point = p1
        rec = DimensionRecord(
            dim_id=self._next_id(),
            mode=m,
            value_mm=val_mm,
            display_unit=u,
            entity_ids=list(entity_ids or []),
            anchor_point=self.reference_point if m == MeasureTabMode.ORDINATE else p1,
            ref_point=p2,
            axis_points=self.axis_line if m == MeasureTabMode.SYMMETRIC_DIAMETER else None,
            label_pos=label_pos or ((p1[0] + p2[0]) * 0.5, (p1[1] + p2[1]) * 0.5),
        )
        self.dimensions.append(rec)
        self.apply_dimension_to_geometry(rec)
        self._notify()
        return rec

    def update_dimension_value(
        self,
        dim_id: str,
        new_value: float,
        unit: Optional[LengthUnit] = None,
    ) -> Optional[DimensionRecord]:
        rec = next((d for d in self.dimensions if d.dim_id == dim_id), None)
        if rec is None:
            return None
        u = unit or self.active_unit
        rec.display_unit = u
        rec.value_mm = self.to_mm(new_value, u)
        self.apply_dimension_to_geometry(rec)
        self._notify()
        return rec

    def apply_dimension_to_geometry(self, rec: DimensionRecord) -> bool:
        updated = False
        target_mm = float(rec.value_mm)

        if self.sketch is not None:
            for method_name in ("set_dimension_value", "update_dimension", "set_constraint_value"):
                fn = getattr(self.sketch, method_name, None)
                if callable(fn):
                    try:
                        res = fn(rec.dim_id, target_mm)
                        if res is not False:
                            updated = True
                            break
                    except TypeError:
                        try:
                            fn(rec.entity_ids, target_mm)
                            updated = True
                            break
                        except Exception:
                            pass

        for eid in rec.entity_ids:
            ent = self._find_entity(eid)
            if ent is None:
                continue
            etype = self._entity_type(ent)

            if "circle" in etype or "arc" in etype:
                radius_mm = target_mm * 0.5 if rec.mode == MeasureTabMode.SYMMETRIC_DIAMETER else target_mm
                for r_key in ("radius", "r", "rad"):
                    if isinstance(ent, dict) and r_key in ent:
                        ent[r_key] = radius_mm
                        updated = True
                        break
                    if hasattr(ent, r_key):
                        setattr(ent, r_key, radius_mm)
                        updated = True
                        break
                if not updated and ("diameter" in etype or "circle" in etype):
                    for d_key in ("diameter", "d", "dia"):
                        if isinstance(ent, dict) and d_key in ent:
                            ent[d_key] = target_mm
                            updated = True
                            break
                        if hasattr(ent, d_key):
                            setattr(ent, d_key, target_mm)
                            updated = True
                            break

            p1 = self._get_pt(ent, ("start", "p1", "a", "point1", "origin"))
            p2 = self._get_pt(ent, ("end", "p2", "b", "point2", "target"))
            if p1 is not None and p2 is not None:
                if rec.mode == MeasureTabMode.HORIZONTAL:
                    sign = 1.0 if (p2[0] - p1[0]) >= 0 else -1.0
                    updated = self._set_pt(ent, ("end", "p2", "b", "point2", "target"), (p1[0] + sign * target_mm, p2[1])) or updated
                elif rec.mode == MeasureTabMode.VERTICAL:
                    sign = 1.0 if (p2[1] - p1[1]) >= 0 else -1.0
                    updated = self._set_pt(ent, ("end", "p2", "b", "point2", "target"), (p2[0], p1[1] + sign * target_mm)) or updated
                elif rec.mode == MeasureTabMode.SYMMETRIC_DIAMETER:
                    half = target_mm * 0.5
                    vx, vy = p2[0] - p1[0], p2[1] - p1[1]
                    length = math.hypot(vx, vy)
                    if length > 1e-9:
                        ux, uy = vx / length, vy / length
                        updated = self._set_pt(ent, ("end", "p2", "b", "point2", "target"), (p1[0] + ux * half, p1[1] + uy * half)) or updated
                else:
                    vx, vy = p2[0] - p1[0], p2[1] - p1[1]
                    length = math.hypot(vx, vy)
                    ux, uy = (vx / length, vy / length) if length > 1e-9 else (1.0, 0.0)
                    updated = self._set_pt(ent, ("end", "p2", "b", "point2", "target"), (p1[0] + ux * target_mm, p1[1] + uy * target_mm)) or updated

        if not updated and rec.anchor_point is not None and rec.ref_point is not None:
            ax, ay = rec.anchor_point
            rx, ry = rec.ref_point
            if rec.mode == MeasureTabMode.HORIZONTAL:
                sign = 1.0 if (rx - ax) >= 0 else -1.0
                rec.ref_point = (ax + sign * target_mm, ry)
                updated = True
            elif rec.mode == MeasureTabMode.VERTICAL:
                sign = 1.0 if (ry - ay) >= 0 else -1.0
                rec.ref_point = (rx, ay + sign * target_mm)
                updated = True
            else:
                vx, vy = rx - ax, ry - ay
                length = math.hypot(vx, vy)
                ux, uy = (vx / length, vy / length) if length > 1e-9 else (1.0, 0.0)
                rec.ref_point = (ax + ux * target_mm, ay + uy * target_mm)
                updated = True

        if self.sketch is not None:
            for solver_fn in ("solve", "solve_constraints", "rebuild", "update"):
                fn = getattr(self.sketch, solver_fn, None)
                if callable(fn):
                    try:
                        fn()
                        break
                    except Exception:
                        pass

        return updated