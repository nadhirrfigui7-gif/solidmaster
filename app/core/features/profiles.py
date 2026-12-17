"""Closed-profile extraction from sketch entities + polygon triangulation (holes supported). Pure python."""
import math
from app.core.sketch import geometry as G

TOL = 1e-3


class Profile:
    def __init__(self, outer, holes=None):
        self.outer = [tuple(p) for p in outer]
        self.holes = [[tuple(p) for p in h] for h in (holes or [])]

    def all_loops(self):
        return [self.outer] + self.holes

    def centroid(self):
        n = len(self.outer)
        return (sum(p[0] for p in self.outer) / n, sum(p[1] for p in self.outer) / n)


def area(loop):
    n = len(loop)
    return 0.5 * sum(loop[i][0] * loop[(i + 1) % n][1] - loop[(i + 1) % n][0] * loop[i][1] for i in range(n))


def point_in_poly(p, loop):
    x, y, inside = p[0], p[1], False
    n = len(loop)
    for i in range(n):
        x1, y1, x2, y2 = loop[i][0], loop[i][1], loop[(i + 1) % n][0], loop[(i + 1) % n][1]
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1 + 1e-300) + x1:
            inside = not inside
    return inside


def _chain_loops(segs):
    """segs: open polylines -> (closed_loops, open_chains)"""
    segs = [list(s) for s in segs if len(s) >= 2]
    loops, opens = [], []
    while segs:
        chain = segs.pop(0)
        grew = True
        while grew:
            grew = False
            if G.dist(chain[0], chain[-1]) < TOL and len(chain) > 2:
                break
            for i, s in enumerate(segs):
                if G.dist(chain[-1], s[0]) < TOL:
                    chain += s[1:]
                elif G.dist(chain[-1], s[-1]) < TOL:
                    chain += list(reversed(s))[1:]
                elif G.dist(chain[0], s[-1]) < TOL:
                    chain = s[:-1] + chain
                elif G.dist(chain[0], s[0]) < TOL:
                    chain = list(reversed(s))[:-1] + chain
                else:
                    continue
                segs.pop(i)
                grew = True
                break
        if G.dist(chain[0], chain[-1]) < TOL and len(chain) > 3:
            loops.append(chain[:-1])
        else:
            opens.append(chain)
    return loops, opens


def extract_profiles(entities):
    """returns (profiles, open_chains). Construction geometry, points and text are ignored."""
    closed, open_segs = [], []
    for e in entities:
        if e.get("is_construction") or e["type"] in ("point", "text"):
            continue
        pl = G.entity_polyline(e)
        if G.is_closed_entity(e):
            closed.append(pl[:-1] if G.dist(pl[0], pl[-1]) < TOL else pl)
        elif len(pl) >= 2:
            open_segs.append(pl)
    loops, opens = _chain_loops(open_segs)
    loops += closed
    loops = [l for l in loops if len(l) >= 3 and abs(area(l)) > 1e-6]
    depth = [sum(1 for j, o in enumerate(loops) if j != i and abs(area(o)) > abs(area(l)) and point_in_poly(l[0], o))
             for i, l in enumerate(loops)]
    profiles = []
    for i, l in enumerate(loops):
        if depth[i] % 2 == 0:
            holes = [h for j, h in enumerate(loops) if depth[j] == depth[i] + 1 and point_in_poly(h[0], l)]
            profiles.append(Profile(l, holes))
    return profiles, opens


def chain_polyline(entities):
    """longest open chain (or loop) of a sketch - used as sweep path / rib centre-line"""
    segs = [G.entity_polyline(e) for e in entities if not e.get("is_construction") and e["type"] not in ("point", "text")]
    loops, opens = _chain_loops(segs)
    cands = opens + [l + [l[0]] for l in loops]
    return max(cands, key=len) if cands else []


def _cross(o, a, b):
    return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])


def _seg_cross(a, b, c, d):
    return (_cross(a, b, c) * _cross(a, b, d) < -1e-12) and (_cross(c, d, a) * _cross(c, d, b) < -1e-12)


def _in_tri(p, a, b, c):
    return _cross(a, b, p) > 1e-12 and _cross(b, c, p) > 1e-12 and _cross(c, a, p) > 1e-12


