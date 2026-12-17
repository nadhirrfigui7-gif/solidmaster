"""Parametric feature tree: features reference sketches (by index) and are rebuilt from the live sketch geometry,
so editing a sketch dimension and rebuilding updates the 3D body.  No Qt dependency."""
import numpy as np
from app.core.features import profiles as PR, meshing as M
from app.core.sketch import geometry as G

BOSS_RGBA = (0.45, 0.50, 0.60, 0.95)
CUT_RGBA = (0.88, 0.25, 0.25, 0.55)
NEEDS_KERNEL = {"fillet3d": "3D Fillet", "chamfer3d": "3D Chamfer", "shell": "Shell", "draft": "Draft (face)"}
REFERENCE_KINDS = {"ref_plane", "ref_axis", "coord_sys", "center_of_mass"}

NAMES = {"extrude": ("Boss-Extrude", "Cut-Extrude"), "revolve": ("Boss-Revolve", "Cut-Revolve"),
         "sweep": ("Boss-Sweep", "Cut-Sweep"), "loft": ("Boss-Loft", "Cut-Loft"), "rib": ("Rib", "Rib"),
         "hole": ("Hole", "Hole"), "linear_pattern": ("LPattern", "LPattern"), "circular_pattern": ("CPattern", "CPattern"),
         "mirror": ("Mirror", "Mirror"), "ref_plane": ("Plane", "Plane"), "ref_axis": ("Axis", "Axis"),
         "coord_sys": ("Coordinate System", "Coordinate System"), "center_of_mass": ("Center of Mass", "Center of Mass"),
         "fillet3d": ("Fillet", "Fillet"), "chamfer3d": ("Chamfer", "Chamfer"), "shell": ("Shell", "Shell"),
         "draft": ("Draft", "Draft")}


class BuildContext:
    """Adapter the UI (or a test) implements."""
    def sketch(self, index):          # -> {"plane": str, "items": [entity dicts]} | None
        raise NotImplementedError

    def to_world(self, plane):        # -> callable(uv Nx2, n) -> Nx3
        raise NotImplementedError

    def plane_frame(self, plane):     # -> (origin, u, v, n) numpy arrays
        raise NotImplementedError


class Feature:
    def __init__(self, fid, kind, name, params):
        self.id, self.kind, self.name, self.params = fid, kind, name, dict(params)
        self.suppressed = False
        self.status = "ok"

    def to_dict(self):
        return {"id": self.id, "kind": self.kind, "name": self.name, "params": self.params, "suppressed": self.suppressed}

    @staticmethod
    def from_dict(d):
        f = Feature(d["id"], d["kind"], d["name"], d["params"])
        f.suppressed = d.get("suppressed", False)
        return f


class Result:
    def __init__(self, fid, name, mesh, is_cut, status="ok"):
        self.fid, self.name, self.mesh, self.is_cut, self.status = fid, name, mesh, is_cut, status

    @property
    def rgba(self):
        return CUT_RGBA if self.is_cut else BOSS_RGBA


