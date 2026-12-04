"""Lane D (optional): external / AI-generated candidate geometry behind a validation gate.

Nothing here is required. :func:`discover_backends` only *reports* which local reconstruction
backends are importable or configured; the Foundry never downloads models, never calls a paid
service, and never accepts a candidate that has not passed :func:`gate`.

A candidate (OBJ from any local tool, a sculpt export, a scan) is accepted only if it passes:
finite coordinates, a scale check against the expected bounding box, polygon quality (no needles /
degenerate faces after optional cleanup), manifold edges, consistent winding and a triangle budget.
Accepted candidates can be *reconstructed* onto a clean Lane B cage (:func:`reconstruct`): the cage
is shrink-wrapped to the candidate and fitted, so the output has intentional topology regardless
of the candidate's triangulation.
"""

from __future__ import annotations

import importlib.util
import os
from pathlib import Path

import numpy as np

from .mesh import PolyMesh
from .registry import OpError, op

KNOWN_BACKENDS = {"hy3dgen": "local image-to-3D package (optional)", "trellis": "local structured-latent 3D package (optional)",
                  "open3d": "point-cloud / mesh processing (optional)", "trimesh": "mesh IO (optional)"}


def discover_backends() -> dict:
    found = {k: {"importable": importlib.util.find_spec(k) is not None, "role": v} for k, v in KNOWN_BACKENDS.items()}
    cmd = os.environ.get("FOUNDRY_AI_CANDIDATE_CMD")
    return {"backends": found, "external_command_configured": bool(cmd), "mandatory": False,
            "note": "optional; the engine runs fully without any of these"}


def load_obj(path) -> PolyMesh:
    V, F = [], []
    for line in Path(path).read_text(encoding="utf-8", errors="replace").splitlines():
        if line.startswith("v "):
            V.append([float(x) for x in line.split()[1:4]])
        elif line.startswith("f "):
            F.append(tuple(int(x.split("/")[0]) - 1 for x in line.split()[1:]))
    return PolyMesh(np.array(V, float), F)


def save_obj(m: PolyMesh, path) -> None:
    lines = [f"v {x:.7f} {y:.7f} {z:.7f}" for x, y, z in m.verts]
    lines += ["f " + " ".join(str(i + 1) for i in f) for f in m.faces]
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text("\n".join(lines) + "\n", encoding="utf-8")


@op("candidate.gate", "D", "Validation gate for an external / AI candidate mesh: scale, finiteness, polygon quality, manifoldness, winding and triangle budget. Rejected candidates never enter an assembly.",
    params={"mesh": {"type": "mesh"}, "expected_size": {"type": "vec3", "doc": "expected bounding-box size in metres"},
            "size_tolerance": {"type": "number", "min": 0.01, "max": 1.0, "default": 0.15},
            "max_triangles": {"type": "integer", "min": 10, "default": 200000}},
    returns={"type": "object", "doc": "{accepted, reasons[], report}"})
def gate(mesh, expected_size, size_tolerance=0.15, max_triangles=200000):
    from .validate import quality, topology
    reasons = []
    if not np.all(np.isfinite(mesh.verts)):
        reasons.append("non-finite coordinates")
    size = mesh.verts.max(0) - mesh.verts.min(0)
    rel = np.abs(size - expected_size) / np.maximum(expected_size, 1e-9)
    if np.any(rel > size_tolerance):
        reasons.append(f"bounding box {np.round(size, 4).tolist()} differs from expected {np.round(expected_size, 4).tolist()} by > {size_tolerance:.0%}")
    top = topology(mesh)
    q = quality(mesh)
    if top["non_manifold_edges"]:
        reasons.append(f"{top['non_manifold_edges']} non-manifold edges")
    if top["inconsistent_winding_edges"]:
        reasons.append(f"{top['inconsistent_winding_edges']} inconsistent winding edges")
    if q["needles"] or q["degenerate"]:
        reasons.append(f"{q['needles']} needles / {q['degenerate']} degenerate faces")
    if top["triangles"] > max_triangles:
        reasons.append(f"{top['triangles']} triangles > budget {max_triangles}")
    return {"accepted": not reasons, "reasons": reasons, "report": {"topology": top, "quality": q, "size_m": np.round(size, 5).tolist()}}


@op("candidate.reconstruct", "D", "Rebuild a candidate surface with intentional topology: shrink-wrap a Lane B cage onto it and fit the limit surface to the projected points.",
    params={"candidate": {"type": "mesh"}, "cage": {"type": "mesh"}, "levels": {"type": "integer", "min": 1, "max": 4, "default": 3},
            "iterations": {"type": "integer", "min": 1, "max": 10, "default": 4}},
    returns={"type": "mesh", "doc": "fitted cage; meta.reconstruct reports deviation of the limit surface from the candidate"})
def reconstruct(candidate, cage, levels=3, iterations=4):
    from .geom import closest_points, distance_to_mesh
    from .subd import evaluate, fit_to_targets
    c = cage.copy()
    for _ in range(iterations):
        q, _ = closest_points(candidate, c.verts)
        c, _rep = fit_to_targets(c, q, levels, 8)
    ev = evaluate(c, levels)
    d = distance_to_mesh(candidate, ev.verts)
    c.meta["reconstruct"] = {"max_dev_mm": round(float(d.max() * 1000), 3), "rms_dev_mm": round(float(np.sqrt((d ** 2).mean()) * 1000), 3)}
    return c
