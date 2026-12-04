"""Phase 2B.2.1 runner: Kestrel GT V2 surface mastery — build, validate, draw, render, compare.

    python -m foundry phase2b21 [--out benchmarks/v2/phase2b21] [--build workspace/phase2b21]
                                [--blender PATH] [--no-blender] [--skip-v1-intersections]

Every number written to ``phase2b21_summary.json`` is measured by this run from generated
geometry (or re-imported exports). Checks that fail are recorded as failed, not hidden.

Steps:
  1. Surfacing library: build the three parametric example panels (door, two fender
     configurations, hood) and record their validation contracts.
  2. Kestrel GT V1 (baseline spec, unchanged) and V2 (references/phase2b/zp_kestrel_gt_v2):
     exterior build, polygon quality, symmetry, continuity with declared feature lines, seams,
     mirror-plane G1, package, stance and wheel fitment, component intersections, recess depths.
  3. Drawings: front / rear / side / top orthographic drawings with panel lines, glazing, lamps
     and openings and measured dimensions; patch-layout control-cage views.
  4. Blender (neutral studio, no HDRI or post): V2 clay / paint / wireframe / zebra and close-ups,
     GLB + FBX export with re-import validation; V1 clay / zebra / paint with the same cameras and
     lights, and V1-versus-V2 sheets.
  5. Private targets: comparisons stay in the gitignored folder; only hashes are published.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import time
from pathlib import Path

import numpy as np

from . import drawings as D
from . import stance
from . import validate as V
from .assemble import build_all, save_bundle
from .intersect import find_intersections
from .phase2b import DEFAULT_BLENDER, ROOT, _rel, run_blender, side_by_side
from .spec import DesignSpec

SPEC_V1 = ROOT / "references/phase2b/zp_kestrel_gt/design_spec.json"
SPEC_V2 = ROOT / "references/phase2b/zp_kestrel_gt_v2/design_spec.json"
CLOSE_VIEWS = ["close_front", "close_rear", "close_door", "close_wheel_front", "close_wheel_rear"]


def _sha256(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _js(o):
    if isinstance(o, np.ndarray):
        return o.tolist()
    if isinstance(o, (np.floating, np.integer)):
        return o.item()
    if isinstance(o, np.bool_):
        return bool(o)
    return str(o)


# ---------------------------------------------------------------------------------- library
def library_examples() -> dict:
    from .surfacing import examples as E
    out = {}
    configs = {"door": lambda: E.door_panel(), "fender_left_fuel_door": lambda: E.fender_panel(side=1),
               "fender_right_plain": lambda: E.fender_panel(side=-1), "hood": lambda: E.hood_panel()}
    for name, fn in configs.items():
        t = time.perf_counter()
        r = fn()
        rep = dict(r["reports"])
        se = rep.pop("sharp_edges")
        out[name] = {"build_s": round(time.perf_counter() - t, 2),
                     "meshes": {k: {kk: v[kk] for kk in ("faces", "zero_area", "needles", "worst_area_ratio", "valid")}
                                for k, v in rep.items() if isinstance(v, dict) and "faces" in v},
                     "crease_g1": rep.get("crease_g1"),
                     "sharp_edges": {k: se[k] for k in ("interior_edges", "sharp", "intended", "defect_candidates", "max_dihedral_deg")},
                     "declared_lines": se["lines"], "openings": sorted(r["openings"]), "label": "measured"}
    return out


# ---------------------------------------------------------------------------------- vehicle
def recess_depths(comps, voids) -> dict:
    """Measured depth of each opening's floor / lens behind its aperture surface (nearest
    distance from the layer's vertices to the aperture's design mesh)."""
    from types import SimpleNamespace as NS
    out = {}
    by = {c.name: c for c in comps}
    for label, pms in voids.items():
        kind = label.split(":", 1)[1]
        for k, pm in enumerate(pms):
            side = "" if len(pms) == 1 else ("_L" if k == 0 else "_R")
            idx = stance.TriIndex([NS(name=label, verts=pm.verts, faces=[tuple(f) for f in pm.faces])], cell=0.05)
            for part in ("housing", "lens", "back_mesh", "mesh", "recess", "duct", "bezel"):
                c = by.get(f"{kind}{side}_{part}")
                if c is None:
                    continue
                d, _ = idx.nearest(np.asarray(c.verts, float), radius=0.25)
                d = d[np.isfinite(d)]
                if len(d):
                    out[f"{kind}{side}_{part}"] = {"max_depth_m": round(float(d.max()), 4), "median_m": round(float(np.median(d)), 4)}
    return out


def evaluate_vehicle(spec: DesignSpec, label: str, intersections: bool = True) -> tuple[dict, list, dict]:
    t0 = time.perf_counter()
    comps, info = build_all(spec)
    timings = {"build_s": round(time.perf_counter() - t0, 2)}
    t = time.perf_counter()
    fl = getattr(info["body"], "feature_lines", None)
    quality = {c.name: V.polygon_quality(c.verts, c.faces) for c in comps}
    continuity = [V.panel_continuity(r, l, pm, (fl or {}).get(r)) for r, l, pm in info["design_panels"]]
    seams = V.seam_continuity(info["design_panels"], fl)
    for s_ in seams:
        s_["classification"] = ("intended: shut line on a designed crease" if s_["vertices_on_intended_crease"] >= 0.8 * s_["shared_vertices"]
                                else ("G1 within 5 deg" if s_["normal_jump_deg"]["max"] <= 5 else "defect_candidate"))
    mirror = V.mirror_plane_continuity(info["design_panels"])
    package = V.measure_package(comps, spec)
    timings["validation_s"] = round(time.perf_counter() - t, 2)
    t = time.perf_counter()
    st = stance.evaluate(spec, comps)
    timings["stance_s"] = round(time.perf_counter() - t, 2)
    isect = None
    if intersections:
        t = time.perf_counter()
        from .interfaces import load_contracts
        isect = find_intersections(comps, contracts=load_contracts(spec))
        timings["intersections_s"] = round(time.perf_counter() - t, 2)
    defects = [dict(d, region=c["region"], panel=c["label"]) for c in continuity for d in c["defect_examples"]]
    res = {
        "design_id": spec.data["design_id"], "label": label,
        "components": len(comps), "faces": int(sum(len(c.faces) for c in comps)), "vertices": int(sum(len(c.verts) for c in comps)),
        "layouts": info["report"]["layouts"],
        "polygon_quality": {"needles": int(sum(q["needles"] for q in quality.values())),
                            "degenerate": int(sum(q["degenerate"] for q in quality.values())),
                            "worst_area_ratio": min(q["worst_area_ratio"] for q in quality.values())},
        "mirror_symmetry": V.mirror_symmetry(comps),
        "continuity": {"sharp_threshold_deg": V.SHARP_DEG, "defect_candidates_total": int(sum(c["defect_candidates"] for c in continuity)),
                       "intended_by_line": _sum_intended(continuity), "defect_examples": sorted(defects, key=lambda d: -d["angle_deg"])[:12],
                       "panels": continuity},
        "seams": seams,
        "seam_defect_candidates": [s_ for s_ in seams if s_["classification"] == "defect_candidate"],
        "mirror_plane": mirror,
        "mirror_plane_max_crease_deg": round(max((m["crease_deg"]["max"] for m in mirror), default=0.0), 3),
        "package": package,
        "stance": st,
        "intersections": isect,
        "fascia": info.get("fascia_report"),
        "recess_depths": recess_depths(comps, info["voids"]) if spec.data.get("fascia_v2") else None,
        "slivers": info.get("slivers"),
        "timings_s": timings,
    }
    return res, comps, info


def _sum_intended(continuity) -> dict:
    acc: dict = {}
    for c in continuity:
        for k, v in c["sharp_edges"].items():
            if k.startswith("intended:"):
                acc[k[9:]] = acc.get(k[9:], 0) + v
    return acc


def checks(v1: dict, v2: dict, spec2: DesignSpec, exports: dict | None) -> list[dict]:
    pk = v2["package"]
    out = []

    def add(name, measured, threshold, ok, note=""):
        out.append({"check": name, "measured": measured, "threshold": threshold, "pass": bool(ok), "note": note})

    add("V2 polygon needles / degenerate (generated mesh)", [v2["polygon_quality"]["needles"], v2["polygon_quality"]["degenerate"]], "0 / 0",
        v2["polygon_quality"]["needles"] == 0 and v2["polygon_quality"]["degenerate"] == 0)
    for k, e in (exports or {}).items():
        add(f"V2 {k.upper()} re-import needles / zero-area", [e["needle_triangles"], e["zero_area_triangles"]], "0 / 0",
            e["needle_triangles"] == 0 and e["zero_area_triangles"] == 0 and e["pass"])
    add("V2 surface defect candidates (sharp edges off declared feature lines)", v2["continuity"]["defect_candidates_total"], "0",
        v2["continuity"]["defect_candidates_total"] == 0, f"V1: {v1['continuity']['defect_candidates_total']}")
    add("V2 seams: G1 jumps > 5 deg not on a declared crease", len(v2["seam_defect_candidates"]), "0", not v2["seam_defect_candidates"],
        "; ".join(f"{s['a']}|{s['b']} {s['normal_jump_deg']['max']} deg" for s in v2["seam_defect_candidates"]))
    add("V2 mirror-plane crease (max over centre panels)", v2["mirror_plane_max_crease_deg"], "<= 1.0 deg", v2["mirror_plane_max_crease_deg"] <= 1.0,
        f"V1: {v1['mirror_plane_max_crease_deg']} deg")
    w = pk["width_body"]
    add("V2 body width vs spec", w["delta_mm"], "|delta| <= 3 mm", abs(w["delta_mm"]) <= 3, f"V1 delta {v1['package']['width_body']['delta_mm']} mm")
    for k in ("length", "height", "wheelbase", "track_front", "track_rear", "front_overhang", "rear_overhang"):
        add(f"V2 {k} vs spec", pk[k]["delta_mm"], "|delta| <= 5 mm", abs(pk[k]["delta_mm"]) <= 5)
    st = v2["stance"]
    add("V2 wheel clearance, all steer/bump cases", st["min_clearance_m"], f">= {st['assumptions']['min_clearance_m']} m", st["all_pass"],
        f"V1 (default travel 60/70 mm, 33 deg): {v1['stance']['min_clearance_m']} m")
    g = st["ground"]
    add("V2 lowest body/aero point vs spec ground clearance", g["min_body_z_m"], f">= {g['spec_ground_clearance_m']} m",
        g["min_body_z_m"] >= g["spec_ground_clearance_m"] - 1e-4, f"V1: {v1['stance']['ground']['min_body_z_m']} m")
    cov = min(c["coverage_m"] for c in st["fender_coverage"])
    add("V2 fender coverage of tyre (60/90/120 deg, front and rear)", cov, ">= 0 m (lip outboard of tyre face)", cov >= 0,
        f"V1 min: {min(c['coverage_m'] for c in v1['stance']['fender_coverage'])} m")
    if v2["intersections"]:
        un = [p for p in v2["intersections"]["pairs"] if not p["intended"]]
        add("V2 unintended component intersections (pairs)", len(un), "0", not un,
            "; ".join(f"{p['a']}|{p['b']}:{p['hits']}" for p in un[:14]))
    if v2.get("recess_depths"):
        need = lambda k: 0.015 if k.startswith("plate") else 0.025  # noqa: E731 - a plate recess only needs to house the plate
        shallow = {k: v["max_depth_m"] for k, v in v2["recess_depths"].items() if k.endswith(("housing", "recess", "duct", "bezel"))
                   and v["max_depth_m"] < need(k)}
        add("V2 opening depth (lamp housing / duct / bezel / exhaust floor >= 25 mm, plate recess >= 15 mm behind aperture)",
            len(shallow), "0 shallow", not shallow, json.dumps(shallow))
    if v2.get("slivers") is not None:
        add("V2 export sliver pass (collapsed sub-0.5 mm edges / dropped zero-width folded faces)",
            [sum(x["collapsed_edges"] for x in v2["slivers"].values()), sum(x["dropped_folded_faces"] for x in v2["slivers"].values())],
            "reported (not a pass criterion)", True, json.dumps(v2["slivers"]) if v2["slivers"] else "no component needed the pass")
    return out


# ---------------------------------------------------------------------------------- drawings
def make_drawings(spec: DesignSpec, comps, info, out: Path, tag: str) -> dict:
    body = info["body"]
    layouts = [body.main_layout(), body.front_layout(), body.rear_layout()]
    surf = {L.name: L.surface for L in layouts}
    lines = D.panel_line_sets(info["design_panels"])
    feat = []
    for region, lns in (getattr(body, "feature_lines", None) or {}).items():
        for ln in lns:
            uv = np.asarray(ln["path"], float)
            p = surf[region](uv[:, 0], uv[:, 1])
            s = np.stack([p[:-1], p[1:]], 1)
            feat += [s, s * [1, -1, 1]]
    if feat:
        lines.append((np.vstack(feat), (110, 110, 115), 1.0))
    allv = np.vstack([c.verts for c in comps if c.category in ("body_panel", "trim", "glass")])
    tyres = {c.name: np.asarray(c.verts) for c in comps if c.name.startswith("tyre_")}
    xmn, xmx = allv[:, 0].min(), allv[:, 0].max()
    ymx = allv[:, 1].max()
    zmx = allv[:, 2].max()
    fa, ra = tyres["tyre_FL"][:, 0].mean(), tyres["tyre_RL"][:, 0].mean()
    tf = tyres["tyre_FL"][:, 1].mean() - tyres["tyre_FR"][:, 1].mean()
    tr = tyres["tyre_RL"][:, 1].mean() - tyres["tyre_RR"][:, 1].mean()
    mm = lambda v: f"{v * 1000:.0f} mm"  # noqa: E731
    dims = {
        "side": [(f"length {mm(xmx - xmn)}", np.array([xmn, 0, -0.05]), np.array([xmx, 0, -0.05]), 0.12),
                 (f"wheelbase {mm(fa - ra)}", np.array([ra, 0, 0.0]), np.array([fa, 0, 0.0]), 0.06),
                 (f"height {mm(zmx)}", np.array([xmn - 0.25, 0, 0]), np.array([xmn - 0.25, 0, zmx]), 0.0),
                 (f"front overhang {mm(xmx - fa)}", np.array([fa, 0, zmx + 0.06]), np.array([xmx, 0, zmx + 0.06]), -0.0),
                 (f"rear overhang {mm(ra - xmn)}", np.array([xmn, 0, zmx + 0.06]), np.array([ra, 0, zmx + 0.06]), -0.0)],
        "front": [(f"body width {mm(2 * ymx)}", np.array([0, -ymx, -0.16]), np.array([0, ymx, -0.16]), 0.0),
                  (f"track {mm(tf)}", np.array([0, -tf / 2, -0.06]), np.array([0, tf / 2, -0.06]), 0.0),
                  (f"height {mm(zmx)}", np.array([0, -ymx - 0.15, 0]), np.array([0, -ymx - 0.15, zmx]), 0.0)],
        "rear": [(f"body width {mm(2 * ymx)}", np.array([0, ymx, -0.16]), np.array([0, -ymx, -0.16]), 0.0),
                 (f"track {mm(tr)}", np.array([0, tr / 2, -0.06]), np.array([0, -tr / 2, -0.06]), 0.0)],
        "top": [(f"length {mm(xmx - xmn)}", np.array([xmn, ymx + 0.08, 0]), np.array([xmx, ymx + 0.08, 0]), 0.0),
                (f"body width {mm(2 * ymx)}", np.array([xmn - 0.08, -ymx, 0]), np.array([xmn - 0.08, ymx, 0]), 0.0)],
    }
    rep = {}
    name = spec.data["design_id"]
    for v in ("side", "front", "rear", "top"):
        rep[v] = D.render_view(comps, v, out / f"{tag}_drawing_{v}.png", line_sets=lines, dims=dims[v],
                               title=f"{name} - {v} view, orthographic. Panel lines: design shut lines (black), glazing (blue), "
                                     f"openings (red), declared feature lines (grey). Dimensions measured from the generated mesh.")
    cage, nodes = D.cage_line_sets(layouts)
    for v in ("three_quarter_front", "three_quarter_rear", "side"):
        rep[f"cage_{v}"] = D.render_view([c for c in comps if c.category != "interior_placeholder"], v,
                                         out / f"{tag}_control_cage_{v}.png", line_sets=cage,
                                         title=f"{name} - patch-layout control cage ({sum(len(L.patches) for L in layouts)} patches, "
                                               f"{sum(len(L.edges) for L in layouts)} edges per half) over the shaded body")
    for r in rep.values():
        r["path"] = _rel(Path(r["path"]))
    return rep


# ---------------------------------------------------------------------------------- run
def run(out: Path, build: Path, blender: str | None, v1_intersections: bool = True) -> dict:
    t0 = time.perf_counter()
    out.mkdir(parents=True, exist_ok=True)
    build.mkdir(parents=True, exist_ok=True)
    s2, s1 = DesignSpec.load(SPEC_V2), DesignSpec.load(SPEC_V1)
    summary: dict = {"schema": "aaa-foundry/phase2b21-summary/1", "spec_v2": _rel(SPEC_V2), "spec_v2_sha256": _sha256(SPEC_V2),
                     "spec_v1": _rel(SPEC_V1), "spec_v1_sha256": _sha256(SPEC_V1), "baseline_commit": s2.data.get("revision", {}).get("baseline_commit"),
                     "labels": {"measured": "computed by this run from generated geometry or re-imported exports",
                                "design_input": "a value chosen in the design spec",
                                "manually_reviewed": "a judgement recorded with its basis; not a measurement"}}
    t = time.perf_counter()
    summary["surfacing_library"] = library_examples()
    summary["surfacing_library_s"] = round(time.perf_counter() - t, 2)
    v1, c1, i1 = evaluate_vehicle(s1, "V1 baseline (spec unchanged since 83ce406)", intersections=v1_intersections)
    v2, c2, i2 = evaluate_vehicle(s2, "V2 (Phase 2B.2.1)")
    p2b = ROOT / "benchmarks/v2/phase2b/phase2b_summary.json"
    if p2b.exists():
        e = json.loads(p2b.read_text(encoding="utf-8"))["exterior"]
        summary["v1_reproduction"] = {"phase2b_published": {"components": e["components"], "faces": e["faces"], "vertices": e["vertices"],
                                                             "defect_candidates": e["continuity"]["defect_candidates_total"]},
                                      "this_run": {"components": v1["components"], "faces": v1["faces"], "vertices": v1["vertices"],
                                                   "defect_candidates": v1["continuity"]["defect_candidates_total"]},
                                      "identical_counts": (e["components"], e["faces"], e["vertices"]) == (v1["components"], v1["faces"], v1["vertices"])}
    for tag, comps in (("v1", c1), ("v2", c2)):
        save_bundle(comps, build / f"{tag}.npz", {"design_id": tag})
    dr = out / "drawings"
    summary["drawings"] = {"v2": make_drawings(s2, c2, i2, dr, "v2"), "label": "generated from the meshes (numpy + Pillow); not traced"}
    exports = None
    if blender:
        rd = out / "renders"
        rd.mkdir(parents=True, exist_ok=True)
        jobs = [("v2_main", ["--bundle", str(build / "v2.npz"), "--out", str(build / "v2"), "--renders", "clay,paint,wire,zebra", "--export",
                              "--res", "1600x900", "--prefix", "v2_"]),
                ("v2_close", ["--bundle", str(build / "v2.npz"), "--out", str(build / "v2"), "--renders", "clay,paint",
                              "--res", "1600x900", "--prefix", "v2_", "--views", ",".join(CLOSE_VIEWS)]),
                ("v1_main", ["--bundle", str(build / "v1.npz"), "--out", str(build / "v1"), "--renders", "clay,paint,zebra",
                             "--res", "1600x900", "--prefix", "v1_"]),
                ("v1_close", ["--bundle", str(build / "v1.npz"), "--out", str(build / "v1"), "--renders", "clay",
                              "--res", "1600x900", "--prefix", "v1_", "--views", ",".join(CLOSE_VIEWS)])]
        bt = {}
        for name, args in jobs:
            t = time.perf_counter()
            rc = run_blender(blender, ["foundry/automotive/blender_build.py", "--", *args], build / f"blender_{name}.log")
            if rc != 0:
                raise RuntimeError(f"Blender job {name} failed (see {build / f'blender_{name}.log'})")
            bt[name] = round(time.perf_counter() - t, 1)
        for sub in ("v1", "v2"):
            for p in sorted((build / sub).glob("*.png")):
                shutil.copy2(p, rd / p.name)
        assets = out / "assets"
        assets.mkdir(parents=True, exist_ok=True)
        for ext in ("glb", "fbx"):
            shutil.copy2(build / "v2" / f"exterior.{ext}", assets / f"zp_kestrel_gt_v2_exterior.{ext}")
        t = time.perf_counter()
        rc = run_blender(blender, ["foundry/automotive/blender_validate.py", "--", "--glb", str(build / "v2" / "exterior.glb"), "--fbx",
                                   str(build / "v2" / "exterior.fbx"), "--bundle", str(build / "v2.npz"), "--out", str(out / "export_validation.json")],
                         build / "blender_validate.log")
        if rc != 0:
            raise RuntimeError(f"export validation failed (see {build / 'blender_validate.log'})")
        bt["export_validation"] = round(time.perf_counter() - t, 1)
        ev = json.loads((out / "export_validation.json").read_text(encoding="utf-8"))
        exports = {k: {"file": f"assets/zp_kestrel_gt_v2_exterior.{k}", "pass": ev[k]["pass"], "needle_triangles": ev[k]["needle_triangles"],
                       "zero_area_triangles": ev[k]["zero_area_triangles"], "missing_components": len(ev[k]["missing_components"]),
                       "mesh_objects": ev[k]["mesh_objects"], "triangles": ev[k]["triangles"], "label": "measured (re-imported)"}
                   for k in ("glb", "fbx")}
        summary["exports"] = exports
        cmp_dir = out / "comparisons"
        made = []
        for kind in ("clay", "zebra", "paint"):
            for view in ("persp_front", "persp_rear", "side", "front", "rear", "top", *CLOSE_VIEWS):
                a, b = rd / f"v1_{kind}_{view}.png", rd / f"v2_{kind}_{view}.png"
                if a.exists() and b.exists():
                    made.append(_rel(side_by_side(a, b, cmp_dir / f"v1_vs_v2_{kind}_{view}.png",
                                                  (f"V1 baseline (83ce406 spec): {kind} {view}", f"V2 (Phase 2B.2.1): {kind} {view}"))))
        summary["renders"] = {"dir": _rel(rd), "files": sorted(p.name for p in rd.glob("*.png")), "blender_s": bt,
                              "lighting": "neutral studio: grey gradient world, white area lights, matte grey ground; identical cameras "
                                          "and lights for V1 and V2; no HDRI, fog, depth of field, motion blur or post-processing"}
        summary["comparisons"] = {"files": made, "label": "matched cameras and lighting; visual judgement belongs to the owner"}
    else:
        summary["renders"] = {"status": "skipped (--no-blender)"}
    # private targets (owner-supplied, not licence-clear): local comparisons only
    priv_dir = ROOT / "references/private_visual_targets"
    priv = {}
    if priv_dir.exists() and blender:
        pairing = {"ref_05.webp": "v2_paint_persp_front.png", "ref_06.webp": "v2_paint_persp_rear.png", "ref_07.png": "v2_clay_side.png",
                   "ref_01_hr.webp": "v2_clay_persp_front.png", "ref_03_hr.webp": "v2_clay_persp_rear.png"}
        for ref, ours in pairing.items():
            rp, mine = priv_dir / ref, out / "renders" / ours
            if rp.exists() and mine.exists():
                try:
                    side_by_side(rp, mine, priv_dir / "comparisons" / f"{rp.stem}_vs_phase2b21.png", ("private visual target (not licence-clear)", ours))
                    priv[ref] = {"sha256_16": _sha256(rp)[:16], "compared_with": ours, "comparison_published": False}
                except Exception as exc:  # noqa: BLE001 - unreadable format is recorded, not fatal
                    priv[ref] = {"sha256_16": _sha256(rp)[:16], "status": f"not compared: {type(exc).__name__}"}
    summary["private_visual_targets"] = {"entries": priv, "note": "comparison sheets stay in the gitignored folder"}
    summary["v1"] = {k: v for k, v in v1.items() if k not in ("continuity", "seams", "mirror_plane")}
    summary["v1"]["continuity_total"] = v1["continuity"]["defect_candidates_total"]
    summary["v2"] = {k: v for k, v in v2.items() if k not in ("continuity", "seams", "mirror_plane")}
    summary["v2"]["continuity"] = {k: v for k, v in v2["continuity"].items() if k != "panels"}
    summary["checks"] = checks(v1, v2, s2, exports)
    summary["failed_checks"] = [c["check"] for c in summary["checks"] if not c["pass"]]
    summary["tracked_not_claimed"] = ["retopology for production LODs (P2B_RETOPO)", "LOD chain (P2B_LOD)", "interior (Phase 2B.5)",
                                      "final materials and lookdev", "mirror redesign (slim pods)"]
    summary["visual_acceptance"] = {"status": "pending owner review", "label": "manually_reviewed",
                                    "note": "no realism score is computed; final visual acceptance belongs to the owner"}
    summary["timings_s"] = {"total": round(time.perf_counter() - t0, 1)}
    (out / "vehicle_validation_v1.json").write_text(json.dumps(v1, indent=1, default=_js) + "\n", encoding="utf-8")
    (out / "vehicle_validation_v2.json").write_text(json.dumps(v2, indent=1, default=_js) + "\n", encoding="utf-8")
    (out / "phase2b21_summary.json").write_text(json.dumps(summary, indent=1, default=_js) + "\n", encoding="utf-8")
    return summary


def main() -> int:
    ap = argparse.ArgumentParser(description="Phase 2B.2.1: Kestrel GT V2 surface mastery")
    ap.add_argument("--out", type=Path, default=ROOT / "benchmarks/v2/phase2b21")
    ap.add_argument("--build", type=Path, default=ROOT / "workspace/phase2b21")
    ap.add_argument("--blender", default=os.environ.get("FOUNDRY_BLENDER", DEFAULT_BLENDER))
    ap.add_argument("--no-blender", action="store_true")
    ap.add_argument("--skip-v1-intersections", action="store_true")
    a = ap.parse_args()
    blender = None if a.no_blender else a.blender
    if blender and not Path(blender).exists():
        print(f"Blender not found at {blender}; pass --blender or --no-blender")
        return 2
    s = run(a.out, a.build, blender, not a.skip_v1_intersections)
    print(json.dumps({"checks": [(c["check"], c["measured"], c["pass"]) for c in s["checks"]], "failed": s["failed_checks"],
                      "timings_s": s["timings_s"]}, indent=1, default=_js))
    return 0
