"""CAM data library: posts, machines, tools, analysis setups, stocks, work offsets (full CRUD, JSON persisted).
Records are plain dicts described by SCHEMAS, so any editor dialog can be generated from the schema."""
import copy
import json
import os
from pathlib import Path

F = lambda key, label, typ="str", default="", extra=None: dict(key=key, label=label, type=typ, default=default, extra=extra)

SCHEMAS = {
    "posts": [
        F("name", "Name", "str", "New Post"),
        F("controller", "Controller", "choice", "Fanuc", ["Fanuc", "Haas", "Siemens", "Mazak", "Okuma", "Heidenhain-ISO", "Generic"]),
        F("ext", "File extension", "str", ".nc"),
        F("units", "Output units", "choice", "mm", ["mm", "inch"]),
        F("line_numbers", "Line numbers (N)", "bool", False),
        F("line_start", "First N", "int", 10, (0, 99999)),
        F("line_step", "N increment", "int", 10, (1, 1000)),
        F("decimals", "Decimals", "int", 3, (0, 6)),
        F("program_number", "Program number", "int", 1000, (1, 99999)),
        F("header", "Header", "text", "%\nO{prog} ({name})\n(DATE {date})\nG90 G17 G40 G49 G80 {units_code} {wcs}"),
        F("footer", "Footer", "text", "G91 G28 Z0\nG90\nM30\n%"),
        F("tool_change", "Tool change", "str", "T{t} M6"),
        F("spindle_on", "Spindle CW", "str", "M3"),
        F("spindle_off", "Spindle stop", "str", "M5"),
        F("coolant_on", "Coolant on", "str", "M8"),
        F("coolant_off", "Coolant off", "str", "M9"),
        F("tool_length_comp", "Tool length comp", "str", "G43 H{t}"),
        F("arc_ij", "Arcs with I/J (else R)", "bool", True),
    ],
    "machines": [
        F("name", "Name", "str", "New Machine"),
        F("kind", "Type", "choice", "Mill 3-Axis", ["Mill 3-Axis", "Mill 4-Axis", "Mill 5-Axis", "Lathe", "Mill-Turn", "Swiss-Type"]),
        F("post", "Post processor", "str", "Generic Fanuc"),
        F("axes", "Axes", "str", "XYZ"),
        F("x_min", "X min", "float", -500.0, (-99999, 99999)), F("x_max", "X max", "float", 500.0, (-99999, 99999)),
        F("y_min", "Y min", "float", -300.0, (-99999, 99999)), F("y_max", "Y max", "float", 300.0, (-99999, 99999)),
        F("z_min", "Z min", "float", -500.0, (-99999, 99999)), F("z_max", "Z max", "float", 300.0, (-99999, 99999)),
        F("spindle_rpm_max", "Spindle max RPM", "int", 10000, (1, 100000)),
        F("rapid", "Rapid (mm/min)", "float", 15000.0, (1, 1000000)),
        F("tool_capacity", "Tool capacity", "int", 24, (1, 500)),
        F("holder_radius", "Default holder radius", "float", 20.0, (0, 500)),
        F("table_x", "Table size X", "float", 600.0, (1, 99999)), F("table_y", "Table size Y", "float", 400.0, (1, 99999)),
        F("diameter_mode", "Lathe: X is diameter", "bool", True),
    ],
    "tools": [
        F("number", "Tool #", "int", 1, (0, 9999)),
        F("name", "Name", "str", "New Tool"),
        F("type", "Type", "choice", "Flat End Mill", ["Flat End Mill", "Ball End Mill", "Bull Nose", "Drill", "Face Mill", "Tap", "Boring Bar", "Turning Insert", "Probe"]),
        F("diameter", "Diameter", "float", 10.0, (0.01, 1000)),
        F("corner_radius", "Corner radius", "float", 0.0, (0, 500)),
        F("flutes", "Flutes", "int", 4, (1, 50)),
        F("flute_length", "Flute length", "float", 25.0, (0.1, 1000)),
        F("overall_length", "Overall length", "float", 75.0, (1, 2000)),
        F("stickout", "Stick-out below holder", "float", 40.0, (1, 2000)),
        F("holder_dia", "Holder diameter", "float", 40.0, (0, 500)),
        F("material", "Material", "choice", "Carbide", ["Carbide", "HSS", "Cobalt", "Ceramic", "Diamond"]),
        F("rpm", "Spindle RPM", "int", 4000, (1, 100000)),
        F("feed", "Feed (mm/min)", "float", 600.0, (1, 100000)),
        F("plunge", "Plunge feed", "float", 250.0, (1, 100000)),
        F("comment", "Comment", "str", ""),
    ],
    "analysis": [
        F("name", "Name", "str", "New Analysis"),
        F("resolution", "Grid resolution (0 = auto)", "float", 0.0, (0, 20)),
        F("tolerance", "Tolerance", "float", 0.05, (0.0001, 10)),
        F("check_rapid", "Check rapid in material", "bool", True),
        F("check_holder", "Check holder collision", "bool", True),
        F("check_flute", "Check flute length", "bool", True),
        F("check_fixture", "Check fixture/table", "bool", True),
        F("check_limits", "Check machine limits", "bool", True),
        F("max_issues", "Max reported issues", "int", 200, (1, 5000)),
        F("show_trail", "Show tool path trail", "bool", True),
    ],
    "stocks": [
        F("name", "Name", "str", "New Stock"),
        F("shape", "Shape", "choice", "Box", ["Box", "Cylinder"]),
        F("x0", "Min X", "float", -50.0, (-99999, 99999)), F("y0", "Min Y", "float", -50.0, (-99999, 99999)),
        F("z0", "Bottom Z", "float", -20.0, (-99999, 99999)),
        F("dx", "Size X (dia. if cylinder)", "float", 100.0, (0.1, 99999)), F("dy", "Size Y", "float", 100.0, (0.1, 99999)),
        F("dz", "Height Z", "float", 20.0, (0.1, 99999)),
        F("material", "Material", "choice", "Aluminium 6061", ["Aluminium 6061", "Steel 1045", "Stainless 304", "Titanium", "Brass", "Plastic"]),
    ],
    "offsets": [
        F("name", "Name", "str", "G54"),
        F("code", "Code", "choice", "G54", ["G54", "G55", "G56", "G57", "G58", "G59"]),
        F("x", "X", "float", 0.0, (-99999, 99999)), F("y", "Y", "float", 0.0, (-99999, 99999)), F("z", "Z", "float", 0.0, (-99999, 99999)),
        F("a", "A", "float", 0.0, (-360, 360)), F("b", "B", "float", 0.0, (-360, 360)), F("c", "C", "float", 0.0, (-360, 360)),
    ],
}
TITLES = {"posts": "Post Processors", "machines": "Machines", "tools": "Cutting Tools", "analysis": "Analysis / Verification Setups",
          "stocks": "Stock Setups", "offsets": "Work Offsets (G54-G59)"}


