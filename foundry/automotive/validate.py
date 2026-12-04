"""Geometry validation for the panelized exterior (2B.2): continuity, needles, package.

Everything here is computed from the generated meshes; nothing is estimated or scored.

* Surface continuity is measured on the *unfinished* design surfaces (before panel gaps, edge
  rolls and return flanges are cut), because the finished panels deliberately turn 90 degrees at
  every shut line. For every interior mesh edge the dihedral angle between its two faces is
  computed. Edges above ``SHARP_DEG`` are classified as an intended crease when both vertices
  lie on a crease landmark of the section field (rocker crease ``T1``, belt/shoulder crease
  ``T3``) and as a defect candidate otherwise.
* Seam continuity: patches of one region that meet along a boundary share vertices; the angle
  between the one-sided vertex normals on either side measures tangent (G1) continuity across
  the patch/panel boundary. Regions meet the main body along a shared boundary curve too.
* Needles: polygon area / longest-edge^2 below ``NEEDLE_RATIO`` (the Phase 2A.1 validator rule).
"""

from __future__ import annotations

import math
from collections import defaultdict

import numpy as np

from .layout import PanelMesh, vertex_normals
from .spec import T_LANDMARKS

SHARP_DEG = 8.0
CREASE_TOL_T = 0.012
NEEDLE_RATIO = 1e-3
# Landmarks where the section construction itself breaks the tangent (spec.section): rocker
# crease (shortened handles), belt/shoulder crease, greenhouse base (DLO base / hood-edge kink)
# and roof rail (rail corner). Edges along these are designed creases, not defects.
CREASES_MAIN = {"rocker_crease_T1": float(T_LANDMARKS[1]), "belt_crease_T3": float(T_LANDMARKS[3]),
                "greenhouse_base_T4": float(T_LANDMARKS[4]), "roof_rail_T5": float(T_LANDMARKS[5])}


def _face_normals(v: np.ndarray, faces) -> np.ndarray:
    out = np.zeros((len(faces), 3))
    for i, f in enumerate(faces):
        p = v[list(f)]
        n = np.zeros(3)
        for k in range(len(p)):
            n += np.cross(p[k], p[(k + 1) % len(p)])
        ln = np.linalg.norm(n)
        out[i] = n / ln if ln > 0 else n
    return out


def _edge_faces(faces) -> dict:
    ef = defaultdict(list)
    for fi, f in enumerate(faces):
        for k in range(len(f)):
            a, b = f[k], f[(k + 1) % len(f)]
            ef[(min(a, b), max(a, b))].append(fi)
    return ef


def polygon_quality(v: np.ndarray, faces) -> dict:
    needles = degenerate = 0
    worst = 1.0
    for f in faces:
        p = v[list(f)]
        n = np.zeros(3)
        for k in range(len(p)):
            n += np.cross(p[k], p[(k + 1) % len(p)])
        area = 0.5 * np.linalg.norm(n)
        longest = max(np.linalg.norm(p[k] - p[(k + 1) % len(p)]) for k in range(len(p)))
        ratio = area / max(longest ** 2, 1e-30)
        worst = min(worst, ratio)
        if area < 1e-12:
            degenerate += 1
        elif ratio < NEEDLE_RATIO:
            needles += 1
        elif len(f) == 4:
            # A quad is only safe if both of its triangles are, whichever diagonal an exporter
            # picks: count it when its better diagonal still yields a needle or a zero triangle.
            def tr(a, b, c):
                ar = 0.5 * np.linalg.norm(np.cross(p[b] - p[a], p[c] - p[a]))
                L = max(np.linalg.norm(p[a] - p[b]), np.linalg.norm(p[b] - p[c]), np.linalg.norm(p[c] - p[a]))
                return ar / max(L * L, 1e-30)
            best = max(min(tr(0, 1, 2), tr(0, 2, 3)), min(tr(0, 1, 3), tr(1, 2, 3)))
            if best < NEEDLE_RATIO:
                needles += 1
            worst = min(worst, best)
    return {"faces": len(faces), "needles": needles, "degenerate": degenerate, "worst_area_ratio": round(float(worst), 5)}


def _near_polyline(uv: np.ndarray, poly: np.ndarray, tol: float) -> np.ndarray:
    best = np.full(len(uv), np.inf)
    for a, b in zip(poly[:-1], poly[1:]):
        e = b - a
        L2 = max(float(e @ e), 1e-30)
        t = np.clip(((uv - a) @ e) / L2, 0, 1)
        best = np.minimum(best, np.linalg.norm(uv - (a + t[:, None] * e), axis=1))
    return best < tol


