"""Triangle-mesh feature generators (extrude / revolve / sweep / loft / rib / patterns). numpy only.
`to_world(uv, n)` maps Nx2 sketch coords + a normal offset to Nx3 world coords (supplied by the viewport)."""
import math
import numpy as np
from app.core.features import profiles as PR


class Mesh:
    def __init__(self, verts, faces):
        self.verts = np.asarray(verts, dtype=np.float32).reshape(-1, 3)
        self.faces = np.asarray(faces, dtype=np.int32).reshape(-1, 3)

    def transformed(self, R=None, t=None):
        v = self.verts.astype(np.float64)
        if R is not None:
            v = v @ np.asarray(R, dtype=np.float64).T
        if t is not None:
            v = v + np.asarray(t, dtype=np.float64)
        return Mesh(v, self.faces.copy())

    def mirrored(self, n, d):
        n = np.asarray(n, dtype=np.float64)
        n = n / np.linalg.norm(n)
        v = self.verts.astype(np.float64)
        v = v - 2.0 * ((v @ n) - d)[:, None] * n[None, :]
        return Mesh(v, self.faces[:, ::-1].copy())

    def bbox(self):
        return self.verts.min(axis=0), self.verts.max(axis=0)


def merge(meshes):
    meshes = [m for m in meshes if m is not None and len(m.faces)]
    if not meshes:
        return None
    off, vs, fs = 0, [], []
    for m in meshes:
        vs.append(m.verts)
        fs.append(m.faces + off)
        off += len(m.verts)
    return Mesh(np.vstack(vs), np.vstack(fs))


class _Acc:
    def __init__(self):
        self.v, self.f, self.n = [], [], 0

    def add(self, verts, faces):
        verts = np.asarray(verts, dtype=np.float64)
        self.v.append(verts)
        self.f += [(a + self.n, b + self.n, c + self.n) for a, b, c in faces]
        self.n += len(verts)

    def mesh(self):
        return Mesh(np.vstack(self.v), self.f) if self.v else None


def _wall_faces(n):
    f = []
    for i in range(n):
        j = (i + 1) % n
        f += [(i, j, j + n), (i, j + n, i + n)]
    return f


def extrude_profile(profile, to_world, z0, z1, draft_deg=0.0):
    if z1 < z0:
        z0, z1 = z1, z0
    k = math.tan(math.radians(draft_deg)) * (z1 - z0) if draft_deg else 0.0
    loops = profile.all_loops()
    acc = _Acc()
    pts2, tris = PR.triangulate(profile.outer, profile.holes)
    acc.add(to_world(np.asarray(pts2, dtype=np.float64), z0), [(a, c, b) for a, b, c in tris])
    if k:
        top_loops = [PR.offset_loop(l, -k if i == 0 else k) for i, l in enumerate(loops)]
        p3, t3 = PR.triangulate(top_loops[0], top_loops[1:])
    else:
        top_loops, p3, t3 = loops, pts2, tris
    acc.add(to_world(np.asarray(p3, dtype=np.float64), z1), t3)
    for li, (l, tl) in enumerate(zip(loops, top_loops)):
        want_ccw = li == 0                       # outer CCW, holes CW => wall normals face away from material
        if (PR.area(l) > 0) != want_ccw:
            l, tl = l[::-1], tl[::-1]
        b = to_world(np.asarray(l, dtype=np.float64), z0)
        t = to_world(np.asarray(tl, dtype=np.float64), z1)
        acc.add(np.vstack([b, t]), _wall_faces(len(l)))
    return acc.mesh()


def extrude(profiles, to_world, depth, mid_plane=False, draft_deg=0.0):
    z0, z1 = (-depth / 2.0, depth / 2.0) if mid_plane else (0.0, depth)
    return merge([extrude_profile(p, to_world, z0, z1, draft_deg) for p in profiles])