def defaults(coll, **over):
    rec = {f["key"]: copy.deepcopy(f["default"]) for f in SCHEMAS[coll]}
    rec.update(over)
    return rec


def _seed():
    d = {c: [] for c in SCHEMAS}
    d["posts"] = [
        defaults("posts", name="Generic Fanuc"),
        defaults("posts", name="Haas VF", controller="Haas", line_numbers=True, program_number=1000),
        defaults("posts", name="Siemens Sinumerik", controller="Siemens", ext=".mpf", header="; {name}\n; DATE {date}\nG90 G17 G40 {wcs}", footer="M30", tool_length_comp="D1"),
        defaults("posts", name="Mazak", controller="Mazak", header="%\nO{prog}\nG90 G17 G40 G80 {units_code} {wcs}"),
    ]
    d["machines"] = [
        defaults("machines", name="Generic 3-Axis VMC"),
        defaults("machines", name="5-Axis Trunnion", kind="Mill 5-Axis", axes="XYZAB", x_min=-400, x_max=400, y_min=-300, y_max=300),
        defaults("machines", name="CNC Lathe", kind="Lathe", axes="XZ", post="Generic Fanuc"),
        defaults("machines", name="Mill-Turn Multitask", kind="Mill-Turn", axes="XYZCB"),
        defaults("machines", name="Swiss-Type Sliding Head", kind="Swiss-Type", axes="XYZC"),
    ]
    d["tools"] = [
        defaults("tools", number=1, name="12mm Flat End Mill", diameter=12, flutes=4, flute_length=26, holder_dia=40),
        defaults("tools", number=2, name="6mm Flat End Mill", diameter=6, flutes=3, flute_length=15, rpm=8000, feed=800, holder_dia=30),
        defaults("tools", number=3, name="8mm Ball End Mill", type="Ball End Mill", diameter=8, flute_length=20, rpm=7000, feed=700),
        defaults("tools", number=4, name="8.5mm Drill", type="Drill", diameter=8.5, flutes=2, flute_length=40, rpm=3000, feed=300),
        defaults("tools", number=5, name="50mm Face Mill", type="Face Mill", diameter=50, flutes=5, flute_length=8, holder_dia=63, rpm=2500, feed=900),
        defaults("tools", number=20, name="Touch Probe (6mm ball)", type="Probe", diameter=6, flute_length=30, holder_dia=40, rpm=1, feed=100),
    ]
    d["analysis"] = [defaults("analysis", name="Standard verification"), defaults("analysis", name="Fine (finishing)", resolution=0.25),
                     defaults("analysis", name="Quick check", resolution=1.0, check_holder=False)]
    d["stocks"] = [defaults("stocks", name="Block 100x100x20"),
                   defaults("stocks", name="Cylinder D80x40", shape="Cylinder", x0=-40, y0=-40, z0=-40, dx=80, dy=80, dz=40)]
    d["offsets"] = [defaults("offsets", name=c, code=c) for c in ("G54", "G55", "G56", "G57", "G58", "G59")]
    for c in d:
        for i, r in enumerate(d[c], 1):
            r["id"] = i
    return d


