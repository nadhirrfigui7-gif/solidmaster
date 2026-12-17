"""Assembly (CATIA-style): components, references, mates (coincident / concentric / distance / angle / offset / parallel)
and a sequential geometric solver. Pure numpy; no Qt."""
import copy
import math
import numpy as np
from app.core.features.meshing import Mesh

MATE_TYPES = ["Coincident", "Concentric", "Distance", "Offset", "Angle", "Parallel"]
_I = np.eye(3)


def rot_between(a, b):
    a = np.asarray(a, float) / np.linalg.norm(a)
    b = np.asarray(b, float) / np.linalg.norm(b)
    c = float(a @ b)
    if c > 1 - 1e-12:
        return _I.copy()
    if c < -1 + 1e-12:
        ax = np.cross(a, [1.0, 0, 0])
        if np.linalg.norm(ax) < 1e-6:
            ax = np.cross(a, [0, 1.0, 0])
        ax /= np.linalg.norm(ax)
        return 2 * np.outer(ax, ax) - _I
    v = np.cross(a, b)
    K = np.array([[0, -v[2], v[1]], [v[2], 0, -v[0]], [-v[1], v[0], 0]])
    return _I + K + K @ K / (1 + c)


def rot_axis_angle(axis, deg):
    axis = np.asarray(axis, float)
    axis = axis / np.linalg.norm(axis)
    a = math.radians(deg)
    K = np.array([[0, -axis[2], axis[1]], [axis[2], 0, -axis[0]], [-axis[1], axis[0], 0]])
    return _I + math.sin(a) * K + (1 - math.cos(a)) * (K @ K)


class Ref:
    def __init__(self, name, kind, origin, vec):
        self.name, self.kind = name, kind              # kind: plane | axis | point
        self.origin, self.vec = np.asarray(origin, float), np.asarray(vec, float)


def bbox_refs(mesh):
    lo, hi = mesh.bbox()
    lo, hi = lo.astype(float), hi.astype(float)
    c = (lo + hi) / 2
    refs = [
        Ref("Top face (+Z)", "plane", [c[0], c[1], hi[2]], [0, 0, 1]), Ref("Bottom face (-Z)", "plane", [c[0], c[1], lo[2]], [0, 0, -1]),
        Ref("Front face (-Y)", "plane", [c[0], lo[1], c[2]], [0, -1, 0]), Ref("Back face (+Y)", "plane", [c[0], hi[1], c[2]], [0, 1, 0]),
        Ref("Left face (-X)", "plane", [lo[0], c[1], c[2]], [-1, 0, 0]), Ref("Right face (+X)", "plane", [hi[0], c[1], c[2]], [1, 0, 0]),
        Ref("Axis Z (centre)", "axis", c, [0, 0, 1]), Ref("Axis X (centre)", "axis", c, [1, 0, 0]), Ref("Axis Y (centre)", "axis", c, [0, 1, 0]),
        Ref("Centre point", "point", c, [0, 0, 1]),
    ]
    return {r.name: r for r in refs}


class Component:
    def __init__(self, cid, name, mesh, fixed=False):
        self.id, self.name, self.mesh, self.fixed = cid, name, mesh, fixed
        self.R, self.t = np.eye(3), np.zeros(3)
        self.visible, self.suppressed = True, False
        self.refs = bbox_refs(mesh)

    def world_mesh(self):
        return self.mesh.transformed(self.R, self.t)

    def world_ref(self, name):
        r = self.refs[name]
        return self.R @ r.origin + self.t, self.R @ r.vec, r.kind

    def rotate_about(self, Rot, pivot):
        self.R = Rot @ self.R
        self.t = pivot + Rot @ (self.t - pivot)


class Mate:
    def __init__(self, mid, kind, a, ref_a, b, ref_b, value=0.0, flip=False):
        self.id, self.type, self.a, self.ref_a, self.b, self.ref_b = mid, kind, a, ref_a, b, ref_b
        self.value, self.flip, self.status, self.suppressed = float(value), flip, "ok", False

    def label(self):
        v = f" = {self.value:g}" if self.type in ("Distance", "Offset", "Angle") else ""
        return f"{self.type}{v}"