def _rodrigues(v, axis, ang):
    c, s = math.cos(ang), math.sin(ang)
    return v * c + np.cross(axis, v) * s + axis * (v @ axis) * (1 - c)


def _ring(wf, rad, ax, ang):
    return np.asarray([wf[i] + _rodrigues(rad[i], ax, ang) for i in range(len(wf))])


def revolve(profiles, to_world, axis_a, axis_b, angle_deg=360.0):
    a2, b2 = np.asarray(axis_a, float), np.asarray(axis_b, float)
    d2 = b2 - a2
    L = np.linalg.norm(d2)
    if L < 1e-9:
        return None
    d2 = d2 / L
    w = to_world(np.asarray([a2, b2]), 0.0).astype(np.float64)
    ax = w[1] - w[0]
    ax = ax / np.linalg.norm(ax)
    full = abs(angle_deg) >= 359.999
    steps = max(8, int(abs(angle_deg) / 6.0))

    def split(arr):
        arr = np.asarray(arr, dtype=np.float64)
        foot = a2[None, :] + ((arr - a2) @ d2)[:, None] * d2[None, :]
        wf = to_world(foot, 0.0).astype(np.float64)
        return wf, to_world(arr, 0.0).astype(np.float64) - wf

    acc = _Acc()
    for pr in profiles:
        for l in pr.all_loops():
            wf, rad = split(l)
            n = len(wf)
            nsl = steps if full else steps + 1
            rings = [_ring(wf, rad, ax, math.radians(angle_deg) * s / steps) for s in range(nsl)]
            faces = []
            for s in range(nsl if full else nsl - 1):
                s2 = (s + 1) % nsl
                for i in range(n):
                    j = (i + 1) % n
                    a, b, c, d = s * n + i, s * n + j, s2 * n + j, s2 * n + i
                    faces += [(a, b, c), (a, c, d)]
            acc.add(np.vstack(rings), faces)
        if not full:
            pts2, tris = PR.triangulate(pr.outer, pr.holes)
            wf, rad = split(pts2)
            acc.add(_ring(wf, rad, ax, 0.0), tris)
            acc.add(_ring(wf, rad, ax, math.radians(angle_deg)), [(a, c, b) for a, b, c in tris])
    return acc.mesh()


def _frames(path):
    path = np.asarray(path, dtype=np.float64)
    n = len(path)
    T = np.zeros_like(path)
    for i in range(n):
        v = path[min(n - 1, i + 1)] - path[max(0, i - 1)]
        T[i] = v / (np.linalg.norm(v) + 1e-12)
    ref = np.array([0.0, 0.0, 1.0]) if abs(T[0][2]) < 0.9 else np.array([1.0, 0.0, 0.0])
    N0 = np.cross(T[0], np.cross(ref, T[0]))
    N0 /= np.linalg.norm(N0)
    Ns, Bs = [N0], [np.cross(T[0], N0)]
    for i in range(1, n):
        ax = np.cross(T[i - 1], T[i])
        s = np.linalg.norm(ax)
        N = Ns[-1]
        if s > 1e-9:
            N = _rodrigues(N, ax / s, math.atan2(s, float(T[i - 1] @ T[i])))
        Ns.append(N)
        Bs.append(np.cross(T[i], N))
    return np.asarray(Ns), np.asarray(Bs)


def sweep(profile, path_world):
    """sweep the profile (placed by its centroid on the path start) along a world polyline"""
    path = np.asarray(path_world, dtype=np.float64)
    if len(path) < 2:
        return None
    N, B = _frames(path)
    loop = np.asarray(profile.outer, dtype=np.float64) - np.asarray(profile.centroid())
    n, m = len(loop), len(path)
    verts = [path[i] + loop[k, 0] * N[i] + loop[k, 1] * B[i] for i in range(m) for k in range(n)]
    faces = []
    for i in range(m - 1):
        for k in range(n):
            k2 = (k + 1) % n
            a, b, c, d = i * n + k, i * n + k2, (i + 1) * n + k2, (i + 1) * n + k
            faces += [(a, b, c), (a, c, d)]
    pts2, tris = PR.triangulate([tuple(p) for p in loop], [])
    if len(pts2) == n:
        faces += [(a, c, b) for a, b, c in tris]
        base = (m - 1) * n
        faces += [(a + base, b + base, c + base) for a, b, c in tris]
    return Mesh(verts, faces)


