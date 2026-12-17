"""اختبارات وحدة سريعة."""
from app.core.math3d import Vector2, Vector3
from app.core.sketch import Sketch2D, SketchEntity
from app.core.gcode_parser import GCodeParser
from app.core.simulator import GCodeSimulator
from app.core.cam_engine import MachineDefinition


def test_vector_cross():
    r = Vector3(1, 0, 0).cross(Vector3(0, 1, 0))
    assert abs(r.z - 1) < 1e-9


def test_sketch_solve_under_defined():
    s = Sketch2D()
    s.add_entity(SketchEntity("line", (0, 0), (10, 0)))
    assert s.status() == "Under Defined"


def test_sketch_fully_defined():
    s = Sketch2D()
    e = s.add_entity(SketchEntity("line", (0, 0), (10, 0)))
    s.add_relation("horizontal", [e.id])
    s.add_relation("dimension", [e.id], 10.0)
    assert s.status() == "Fully Defined"


def test_gcode_parser():
    code = "G00 X0 Y0\nG01 X10 Y0 F1200\nM30"
    prog = GCodeParser().parse(code)
    assert len(prog.lines) >= 2


def test_simulator_success():
    code = "G00 X0 Y0 Z5\nG01 X10 Y0 Z-1 F1200\nM30"
    rep = GCodeSimulator(MachineDefinition()).simulate(code)
    assert rep.total_distance_mm > 0