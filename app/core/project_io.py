"""Project file (.smproj, JSON): sketches, features, assembly, CAM operations. Pure python/numpy."""
import json
import numpy as np
from app.core.geometry.geometry_math import Point2D

VERSION = 1


def _enc(o):
    if isinstance(o, Point2D):
        return {"__p": [o.x, o.y]}
    if isinstance(o, np.ndarray):
        return {"__nd": o.tolist(), "dt": str(o.dtype)}
    if isinstance(o, (np.floating, np.integer)):
        return o.item()
    if isinstance(o, tuple):
        return list(o)
    raise TypeError(f"cannot serialise {type(o)}")


def _dec(d):
    if "__p" in d:
        return Point2D(*d["__p"])
    if "__nd" in d:
        return np.asarray(d["__nd"], dtype=d.get("dt", "float64"))
    return d


def dumps(project):
    return json.dumps({"version": VERSION, **project}, default=_enc, indent=1)


def loads(text):
    return json.loads(text, object_hook=_dec)


def save(path, project):
    with open(path, "w", encoding="utf-8") as f:
        f.write(dumps(project))


def load(path):
    with open(path, "r", encoding="utf-8") as f:
        return loads(f.read())


def assembly_to_dict(asm):
    return {"name": asm.name, "next": [asm._cid, asm._mid],
            "components": [{"id": c.id, "name": c.name, "fixed": c.fixed, "R": c.R, "t": c.t, "verts": c.mesh.verts, "faces": c.mesh.faces,
                            "visible": c.visible} for c in asm.components],
            "mates": [{"id": m.id, "type": m.type, "a": m.a, "ref_a": m.ref_a, "b": m.b, "ref_b": m.ref_b, "value": m.value, "flip": m.flip,
                       "suppressed": m.suppressed} for m in asm.mates]}


def assembly_from_dict(d):
    from app.core.assembly.model import Assembly, Component, Mate
    from app.core.features.meshing import Mesh
    a = Assembly(d.get("name", "Assembly1"))
    for c in d.get("components", []):
        comp = Component(c["id"], c["name"], Mesh(c["verts"], c["faces"]), c.get("fixed", False))
        comp.R, comp.t, comp.visible = np.asarray(c["R"], float), np.asarray(c["t"], float), c.get("visible", True)
        a.components.append(comp)
    for m in d.get("mates", []):
        mt = Mate(m["id"], m["type"], m["a"], m["ref_a"], m["b"], m["ref_b"], m["value"], m.get("flip", False))
        mt.suppressed = m.get("suppressed", False)
        a.mates.append(mt)
    a._cid, a._mid = d.get("next", [1, 1])
    a.solve()
    return a