class FeatureTree:
    def __init__(self):
        self.features, self.results, self._next = [], [], 1
        self._counts = {}

    # ------------------------------------------------------------ CRUD
    def add(self, kind, params):
        is_cut = bool(params.get("cut"))
        base = NAMES.get(kind, (kind, kind))[1 if is_cut else 0]
        key = base
        self._counts[key] = self._counts.get(key, 0) + 1
        f = Feature(self._next, kind, f"{base}{self._counts[key]}", params)
        self._next += 1
        self.features.append(f)
        return f

    def get(self, fid):
        return next((f for f in self.features if f.id == fid), None)

    def update(self, fid, **params):
        f = self.get(fid)
        if f:
            f.params.update(params)
        return f

    def delete(self, fid):
        dead = {fid} | {f.id for f in self.features if f.params.get("target") == fid}
        self.features = [f for f in self.features if f.id not in dead]
        return dead

    def rename(self, fid, name):
        f = self.get(fid)
        if f:
            f.name = name

    def move(self, fid, delta):
        i = next((k for k, f in enumerate(self.features) if f.id == fid), None)
        if i is None:
            return
        j = max(0, min(len(self.features) - 1, i + delta))
        self.features.insert(j, self.features.pop(i))

    def export(self):
        return {"next": self._next, "counts": dict(self._counts), "features": [f.to_dict() for f in self.features]}

    def load(self, data):
        self.features = [Feature.from_dict(d) for d in data.get("features", [])]
        self._next, self._counts = data.get("next", 1), dict(data.get("counts", {}))

    # ----------------------------------------------------------- rebuild
    def rebuild(self, ctx):
        self.results = []
        by_fid = {}
        for f in self.features:
            f.status = "ok"
            if f.suppressed:
                f.status = "suppressed"
                continue
            try:
                meshes = self._build(f, ctx, by_fid)
            except Exception as ex:  # keep the tree alive; surface the error on the feature
                f.status = f"error: {ex}"
                meshes = []
            by_fid[f.id] = [(m, c) for m, c in meshes]
            for m, c in meshes:
                self.results.append(Result(f.id, f.name, m, c, f.status))
        return self.results

    def stats(self):
        boss = sum(M.volume(r.mesh) for r in self.results if not r.is_cut and r.mesh is not None)
        cut = sum(M.volume(r.mesh) for r in self.results if r.is_cut and r.mesh is not None)
        return {"boss_volume": boss, "cut_volume": cut, "bodies": sum(1 for r in self.results if not r.is_cut)}

    def _profiles(self, ctx, idx):
        sk = ctx.sketch(idx)
        if not sk:
            raise ValueError(f"Sketch{idx + 1} not found")
        profs, opens = PR.extract_profiles(sk["items"])
        if not profs:
            raise ValueError(f"Sketch{idx + 1} has no closed profile")
        return sk, profs, opens

    def _build(self, f, ctx, by_fid):
        p, k = f.params, f.kind
        cut = bool(p.get("cut"))
        if k in NEEDS_KERNEL:
            f.status = f"needs B-rep kernel ({NEEDS_KERNEL[k]})"
            return []
        if k in REFERENCE_KINDS:
            return []
        if k == "extrude":
            sk, profs, _ = self._profiles(ctx, p["sketch"])
            depth = 1e4 if p.get("end") == "Through All" else float(p.get("depth", 10.0))
            if p.get("reverse"):
                depth = -depth
            mesh = M.extrude(profs, ctx.to_world(sk["plane"]), abs(depth), bool(p.get("mid")), float(p.get("draft", 0.0)))
            if depth < 0 and not p.get("mid"):
                mesh = mesh.transformed(None, -ctx.plane_frame(sk["plane"])[3] * abs(depth))
            return [(mesh, cut)]
        if k == "hole":
            c = G.arc_points((float(p["x"]), float(p["y"])), float(p["diameter"]) / 2.0, 0, 360, 48)[:-1]
            mesh = M.extrude([PR.Profile(c)], ctx.to_world(p["plane"]), abs(float(p["depth"])), False, 0.0)
            if p.get("reverse"):
                mesh = mesh.transformed(None, -ctx.plane_frame(p["plane"])[3] * abs(float(p["depth"])))
            return [(mesh, True)]
        if k == "revolve":
            sk, profs, _ = self._profiles(ctx, p["sketch"])
            a, b = self._axis(sk, p.get("axis", "Auto"))
            return [(M.revolve(profs, ctx.to_world(sk["plane"]), a, b, float(p.get("angle", 360.0))), cut)]
        if k == "sweep":
            sk, profs, _ = self._profiles(ctx, p["sketch"])
            path_sk = ctx.sketch(p["path_sketch"])
            if not path_sk:
                raise ValueError("path sketch not found")
            poly = PR.chain_polyline(path_sk["items"])
            if len(poly) < 2:
                raise ValueError("path sketch is empty")
            path3 = ctx.to_world(path_sk["plane"])(np.asarray(poly, dtype=np.float64), 0.0)
            return [(M.sweep(profs[0], path3), cut)]
        if k == "loft":
            items = [self._profiles(ctx, i) for i in p["sketches"]]
            if len(items) < 2:
                raise ValueError("loft needs two or more profiles")
            return [(M.loft([pr[1][0] for pr in items], [ctx.to_world(pr[0]["plane"]) for pr in items]), cut)]
        if k == "rib":
            sk = ctx.sketch(p["sketch"])
            poly = PR.chain_polyline(sk["items"]) if sk else []
            if len(poly) < 2:
                raise ValueError("rib needs an open sketch line")
            return [(M.rib(poly, float(p.get("thickness", 3.0)), ctx.to_world(sk["plane"]), float(p.get("depth", 10.0))), False)]
        if k in ("linear_pattern", "circular_pattern", "mirror"):
            src = by_fid.get(p.get("target"), [])
            if not src:
                raise ValueError("pattern target not found")
            org, u, v, n = ctx.plane_frame(p.get("plane", "Front Plane"))
            out = []
            for mesh, c in src:
                if k == "linear_pattern":
                    d = {"U": u, "V": v, "N": n}[p.get("direction", "U")]
                    out += [(m2, c) for m2 in M.linear_pattern(mesh, d, float(p["spacing"]), int(p["count"]))]
                elif k == "circular_pattern":
                    cen = org + u * float(p.get("cx", 0.0)) + v * float(p.get("cy", 0.0))
                    out += [(m2, c) for m2 in M.circular_pattern(mesh, cen, n, int(p["count"]), float(p.get("angle", 360.0)))]
                else:
                    out.append((mesh.mirrored(n, float(np.dot(org, n))), c))
            return out
        raise ValueError(f"unknown feature kind '{k}'")

    def _axis(self, sk, mode):
        for e in sk["items"]:
            if e["type"] == "line" and e.get("is_construction") and mode in ("Auto", "Centerline"):
                return G.xy(e["p1"]), G.xy(e["p2"])
        return ((0.0, 0.0), (1.0, 0.0)) if mode == "X Axis" else ((0.0, 0.0), (0.0, 1.0))
