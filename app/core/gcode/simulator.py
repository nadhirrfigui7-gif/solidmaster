"""Vericut-style material-removal simulation on a heightmap + collision / limit / consistency analysis.
Milling is simulated as 2.5D (one material layer per XY cell: no undercuts). Turning shows motion only."""
import math
import numpy as np
from app.core.gcode.parser import arc_samples

CUTTING_TYPES = ("Flat End Mill", "Ball End Mill", "Bull Nose", "Drill", "Face Mill", "Tap", "Boring Bar", "Turning Insert")


class Issue:
    def __init__(self, step_index, line, kind, level, msg, pos):
        self.step_index, self.line, self.kind, self.level, self.msg, self.pos = step_index, line, kind, level, msg, pos

    def __repr__(self):
        return f"[{self.level}] L{self.line} {self.kind}: {self.msg}"


class Simulation:
    def __init__(self, program, stock, machine=None, tools=None, analysis=None, offsets=None):
        self.prog = program
        self.stock = dict(stock)
        self.machine = machine or {}
        self.tools = tools or {}
        self.an = analysis or {}
        self.offsets = offsets or {}
        self.reset()

    # ------------------------------------------------------------ setup
    def reset(self):
        s = self.stock
        self.x0, self.y0, self.z0 = float(s.get("x0", 0.0)), float(s.get("y0", 0.0)), float(s.get("z0", -10.0))
        self.dx, self.dy, self.dz = float(s.get("dx", 100.0)), float(s.get("dy", 100.0)), float(s.get("dz", 10.0))
        res = float(self.an.get("resolution", 0) or max(0.5, max(self.dx, self.dy) / 160.0))
        res = max(res, max(self.dx, self.dy) / 400.0)
        self.res = res
        self.nx, self.ny = max(2, int(math.ceil(self.dx / res))), max(2, int(math.ceil(self.dy / res)))
        xs = self.x0 + (np.arange(self.nx) + 0.5) * res
        ys = self.y0 + (np.arange(self.ny) + 0.5) * res
        self.xs, self.ys = xs, ys
        if s.get("shape", "Box") == "Cylinder":
            cx, cy, r = self.x0 + self.dx / 2, self.y0 + self.dy / 2, min(self.dx, self.dy) / 2
            self.mask = np.hypot(xs[:, None] - cx, ys[None, :] - cy) <= r
        else:
            self.mask = np.ones((self.nx, self.ny), dtype=bool)
        self.top = self.z0 + self.dz
        self.H = np.where(self.mask, self.top, self.z0).astype(np.float32)
        self.H0 = self.H.copy()
        self.idx = 0
        self.issues, self._seen = [], set()
        self.removed = 0.0
        self.trail = []
        self.tool_pos = tuple(self.prog.steps[0].p0) if self.prog.steps else (0, 0, 0, 0, 0, 0)
        self.cur = None
        self.cut_time = 0.0
        self._snaps = {}
        self._snap_every = max(50, len(self.prog.steps) // 25)

    @property
    def done(self):
        return self.idx >= len(self.prog.steps)

    def stock_volume(self):
        return float(((self.H - self.z0) * self.mask).sum() * self.res ** 2)

    # ----------------------------------------------------------- tools
    def _tool(self, n):
        t = self.tools.get(n)
        if t is None:
            return None
        return t

    def _issue(self, si, step, kind, level, msg, pos):
        key = (step.line, kind)
        if key in self._seen or len(self.issues) >= int(self.an.get("max_issues", 200)):
            return
        self._seen.add(key)
        self.issues.append(Issue(si, step.line, kind, level, msg, tuple(pos[:3])))

    def _profile(self, tool, d):
        r = float(tool.get("diameter", 6.0)) / 2.0
        t = tool.get("type", "Flat End Mill")
        if t == "Ball End Mill":
            return r - np.sqrt(np.maximum(r * r - d * d, 0.0))
        if t == "Bull Nose":
            rc = min(float(tool.get("corner_radius", 0.0)), r)
            if rc <= 1e-6:
                return np.zeros_like(d)
            e = np.maximum(d - (r - rc), 0.0)
            return rc - np.sqrt(np.maximum(rc * rc - e * e, 0.0))
        return np.zeros_like(d)

    def _window(self, x, y, rad):
        i0 = max(0, int((x - rad - self.x0) / self.res))
        i1 = min(self.nx - 1, int((x + rad - self.x0) / self.res))
        j0 = max(0, int((y - rad - self.y0) / self.res))
        j1 = min(self.ny - 1, int((y + rad - self.y0) / self.res))
        if i1 < i0 or j1 < j0:
            return None
        return i0, i1 + 1, j0, j1 + 1

    def _footprint(self, x, y, rad):
        w = self._window(x, y, rad)
        if not w:
            return None
        i0, i1, j0, j1 = w
        d = np.hypot(self.xs[i0:i1, None] - x, self.ys[None, j0:j1] - y)
        return w, d

    # --------------------------------------------------------- stepping
    def step(self, n=1):
        for _ in range(n):
            if self.done:
                return False
            self._apply(self.idx, self.prog.steps[self.idx])
            self.idx += 1
            if self.idx % self._snap_every == 0 and self.idx not in self._snaps:
                self._snaps[self.idx] = (self.H.copy(), self.removed, len(self.trail), len(self.issues), self.cur, self.tool_pos)
        return not self.done

    def run_to(self, idx):
        idx = max(0, min(idx, len(self.prog.steps)))
        if idx < self.idx:
            keep = max([k for k in self._snaps if k <= idx] or [0])
            if keep:
                H, rem, nt, ni, cur, tp = self._snaps[keep]
                snaps = {k: v for k, v in self._snaps.items() if k <= keep}
                self.H, self.removed, self.cur, self.tool_pos, self.idx = H.copy(), rem, cur, tp, keep
                del self.trail[nt:]
                del self.issues[ni:]
                self._seen = {(i.line, i.kind) for i in self.issues}
                self._snaps = snaps
            else:
                snaps = {}
                self.reset()
        while self.idx < idx:
            self.step()

    def run_all(self):
        while not self.done:
            self.step(200)
        return self

    def _samples(self, s):
        if s.kind == "arc":
            return arc_samples(s)
        L = math.dist(s.p0[:3], s.p1[:3])
        n = max(1, int(L / max(self.res * 0.7, 0.05)))
        n = min(n, 2000)
        return [tuple(s.p0[i] + (s.p1[i] - s.p0[i]) * k / n for i in range(3)) for k in range(n + 1)]

    def _apply(self, si, s):
        self.cur = s
        self.tool_pos = tuple(s.p1)
        if s.kind in ("toolchange",):
            t = self._tool(s.tool)
            if t is None and self.tools:
                self._issue(si, s, "tool_missing", "warn", f"Tool T{s.tool} is not in the tool library", s.p1)
            return
        if s.kind not in ("rapid", "feed", "arc", "probe"):
            return
        tool = self._tool(s.tool)
        pts = self._samples(s)
        if s.kind == "arc":
            self.trail.extend((tuple(a), tuple(b), s.kind, s.line) for a, b in zip(pts[:-1], pts[1:]))
        else:
            self.trail.append((tuple(s.p0[:3]), tuple(s.p1[:3]), s.kind, s.line))
        an = self.an
        # machine travel limits (machine coords = WCS + offset)
        off = self.offsets.get(s.wcs, [0.0] * 6)
        m = self.machine
        if an.get("check_limits", True) and m:
            for i, a in enumerate("xyz"):
                lo, hi = m.get(f"{a}_min"), m.get(f"{a}_max")
                if lo is None or hi is None or (lo == 0 and hi == 0):
                    continue
                v = s.p1[i] + off[i]
                if v < lo - 1e-6 or v > hi + 1e-6:
                    self._issue(si, s, f"limit_{a}", "error", f"{a.upper()} travel limit exceeded ({v:.2f} not in [{lo:g}, {hi:g}])", s.p1)
        if s.feed in (None, 0) and s.kind in ("feed", "arc"):
            self._issue(si, s, "no_feed", "warn", "Cutting move without feed rate", s.p1)
        if tool is None:
            return
        r = float(tool.get("diameter", 6.0)) / 2.0
        cutting_tool = tool.get("type", "Flat End Mill") in CUTTING_TYPES and s.kind != "probe"
        hold_r = float(tool.get("holder_dia", 0) or 0) / 2.0 or float(m.get("holder_radius", 0) or 0)
        stick = float(tool.get("stickout", 0) or 0) or float(tool.get("flute_length", 20.0)) + 5.0
        flute = float(tool.get("flute_length", 1e9) or 1e9)
        for (x, y, z) in pts:
            fp = self._footprint(x, y, r)
            if fp is not None:
                (i0, i1, j0, j1), d = fp
                inside = (d <= r) & self.mask[i0:i1, j0:j1]
                Hw = self.H[i0:i1, j0:j1]
                prof = self._profile(tool, d)
                zc = (z + prof).astype(np.float32)
                if inside.any():
                    hmax = float(Hw[inside].max())
                    if s.kind == "rapid" and an.get("check_rapid", True) and hmax > z + 0.01:
                        self._issue(si, s, "rapid_in_material", "error", "Rapid move through material", (x, y, z))
                    if s.kind in ("feed", "arc") and cutting_tool:
                        if s.spin == 0 and hmax > z + 0.01:
                            self._issue(si, s, "spindle_off", "error", "Cutting with spindle stopped", (x, y, z))
                        if hmax - z > flute + 0.01 and an.get("check_flute", True):
                            self._issue(si, s, "flute_length", "error", f"Cut depth {hmax - z:.2f} exceeds flute length {flute:g}", (x, y, z))
                        new = np.where(inside, np.minimum(Hw, zc), Hw)
                        self.removed += float((Hw - new).sum()) * self.res ** 2
                        self.H[i0:i1, j0:j1] = new
                    if z < self.z0 - 0.01 and s.kind != "rapid" and an.get("check_fixture", True):
                        self._issue(si, s, "fixture", "error", "Tool below stock bottom (table / fixture crash)", (x, y, z))
            if hold_r > 0 and an.get("check_holder", True):
                hp = self._footprint(x, y, hold_r)
                if hp is not None:
                    (i0, i1, j0, j1), d = hp
                    ins = (d <= hold_r) & self.mask[i0:i1, j0:j1]
                    if ins.any() and float(self.H[i0:i1, j0:j1][ins].max()) > z + stick + 0.01:
                        self._issue(si, s, "holder", "error", "Tool holder collides with stock", (x, y, z))

    # ------------------------------------------------------------ results
    def report(self):
        errs = [i for i in self.issues if i.level == "error"]
        return {"steps": len(self.prog.steps), "executed": self.idx, "removed_volume": self.removed,
                "stock_volume": self.stock_volume(), "errors": len(errs), "warnings": len(self.issues) - len(errs),
                "est_time_s": self.prog.time_s, "tools": list(self.prog.tools_used)}

    def report_text(self):
        r = self.report()
        out = ["SolidMaster Verify report", "=" * 28,
               f"Steps executed : {r['executed']}/{r['steps']}", f"Tools used     : {', '.join('T%d' % t for t in r['tools']) or '-'}",
               f"Estimated time : {r['est_time_s'] / 60:.1f} min", f"Removed volume : {r['removed_volume']:.1f} mm3",
               f"Stock remaining: {r['stock_volume']:.1f} mm3", f"Errors / warnings: {r['errors']} / {r['warnings']}", ""]
        out += [repr(i) for i in self.issues] or ["No collisions or limit violations detected."]
        for ln, lvl, msg in self.prog.issues:
            out.append(f"[{lvl}] L{ln} parser: {msg}")
        return "\n".join(out)

    def stock_mesh(self):
        """(verts Nx3, faces Mx3, colors Nx4) for the current stock surface incl. skirt"""
        nx, ny = self.nx, self.ny
        X, Y = np.meshgrid(self.xs, self.ys, indexing="ij")
        top = np.column_stack([X.ravel(), Y.ravel(), self.H.ravel()])
        h = (self.H.ravel() - self.z0) / max(self.dz, 1e-6)
        cut = (self.H.ravel() < self.H0.ravel() - 1e-3)
        col = np.zeros((nx * ny, 4), dtype=np.float32)
        col[:] = (0.62, 0.70, 0.82, 1.0)
        shade = (0.55 + 0.45 * np.clip(h, 0, 1))[:, None]
        col[cut, :3] = np.array([0.95, 0.62, 0.15], dtype=np.float32) * shade[cut]
        idx = np.arange(nx * ny).reshape(nx, ny)
        a, b, c, d = idx[:-1, :-1].ravel(), idx[1:, :-1].ravel(), idx[1:, 1:].ravel(), idx[:-1, 1:].ravel()
        ok = self.mask[:-1, :-1].ravel() | self.mask[1:, 1:].ravel()
        faces = np.vstack([np.column_stack([a, b, c])[ok], np.column_stack([a, c, d])[ok]])
        verts = [top]
        cols = [col]
        edges = [idx[:, 0], idx[:, -1], idx[0, :], idx[-1, :]]
        base = nx * ny
        extra = []
        for e in edges:
            bot = top[e].copy()
            bot[:, 2] = self.z0
            verts.append(bot)
            cols.append(np.tile(np.array([[0.40, 0.45, 0.55, 1.0]], dtype=np.float32), (len(e), 1)))
            n = len(e)
            for k in range(n - 1):
                extra += [(e[k], e[k + 1], base + k + 1), (e[k], base + k + 1, base + k)]
            base += n
        if extra:
            faces = np.vstack([faces, np.asarray(extra)])
        return np.vstack(verts).astype(np.float32), faces.astype(np.int32), np.vstack(cols)
