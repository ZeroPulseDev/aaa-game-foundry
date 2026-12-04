"""Lane A: the existing procedural generators exposed as contract ops (no new geometry code).

These wrap the Phase 2B.2.1 surfacing library and vehicle part generators so a recipe can mix
them with Lane B/C/D results. They are the right tool for parametric, package-driven or
repetitive parts (wheels, brakes, rails, trims); the benchmark shows where they are not.
"""

from __future__ import annotations

import numpy as np

from .mesh import PolyMesh
from .registry import OpError, op


def from_panel(pm, tag: str = "") -> PolyMesh:
    m = PolyMesh(np.asarray(pm.verts, float), [tuple(f) for f in np.asarray(pm.faces).tolist()], uv=getattr(pm, "uv", None),
                 face_tags=[tag or pm.label] * len(pm.faces))
    m.meta.update(lane="A", source=f"surfacing:{pm.label}")
    return m


def from_component(c) -> PolyMesh:
    m = PolyMesh(np.asarray(c.verts, float), [tuple(f) for f in c.faces], face_tags=[c.name] * len(c.faces))
    m.meta.update(lane="A", source=f"component:{c.name}", category=c.category, material=c.material)
    return m


@op("procedural.surfacing_panel", "A", "Phase 2B.2.1 surfacing-library demonstration panel (layout + sculpt field + recessed openings): door, fender or hood.",
    params={"kind": {"type": "enum", "enum": ["door", "fender", "hood"]}, "params": {"type": "object", "default": {}, "doc": "keyword parameters of the library function"},
            "finished": {"type": "boolean", "default": False, "doc": "rolled-edge finished panel instead of the design surface"}},
    returns={"type": "mesh", "doc": "panel mesh (lane A)"},
    failure_modes=[{"code": "E_LIBRARY", "when": "the library rejects the parameters", "hint": "see foundry/automotive/surfacing/examples.py"}])
def surfacing_panel(kind, params=None, finished=False):
    from ..automotive.surfacing import examples as X
    fn = {"door": X.door_panel, "fender": X.fender_panel, "hood": X.hood_panel}[kind]
    try:
        r = fn(**(params or {}))
    except Exception as e:  # library contract errors
        raise OpError("E_LIBRARY", str(e)) from None
    return from_panel(r["finished" if finished else "design"], kind)


@op("procedural.wheel_package", "A", "Wheel package (rim, tyre, disc, caliper) of one corner of a vehicle design spec, from the existing generators.",
    params={"spec_path": {"type": "string"}, "corner": {"type": "enum", "enum": ["FL", "FR", "RL", "RR"], "default": "FL"}},
    returns={"type": "list", "doc": "list of meshes, one per component (identities preserved)"},
    failure_modes=[{"code": "E_SPEC", "when": "spec cannot be loaded", "hint": "pass a DesignSpec JSON path"}])
def wheel_package(spec_path, corner="FL"):
    from ..automotive.assemble import wheel_parts
    from ..automotive.spec import DesignSpec
    try:
        spec = DesignSpec.load(spec_path)
    except Exception as e:
        raise OpError("E_SPEC", str(e)) from None
    return [from_component(c) for c in wheel_parts(spec) if c.name.endswith(corner)]