def triangulate(outer, holes=()):
    """ear clipping with hole bridging -> (points, CCW triangles as index triples)"""
    pts = [tuple(p) for p in outer]
    idx = list(range(len(pts)))
    if area(pts) < 0:
        idx.reverse()
    hole_idx = []
    for h in holes:
        base = len(pts)
        pts += [tuple(p) for p in h]
        ids = list(range(base, base + len(h)))
        if area(h) > 0:
            ids.reverse()
        hole_idx.append(ids)
    hole_idx.sort(key=lambda ids: -max(pts[i][0] for i in ids))
    for hid in hole_idx:
        m = max(hid, key=lambda i: pts[i][0])
        edges = [(pts[idx[k]], pts[idx[(k + 1) % len(idx)]]) for k in range(len(idx))]
        for h2 in hole_idx:
            edges += [(pts[h2[k]], pts[h2[(k + 1) % len(h2)]]) for k in range(len(h2))]
        best = None
        for k in sorted(range(len(idx)), key=lambda k: G.dist(pts[idx[k]], pts[m])):
            v = pts[idx[k]]
            if all(not _seg_cross(pts[m], v, a, b) for a, b in edges):
                best = k
                break
        if best is None:
            continue
        mp = hid.index(m)
        ring = hid[mp:] + hid[:mp] + [m]
        idx = idx[:best + 1] + ring + [idx[best]] + idx[best + 1:]
    tris, guard = [], 0
    while len(idx) > 3 and guard < 20000:
        guard += 1
        n, clipped = len(idx), False
        for k in range(n):
            i0, i1, i2 = idx[k - 1], idx[k], idx[(k + 1) % n]
            a, b, c = pts[i0], pts[i1], pts[i2]
            if _cross(a, b, c) <= 1e-12:
                continue
            if any(pts[j] not in (a, b, c) and _in_tri(pts[j], a, b, c) for j in idx if j not in (i0, i1, i2)):
                continue
            tris.append((i0, i1, i2))
            idx.pop(k)
            clipped = True
            break
        if not clipped:
            drop = next((k for k in range(n) if abs(_cross(pts[idx[k - 1]], pts[idx[k]], pts[idx[(k + 1) % n]])) <= 1e-9), None)
            if drop is None:
                break
            idx.pop(drop)
    if len(idx) == 3 and _cross(pts[idx[0]], pts[idx[1]], pts[idx[2]]) > 1e-12:
        tris.append(tuple(idx))
    return pts, tris


def offset_loop(loop, d):
    """miter offset; positive d = outward"""
    n = len(loop)
    ccw = area(loop) > 0
    out = []
    for i in range(n):
        p0, p1, p2 = loop[i - 1], loop[i], loop[(i + 1) % n]
        e1 = G.unit((p1[0] - p0[0], p1[1] - p0[1]))
        e2 = G.unit((p2[0] - p1[0], p2[1] - p1[1]))
        n1 = (e1[1], -e1[0]) if ccw else (-e1[1], e1[0])
        n2 = (e2[1], -e2[0]) if ccw else (-e2[1], e2[0])
        bis = (n1[0] + n2[0], n1[1] + n2[1])
        bl2 = bis[0] ** 2 + bis[1] ** 2
        k = d * 2.0 / bl2 if bl2 > 0.04 else d
        out.append((p1[0] + bis[0] * k, p1[1] + bis[1] * k) if bl2 > 1e-12 else p1)
    return out


def resample_loop(loop, m):
    pts = list(loop) + [loop[0]]
    seg = [G.dist(pts[i], pts[i + 1]) for i in range(len(pts) - 1)]
    total = sum(seg)
    out, j, acc = [], 0, 0.0
    for k in range(m):
        t = total * k / m
        while j < len(seg) - 1 and acc + seg[j] < t:
            acc += seg[j]
            j += 1
        f = (t - acc) / seg[j] if seg[j] > 1e-12 else 0.0
        out.append((pts[j][0] + (pts[j + 1][0] - pts[j][0]) * f, pts[j][1] + (pts[j + 1][1] - pts[j][1]) * f))
    return out