def panel_continuity(region: str, label: str, pm: PanelMesh, feature_lines: list | None = None, line_tol: float = 0.004) -> dict:
    """``feature_lines`` (V2): declared sculpt creases [{"name", "path": (n, 2) uv}] in this
    region's parameters. An edge counts as intended when both vertices lie on one (they are mesh
    lines by construction, so ``line_tol`` only absorbs sampling round-off)."""
    v, faces = pm.verts, [tuple(f) for f in pm.faces]
    on_line = {ln["name"]: _near_polyline(pm.uv, np.asarray(ln["path"], float), line_tol) for ln in (feature_lines or [])}
    fn = _face_normals(v, faces)
    ang, cls, where = [], [], []
    for (a, b), fs in _edge_faces(faces).items():
        if len(fs) != 2:
            continue
        d = math.degrees(math.acos(float(np.clip(fn[fs[0]] @ fn[fs[1]], -1, 1))))
        ang.append(d)
        if d <= SHARP_DEG:
            continue
        kind = "defect_candidate"
        if region == "main":
            for name, t in CREASES_MAIN.items():
                if abs(pm.uv[a, 1] - t) < CREASE_TOL_T and abs(pm.uv[b, 1] - t) < CREASE_TOL_T:
                    kind = "intended:" + name
                    break
        if kind == "defect_candidate":
            for name, m in on_line.items():
                if m[a] and m[b]:
                    kind = "intended:" + name
                    break
        cls.append(kind)
        where.append({"kind": kind, "angle_deg": round(d, 2), "at_m": [round(float(x), 3) for x in (v[a] + v[b]) / 2]})
    ang = np.array(ang) if ang else np.zeros(1)
    counts: dict = defaultdict(int)
    for c in cls:
        counts[c] += 1
    defects = [w for w in where if w["kind"] == "defect_candidate"]
    defects.sort(key=lambda w: -w["angle_deg"])
    return {"region": region, "label": label, "interior_edges": int(len(ang)),
            "dihedral_deg": {"max": round(float(ang.max()), 2), "p99": round(float(np.percentile(ang, 99)), 2),
                             "p50": round(float(np.percentile(ang, 50)), 3)},
            "sharp_edges": dict(counts), "defect_candidates": len(defects), "defect_examples": defects[:6]}


def seam_continuity(panels: list[tuple[str, str, PanelMesh]], feature_lines: dict | None = None, line_tol: float = 0.004) -> list[dict]:
    """G1 across shared boundaries of different panels (same or different regions).
    ``feature_lines`` (V2, optional): {region: [{"name", "path"}]} declared creases; a shared
    vertex on one of them counts as lying on an intended crease."""
    feature_lines = feature_lines or {}
    keyed = []
    for region, label, pm in panels:
        n = vertex_normals(pm.verts, np.asarray(pm.faces))
        keys = {tuple(np.round(p, 6)): i for i, p in enumerate(pm.verts)}
        keyed.append((region, label, pm, n, keys))
    out = []
    for i in range(len(keyed)):
        for j in range(i + 1, len(keyed)):
            ri, li, pi, ni, ki = keyed[i]
            rj, lj, pj, nj, kj = keyed[j]
            if li.startswith("glass") or lj.startswith("glass") or li.startswith("void") or lj.startswith("void"):
                continue
            shared = set(ki) & set(kj)
            if len(shared) < 3:
                continue
            angs, crease = [], 0
            on_i = on_j = None
            if feature_lines.get(ri):
                on_i = np.any([_near_polyline(pi.uv, np.asarray(ln["path"], float), line_tol) for ln in feature_lines[ri]], axis=0)
            if feature_lines.get(rj):
                on_j = np.any([_near_polyline(pj.uv, np.asarray(ln["path"], float), line_tol) for ln in feature_lines[rj]], axis=0)
            for k in shared:
                a, b = ki[k], kj[k]
                d = math.degrees(math.acos(float(np.clip(ni[a] @ nj[b], -1, 1))))
                angs.append(d)
                if ri == rj == "main" and any(abs(pi.uv[a, 1] - t) < CREASE_TOL_T for t in CREASES_MAIN.values()):
                    crease += 1
                elif (on_i is not None and on_i[a]) or (on_j is not None and on_j[b]):
                    crease += 1
            angs = np.array(angs)
            out.append({"a": f"{ri}:{li}", "b": f"{rj}:{lj}", "shared_vertices": len(shared),
                        "normal_jump_deg": {"max": round(float(angs.max()), 2), "p95": round(float(np.percentile(angs, 95)), 2),
                                            "mean": round(float(angs.mean()), 3)},
                        "vertices_on_intended_crease": crease})
    out.sort(key=lambda r: -r["normal_jump_deg"]["max"])
    return out


