"""Geometry validators with rule profiles per component type.

Every check returns a status of `pass`, `fail` or `unverified`. `unverified` means the data needed
for the check was not supplied (for example self-intersection results, which need Blender's BVH
tree). Gates treat `unverified` exactly like `fail`: missing data never passes.
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any

import numpy as np

from foundry.geometry.meshdata import MeshData
from foundry.geometry.silhouette import rasterize_triangles

# Rule profiles. A key set to None is not checked for that component type.
PROFILES: dict[str, dict[str, Any]] = {
    # Subdivision cage of a Class-A surface: closed, quad-dominant, smooth between loops.
    "subd_cage": {
        "closed": True, "max_nonmanifold_edges": 0, "max_degenerate_faces": 0, "consistent_winding": True,
        "outward_normals": True, "islands": 1, "max_ngons": 0, "max_triangle_fraction": 0.03,
        "self_intersections": 0, "dihedral_p99_max_deg": 40.0, "uv_required": True, "max_uv_overlap_fraction": 0.001,
        "max_uv_out_of_range": 0, "max_uv_degenerate_faces": 0,
    },
    # Final high-resolution outer shell, possibly with boolean cut-outs.
    "class_a_shell": {
        "closed": True, "max_nonmanifold_edges": 0, "max_degenerate_faces": 0, "consistent_winding": True,
        "outward_normals": True, "islands": 1, "max_ngons": None, "max_triangle_fraction": None,
        "self_intersections": 0, "dihedral_p99_max_deg": 20.0, "uv_required": True, "max_uv_overlap_fraction": 0.002,
        "max_uv_out_of_range": 0, "max_uv_degenerate_faces": None,
    },
    # Outer shell after intentional cut-outs (wheel wells, openings): same rules as class_a_shell
    # except continuity, because cut edges are deliberate features. Continuity is checked on the
    # uncut skin instead.
    "class_a_shell_cut": {
        "closed": True, "max_nonmanifold_edges": 0, "max_degenerate_faces": 0, "consistent_winding": True,
        "outward_normals": True, "islands": 1, "max_ngons": None, "max_triangle_fraction": None,
        "self_intersections": 0, "dihedral_p99_max_deg": None, "uv_required": True, "max_uv_overlap_fraction": 0.002,
        "max_uv_out_of_range": 0, "max_uv_degenerate_faces": None,
    },
    # Machined or cast part: closed solid, any polygon type, sharp edges allowed.
    "mechanical_part": {
        "closed": True, "max_nonmanifold_edges": 0, "max_degenerate_faces": 0, "consistent_winding": True,
        "outward_normals": True, "islands": 1, "max_ngons": None, "max_triangle_fraction": None,
        "self_intersections": 0, "dihedral_p99_max_deg": None, "uv_required": False, "max_uv_overlap_fraction": None,
        "max_uv_out_of_range": None, "max_uv_degenerate_faces": None,
    },
    # Thin open panel (glass, decals): boundary edges allowed, still no defects.
    "open_panel": {
        "closed": False, "max_nonmanifold_edges": 0, "max_degenerate_faces": 0, "consistent_winding": True,
        "outward_normals": None, "islands": None, "max_ngons": None, "max_triangle_fraction": None,
        "self_intersections": 0, "dihedral_p99_max_deg": None, "uv_required": True, "max_uv_overlap_fraction": 0.002,
        "max_uv_out_of_range": 0, "max_uv_degenerate_faces": 0,
    },
}


def _face_normals_areas(v: np.ndarray, faces: list[list[int]]) -> tuple[np.ndarray, np.ndarray]:
    """Newell normals (robust for non-planar polygons) and polygon areas."""
    normals = np.zeros((len(faces), 3))
    for i, f in enumerate(faces):
        p = v[f]
        q = np.roll(p, -1, axis=0)
        normals[i] = [
            np.sum((p[:, 1] - q[:, 1]) * (p[:, 2] + q[:, 2])),
            np.sum((p[:, 2] - q[:, 2]) * (p[:, 0] + q[:, 0])),
            np.sum((p[:, 0] - q[:, 0]) * (p[:, 1] + q[:, 1])),
        ]
    areas = 0.5 * np.linalg.norm(normals, axis=1)
    with np.errstate(invalid="ignore", divide="ignore"):
        unit = normals / (2.0 * areas[:, None])
    return unit, areas


def topology_report(mesh: MeshData, continuity_mask: list[bool] | None = None) -> dict[str, Any]:
    v = mesh.vertices
    faces = mesh.faces
    unit, areas = _face_normals_areas(v, faces)
    # Degenerate: (near) zero area, or a needle whose area is tiny relative to its longest edge.
    # Small but well-shaped faces are not degenerate; they are counted separately as micro faces.
    longest = np.zeros(len(faces))
    shortest = np.zeros(len(faces))
    for i, f in enumerate(faces):
        p = v[f]
        el = np.linalg.norm(p - np.roll(p, -1, axis=0), axis=1)
        longest[i], shortest[i] = el.max(), el.min()
    with np.errstate(invalid="ignore", divide="ignore"):
        shape = areas / np.maximum(longest ** 2, 1e-30)
    degenerate = int(np.sum(~np.isfinite(areas) | (areas < 1e-12) | (shape < 1e-3)))
    micro_faces = int(np.sum(shortest < 5e-4))

    edges: dict[tuple[int, int], list[tuple[int, int]]] = defaultdict(list)
    for fi, f in enumerate(faces):
        for k in range(len(f)):
            a, b = f[k], f[(k + 1) % len(f)]
            edges[(min(a, b), max(a, b))].append((fi, 1 if a < b else -1))
    nonmanifold = sum(1 for e in edges.values() if len(e) > 2)
    boundary = sum(1 for e in edges.values() if len(e) == 1)
    winding_bad = sum(1 for e in edges.values() if len(e) == 2 and e[0][1] == e[1][1])

    # Islands via union-find over faces sharing an edge.
    parent = list(range(len(faces)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for e in edges.values():
        for (fa, _), (fb, _) in zip(e, e[1:]):
            ra, rb = find(fa), find(fb)
            if ra != rb:
                parent[ra] = rb
    islands = len({find(i) for i in range(len(faces))}) if faces else 0
    used = np.zeros(len(v), dtype=bool)
    for f in faces:
        used[f] = True
    loose_vertices = int((~used).sum())

    # Signed volume: positive for a closed mesh with outward normals.
    tris = mesh.triangles()
    if len(tris):
        a, b, c = v[tris[:, 0]], v[tris[:, 1]], v[tris[:, 2]]
        volume = float(np.einsum("ij,ij->i", a, np.cross(b, c)).sum() / 6.0)
    else:
        volume = 0.0

    # Dihedral angles across manifold edges (angle between adjacent face normals).
    dihedral = []
    for e in edges.values():
        if len(e) == 2 and (continuity_mask is None or (continuity_mask[e[0][0]] and continuity_mask[e[1][0]])):
            n1, n2 = unit[e[0][0]], unit[e[1][0]]
            if np.all(np.isfinite(n1)) and np.all(np.isfinite(n2)):
                dihedral.append(np.degrees(np.arccos(np.clip(np.dot(n1, n2), -1.0, 1.0))))
    dihedral = np.asarray(dihedral) if dihedral else np.zeros(1)

    sizes = np.array([len(f) for f in faces]) if faces else np.zeros(0)
    valence = np.zeros(len(v), dtype=int)
    for (a, b), e in edges.items():
        valence[a] += 1
        valence[b] += 1
    interior = np.ones(len(v), dtype=bool)
    for (a, b), e in edges.items():
        if len(e) == 1:
            interior[a] = interior[b] = False
    poles = int(np.sum(used & interior & (valence != 4)))

    return {
        "vertices": int(len(v)),
        "faces": int(len(faces)),
        "triangles_after_triangulation": int(len(tris)),
        "quads": int(np.sum(sizes == 4)),
        "triangles": int(np.sum(sizes == 3)),
        "ngons": int(np.sum(sizes > 4)),
        "degenerate_faces": degenerate,
        "micro_faces_edge_lt_0_5mm": micro_faces,
        "invalid_normals": int(np.sum(~np.all(np.isfinite(unit), axis=1))),
        "nonmanifold_edges": int(nonmanifold),
        "boundary_edges": int(boundary),
        "inconsistent_winding_edges": int(winding_bad),
        "islands": int(islands),
        "loose_vertices": loose_vertices,
        "signed_volume_m3": round(volume, 6),
        "surface_area_m2": round(float(np.nansum(areas)), 4),
        "poles": poles,
        "dihedral_deg": {
            "p50": round(float(np.percentile(dihedral, 50)), 3),
            "p95": round(float(np.percentile(dihedral, 95)), 3),
            "p99": round(float(np.percentile(dihedral, 99)), 3),
            "max": round(float(dihedral.max()), 3),
        },
    }


def uv_report(mesh: MeshData, resolution: int = 1024) -> dict[str, Any]:
    if mesh.uvs is None:
        return {"present": False}
    if len(mesh.uvs) != len(mesh.faces) or any(len(u) != len(f) for u, f in zip(mesh.uvs, mesh.faces)):
        return {"present": True, "malformed": True}
    tri = mesh.uv_triangles()
    finite = np.all(np.isfinite(tri))
    out_of_range = int(np.sum(np.any((tri < -1e-6) | (tri > 1 + 1e-6), axis=(1, 2))))
    e1 = tri[:, 1] - tri[:, 0]
    e2 = tri[:, 2] - tri[:, 0]
    uv_area = 0.5 * np.abs(e1[:, 0] * e2[:, 1] - e1[:, 1] * e2[:, 0])
    degenerate = int(np.sum(uv_area < 1e-12))
    px = np.empty_like(tri)
    px[..., 0] = tri[..., 0] * resolution
    px[..., 1] = (1.0 - tri[..., 1]) * resolution
    # Shrink each UV triangle slightly toward its centroid so shared edges are not counted as overlap.
    centroid = px.mean(axis=1, keepdims=True)
    px = centroid + (px - centroid) * 0.98
    cover = rasterize_triangles(px, resolution, resolution, count=True)
    covered = int((cover > 0).sum())
    overlap = int((cover > 1).sum())
    return {
        "present": True,
        "malformed": False,
        "finite": bool(finite),
        "out_of_range_triangles": out_of_range,
        "degenerate_uv_triangles": degenerate,
        "uv_coverage_fraction": round(covered / float(resolution * resolution), 4),
        "overlap_fraction": round(overlap / float(max(covered, 1)), 5),
    }


def _check(cid: str, measured: Any, ok: bool | None, limit: str) -> dict[str, Any]:
    return {"id": cid, "status": "unverified" if ok is None else ("pass" if ok else "fail"), "measured": measured, "limit": limit}


def validate_mesh(
    mesh: MeshData,
    profile: str | None = None,
    *,
    self_intersections: int | None = None,
    silhouette: dict[str, float] | None = None,
    silhouette_min_iou: float | None = None,
    extra_checks: list[dict[str, Any]] | None = None,
    continuity_mask: list[bool] | None = None,
) -> dict[str, Any]:
    """Run topology, normal and UV validation against the rule profile for the component type."""
    profile = profile or mesh.component_type
    if profile not in PROFILES:
        raise ValueError(f"unknown component profile {profile!r}; expected one of {sorted(PROFILES)}")
    rules = PROFILES[profile]
    # Continuity is a property of the smooth outer skin; deliberate features (wheel-well liners,
    # cut edges) can be excluded with a per-face mask. Every other check still covers all faces.
    fm = mesh.metadata.get("face_materials")
    if continuity_mask is None and fm and any("liner" in str(m).lower() for m in fm):
        continuity_mask = ["liner" not in str(m).lower() for m in fm]
    topo = topology_report(mesh, continuity_mask)
    topo["continuity_scope"] = "all faces" if continuity_mask is None else f"{sum(continuity_mask)} outer-skin faces"
    uv = uv_report(mesh)
    checks: list[dict[str, Any]] = []

    if rules["closed"] is True:
        checks.append(_check("closed_surface", topo["boundary_edges"], topo["boundary_edges"] == 0, "0 boundary edges"))
    checks.append(_check("nonmanifold_edges", topo["nonmanifold_edges"], topo["nonmanifold_edges"] <= rules["max_nonmanifold_edges"], f"<= {rules['max_nonmanifold_edges']}"))
    checks.append(_check("degenerate_faces", topo["degenerate_faces"], topo["degenerate_faces"] <= rules["max_degenerate_faces"], f"<= {rules['max_degenerate_faces']}"))
    checks.append(_check("invalid_normals", topo["invalid_normals"], topo["invalid_normals"] == 0, "0"))
    if rules["consistent_winding"]:
        checks.append(_check("consistent_winding", topo["inconsistent_winding_edges"], topo["inconsistent_winding_edges"] == 0, "0 edges"))
    if rules["outward_normals"]:
        checks.append(_check("outward_normals", topo["signed_volume_m3"], topo["signed_volume_m3"] > 0, "signed volume > 0"))
    if rules["islands"] is not None:
        checks.append(_check("disconnected_geometry", {"islands": topo["islands"], "loose_vertices": topo["loose_vertices"]},
                             topo["islands"] == rules["islands"] and topo["loose_vertices"] == 0, f"{rules['islands']} island, 0 loose vertices"))
    if rules["max_ngons"] is not None:
        checks.append(_check("ngons", topo["ngons"], topo["ngons"] <= rules["max_ngons"], f"<= {rules['max_ngons']}"))
    if rules["max_triangle_fraction"] is not None:
        frac = topo["triangles"] / max(1, topo["faces"])
        checks.append(_check("triangle_fraction", round(frac, 4), frac <= rules["max_triangle_fraction"], f"<= {rules['max_triangle_fraction']}"))
    if rules["self_intersections"] is not None:
        ok = None if self_intersections is None else self_intersections <= rules["self_intersections"]
        checks.append(_check("self_intersections", "not supplied (needs Blender BVH)" if self_intersections is None else self_intersections, ok, f"<= {rules['self_intersections']}"))
    if rules["dihedral_p99_max_deg"] is not None:
        p99 = topo["dihedral_deg"]["p99"]
        checks.append(_check("surface_continuity_dihedral_p99", p99, p99 <= rules["dihedral_p99_max_deg"], f"<= {rules['dihedral_p99_max_deg']} deg"))
    if rules["uv_required"]:
        if not uv.get("present"):
            checks.append(_check("uv_present", False, False, "UVs required"))
        elif uv.get("malformed"):
            checks.append(_check("uv_present", "malformed", False, "one UV per face corner"))
        else:
            checks.append(_check("uv_finite", uv["finite"], uv["finite"], "all finite"))
            if rules["max_uv_out_of_range"] is not None:
                checks.append(_check("uv_out_of_range", uv["out_of_range_triangles"], uv["out_of_range_triangles"] <= rules["max_uv_out_of_range"], f"<= {rules['max_uv_out_of_range']} triangles"))
            if rules["max_uv_degenerate_faces"] is not None:
                checks.append(_check("uv_degenerate", uv["degenerate_uv_triangles"], uv["degenerate_uv_triangles"] <= rules["max_uv_degenerate_faces"], f"<= {rules['max_uv_degenerate_faces']}"))
            if rules["max_uv_overlap_fraction"] is not None:
                checks.append(_check("uv_overlap", uv["overlap_fraction"], uv["overlap_fraction"] <= rules["max_uv_overlap_fraction"], f"<= {rules['max_uv_overlap_fraction']}"))
    if silhouette_min_iou is not None:
        if not silhouette:
            checks.append(_check("reference_silhouette", "not supplied", None, f"IoU >= {silhouette_min_iou}"))
        else:
            for view, value in sorted(silhouette.items()):
                checks.append(_check(f"reference_silhouette_{view}", round(value, 4), value >= silhouette_min_iou, f"IoU >= {silhouette_min_iou}"))
    for extra in extra_checks or []:
        checks.append(extra)

    failed = [c["id"] for c in checks if c["status"] != "pass"]
    return {
        "mesh": mesh.name,
        "profile": profile,
        "passed": not failed,
        "failed_checks": failed,
        "checks": checks,
        "topology": topo,
        "uv": uv,
    }