class Library:
    def __init__(self, path=None):
        self.path = Path(path) if path else Path(os.environ.get("SOLIDMASTER_HOME", Path.home() / ".solidmaster")) / "cam_library.json"
        self.data = _seed()
        self.active = {"posts": 1, "machines": 1, "tools": 1, "analysis": 1, "stocks": 1, "offsets": 1}
        self.load()

    # persistence ------------------------------------------------
    def load(self):
        try:
            if self.path.exists():
                raw = json.loads(self.path.read_text(encoding="utf-8"))
                for c in SCHEMAS:
                    if c in raw.get("data", {}):
                        self.data[c] = raw["data"][c]
                self.active.update(raw.get("active", {}))
        except Exception as e:
            print(f"[CAM library] load failed ({e}); using defaults")

    def save(self):
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps({"data": self.data, "active": self.active}, indent=2), encoding="utf-8")
            return True
        except Exception as e:
            print(f"[CAM library] save failed: {e}")
            return False

    def export_file(self, path):
        Path(path).write_text(json.dumps({"data": self.data, "active": self.active}, indent=2), encoding="utf-8")

    def import_file(self, path):
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
        for c in SCHEMAS:
            if c in raw.get("data", {}):
                self.data[c] = raw["data"][c]
        self.active.update(raw.get("active", {}))
        self.save()

    # CRUD ---------------------------------------------------------
    def list(self, coll):
        return self.data[coll]

    def get(self, coll, rid):
        return next((r for r in self.data[coll] if r["id"] == rid), None)

    def add(self, coll, rec=None):
        rec = defaults(coll, **(rec or {}))
        rec["id"] = 1 + max([r["id"] for r in self.data[coll]] + [0])
        self.data[coll].append(rec)
        self.save()
        return rec

    def update(self, coll, rid, **kw):
        r = self.get(coll, rid)
        if r:
            r.update(kw)
            self.save()
        return r

    def delete(self, coll, rid):
        if len(self.data[coll]) <= 1:
            return False
        self.data[coll] = [r for r in self.data[coll] if r["id"] != rid]
        if self.active.get(coll) == rid:
            self.active[coll] = self.data[coll][0]["id"]
        self.save()
        return True

    def duplicate(self, coll, rid):
        r = self.get(coll, rid)
        if not r:
            return None
        c = copy.deepcopy(r)
        c.pop("id", None)
        c["name"] = c.get("name", "") + " copy"
        return self.add(coll, c)

    def set_active(self, coll, rid):
        if self.get(coll, rid):
            self.active[coll] = rid
            self.save()

    def current(self, coll):
        return self.get(coll, self.active.get(coll)) or (self.data[coll][0] if self.data[coll] else None)

    # derived ------------------------------------------------------
    def tools_by_number(self):
        return {t["number"]: t for t in self.data["tools"]}

    def offsets_table(self):
        out = {}
        for o in self.data["offsets"]:
            out[o["code"]] = [o["x"], o["y"], o["z"], o["a"], o["b"], o["c"]]
        return out

    def post_for_machine(self, machine):
        n = (machine or {}).get("post")
        return next((p for p in self.data["posts"] if p["name"] == n), None) or self.current("posts")
