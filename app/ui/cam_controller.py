"""CAM Controller — يحول Sketch إلى Toolpaths و G-Code."""
import math
import numpy as np
from app.core.features.profiles import extract_profiles
from app.core.cam import toolpaths as TP
from app.core.cam.models import defaults as tool_defaults
from app.core.cam.toolpaths import Poster


class CamController:
    def __init__(self, viewport, sketch_manager):
        self.viewport = viewport
        self.sketch_manager = sketch_manager
        self.last_toolpath = []          # قائمة نقاط [(x,y,z), ...]
        self.last_gcode = ""
        self.last_op_name = ""

        # أداة افتراضية (12mm Flat End Mill)
        self.tool = {
            "number": 1,
            "name": "12mm Flat End Mill",
            "type": "Flat End Mill",
            "diameter": 12.0,
            "flutes": 4,
            "rpm": 4000,
            "feed": 600.0,
            "plunge": 250.0,
            "flute_length": 26.0,
        }

        # Post Processor افتراضي (Fanuc)
        self.post = {
            "name": "Generic Fanuc",
            "controller": "Fanuc",
            "ext": ".nc",
            "units": "mm",
            "line_numbers": False,
            "decimals": 3,
            "program_number": 1000,
            "header": "%\nO{prog} ({name})\n(DATE {date})\nG90 G17 G40 G49 G80 {units_code} {wcs}",
            "footer": "G91 G28 Z0\nG90\nM30\n%",
            "tool_change": "T{t} M6",
            "spindle_on": "M3",
            "spindle_off": "M5",
            "tool_length_comp": "G43 H{t}",
        }
        self.wcs = "G54"

    # ---------------------------------------------------------- helpers
    def _sketch_items(self):
        items = []
        for e in self.sketch_manager.entities:
            if e.get("is_construction"):
                continue
            t = e.get("type")
            if t == "line":
                items.append({"type": "line", "p1": e["p1"], "p2": e["p2"], "is_construction": False})
            elif t == "circle":
                items.append({"type": "circle", "center": e["center"], "radius": e["radius"], "is_construction": False})
        return items

    def _moves_to_points(self, moves):
        """يحول Moves (من toolpaths) إلى قائمة نقاط للعرض [(x,y,z), ...]."""
        pts = []
        for m in moves:
            if m.kind in ("rapid", "feed") and m.x is not None and m.y is not None:
                z = m.z if m.z is not None else (pts[-1][2] if pts else 0.0)
                pts.append((m.x, m.y, z))
        return pts

    # ---------------------------------------------------------- ops
    def contour(self, depth=5.0, side="Outside", climb=True):
        items = self._sketch_items()
        if not items:
            return None, "Sketch is empty."
        try:
            profiles, _ = extract_profiles(items)
        except Exception as e:
            return None, f"Profile extraction failed: {e}"
        if not profiles:
            return None, "No closed profile found."

        op = TP.op_contour(
            profiles[0].outer, self.tool,
            top=0.0, depth=depth, step_down=min(depth, 2.0),
            safe=5.0, side=side, climb=climb,
            feed=self.tool["feed"], plunge=self.tool["plunge"],
        )
        self.last_op_name = op.name
        self.last_toolpath = self._moves_to_points(op.moves)
        self._generate_gcode(op)
        return op, None

    def pocket(self, depth=5.0, stepover=0.5):
        items = self._sketch_items()
        if not items:
            return None, "Sketch is empty."
        try:
            profiles, _ = extract_profiles(items)
        except Exception as e:
            return None, f"Profile extraction failed: {e}"
        if not profiles:
            return None, "No closed profile found."

        try:
            op = TP.op_pocket(
                profiles[0].outer, self.tool,
                top=0.0, depth=depth, step_down=min(depth, 2.0),
                stepover=stepover, safe=5.0,
                feed=self.tool["feed"], plunge=self.tool["plunge"],
            )
        except Exception as e:
            return None, f"Pocket failed: {e}"
        self.last_op_name = op.name
        self.last_toolpath = self._moves_to_points(op.moves)
        self._generate_gcode(op)
        return op, None

    def drill(self, depth=10.0, peck=0.0):
        items = self._sketch_items()
        if not items:
            return None, "Sketch is empty."
        # استخرج مراكز الدوائر والنقاط
        pts = []
        for it in items:
            if it["type"] == "circle":
                pts.append((it["center"].x, it["center"].y))
        if not pts:
            return None, "No circles in sketch to drill."

        op = TP.op_drill(
            pts, self.tool,
            top=0.0, depth=depth, peck=peck,
            retract=2.0, safe=10.0,
            feed=self.tool["feed"], plunge=self.tool["plunge"],
        )
        self.last_op_name = op.name
        self.last_toolpath = self._moves_to_points(op.moves)
        self._generate_gcode(op)
        return op, None

    # ---------------------------------------------------------- gcode
    def _generate_gcode(self, op):
        try:
            poster = Poster(self.post, machine={"name": "Generic 3-Axis", "spindle_rpm_max": 10000}, wcs=self.wcs)
            self.last_gcode = poster.generate([op], name="SOLIDMASTER")
        except Exception as e:
            self.last_gcode = f"(G-Code generation failed: {e})"
        return self.last_gcode