def loft(profiles, to_worlds, samples=64):
    rings, caps = [], []
    for pr, tw in zip(profiles, to_worlds):
        loop = list(pr.outer)
        if PR.area(loop) < 0:
            loop.reverse()
        rs = PR.resample_loop(loop, samples)
        rings.append(tw(np.asarray(rs, dtype=np.float64), 0.0).astype(np.float64))
        caps.append(np.asarray(rs))
    for i in range(1, len(rings)):
        shift = int(np.argmin(np.linalg.norm(rings[i] - rings[i - 1][0], axis=1)))
        rings[i] = np.roll(rings[i], -shift, axis=0)
        caps[i] = np.roll(caps[i], -shift, axis=0)
    n = samples
    faces = []
    for r in range(len(rings) - 1):
        for k in range(n):
            k2 = (k + 1) % n
            a, b, c, d = r * n + k, r * n + k2, (r + 1) * n + k2, (r + 1) * n + k
            faces += [(a, b, c), (a, c, d)]
    _, tris = PR.triangulate([tuple(p) for p in caps[0]], [])
    faces += [(a, c, b) for a, b, c in tris]
    _, tris = PR.triangulate([tuple(p) for p in caps[-1]], [])
    base = (len(rings) - 1) * n
    faces += [(a + base, b + base, c + base) for a, b, c in tris]
    return Mesh(np.vstack(rings), faces)


def rib(polyline, thickness, to_world, depth):
    out = []
    for i in range(len(polyline) - 1):
        a, b = polyline[i], polyline[i + 1]
        ln = math.hypot(b[0] - a[0], b[1] - a[1])
        if ln < 1e-9:
            continue
        n = (-(b[1] - a[1]) / ln * thickness / 2, (b[0] - a[0]) / ln * thickness / 2)
        quad = [(a[0] + n[0], a[1] + n[1]), (b[0] + n[0], b[1] + n[1]), (b[0] - n[0], b[1] - n[1]), (a[0] - n[0], a[1] - n[1])]
        out.append(extrude_profile(PR.Profile(quad), to_world, 0.0, depth))
    return merge(out)


def rot_matrix(axis, deg):
    axis = np.asarray(axis, dtype=np.float64)
    axis = axis / np.linalg.norm(axis)
    a = math.radians(deg)
    K = np.array([[0, -axis[2], axis[1]], [axis[2], 0, -axis[0]], [-axis[1], axis[0], 0]])
    return np.eye(3) + math.sin(a) * K + (1 - math.cos(a)) * (K @ K)


def linear_pattern(mesh, direction, spacing, count):
    d = np.asarray(direction, dtype=np.float64)
    d = d / np.linalg.norm(d)
    return [mesh.transformed(None, d * spacing * i) for i in range(1, int(count))]


def circular_pattern(mesh, axis_point, axis_dir, count, total_deg=360.0):
    p = np.asarray(axis_point, dtype=np.float64)
    step = total_deg / count if abs(total_deg - 360.0) < 1e-9 else total_deg / max(1, count - 1)
    out = []
    for i in range(1, int(count)):
        R = rot_matrix(axis_dir, step * i)
        out.append(Mesh((mesh.verts.astype(np.float64) - p) @ R.T + p, mesh.faces.copy()))
    return out


def volume(mesh):
    v = mesh.verts.astype(np.float64)
    f = mesh.faces
    return abs(float(np.einsum("ij,ij->i", v[f[:, 0]], np.cross(v[f[:, 1]], v[f[:, 2]])).sum() / 6.0))
