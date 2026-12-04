"""Sculpt fields: local convex/concave shaping, ridges, channels and character-line creases.

A feature lives in a surface's parameter domain (u, v) and produces a scalar displacement d(u, v)
in metres. :class:`SculptField` adds the features and moves the base surface along a *smoothed*
normal direction: ``S'(u, v) = S(u, v) + d(u, v) * n_smooth(u, v)``. The direction field is the
normalised cross product of wide central differences, so it stays continuous across the base
surface's own creases (a displacement never tears the surface).

Distances are measured in metres through a local metric (|dS/du|, |dS/dv|) evaluated at each
query point, so a feature keeps its physical size where the parameterisation stretches.

Profiles (x = distance / width):

* ``Bump``: (1 - r^2)^3 inside an ellipse -> C2 at its edge; height < 0 gives a concave dish.
* ``Ridge``: (1 - x^2)^3 across a path -> C2; negative height is a channel.
* ``Crease``: a character line. The line itself is a ridge of height ``lip``; above it the
  surface falls back as lip (1 - x)^3 (C2 at the outer edge) and below it falls through zero into a
  concave scallop of ``depth``: lip (1 - x)^3 - depth * c x (1 - x)^3. Both sides leave the line
  with non-zero slope, so the line is a genuine tangent break whose angle ``kink_deg`` is known in
  closed form; everything away from the line is C2.

Every feature has ``side``: ``"both"`` (symmetric), ``"left"`` (+y) or ``"right"`` (-y), which is
how asymmetric details are expressed. Paths fade in and out over ``end_taper`` metres.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Callable

import numpy as np

from .contracts import require

C_SCALLOP = 1.0 / (0.25 * 0.75 ** 3)  # normalises x (1 - x)^3 to peak 1 at x = 1/4


def fall3(x):
    """(1 - x)^3 on [0, 1], 0 beyond: value 1, slope -3 at 0; C2 at 1."""
    x = np.clip(x, 0.0, 1.0)
    return (1 - x) ** 3


def bump_profile(x):
    """(1 - x^2)^3 on [0, 1]: flat top, C2 at 1."""
    x = np.clip(np.abs(x), 0.0, 1.0)
    return (1 - x * x) ** 3


def dish(x):
    """c x (1 - x)^3 on [0, 1]: 0 at both ends, peak 1 at x = 1/4, C2 at 1."""
    x = np.clip(x, 0.0, 1.0)
    return C_SCALLOP * x * (1 - x) ** 3


@dataclass
class Feature:
    side: str = "both"
    name: str = ""

    def applies(self, side: int) -> bool:
        return self.side == "both" or (self.side == "left" and side > 0) or (self.side == "right" and side < 0)

    def validate(self) -> None:
        require(self.side in ("both", "left", "right"), f"{self.name or type(self).__name__}: side must be both/left/right")


@dataclass
class Bump(Feature):
    center: tuple = (0.0, 0.0)
    radii: tuple = (0.1, 0.1)  # metres along u and v
    height: float = 0.005  # metres; negative = concave
    angle_deg: float = 0.0

    def validate(self) -> None:
        super().validate()
        require(self.radii[0] > 0 and self.radii[1] > 0, f"{self.name}: radii must be positive")
        require(abs(self.height) < 0.5 * min(self.radii), f"{self.name}: |height| must be < half the smaller radius")

    def value(self, U, V, su, sv):
        a = math.radians(self.angle_deg)
        du, dv = (U - self.center[0]) * su, (V - self.center[1]) * sv
        x = (du * math.cos(a) + dv * math.sin(a)) / self.radii[0]
        y = (-du * math.sin(a) + dv * math.cos(a)) / self.radii[1]
        return self.height * bump_profile(np.sqrt(x * x + y * y))


@dataclass
class PathFeature(Feature):
    path: list = field(default_factory=list)  # [(u, v), ...] in parameter space
    end_taper: float = 0.0  # metres over which the feature fades in/out at the path ends

    def validate(self) -> None:
        super().validate()
        p = np.asarray(self.path, float)
        require(p.ndim == 2 and p.shape[0] >= 2 and p.shape[1] == 2, f"{self.name}: path needs >= 2 (u, v) points")
        require(np.all(np.linalg.norm(np.diff(p, axis=0), axis=1) > 0), f"{self.name}: repeated path points")
        require(self.end_taper >= 0, f"{self.name}: end_taper must be >= 0")

    def _frame(self, U, V, su, sv):
        """Signed distance (left of the path direction positive), arc position and total length,
        all in metres, measured in the query point's local metric."""
        P = np.asarray(self.path, float)
        best = np.full(U.shape, np.inf)
        signed = np.zeros(U.shape)
        along = np.zeros(U.shape)
        seg_len_acc = np.zeros(U.shape)
        total = np.zeros(U.shape)
        for k in range(len(P) - 1):
            ax, ay = P[k, 0] * su, P[k, 1] * sv
            bx, by = P[k + 1, 0] * su, P[k + 1, 1] * sv
            qx, qy = U * su, V * sv
            ex, ey = bx - ax, by - ay
            L2 = ex * ex + ey * ey
            t = np.clip(((qx - ax) * ex + (qy - ay) * ey) / np.maximum(L2, 1e-30), 0, 1)
            px, py = ax + t * ex, ay + t * ey
            d = np.hypot(qx - px, qy - py)
            cross = ex * (qy - ay) - ey * (qx - ax)
            L = np.sqrt(L2)
            take = d < best
            best = np.where(take, d, best)
            signed = np.where(take, np.sign(cross) * d, signed)
            along = np.where(take, seg_len_acc + t * L, along)
            seg_len_acc = seg_len_acc + L
            total = total + L
        return signed, along, total

    def taper(self, along, total):
        if self.end_taper <= 0:
            return np.ones_like(along)
        a = np.clip(along / self.end_taper, 0, 1)
        b = np.clip((total - along) / self.end_taper, 0, 1)
        s = lambda x: x * x * x * (10 - 15 * x + 6 * x * x)  # noqa: E731  (C2 smootherstep)
        return s(a) * s(b)


