"""Virtual part used to emulate probe 'skip' contacts while simulating G31 cycles."""
import math


class ProbeModel:
    """features: dicts. kinds: bore{cx,cy,r} boss{cx,cy,r} plane_x{x} plane_y{y} plane_z{z} (all in WCS mm).
    Tool centre (stylus ball of radius `pr`) stops at first contact along the move."""
    def __init__(self, features=None, pr=0.0):
        self.features, self.pr = list(features or []), float(pr)

    def contact(self, a, b):
        best = None
        d = [b[i] - a[i] for i in range(3)]
        L = math.sqrt(sum(v * v for v in d))
        if L < 1e-9:
            return None
        for f in self.features:
            t = self._hit(f, a, d)
            if t is not None and 0.0 <= t <= 1.0 and (best is None or t < best):
                best = t
        return None if best is None else tuple(a[i] + d[i] * best for i in range(3))

    def _hit(self, f, a, d):
        k, pr = f["kind"], self.pr
        if k in ("plane_x", "plane_y", "plane_z"):
            i = "xyz".index(k[-1])
            if abs(d[i]) < 1e-12:
                return None
            plane = f[k[-1]]
            off = 0.0 if i == 2 else pr
            target = plane - off if a[i] < plane else plane + off
            t = (target - a[i]) / d[i]
            return t if t >= 0.0 else None
        if k in ("bore", "boss"):
            R = f["r"] - pr if k == "bore" else f["r"] + pr
            fx, fy = a[0] - f["cx"], a[1] - f["cy"]
            A = d[0] ** 2 + d[1] ** 2
            if A < 1e-12:
                return None
            B = 2 * (fx * d[0] + fy * d[1])
            C = fx * fx + fy * fy - R * R
            disc = B * B - 4 * A * C
            if disc < 0:
                return None
            sq = math.sqrt(disc)
            ts = sorted(t for t in ((-B - sq) / (2 * A), (-B + sq) / (2 * A)) if t >= -1e-9)
            return ts[0] if ts else None
        return None
