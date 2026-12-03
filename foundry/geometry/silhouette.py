"""Orthographic silhouettes and reference comparison.

Masks live on a metric grid: a `Grid` maps world coordinates in a view plane to pixels at a fixed
metres-per-pixel resolution, so reference drawings and generated meshes are compared in metres,
not in image pixels.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

# view name -> (horizontal world axis, vertical world axis, horizontal sign)
# side:  camera on +Y looking toward -Y; the nose (+X) is on the left of the image
# top:   nose on the left, +Y toward the top of the image (a mirror image of the true top view,
#        identical for the left/right symmetric assets this is used on)
# front: camera on +X looking toward -X; the car's left (+Y) is on the right of the image
VIEWS = {
    "side": (0, 2, -1.0),
    "top": (0, 1, -1.0),
    "front": (1, 2, 1.0),
}


@dataclass
class Grid:
    h0: float  # world coordinate of the left edge (after sign flip)
    v0: float  # world coordinate of the bottom edge
    m_per_px: float
    width: int
    height: int

    def to_px(self, h: np.ndarray, v: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        col = (h - self.h0) / self.m_per_px
        row = self.height - (v - self.v0) / self.m_per_px
        return col, row

    def as_dict(self) -> dict:
        return {"h0": self.h0, "v0": self.v0, "m_per_px": self.m_per_px, "width": self.width, "height": self.height}

    @classmethod
    def from_dict(cls, d: dict) -> "Grid":
        return cls(float(d["h0"]), float(d["v0"]), float(d["m_per_px"]), int(d["width"]), int(d["height"]))


def rasterize_triangles(tri_px: np.ndarray, height: int, width: int, count: bool = False) -> np.ndarray:
    """Rasterise 2D triangles given in pixel coordinates (col, row). Pixel centres are sampled.
    With count=True returns how many triangles cover each pixel (used for UV overlap tests)."""
    out = np.zeros((height, width), dtype=np.int32 if count else bool)
    for tri in tri_px:
        (x0, y0), (x1, y1), (x2, y2) = tri
        area = (x1 - x0) * (y2 - y0) - (x2 - x0) * (y1 - y0)
        if abs(area) < 1e-12:
            continue
        c0 = max(int(np.floor(min(x0, x1, x2))), 0)
        c1 = min(int(np.ceil(max(x0, x1, x2))), width - 1)
        r0 = max(int(np.floor(min(y0, y1, y2))), 0)
        r1 = min(int(np.ceil(max(y0, y1, y2))), height - 1)
        if c1 < c0 or r1 < r0:
            continue
        xs = np.arange(c0, c1 + 1) + 0.5
        ys = np.arange(r0, r1 + 1) + 0.5
        X, Y = np.meshgrid(xs, ys)
        w0 = ((x1 - X) * (y2 - Y) - (x2 - X) * (y1 - Y)) / area
        w1 = ((x2 - X) * (y0 - Y) - (x0 - X) * (y2 - Y)) / area
        w2 = 1.0 - w0 - w1
        inside = (w0 >= -1e-9) & (w1 >= -1e-9) & (w2 >= -1e-9)
        if count:
            out[r0:r1 + 1, c0:c1 + 1] += inside
        else:
            out[r0:r1 + 1, c0:c1 + 1] |= inside
    return out


def project_mask(vertices: np.ndarray, triangles: np.ndarray, view: str, grid: Grid) -> np.ndarray:
    """Orthographic silhouette of a triangle mesh on a metric grid."""
    ha, va, sign = VIEWS[view]
    v = np.asarray(vertices, dtype=float)
    h = sign * v[:, ha]
    col, row = grid.to_px(h, v[:, va])
    pts = np.column_stack([col, row])
    return rasterize_triangles(pts[triangles], grid.height, grid.width)


def iou(a: np.ndarray, b: np.ndarray) -> float:
    a = a.astype(bool)
    b = b.astype(bool)
    union = np.logical_or(a, b).sum()
    return float(np.logical_and(a, b).sum() / union) if union else 1.0


def boundary_error_m(a: np.ndarray, b: np.ndarray, m_per_px: float) -> dict[str, float]:
    """Per-column vertical envelope error between two masks (top and bottom edge), in metres.
    Gives a local, interpretable error alongside IoU."""
    errs_top, errs_bot = [], []
    for col in range(a.shape[1]):
        ca, cb = np.nonzero(a[:, col])[0], np.nonzero(b[:, col])[0]
        if len(ca) and len(cb):
            errs_top.append(abs(int(ca[0]) - int(cb[0])))
            errs_bot.append(abs(int(ca[-1]) - int(cb[-1])))
    if not errs_top:
        return {"top_mean_m": float("nan"), "top_max_m": float("nan"), "bottom_mean_m": float("nan"), "bottom_max_m": float("nan")}
    t, b_ = np.asarray(errs_top) * m_per_px, np.asarray(errs_bot) * m_per_px
    return {
        "top_mean_m": round(float(t.mean()), 4),
        "top_p95_m": round(float(np.percentile(t, 95)), 4),
        "bottom_mean_m": round(float(b_.mean()), 4),
        "bottom_p95_m": round(float(np.percentile(b_, 95)), 4),
    }