@dataclass
class Ridge(PathFeature):
    width: float = 0.05  # half-width in metres
    height: float = 0.004  # negative = channel

    def validate(self) -> None:
        super().validate()
        require(self.width > 0, f"{self.name}: width must be positive")
        require(abs(self.height) < self.width, f"{self.name}: |height| must be below the half-width")

    def value(self, U, V, su, sv):
        s, a, L = self._frame(U, V, su, sv)
        return self.height * bump_profile(s / self.width) * self.taper(a, L)


@dataclass
class Crease(PathFeature):
    lip: float = 0.003  # ridge height at the line (m)
    above_width: float = 0.05  # fall-back width on the + (left-of-path) side
    depth: float = 0.008  # scallop depth on the - side
    below_width: float = 0.18

    def validate(self) -> None:
        super().validate()
        require(self.lip >= 0 and self.depth >= 0, f"{self.name}: lip and depth must be >= 0")
        require(self.above_width > 0 and self.below_width > 0, f"{self.name}: widths must be positive")
        k = self.kink_deg()
        require(2.0 <= k <= 60.0, f"{self.name}: crease angle {k:.1f} deg outside 2-60 deg (not a usable character line)")

    def kink_deg(self) -> float:
        """Tangent break at the line in the local normal section, relative to the base surface."""
        up = 3 * self.lip / self.above_width
        dn = (3 * self.lip + C_SCALLOP * self.depth) / self.below_width
        return math.degrees(math.atan(up) + math.atan(dn))

    def value(self, U, V, su, sv):
        s, a, L = self._frame(U, V, su, sv)
        above = self.lip * fall3(s / self.above_width)
        x = -s / self.below_width
        below = self.lip * fall3(x) - self.depth * dish(x)
        return np.where(s >= 0, above, below) * self.taper(a, L)


class SculptField:
    """Sum of features applied along a smoothed normal of a base surface ``base(U, V) -> xyz``."""

    def __init__(self, features: list[Feature], step: tuple[float, float] = (0.02, 0.02),
                 outward: Callable[[np.ndarray], np.ndarray] | None = None):
        self.features = list(features)
        self.step = step
        self.outward = outward
        self.validate()

    def validate(self) -> None:
        require(self.step[0] > 0 and self.step[1] > 0, "normal step must be positive")
        for f in self.features:
            f.validate()

    def metric(self, base, U, V):
        hu, hv = 1e-3, 1e-3
        su = np.linalg.norm(base(U + hu, V) - base(U - hu, V), axis=-1) / (2 * hu)
        sv = np.linalg.norm(base(U, V + hv) - base(U, V - hv), axis=-1) / (2 * hv)
        return su, sv

    def displacement(self, base, U, V, side: int = 1):
        U = np.asarray(U, float)
        V = np.asarray(V, float)
        d = np.zeros(np.broadcast(U, V).shape)
        if not self.features:
            return d
        su, sv = self.metric(base, U, V)
        for f in self.features:
            if f.applies(side):
                d = d + f.value(U, V, su, sv)
        return d

    def direction(self, base, U, V):
        hu, hv = self.step
        a = base(U + hu, V) - base(U - hu, V)
        b = base(U, V + hv) - base(U, V - hv)
        n = np.cross(a, b)
        n = n / np.maximum(np.linalg.norm(n, axis=-1, keepdims=True), 1e-30)
        if self.outward is not None:
            p = base(U, V)
            s = np.sign((n * self.outward(p.reshape(-1, 3)).reshape(p.shape)).sum(-1, keepdims=True))
            n = n * np.where(s == 0, 1, s)
        return n

    def apply(self, base, U, V, side: int = 1):
        U = np.asarray(U, float)
        V = np.asarray(V, float)
        p = base(U, V)
        d = self.displacement(base, U, V, side)
        if not np.any(d):
            return p
        return p + self.direction(base, U, V) * d[..., None]

    def wrap(self, base, side: int = 1):
        return lambda U, V: self.apply(base, U, V, side)

    def feature_lines(self) -> list[dict]:
        """Declared tangent-break lines (for continuity classification)."""
        return [{"name": f.name, "path": [tuple(map(float, p)) for p in f.path], "side": f.side, "kink_deg": round(f.kink_deg(), 2)}
                for f in self.features if isinstance(f, Crease)]


def features_from_spec(items: list[dict]) -> list[Feature]:
    """Build features from JSON-like dicts: {"type": "bump"|"ridge"|"crease", ...}."""
    kinds = {"bump": Bump, "ridge": Ridge, "crease": Crease}
    out = []
    for it in items:
        it = dict(it)
        k = it.pop("type")
        require(k in kinds, f"unknown feature type {k!r}")
        for key in ("center", "radii"):
            if key in it:
                it[key] = tuple(it[key])
        out.append(kinds[k](**it))
    return out
