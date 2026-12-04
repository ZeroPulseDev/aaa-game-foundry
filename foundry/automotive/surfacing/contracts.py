"""Validation contracts shared by the surfacing library."""

from __future__ import annotations

import numpy as np


class ContractError(ValueError):
    """Raised when parameters violate a capability's validation contract."""


def require(cond, msg: str) -> None:
    if not bool(cond):
        raise ContractError(msg)


def finite(a, name: str) -> np.ndarray:
    a = np.asarray(a, float)
    require(np.all(np.isfinite(a)), f"{name} must be finite")
    return a


def mesh_report(verts: np.ndarray, faces) -> dict:
    """Basic mesh validity: finite coordinates, index range, repeated indices, zero/needle faces
    (quads checked on their better diagonal, the Phase 2A.1 needle rule)."""
    v = np.asarray(verts, float)
    bad_idx = rep = zero = needle = 0
    worst = 1.0
    for f in faces:
        q = [int(i) for i in f]
        if min(q) < 0 or max(q) >= len(v):
            bad_idx += 1
            continue
        if len(set(q)) < len(q):
            rep += 1
            continue
        p = v[q]

        def tri(a, b, c):
            ar = 0.5 * np.linalg.norm(np.cross(p[b] - p[a], p[c] - p[a]))
            L = max(np.linalg.norm(p[a] - p[b]), np.linalg.norm(p[b] - p[c]), np.linalg.norm(p[c] - p[a]))
            return ar, ar / max(L * L, 1e-30)
        if len(q) == 3:
            ar, r = tri(0, 1, 2)
        else:
            d1 = [tri(0, 1, 2), tri(0, 2, 3)]
            d2 = [tri(0, 1, 3), tri(1, 2, 3)]
            r1, r2 = min(x[1] for x in d1), min(x[1] for x in d2)
            ar, r = (sum(x[0] for x in d1), r1) if r1 >= r2 else (sum(x[0] for x in d2), r2)
        worst = min(worst, r)
        if ar < 1e-12:
            zero += 1
        elif r < 1e-3:
            needle += 1
    return {"vertices": int(len(v)), "faces": int(len(faces)), "finite": bool(np.all(np.isfinite(v))),
            "bad_indices": bad_idx, "repeated_indices": rep, "zero_area": zero, "needles": needle,
            "worst_area_ratio": round(float(worst), 6),
            "valid": bool(np.all(np.isfinite(v))) and bad_idx == rep == zero == needle == 0}
