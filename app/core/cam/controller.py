"""CAM controller (no Qt): operation list (associative to sketches), posting, probing, simulation set-up."""
import copy
from app.core.cam.models import Library, F
from app.core.cam import toolpaths as TP, probing as PB
from app.core.features import profiles as PR
from app.core.gcode.parser import parse_program
from app.core.gcode.simulator import Simulation
from app.core.gcode.probe_model import ProbeModel

OP_KINDS = ["contour", "pocket", "drill", "face", "probe", "raw"]


def op_schema(kind, tool_names, sketch_names):
    tool = F("tool", "Tool", "choice", tool_names[0] if tool_names else "", tool_names)
    skt = F("sketch", "Geometry (sketch)", "choice", sketch_names[-1] if sketch_names else "", sketch_names)
    common = [F("top", "Stock top Z", "float", 0.0, (-9999, 9999)), F("safe", "Safe retract above top", "float", 5.0, (0.1, 999)),
              F("feed", "Feed (0 = tool default)", "float", 0.0, (0, 99999)), F("plunge", "Plunge feed (0 = default)", "float", 0.0, (0, 99999))]
    if kind == "contour":
        return [skt, tool, F("side", "Side", "choice", "Outside", ["Outside", "Inside", "On"]), F("climb", "Climb milling", "bool", True),
                F("depth", "Total depth", "float", 5.0, (0.01, 9999)), F("step_down", "Step down", "float", 2.0, (0.01, 999))] + common
    if kind == "pocket":
        return [skt, tool, F("depth", "Total depth", "float", 5.0, (0.01, 9999)), F("step_down", "Step down", "float", 2.0, (0.01, 999)),
                F("stepover", "Stepover (fraction of dia.)", "float", 0.5, (0.05, 1.0))] + common
    if kind == "drill":
        return [skt, tool, F("depth", "Hole depth", "float", 10.0, (0.01, 9999)), F("peck", "Peck depth (0 = G81)", "float", 0.0, (0, 999)),
                F("dwell", "Dwell (s, G82)", "float", 0.0, (0, 60)), F("retract", "R plane above top", "float", 2.0, (0, 999))] + common
    if kind == "face":
        return [tool, F("depth", "Depth", "float", 1.0, (0.01, 99)), F("stepover", "Stepover", "float", 0.7, (0.1, 1.0))] + common
    return []


