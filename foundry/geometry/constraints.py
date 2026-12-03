"""Units, axis conventions and dimensional constraints.

Foundry convention (matches auto_rig.py and the glTF importer settings used by the factory):
metres, +X forward, +Y left, +Z up, ground at Z = 0, origin at the footprint centre.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np

AXES = {"forward": "+X", "left": "+Y", "up": "+Z", "units": "m"}


@dataclass
class DimensionConstraint:
    name: str
    target_m: float
    tolerance_m: float
    axis: int  # 0 = X length, 1 = Y width, 2 = Z height

    def check(self, bbox_min: np.ndarray, bbox_max: np.ndarray) -> dict[str, Any]:
        measured = float(bbox_max[self.axis] - bbox_min[self.axis])
        err = measured - self.target_m
        return {
            "id": f"dimension_{self.name}",
            "status": "pass" if abs(err) <= self.tolerance_m else "fail",
            "measured": round(measured, 4),
            "limit": f"{self.target_m:.3f} ± {self.tolerance_m:.3f} m",
        }


def normalize_to_ground_center(vertices: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Translate so the footprint is centred on the origin and the lowest point sits on Z = 0.
    Returns the moved vertices and the translation applied."""
    v = np.asarray(vertices, dtype=float)
    lo, hi = v.min(axis=0), v.max(axis=0)
    offset = np.array([-(lo[0] + hi[0]) / 2.0, -(lo[1] + hi[1]) / 2.0, -lo[2]])
    return v + offset, offset


def constraints_from_dimensions(dims: dict[str, float], tolerance_fraction: float = 0.01) -> list[DimensionConstraint]:
    """Build length/width/height constraints from a dict like {"length_m": 4.48, ...}."""
    out = []
    for key, axis in (("length_m", 0), ("width_m", 1), ("height_m", 2)):
        if key in dims:
            out.append(DimensionConstraint(key.replace("_m", ""), float(dims[key]), max(0.005, tolerance_fraction * float(dims[key])), axis))
    return out
