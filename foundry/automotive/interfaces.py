"""Component interface contracts (Phase 2B.2.2).

Phase 2B.2.1 excused intersecting component pairs by name pattern alone
(``intersect.INTENDED_CONTACT``): a matching pair was excused wherever and however deep it
intersected. That is a whitelist, and it can hide a real penetration elsewhere on the same pair.

A contract states *where* two components are allowed to meet and *how deep*:

``{"name", "a", "b", "kind", "region", "max_depth_m", "reason", "derivation"}``

* ``a`` / ``b``: fnmatch patterns on component names (either order).
* ``kind``: ``seated`` (one part sits in a seat of the other, e.g. a rim bead in a tyre),
  ``bonded`` (a root embedded in a skin), ``through_mount`` (a part passes through an aperture
  floor), ``overlap_flange`` (two return flanges designed to overlap behind a shut line).
* ``region``: where every hit must lie. Types:

  - ``{"type": "aabb", "lo": [x, y, z], "hi": [x, y, z], "mirror_y": bool}``
  - ``{"type": "sphere", "c": [x, y, z], "r": m, "mirror_y": bool}``
  - ``{"type": "wheel_band", "r": [r0, r1], "half_width": m}``: a ring around every wheel axis
    (axis along y through the wheel centres of the design spec), radii from the axis.
* ``max_depth_m``: the largest allowed local penetration (see ``intersect._hit_record``: the
  shorter part of the crossing mesh edge, measured along the pierced triangle's normal).

A pair is *intended* only when a contract covers it and **every** hit is inside the region and
within the depth limit. Otherwise the hits outside / too deep are reported as violations and the
pair counts as unintended. Contracts live in the design spec (``"interfaces"``) because regions
are geometry of that design; :func:`load_contracts` resolves spec-relative regions (wheel bands).
Specs without contracts fall back to the legacy name patterns, labelled as such.
"""

from __future__ import annotations

import fnmatch

import numpy as np

KINDS = ("seated", "bonded", "through_mount", "overlap_flange")

# Set by load_contracts(); used when find_intersections() is called without explicit contracts.
CONTRACTS: list | None = None


def _match(a: str, b: str, c: dict) -> bool:
    return (fnmatch.fnmatch(a, c["a"]) and fnmatch.fnmatch(b, c["b"])) or (fnmatch.fnmatch(a, c["b"]) and fnmatch.fnmatch(b, c["a"]))


def validate_contract(c: dict) -> None:
    for k in ("name", "a", "b", "kind", "region", "max_depth_m", "reason"):
        if k not in c:
            raise ValueError(f"interface contract {c.get('name', '?')}: missing '{k}'")
    if c["kind"] not in KINDS:
        raise ValueError(f"interface contract {c['name']}: kind must be one of {KINDS}")
    if not (0 < float(c["max_depth_m"]) <= 0.1):
        raise ValueError(f"interface contract {c['name']}: max_depth_m must be in (0, 0.1] m")
    if c["region"].get("type") not in ("aabb", "sphere", "wheel_band"):
        raise ValueError(f"interface contract {c['name']}: unknown region type")


def load_contracts(spec) -> list | None:
    """Contracts of a design spec with spec-relative regions resolved; None if it declares none."""
    items = spec.data.get("interfaces")
    if not items:
        return None
    centres = None
    out = []
    for c in items:
        validate_contract(c)
        c = dict(c)
        if c["region"]["type"] == "wheel_band":
            if centres is None:
                centres = np.array(list(spec.wheel_centres().values()), float)
            c["region"] = dict(c["region"], centres=centres.tolist())
        out.append(c)
    return out


def inside(region: dict, pts: np.ndarray) -> np.ndarray:
    pts = np.asarray(pts, float).reshape(-1, 3)
    t = region["type"]
    q = pts.copy()
    if region.get("mirror_y"):
        q[:, 1] = np.abs(q[:, 1])
    if t == "aabb":
        lo, hi = np.asarray(region["lo"], float), np.asarray(region["hi"], float)
        return np.all((q >= lo) & (q <= hi), axis=1)
    if t == "sphere":
        return np.linalg.norm(q - np.asarray(region["c"], float), axis=1) <= float(region["r"])
    if t == "wheel_band":
        ok = np.zeros(len(pts), bool)
        r0, r1 = region["r"]
        for c in np.asarray(region["centres"], float):
            d = pts - c
            rad = np.hypot(d[:, 0], d[:, 2])
            ok |= (rad >= r0) & (rad <= r1) & (np.abs(d[:, 1]) <= float(region["half_width"]))
        return ok
    raise ValueError(t)


def classify(a: str, b: str, pts: np.ndarray, depth: np.ndarray, contracts: list | None) -> dict:
    """Verdict for one intersecting pair (see module docstring)."""
    if contracts is None:  # legacy name-pattern classification (specs without contracts)
        from .intersect import intended_reason
        why = intended_reason(a, b)
        return {"intended": why is not None, "reason": why, "contract": None, "classification": "legacy name pattern"}
    cs = [c for c in contracts if _match(a, b, c)]
    if not cs:
        return {"intended": False, "reason": None, "contract": None}
    pts = np.asarray(pts, float).reshape(-1, 3)
    depth = np.asarray(depth, float)
    ok = np.zeros(len(pts), bool)
    for c in cs:
        ok |= inside(c["region"], pts) & (depth <= float(c["max_depth_m"]) + 1e-9)
    names = [c["name"] for c in cs]
    if len(pts) and ok.all():
        return {"intended": True, "reason": cs[0]["reason"], "contract": names, "violations": 0}
    bad_region = ~np.any([inside(c["region"], pts) for c in cs], axis=0) if len(pts) else np.zeros(0, bool)
    too_deep = ~bad_region & ~ok
    return {"intended": False, "reason": None, "contract": names, "violations": int((~ok).sum()),
            "outside_region": int(bad_region.sum()), "too_deep": int(too_deep.sum()),
            "violation_example_m": np.round(pts[~ok][0], 3).tolist() if (~ok).any() else None}