class CamController:
    def __init__(self, lib=None):
        self.lib = lib or Library()
        self.ops, self._id = [], 1
        self.program = ""
        self.sketch_provider = lambda i: None
        self.sketch_count = lambda: 0
        self.messages = []

    # ------------------------------------------------------------ context
    def machine(self):
        return self.lib.current("machines")

    def post(self):
        m = self.machine()
        return self.lib.post_for_machine(m)

    def tool_by_name(self, label):
        for t in self.lib.list("tools"):
            if f"T{t['number']} {t['name']}" == label:
                return t
        return None

    def tool_labels(self):
        return [f"T{t['number']} {t['name']}" for t in self.lib.list("tools") if t["type"] != "Probe"]

    # --------------------------------------------------------------- ops CRUD
    def add_op(self, kind, params, name=None, raw=None, feats=None):
        op = {"id": self._id, "kind": kind, "name": name or kind.title(), "params": dict(params), "raw": raw, "feats": feats or []}
        self._id += 1
        self.ops.append(op)
        return op

    def get_op(self, oid):
        return next((o for o in self.ops if o["id"] == oid), None)

    def update_op(self, oid, params=None, name=None):
        o = self.get_op(oid)
        if o:
            if params is not None:
                o["params"].update(params)
            if name:
                o["name"] = name
        return o

    def delete_op(self, oid):
        self.ops = [o for o in self.ops if o["id"] != oid]

    def move_op(self, oid, delta):
        i = next((k for k, o in enumerate(self.ops) if o["id"] == oid), None)
        if i is not None:
            j = max(0, min(len(self.ops) - 1, i + delta))
            self.ops.insert(j, self.ops.pop(i))

    def add_probe(self, kind, params):
        lines, feats = PB.generate(kind, params)
        return self.add_op("probe", {"cycle": kind, **params}, name=f"Probe {kind}", raw=lines, feats=feats)

    def regenerate_probe(self, op):
        p = dict(op["params"])
        kind = p.pop("cycle")
        op["raw"], op["feats"] = PB.generate(kind, p)

    # ------------------------------------------------------------- build
    def _sketch(self, label):
        try:
            idx = int(str(label).replace("Sketch", "")) - 1
        except ValueError:
            return None
        return self.sketch_provider(idx)

    def build_ops(self):
        out, self.messages = [], []
        stock = self.lib.current("stocks")
        for o in self.ops:
            k, p = o["kind"], o["params"]
            try:
                if k == "probe":
                    self.regenerate_probe(o)
                    out.append(TP.Op(o["name"], None, [], raw=o["raw"]))
                    continue
                if k == "raw":
                    out.append(TP.Op(o["name"], None, [], raw=o["raw"] or []))
                    continue
                tool = self.tool_by_name(p.get("tool", ""))
                if tool is None:
                    raise ValueError("tool not found in library")
                kw = {x: p[x] for x in ("top", "depth", "step_down", "safe", "stepover", "peck", "dwell", "retract", "side", "climb") if x in p}
                for x in ("feed", "plunge"):
                    if p.get(x):
                        kw[x] = p[x]
                if k == "face":
                    b = (stock["x0"], stock["y0"], stock["x0"] + stock["dx"], stock["y0"] + stock["dy"])
                    out.append(TP.op_face(b, tool, **kw))
                    continue
                sk = self._sketch(p.get("sketch"))
                if not sk:
                    raise ValueError(f"{p.get('sketch')} not found")
                if k == "drill":
                    pts = [(e["center"].x, e["center"].y) for e in sk["items"] if e["type"] == "circle" and not e.get("is_construction")]
                    pts += [(e["p"].x, e["p"].y) for e in sk["items"] if e["type"] == "point"]
                    if not pts:
                        raise ValueError("sketch has no circles/points to drill")
                    out.append(TP.op_drill(pts, tool, **kw))
                    continue
                profs, _ = PR.extract_profiles(sk["items"])
                if not profs:
                    raise ValueError("sketch has no closed profile")
                for pr in profs:
                    out.append(TP.op_contour(pr.outer, tool, **kw) if k == "contour" else TP.op_pocket(pr.outer, tool, **kw))
            except Exception as ex:
                self.messages.append(f"{o['name']}: {ex}")
        return out

    def post_text(self, name="SOLIDMASTER"):
        ops = self.build_ops()
        poster = TP.Poster(self.post(), self.machine(), self.lib.current("offsets")["code"])
        self.program = poster.generate(ops, name)
        return self.program

    # --------------------------------------------------------- simulation
    def probe_model(self):
        feats = [f for o in self.ops if o["kind"] == "probe" for f in o["feats"]]
        return ProbeModel(feats) if feats else None

    def build_simulation(self, text):
        lib, m = self.lib, self.machine()
        offs = lib.offsets_table()
        prog = parse_program(text, offs, rapid_mm_min=float(m.get("rapid", 15000)), probe_model=self.probe_model())
        sim = Simulation(prog, lib.current("stocks"), m, lib.tools_by_number(), lib.current("analysis"), offs)
        return prog, sim

    # ---------------------------------------------------------- persistence
    def export(self):
        return {"ops": copy.deepcopy(self.ops), "next": self._id, "program": self.program, "active": dict(self.lib.active)}

    def load(self, d):
        self.ops, self._id, self.program = d.get("ops", []), d.get("next", 1), d.get("program", "")
        self.lib.active.update(d.get("active", {}))
