"""Automotive design specification → design curves → section field (the main body surface).

The main body is a field of half-sections S(x, t): at every station x a planar curve in (y, z)
runs from the rocker bottom (t = 0) up the body side, over the shoulder and greenhouse, to the
top centreline (t = 1). Seven landmarks sit at fixed parameter values ``T``:

    L0 rocker bottom · L1 rocker crease · L2 widest point · L3 belt / shoulder crease ·
    L4 greenhouse base (bonnet shut line ahead of the cowl, glass base in the cabin, boot-lid shut
    line at the rear) · L5 roof rail / A-pillar (on the crown outside the greenhouse) · L6 centreline

Every landmark comes from a design curve in the spec, so landmark lines (creases, shut lines,
glass edges) are straight lines t = T_k in parameter space and stay crisp on the mesh. Between
landmarks t is arc length, so the field is smooth along t; along x every landmark curve is a C2
spline, so the field is smooth along x. Nothing here is vehicle specific: a different spec gives a
different car.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .curves import Spline1D, cubic_bezier, smoothstep, unit

T_LANDMARKS = np.array([0.0, 0.09, 0.24, 0.38, 0.46, 0.64, 1.0])
LANDMARK_NAMES = ["rocker_bottom", "rocker_crease", "widest", "belt", "greenhouse_base", "rail", "centreline"]


def _sp(points) -> Spline1D:
    p = np.asarray(points, float)
    return Spline1D(p[:, 0], p[:, 1])


@dataclass
class Tire:
    width: float
    aspect: float
    rim_in: float

    @property
    def rim_radius(self) -> float:
        return self.rim_in * 0.0254 / 2

    @property
    def radius(self) -> float:
        return self.rim_radius + self.width * self.aspect


class DesignSpec:
    def __init__(self, data: dict, source: Path | None = None):
        self.data = data
        self.source = source
        self.id = data["design_id"]
        pk = data["package"]
        self.pk = pk
        self.x_front = pk["front_axle_x"] + pk["front_overhang"]
        self.x_rear = pk["rear_axle_x"] - pk["rear_overhang"]
        t = data["tires"]
        self.tire_f = Tire(**t["front"])
        self.tire_r = Tire(**t["rear"])
        self.axle_z_f = self.tire_f.radius - t["static_deflection"]
        self.axle_z_r = self.tire_r.radius - t["static_deflection"]
        self.z_top = _sp(data["profile_top"])
        self.belt_y, self.belt_z = _sp(data["belt"]["y"]), _sp(data["belt"]["z"])
        self.max_y, self.max_z = _sp(data["side_max"]["y"]), _sp(data["side_max"]["z"])
        self.sill_y, self.sill_z = _sp(data["sill"]["y"]), _sp(data["sill"]["z"])
        self.rb_z = _sp(data["rocker_bottom"]["z"])
        self.rb_inset = data["rocker_bottom"]["inset"]
        self.gb_y, self.gb_z = _sp(data["greenhouse_base"]["y"]), _sp(data["greenhouse_base"]["z"])
        cr = data["crown"]
        self.p_hood, self.p_roof, self.p_deck = cr["hood_exponent"], cr["roof_exponent"], cr["deck_exponent"]
        rail = data["rail"]
        pts = [list(p) for p in rail["points"]]
        self.rail_x0, self.rail_x1 = pts[0][0], pts[-1][0]  # front (pillar foot), rear (backlight base corner)
        for p in (pts[0], pts[-1]):
            if p[2] is None:
                p[2] = float(self._crown_outside(p[0], p[1]))
        rp = np.array(pts, float)
        self.rail_y = Spline1D(rp[:, 0], rp[:, 1])
        self.rail_z = Spline1D(rp[:, 0], rp[:, 2])
        if rail.get("tangent_foot"):
            # V2 opt-in: the A-pillar foot leaves the cowl tangent to the crown. Ahead of rail_x0
            # L5 lies on the crown with dy/dx = 0 (smoothstep blend), so the rail spline is clamped
            # to dy/dx = 0 and dz/dx = d(crown)/dx there: L5 and the greenhouse lift become C1
            # (V1: C0, a 10.9 deg normal jump on the pillar / cowl seam).
            # The backlight-base end (rail_x1) gets the same treatment.
            e = 1e-4

            def dcrown(xe, ye):
                return float(self._crown_outside(xe + e, ye) - self._crown_outside(xe - e, ye)) / (2 * e)
            i0, i1 = int(np.argmax(rp[:, 0])), int(np.argmin(rp[:, 0]))
            self.rail_y = Spline1D(rp[:, 0], rp[:, 1], slope_lo=0.0, slope_hi=0.0)
            self.rail_z = Spline1D(rp[:, 0], rp[:, 2], slope_lo=dcrown(rp[i1, 0], rp[i1, 1]), slope_hi=dcrown(rp[i0, 0], rp[i0, 1]))
        self.crown_frac = rail["crown_fraction_outside"]
        self.rail_sharp = rail["corner_sharpness"]
        self.belt_sharp = data["belt"]["sharpness"]
        # V2 opt-in keys (absent in the V1 spec, so V1 rebuilds bit-identically):
        #  belt.sharpness_x   [[x, sharpness], ...]  crease run-out along the car
        #  section.limit_overshoot  keep the L2 -> L3 segment inside the widest line (side_max)
        #  sculpt             sculpt features per region (see foundry.automotive.surfacing.fields)
        bsx = data["belt"].get("sharpness_x")
        # Piecewise-linear (a spline through a long plateau would overshoot it).
        self.belt_sharp_x = (lambda x, a=np.asarray(sorted(bsx), float): np.interp(x, a[:, 0], a[:, 1])) if bsx else None
        self.limit_overshoot = bool(data.get("section", {}).get("limit_overshoot", False))
        self.sculpt = data.get("sculpt", {})
        self.rocker_sharp = data["sill"]["rocker_crease_sharpness"]
        self.validate()

    # ------------------------------------------------------------------ construction helpers
    @classmethod
    def load(cls, path: str | Path) -> "DesignSpec":
        p = Path(path)
        return cls(json.loads(p.read_text(encoding="utf-8")), p)

    def validate(self) -> None:
        pk = self.pk
        errs = []
        if abs(pk["front_overhang"] + pk["wheelbase"] + pk["rear_overhang"] - pk["length"]) > 1e-6:
            errs.append("front_overhang + wheelbase + rear_overhang != length")
        if abs(pk["front_axle_x"] - pk["rear_axle_x"] - pk["wheelbase"]) > 1e-6:
            errs.append("axle positions disagree with wheelbase")
        if abs(float(self.z_top(np.linspace(self.x_rear, self.x_front, 2000)).max()) - pk["height"]) > 0.006:
            errs.append(f"profile_top peak {float(self.z_top(np.linspace(self.x_rear, self.x_front, 2000)).max()):.4f} != height {pk['height']}")
        # V2: sculpt features may push the side out by a declared allowance (checked again on the
        # finished mesh by the phase runner).
        allow = pk.get("width_sculpt_allowance", 0.0)
        if abs(2 * (float(self.max_y(np.linspace(self.x_rear, self.x_front, 2000)).max()) + allow) - pk["width_body"]) > 0.006:
            errs.append("side_max does not reach width_body")
        if errs:
            raise ValueError("design spec inconsistent: " + "; ".join(errs))

    def pexp(self, x) -> np.ndarray:
        x = np.asarray(x, float)
        a = smoothstep(self.rail_x0 - 0.05, self.rail_x0 + 0.20, x)  # 1 → hood
        b = smoothstep(self.rail_x1 - 0.20, self.rail_x1 + 0.05, x)  # 0 → deck
        return a * self.p_hood + (1 - a) * (b * self.p_roof + (1 - b) * self.p_deck)

    def _crown_outside(self, x, y):
        zt, zg, yg = self.z_top(x), self.gb_z(x), self.gb_y(x)
        return zt - (zt - zg) * (np.asarray(y) / yg) ** self.pexp(x)

    def rail_point(self, x: float) -> tuple[float, float, float]:
        """L5 at station x and the greenhouse lift above the crown there (0 outside the cabin)."""
        yg = float(self.gb_y(x))
        y_out = self.crown_frac * yg
        if self.rail_x1 <= x <= self.rail_x0:
            y5 = float(self.rail_y(x))
            z5 = float(self.rail_z(x))
            lift = z5 - float(self._crown_outside(x, y5))
            return y5, z5, max(0.0, lift)
        # Outside the greenhouse L5 is a point on the crown; blend its y toward the rail ends so
        # the parameter lines stay continuous (the surface does not depend on where L5 sits).
        if x > self.rail_x0:
            w = smoothstep(self.rail_x0, self.rail_x0 + 0.30, x)
            y5 = float((1 - w) * self.rail_y(self.rail_x0) + w * y_out)
        else:
            w = smoothstep(self.rail_x1, self.rail_x1 - 0.30, x)
            y5 = float((1 - w) * self.rail_y(self.rail_x1) + w * y_out)
        return y5, float(self._crown_outside(x, y5)), 0.0

    # ------------------------------------------------------------------ sections
    def landmarks(self, x: float) -> np.ndarray:
        y5, z5, _ = self.rail_point(x)
        sy = float(self.sill_y(x))
        return np.array([
            [sy - self.rb_inset, float(self.rb_z(x))],
            [sy, float(self.sill_z(x))],
            [float(self.max_y(x)), float(self.max_z(x))],
            [float(self.belt_y(x)), float(self.belt_z(x))],
            [float(self.gb_y(x)), float(self.gb_z(x))],
            [y5, z5],
            [0.0, float(self.z_top(x))],
        ])

    def section(self, x: float, n_per_seg: int = 48) -> np.ndarray:
        """Half-section polyline (len = 6 * n_per_seg + 1) sampled so that sample index
        k * n_per_seg is landmark k and samples between landmarks are uniform in arc length."""
        L = self.landmarks(x)
        y5, z5, lift = self.rail_point(x)
        lf = float(smoothstep(0.0, 0.03, lift))
        zt = L[6, 1]
        p = float(self.pexp(x))

        def crown_dir(y):  # unit tangent moving inward along the crown anchored at L5
            dzdy = -p * (zt - z5) / y5 * (y / y5) ** (p - 1)
            return unit(np.array([-1.0, -dzdy]))

        chord = lambda a, b: unit(L[b] - L[a])  # noqa: E731
        T1 = unit(chord(0, 1) + chord(1, 2))
        T2 = np.array([0.0, 1.0])
        T3 = unit(chord(2, 3) + chord(3, 4))
        T4_in = chord(3, 4)
        glass = chord(4, 5)
        T4_out = unit((1 - lf) * crown_dir(L[4, 0]) + lf * glass)
        T5_in = unit((1 - lf) * crown_dir(y5) + lf * glass)
        segs = []

        def bez(a, ta, b, tb, ka=1.0, kb=1.0):
            d = np.linalg.norm(L[b] - L[a])
            return cubic_bezier(L[a], L[a] + ta * d / 3 * ka, L[b] - tb * d / 3 * kb, L[b], np.linspace(0, 1, 400))

        rk = 1 - self.rocker_sharp
        bk = 1 - (float(np.clip(self.belt_sharp_x(x), 0.0, 0.95)) if self.belt_sharp_x is not None else self.belt_sharp)
        rs = 1 - self.rail_sharp * lf
        segs.append(bez(0, chord(0, 1), 1, T1, 1.0, rk))
        segs.append(bez(1, T1, 2, T2, rk, 1.0))
        seg2 = bez(2, T2, 3, T3, 1.0, bk)
        if self.limit_overshoot:
            # Shorten the belt-side handle just enough that the segment stays inside the widest
            # line. Bisection gives a handle length that varies continuously with x (no banding).
            if seg2[:, 0].max() > L[2, 0] + 1e-4:
                lo, hi = 0.02, bk
                for _ in range(30):
                    mid = 0.5 * (lo + hi)
                    if bez(2, T2, 3, T3, 1.0, mid)[:, 0].max() > L[2, 0] + 1e-4:
                        hi = mid
                    else:
                        lo = mid
                seg2 = bez(2, T2, 3, T3, 1.0, lo)
        segs.append(seg2)
        segs.append(bez(3, T3, 4, T4_in, bk, 1.0))
        segs.append(bez(4, T4_out, 5, T5_in, 1.0, rs))
        yy = np.linspace(y5, 0.0, 400)
        segs.append(np.stack([yy, zt - (zt - z5) * (yy / y5) ** p], axis=1))
        out = []
        for i, sg in enumerate(segs):
            d = np.linalg.norm(np.diff(sg, axis=0), axis=1)
            s = np.concatenate([[0], np.cumsum(d)])
            u = np.linspace(0, s[-1], n_per_seg + 1)
            res = np.stack([np.interp(u, s, sg[:, 0]), np.interp(u, s, sg[:, 1])], axis=1)
            out.append(res if i == 0 else res[1:])
        return np.vstack(out)

    # ------------------------------------------------------------------ the surface field
    def main_field(self, dx: float = 0.005, n_per_seg: int = 48, x_range: tuple[float, float] | None = None) -> "SectionField":
        x0, x1 = x_range or (self.x_rear + 0.01, self.x_front - 0.03)
        xs = np.arange(x0, x1 + 1e-9, dx)
        P = np.zeros((len(xs), 6 * n_per_seg + 1, 3))
        for i, x in enumerate(xs):
            sec = self.section(float(x), n_per_seg)
            P[i, :, 0] = x
            P[i, :, 1:] = sec
        tg = np.concatenate([np.linspace(T_LANDMARKS[k], T_LANDMARKS[k + 1], n_per_seg + 1)[: -1 if k < 5 else None] for k in range(6)])
        return SectionField(xs, tg, P, crease_ts=T_LANDMARKS[1:6])

    # ------------------------------------------------------------------ package geometry
    def wheel_centres(self) -> dict[str, np.ndarray]:
        pk = self.pk
        return {
            "FL": np.array([pk["front_axle_x"], pk["track_front"] / 2, self.axle_z_f]),
            "FR": np.array([pk["front_axle_x"], -pk["track_front"] / 2, self.axle_z_f]),
            "RL": np.array([pk["rear_axle_x"], pk["track_rear"] / 2, self.axle_z_r]),
            "RR": np.array([pk["rear_axle_x"], -pk["track_rear"] / 2, self.axle_z_r]),
        }

    def arch(self, front: bool) -> tuple[float, float, float]:
        """(centre x, centre z, opening radius) of a wheel-arch opening."""
        a = self.data["wheel_arches"]["front" if front else "rear"]
        tire = self.tire_f if front else self.tire_r
        return (self.pk["front_axle_x"] if front else self.pk["rear_axle_x"],
                self.axle_z_f if front else self.axle_z_r, tire.radius + a["clearance"])


class SectionField:
    """Tabulated S(x, t) with bicubic (Catmull-Rom) interpolation; C1 between samples.

    ``crease_ts`` lists t values where the section has a designed tangent break (landmark
    creases). The t-stencil never reaches across one: the missing neighbour is replaced by linear
    extrapolation from the near side, so the crease stays crisp and the interpolant cannot
    overshoot and fold the surface next to it."""

    def __init__(self, xs: np.ndarray, ts: np.ndarray, P: np.ndarray, crease_ts=None):
        self.xs, self.ts, self.P = xs, ts, P
        brk = np.zeros(len(ts), bool)
        for c in (crease_ts if crease_ts is not None else []):
            k = int(np.argmin(np.abs(ts - c)))
            if abs(ts[k] - c) < 1e-9:
                brk[k] = True
        self.breaks = brk

    def _idx(self, grid: np.ndarray, q: np.ndarray):
        i = np.clip(np.searchsorted(grid, q) - 1, 1, len(grid) - 3)
        f = (q - grid[i]) / (grid[i + 1] - grid[i])
        return i, f

    @staticmethod
    def _cr(f):
        f2, f3 = f * f, f * f * f
        return np.stack([-0.5 * f3 + f2 - 0.5 * f, 1.5 * f3 - 2.5 * f2 + 1, -1.5 * f3 + 2 * f2 + 0.5 * f, 0.5 * f3 - 0.5 * f2], axis=-1)

    def __call__(self, x, t) -> np.ndarray:
        x = np.asarray(x, float)
        t = np.asarray(t, float)
        shape = np.broadcast(x, t).shape
        x = np.broadcast_to(x, shape).ravel()
        t = np.broadcast_to(t, shape).ravel()
        i, fx = self._idx(self.xs, x)
        j, ft = self._idx(self.ts, t)
        wx = self._cr(fx)
        wt = self._cr(ft)
        lo = self.breaks[j][:, None]      # sample j is a crease: P[j-1] lies across it
        hi = self.breaks[j + 1][:, None]  # sample j+1 is a crease: P[j+2] lies across it
        out = np.zeros((len(x), 3))
        for a in range(4):
            row = i - 1 + a
            p0, p1, p2, p3 = (self.P[row, j - 1], self.P[row, j], self.P[row, j + 1], self.P[row, j + 2])
            p0 = np.where(lo, 2 * p1 - p2, p0)
            p3 = np.where(hi, 2 * p2 - p1, p3)
            col = wt[:, 0:1] * p0 + wt[:, 1:2] * p1 + wt[:, 2:3] * p2 + wt[:, 3:4] * p3
            out += wx[:, a:a + 1] * col
        return out.reshape(shape + (3,))

    def t_at_z(self, x: float, z: float, t_lo: float = 0.0, t_hi: float = T_LANDMARKS[3]) -> float:
        """Invert z(t) on the body side (monotone between rocker bottom and belt)."""
        ts = np.linspace(t_lo, t_hi, 600)
        zs = self(np.full_like(ts, x), ts)[:, 2]
        if not (zs.min() <= z <= zs.max()):
            return float(ts[0] if z < zs.min() else ts[-1])
        k = int(np.argmax(zs >= z)) if zs[-1] > zs[0] else int(np.argmax(zs <= z))
        k = max(1, k)
        f = (z - zs[k - 1]) / (zs[k] - zs[k - 1])
        return float(ts[k - 1] + f * (ts[k] - ts[k - 1]))