def measure_package(comps, spec) -> dict:
    """Package dimensions measured from the generated meshes (not copied from the spec)."""
    body = [c for c in comps if c.category in ("body_panel", "trim", "glass")]
    allv = np.vstack([c.verts for c in body])
    tyres = {c.name: c.verts for c in comps if c.name.startswith("tyre_")}
    m = {"length": float(allv[:, 0].max() - allv[:, 0].min()),
         "width_body": float(allv[:, 1].max() - allv[:, 1].min()),
         "height": float(allv[:, 2].max()),
         "front_overhang": float(allv[:, 0].max() - tyres["tyre_FL"][:, 0].mean()),
         "rear_overhang": float(tyres["tyre_RL"][:, 0].mean() - allv[:, 0].min()),
         "wheelbase": float(tyres["tyre_FL"][:, 0].mean() - tyres["tyre_RL"][:, 0].mean()),
         "track_front": float(tyres["tyre_FL"][:, 1].mean() - tyres["tyre_FR"][:, 1].mean()),
         "track_rear": float(tyres["tyre_RL"][:, 1].mean() - tyres["tyre_RR"][:, 1].mean()),
         "tyre_diameter_front": float(tyres["tyre_FL"][:, 2].max() - tyres["tyre_FL"][:, 2].min()),
         "tyre_diameter_rear": float(tyres["tyre_RL"][:, 2].max() - tyres["tyre_RL"][:, 2].min()),
         "ground_clearance_min_body": float(allv[:, 2].min())}
    pk = spec.pk
    target = {"length": pk["length"], "width_body": pk["width_body"], "height": pk["height"],
              "front_overhang": pk["front_overhang"], "rear_overhang": pk["rear_overhang"], "wheelbase": pk["wheelbase"],
              "track_front": pk["track_front"], "track_rear": pk["track_rear"],
              "tyre_diameter_front": 2 * spec.tire_f.radius, "tyre_diameter_rear": 2 * spec.tire_r.radius}
    rows = {}
    for k, val in m.items():
        r = {"measured_m": round(val, 4), "label": "measured (generated mesh)"}
        if k in target:
            r["spec_m"] = round(target[k], 4)
            r["delta_mm"] = round((val - target[k]) * 1000, 1)
        rows[k] = r
    rows["height_to_width"] = {"measured": round(m["height"] / m["width_body"], 4), "label": "measured ratio"}
    rows["wheelbase_to_length"] = {"measured": round(m["wheelbase"] / m["length"], 4), "label": "measured ratio"}
    return rows


def mirror_symmetry(comps) -> dict:
    """Max distance between each _L component and the y-mirror of its _R partner."""
    by = {c.name: c for c in comps}
    worst, pairs = 0.0, 0
    for name, c in by.items():
        if name.endswith("_L") and name[:-2] + "_R" in by:
            r = by[name[:-2] + "_R"]
            if len(r.verts) == len(c.verts):
                worst = max(worst, float(np.abs(c.verts * [1, -1, 1] - r.verts).max()))
                pairs += 1
    return {"pairs": pairs, "max_deviation_m": worst}


def mirror_plane_continuity(design_panels) -> list[dict]:
    """Crease across the symmetry plane of centre-crossing panels. The design panels are left
    halves; at vertices on y = 0 the one-sided normal must lie in the plane (n_y = 0) for the
    mirrored halves to join tangent-continuously. Crease angle = 2 asin(|n_y|)."""
    out = []
    for region, label, pm in design_panels:
        on = np.abs(pm.verts[:, 1]) < 1e-6
        if on.sum() < 3:
            continue
        n = vertex_normals(pm.verts, np.asarray(pm.faces))
        ang = np.degrees(2 * np.arcsin(np.clip(np.abs(n[on, 1]), 0, 1)))
        k = int(np.argmax(ang))
        out.append({"region": region, "label": label, "plane_vertices": int(on.sum()), "crease_deg": {
            "max": round(float(ang.max()), 2), "p95": round(float(np.percentile(ang, 95)), 2), "mean": round(float(ang.mean()), 3)},
            "worst_at_m": [round(float(x), 3) for x in pm.verts[on][k]]})
    return out