class Assembly:
    def __init__(self, name="Assembly1"):
        self.name, self.components, self.mates = name, [], []
        self._cid = self._mid = 1

    # CRUD ------------------------------------------------------
    def insert(self, name, mesh, position=(0, 0, 0)):
        c = Component(self._cid, f"{name}<{sum(1 for x in self.components if x.name.startswith(name)) + 1}>", mesh, fixed=not self.components)
        c.t = np.asarray(position, float)
        self._cid += 1
        self.components.append(c)
        return c

    def comp(self, cid):
        return next((c for c in self.components if c.id == cid), None)

    def delete_component(self, cid):
        self.components = [c for c in self.components if c.id != cid]
        self.mates = [m for m in self.mates if cid not in (m.a, m.b)]
        if self.components and not any(c.fixed for c in self.components):
            self.components[0].fixed = True

    def set_fixed(self, cid, fixed=True):
        c = self.comp(cid)
        if c:
            c.fixed = fixed

    def move_component(self, cid, pos=None, rot_deg=None):
        c = self.comp(cid)
        if not c:
            return
        if pos is not None:
            c.t = np.asarray(pos, float)
        if rot_deg is not None:
            R = rot_axis_angle([0, 0, 1], rot_deg[2]) @ rot_axis_angle([0, 1, 0], rot_deg[1]) @ rot_axis_angle([1, 0, 0], rot_deg[0])
            c.R = R

    def add_mate(self, kind, a, ref_a, b, ref_b, value=0.0, flip=False):
        if a == b or not self.comp(a) or not self.comp(b):
            raise ValueError("A mate needs two different components")
        m = Mate(self._mid, kind, a, ref_a, b, ref_b, value, flip)
        self._mid += 1
        self.mates.append(m)
        self.solve()
        return m

    def edit_mate(self, mid, **kw):
        m = next((x for x in self.mates if x.id == mid), None)
        if m:
            for k, v in kw.items():
                setattr(m, k, v)
            self.solve()
        return m

    def delete_mate(self, mid):
        self.mates = [m for m in self.mates if m.id != mid]
        self.solve()

    # solver ---------------------------------------------------
    def _apply(self, m):
        A, B = self.comp(m.a), self.comp(m.b)
        if A is None or B is None:
            return 0.0
        mv_comp, ref_mv, fix_comp, ref_fix = (B, m.ref_b, A, m.ref_a)
        if B.fixed and not A.fixed:
            mv_comp, ref_mv, fix_comp, ref_fix = (A, m.ref_a, B, m.ref_b)
        if mv_comp.fixed:
            return 0.0
        oF, nF, kF = fix_comp.world_ref(ref_fix)
        oM, nM, kM = mv_comp.world_ref(ref_mv)
        nF, nM = nF / np.linalg.norm(nF), nM / np.linalg.norm(nM)
        before = (mv_comp.R.copy(), mv_comp.t.copy())
        t = m.type
        if kF == "plane" and kM == "plane":
            if t in ("Coincident", "Distance", "Offset"):
                target = -nF if not m.flip else nF
                mv_comp.rotate_about(rot_between(nM, target), oM)
            elif t == "Parallel":
                tgt = nF if float(nM @ nF) >= 0 else -nF
                mv_comp.rotate_about(rot_between(nM, tgt), oM)
            elif t == "Angle":
                cur = math.degrees(math.acos(max(-1, min(1, float(nM @ nF)))))
                ax = np.cross(nM, nF)
                if np.linalg.norm(ax) < 1e-9:
                    ax = np.cross(nF, [1.0, 0, 0]) if abs(nF[0]) < 0.9 else np.cross(nF, [0, 1.0, 0])
                mv_comp.rotate_about(rot_axis_angle(ax, cur - m.value), oM)
            oM, nM, _ = mv_comp.world_ref(ref_mv)
            if t in ("Coincident", "Distance", "Offset"):
                gap = 0.0 if t == "Coincident" else m.value
                d = float((oM - oF) @ nF) - gap
                mv_comp.t = mv_comp.t - nF * d
        elif kF == "axis" and kM == "axis":
            if t in ("Concentric", "Coincident", "Parallel"):
                tgt = nF if float(nM @ nF) >= 0 else -nF
                mv_comp.rotate_about(rot_between(nM, tgt), oM)
                if t != "Parallel":
                    oM, nM, _ = mv_comp.world_ref(ref_mv)
                    w = oM - oF
                    w = w - (w @ nF) * nF
                    mv_comp.t = mv_comp.t - w
            elif t in ("Distance", "Offset"):
                oM, nM, _ = mv_comp.world_ref(ref_mv)
                w = oM - oF
                w = w - (w @ nF) * nF
                dist = float(np.linalg.norm(w))
                dirv = w / dist if dist > 1e-9 else np.cross(nF, [1.0, 0, 0])
                mv_comp.t = mv_comp.t + dirv * (m.value - dist)
        elif kF == "point" or kM == "point":
            mv_comp.t = mv_comp.t - (oM - oF) if t == "Coincident" else mv_comp.t
        else:  # plane vs axis: axis lies in / parallel to plane, or perpendicular for concentric
            pl_n, ax_n = (nF, nM) if kF == "plane" else (nM, nF)
            if t in ("Concentric", "Coincident"):
                mv_comp.rotate_about(rot_between(ax_n if kM == "axis" else nM, pl_n if kM == "axis" else nF), oM) if kM == "axis" else None
        return float(np.linalg.norm(mv_comp.t - before[1]) + np.linalg.norm(mv_comp.R - before[0]))

    def solve(self, passes=12):
        for _ in range(passes):
            moved = sum(self._apply(m) for m in self.mates if not m.suppressed)
            if moved < 1e-9:
                break
        for m in self.mates:
            m.status = "ok" if self.residual(m) < 1e-3 else "conflict"
        return all(m.status == "ok" for m in self.mates)

    def residual(self, m):
        A, B = self.comp(m.a), self.comp(m.b)
        if not A or not B or m.suppressed:
            return 0.0
        oA, nA, kA = A.world_ref(m.ref_a)
        oB, nB, kB = B.world_ref(m.ref_b)
        if kA == "plane" and kB == "plane":
            if m.type in ("Coincident", "Distance", "Offset"):
                gap = 0.0 if m.type == "Coincident" else m.value
                return abs(float((oB - oA) @ nA) - gap) + float(np.linalg.norm(nB + nA if not m.flip else nB - nA))
            if m.type == "Parallel":
                return float(np.linalg.norm(np.cross(nA, nB)))
            ang = math.degrees(math.acos(max(-1, min(1, float(nA @ nB)))))
            return abs(ang - m.value) / 100.0
        if kA == "axis" and kB == "axis":
            w = oB - oA
            w = w - (w @ nA) * nA
            par = float(np.linalg.norm(np.cross(nA, nB)))
            if m.type in ("Concentric", "Coincident"):
                return float(np.linalg.norm(w)) + par
            if m.type == "Parallel":
                return par
            return abs(float(np.linalg.norm(w)) - m.value) + par
        return 0.0

    # reporting --------------------------------------------------
    def tree_lines(self):
        out = [self.name]
        for c in self.components:
            out.append(f"  {'(f) ' if c.fixed else ''}{c.name}")
        for m in self.mates:
            a, b = self.comp(m.a), self.comp(m.b)
            out.append(f"  Mate: {m.label()}  [{a.name} / {b.name}]  {m.status}")
        return out

    def world_meshes(self):
        return [(c, c.world_mesh()) for c in self.components if c.visible and not c.suppressed]
