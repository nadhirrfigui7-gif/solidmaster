"""Tiny mesh primitives (numpy) for the machine model."""
import math
import numpy as np


def box(cx, cy, cz, sx, sy, sz):
    x, y, z = sx / 2.0, sy / 2.0, sz / 2.0
    v = np.array([[cx + a * x, cy + b * y, cz + c * z] for a in (-1, 1) for b in (-1, 1) for c in (-1, 1)], dtype=np.float32)
    f = np.array([(0, 1, 3), (0, 3, 2), (4, 6, 7), (4, 7, 5), (0, 4, 5), (0, 5, 1), (2, 3, 7), (2, 7, 6), (0, 2, 6), (0, 6, 4), (1, 5, 7), (1, 7, 3)], dtype=np.int32)
    return v, f


def cylinder(cx, cy, z0, z1, r, seg=28, r_top=None):
    r_top = r if r_top is None else r_top
    ang = np.linspace(0, 2 * math.pi, seg, endpoint=False)
    bot = np.column_stack([cx + r * np.cos(ang), cy + r * np.sin(ang), np.full(seg, z0)])
    top = np.column_stack([cx + r_top * np.cos(ang), cy + r_top * np.sin(ang), np.full(seg, z1)])
    v = np.vstack([bot, top, [[cx, cy, z0]], [[cx, cy, z1]]]).astype(np.float32)
    f = []
    for i in range(seg):
        j = (i + 1) % seg
        f += [(i, j, seg + j), (i, seg + j, seg + i), (2 * seg, j, i), (2 * seg + 1, seg + i, seg + j)]
    return v, np.array(f, dtype=np.int32)


def sphere(cx, cy, cz, r, n=10):
    pts, faces = [], []
    for i in range(n + 1):
        th = math.pi * i / n
        for j in range(2 * n):
            ph = math.pi * j / n
            pts.append((cx + r * math.sin(th) * math.cos(ph), cy + r * math.sin(th) * math.sin(ph), cz + r * math.cos(th)))
    for i in range(n):
        for j in range(2 * n):
            a, b = i * 2 * n + j, i * 2 * n + (j + 1) % (2 * n)
            faces += [(a, b, b + 2 * n), (a, b + 2 * n, a + 2 * n)]
    return np.array(pts, dtype=np.float32), np.array(faces, dtype=np.int32)


def merge(parts):
    vs, fs, off = [], [], 0
    for v, f in parts:
        vs.append(v)
        fs.append(f + off)
        off += len(v)
    return np.vstack(vs), np.vstack(fs)


def rot_xy(a_deg, b_deg):
    a, b = math.radians(a_deg), math.radians(b_deg)
    rx = np.array([[1, 0, 0], [0, math.cos(a), -math.sin(a)], [0, math.sin(a), math.cos(a)]])
    ry = np.array([[math.cos(b), 0, math.sin(b)], [0, 1, 0], [-math.sin(b), 0, math.cos(b)]])
    return rx @ ry
