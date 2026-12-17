"""Dimension model — SolidWorks-style driving dimensions."""
import math
import uuid


class Dimension:
    """بُعد واحد (Linear / Diameter / Radius / Angle)."""

    def __init__(self, kind, value, p1=None, p2=None, entity_id=None, offset=30.0):
        self.id = str(uuid.uuid4())[:8]
        self.kind = kind              # "linear" | "diameter" | "radius" | "angle"
        self.value = float(value)
        self.p1 = p1                  # (x, y) — بداية القياس
        self.p2 = p2                  # (x, y) — نهاية القياس
        self.entity_id = entity_id    # مرجع للكيان
        self.offset = offset          # إزاحة خط القياس عن الكيان
        self.pos = None               # موقع النص (للسحب)

    def to_dict(self):
        return {
            "id": self.id, "kind": self.kind, "value": self.value,
            "p1": self.p1, "p2": self.p2, "entity_id": self.entity_id,
            "offset": self.offset, "pos": self.pos,
        }

    @classmethod
    def from_dict(cls, d):
        dim = cls(d["kind"], d["value"], d.get("p1"), d.get("p2"),
                  d.get("entity_id"), d.get("offset", 30.0))
        dim.id = d.get("id", dim.id)
        dim.pos = d.get("pos")
        return dim


def format_value(value, unit="mm"):
    """تنسيق القيمة مع الوحدة."""
    if value < 0.01:
        return f"{value*1000:.2f} µm"
    if unit == "mm":
        return f"{value:.2f} mm"
    return f"{value:.3f} {unit}"
