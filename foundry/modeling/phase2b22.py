"""Phase 2B.2.2 controlled component benchmark (``python -m foundry phase2b22``).

For each of the four components of ``references/phase2b22/component_benchmark_spec.json`` and each
lane (A current procedural, B feature-driven subdivision, C hybrid precision surfaces) this
measures, from generated geometry only:

* geometry quality (needles, degenerate faces, worst area ratio, quad ratio, interior poles,
  non-manifold edges, winding);
* reference agreement (distance from the design-intent key curves to the panel surface);
* continuity (sharp edges > 8 deg off declared lines; patch-seam normal jumps);
* curvature defects (section inflections in excess of the intent's own count on the same slices;
  mean-curvature noise);
* triangle count; control complexity (cage / control net / layout);
* intersections (self-intersections of the assembled candidate);
* editing flexibility (a defined edit: requested vs achieved change at the probe, changed-area
  fraction, validity after the edit, inputs touched, rebuild time);
* construction time; export integrity (GLB export + re-import in Blender);
* reusability (the component rebuilt at the spec's variant dimensions, validated).

Renders (clay / zebra / wire / control cage, two matched cameras per component, neutral studio)
and montages are produced by Blender. Nothing here scores realism; visual evidence is supplied.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import platform
import time
from pathlib import Path

import numpy as np

from . import benchmark_design as D
from . import benchmark_lanes as BL
from . import validate as VV
from .geom import TriGrid
from .mesh import PolyMesh, merge

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "benchmarks/v2/phase2b22"
NON_PANEL = ("wall", "floor", "roll", "return", "ret", "_inner", "rim")


def _js(o):
    if isinstance(o, np.ndarray):
        return o.tolist()
    if isinstance(o, (np.floating, np.integer)):
        return o.item()
    if isinstance(o, set):
        return sorted(o)
    if isinstance(o, tuple):
        return list(o)
    return str(o)


def _rel(p: Path) -> str:
    try:
        return str(Path(p).resolve().relative_to(ROOT)).replace("\\", "/")
    except ValueError:
        return Path(p).name


def is_panel_tag(t: str) -> bool:
    return not any(k in t for k in NON_PANEL)


def panel_mesh(parts: dict) -> PolyMesh:
    m = merge(list(parts.values()), list(parts.keys()))
    keep = [i for i, t in enumerate(m.face_tags) if is_panel_tag(t)]
    pm = PolyMesh(m.verts, [m.faces[i] for i in keep], {k: v for k, v in m.creases.items()}, {}, None, [m.face_tags[i] for i in keep])
    return pm.compact()


def dense_intent_mesh(F, n: int = 240) -> PolyMesh:
    from .cage import from_rows
    g = np.linspace(0, 1, n)
    rows = [F(g, np.full(n, v)) for v in g]
    m = from_rows(rows)
    m.landmarks = {}
    return m


def declared_vertices(mesh: PolyMesh, comp: str, c: dict, F, tol: float = 0.006) -> set:
    out = set()
    lines = D.declared_lines_uv(comp, c)
    if lines:
        g = TriGrid(mesh.verts, mesh.triangles())  # noqa: F841  (kept for symmetry; distances below are point-to-polyline)
        pts = np.vstack([F(l[:, 0], l[:, 1]) for l in lines.values()])
        from .cage import resample_polyline
        dense = np.vstack([resample_polyline(F(l[:, 0], l[:, 1]), 600) for l in lines.values()])
        for s in range(0, len(mesh.verts), 4000):
            d = np.min(np.linalg.norm(mesh.verts[s:s + 4000, None] - dense[None], axis=2), axis=1)
            out |= set((np.nonzero(d < tol)[0] + s).tolist())
        del pts
    # boundaries of the panel region (rolled edges / trims) and creased vertices are designed
    out |= set(i for e in mesh.boundary_edges() for i in e)
    out |= set(i for k, s in mesh.creases.items() if s > 0 for i in k)
    return out


def section_offsets(comp, c):
    sc = c["sections_check"]
    b = c["base"]
    if comp == "hood":
        return [(-b["width"] / 2 + b["width"] * f) for f in sc["offsets_frac"]]
    return [b["length"] * f for f in sc["offsets_frac"]]


def curvature_defects(pm: PolyMesh, comp: str, c: dict, F) -> dict:
    sc = c["sections_check"]
    offs = section_offsets(comp, c)
    meas = VV.sections(pm, sc["normal"], offs, step=0.01, k_min=0.25)
    ref = VV.sections(dense_intent_mesh(F), sc["normal"], offs, step=0.01, k_min=0.25)
    per = []
    excess = 0
    for off in offs:
        m_ = [s for s in meas["sections"] if abs(s["offset"] - off) < 1e-9]
        r_ = [s for s in ref["sections"] if abs(s["offset"] - off) < 1e-9]
        mi = max((s["inflections"] for s in m_), default=0)
        ri = max((s["inflections"] for s in r_), default=0)
        excess += max(0, mi - ri)
        per.append({"offset_m": round(off, 4), "measured_inflections": mi, "intent_inflections": ri,
                    "k_range_measured": m_[0]["k_range"] if m_ else None})
    return {"sections": per, "excess_inflections": int(excess), "k_min_per_m": 0.25, "step_m": 0.01, "plane_normal": sc["normal"],
            "note": sc["note"]}


def measure(comp: str, c: dict, cand: dict, F, refs: dict) -> dict:
    parts = cand["parts"]
    allm = merge(list(parts.values()), list(parts.keys()))
    pm = panel_mesh(parts)
    q = {"needles": 0, "degenerate": 0, "worst_area_ratio": 1.0}
    topo = {"non_manifold_edges": 0, "inconsistent_winding_edges": 0, "interior_poles": 0, "quads": 0, "faces": 0, "tris": 0, "ngons": 0}
    for m in parts.values():
        qq = VV.quality(m)
        q["needles"] += qq["needles"]
        q["degenerate"] += qq["degenerate"]
        q["worst_area_ratio"] = min(q["worst_area_ratio"], qq["worst_area_ratio"])
        tt = VV.topology(m)
        for k in topo:
            topo[k] += tt[k]
    topo["quad_ratio"] = round(topo["quads"] / max(topo["faces"], 1), 4)
    dv = declared_vertices(pm, comp, c, F)
    dh = VV.dihedral(pm, 8.0, dv)
    seams = VV.tag_seam_jumps(pm)
    sx = VV.self_intersections(allm)
    ref = VV.reference_deviation(pm, refs)
    cd = curvature_defects(pm, comp, c, F)
    cn = VV.curvature_noise(pm)
    tri = int(sum(len(m.triangles()) for m in parts.values()))
    return {"triangles": tri, "faces": int(sum(len(m.faces) for m in parts.values())), "quality": q, "topology": topo,
            "continuity": {"sharp_off_declared": dh["sharp_off_declared"], "max_dihedral_deg": dh["max_dihedral_deg"],
                           "p99_dihedral_deg": dh["p99_dihedral_deg"], "examples": dh["examples"][:4], "declared_vertices": len(dv),
                           "patch_seams": seams},
            "reference_agreement": ref, "curvature_defects": cd, "curvature_noise": cn, "self_intersections": sx,
            "valid": bool(q["needles"] == 0 and q["degenerate"] == 0 and topo["non_manifold_edges"] == 0 and topo["inconsistent_winding_edges"] == 0
                          and sx["hits"] == 0)}


def edit_measure(comp: str, c: dict, lane: str, base: dict, F) -> dict:
    e = c["edit"]
    t = time.perf_counter()
    try:
        ed = BL.LANES[lane](comp, c, edit=e)
    except Exception as ex:  # an edit the lane cannot express is a measured outcome, not a crash
        return {"edit": e["name"], "supported": False, "error": str(ex)[:300]}
    dt = time.perf_counter() - t
    before = panel_mesh(base["parts"])
    after = panel_mesh(ed["parts"])
    g = TriGrid(before.verts, before.triangles())
    # changed-area fraction over the whole candidate (panel + walls + floor), > 0.5 mm moved
    wb = merge(list(base["parts"].values()), list(base["parts"].keys()))
    wa = merge(list(ed["parts"].values()), list(ed["parts"].keys()))
    d = TriGrid(wb.verts, wb.triangles()).nearest(wa.verts)[2]
    T = wa.triangles()
    ar = 0.5 * np.linalg.norm(np.cross(wa.verts[T[:, 1]] - wa.verts[T[:, 0]], wa.verts[T[:, 2]] - wa.verts[T[:, 0]]), axis=1)
    va = np.zeros(len(wa.verts))
    for k in range(3):
        np.add.at(va, T[:, k], ar / 3)
    changed = float(va[d > 5e-4].sum() / va.sum())
    req, ach = None, None
    metric = None
    if "delta_z_rear" in e:
        # a line edit: measure where the shoulder line (max turning in a vertical section at the
        # probe station) is before and after, not the surface distance at a fixed point
        x = e["probe_uv"][0] * c["base"]["length"]
        z_exp = float(F(e["probe_uv"][0], D.crease_v(c)(e["probe_uv"][0]))[2])
        zb = _crease_z(before, x, z_exp, 0.03)
        za = _crease_z(after, x, z_exp + e["delta_z_rear"] * e["probe_uv"][0], 0.03)
        req = e["delta_z_rear"] * e["probe_uv"][0]
        ach = None if (za is None or zb is None) else za - zb
        metric = f"shoulder-line height shift in the section x = {x:.3f} m (requested = delta x u_probe, linear ramp)"
    elif "probe_uv" in e:
        p = F(*e["probe_uv"])
        ga = TriGrid(after.verts, after.triangles())
        qa = ga.nearest(p[None])[0][0]
        qb = g.nearest(p[None])[0][0]
        ach = float(np.linalg.norm(qa - qb))
        req = e.get("delta_height", e.get("delta_z_rear"))
    elif "delta_depth" in e:
        req = e["delta_depth"]
        db = _recess_depth(base)
        da = _recess_depth(ed)
        ach = (da - db) if (da is not None and db is not None) else None
    v = measure_validity(ed)
    return {"edit": e["name"], "supported": True, "metric": metric or ("normal displacement at the probe point" if "probe_uv" in e else "recess floor depth change"),
            "requested_m": req, "achieved_m": None if ach is None else round(ach, 5),
            "changed_area_fraction": round(changed, 4), "rebuild_s": round(dt, 3), "valid_after_edit": v,
            "how": ed.get("edit") or {"op": "parameter change + rebuild", "inputs_changed": 1}}


def _crease_z(pm: PolyMesh, x: float, z_exp: float, win: float) -> float | None:
    """Height of the strongest bend (feature line) in the section x = const within z_exp +- win."""
    from .cage import resample_polyline
    best = None
    for ln in VV.slice_mesh(pm, [1, 0, 0], x):
        if len(ln) < 5:
            continue
        L = float(np.linalg.norm(np.diff(ln, axis=0), axis=1).sum())
        q = resample_polyline(np.asarray(ln), max(int(L / 0.001), 10))
        k = 4
        a = q[k:-k] - q[:-2 * k]
        b = q[2 * k:] - q[k:-k]
        ang = np.arccos(np.clip((a * b).sum(1) / np.maximum(np.linalg.norm(a, axis=1) * np.linalg.norm(b, axis=1), 1e-30), -1, 1))
        z = q[k:-k, 2]
        ok = np.abs(z - z_exp) < win
        if ok.any():
            i = np.argmax(np.where(ok, ang, -1))
            if best is None or ang[i] > best[0]:
                best = (ang[i], float(z[i]))
    return None if best is None else best[1]


def _recess_depth(cand) -> float | None:
    pm = merge(list(cand["parts"].values()), list(cand["parts"].keys()))
    floor = [i for i, t in enumerate(pm.face_tags) if "floor" in t]
    panel = [i for i, t in enumerate(pm.face_tags) if is_panel_tag(t)]
    if not floor or not panel:
        return None
    fv = np.array(sorted(set(v for i in floor for v in pm.faces[i])))
    pv = np.array(sorted(set(v for i in panel for v in pm.faces[i])))
    g = TriGrid(pm.verts[pv], PolyMesh(pm.verts[pv], []).triangles() if False else _sub_tris(pm, panel, pv))
    return float(np.median(g.nearest(pm.verts[fv])[2]))


def _sub_tris(pm, faces, pv):
    remap = -np.ones(len(pm.verts), int)
    remap[pv] = np.arange(len(pv))
    sub = PolyMesh(pm.verts[pv], [tuple(remap[i] for i in pm.faces[f]) for f in faces])
    return sub.triangles()


def measure_validity(cand) -> bool:
    for m in cand["parts"].values():
        q = VV.quality(m)
        t = VV.topology(m)
        if q["needles"] or q["degenerate"] or t["non_manifold_edges"] or t["inconsistent_winding_edges"]:
            return False
    return True


def variant_measure(comp: str, spec: dict, lane: str) -> dict:
    cv = D.variant_spec(spec, comp)
    Fv, _ = D.intent(comp, cv)
    refs = D.reference_curves(comp, cv, Fv)
    t = time.perf_counter()
    if lane == "A":
        # The library's base forms are module constants: the only way to reach other dimensions
        # without code changes is an affine scale of the default result (features scale too).
        base = BL.lane_a(comp, spec["components"][comp])
        b0, b1 = spec["components"][comp]["base"], cv["base"]
        if comp == "hood":
            S = np.diag([b1["length"] / b0["length"], b1["width"] / b0["width"], 1.0])
        else:
            S = np.diag([b1["length"] / b0["length"], 1.0, b1["height"] / b0["height"]])
            z0 = b0["z0"]
        parts = {}
        for k, m in base["parts"].items():
            mm = m.copy()
            if comp == "hood":
                mm.verts = mm.verts @ S
            else:
                mm.verts = (mm.verts - [0, 0, z0]) @ S + [0, 0, z0]
            parts[k] = mm
        cand = {"parts": parts}
        how = "affine scale of the default (base forms are module constants in the library; no parametric rebuild without code changes)"
    else:
        cand = BL.LANES[lane](comp, cv)
        how = "same recipe builder rebuilt from the variant spec"
    dt = time.perf_counter() - t
    pm = panel_mesh(cand["parts"])
    ref = VV.reference_deviation(pm, refs)
    extra = {}
    if comp == "fender":
        # arch radius actually produced (fit a circle to the panel boundary near the arch)
        extra["arch_radius_target_m"] = cv["arch"]["radius"]
        extra["arch_radius_measured_m"] = round(_arch_radius(pm, cv), 4)
    return {"variant": spec["components"][comp]["variant"], "how": how, "build_s": round(dt, 3), "valid": measure_validity(cand),
            "reference_agreement": {"max_mm": ref["max_mm"], "rms_mm": ref["rms_mm"]}, **extra}


def _arch_radius(pm: PolyMesh, c: dict) -> float:
    a = c["arch"]
    b = set(i for e in pm.boundary_edges() for i in e)
    P = pm.verts[sorted(b)]
    xz = P[:, [0, 2]]
    cen = np.array([a["center_x"], a["center_z"]])
    r = np.linalg.norm(xz - cen, axis=1)
    sel = (r < a["radius"] * 1.25) & (xz[:, 1] > c["base"]["z0"] + 0.05)
    if not sel.any():
        return float("nan")
    # least-squares circle through the selected boundary points
    X = xz[sel]
    A_ = np.hstack([2 * X, np.ones((len(X), 1))])
    bb = (X ** 2).sum(1)
    sol, *_ = np.linalg.lstsq(A_, bb, rcond=None)
    return float(np.sqrt(sol[2] + sol[0] ** 2 + sol[1] ** 2))


# ----------------------------------------------------------------------------------- run
def run(out: Path = OUT, blender: str | None = None, renders: bool = True) -> dict:
    import psutil
    from .blender_adapter import Bundle, find_blender, run as run_blender, subd_cross_check
    from .nurbs import control_net_mesh
    proc = psutil.Process()
    t_all = time.perf_counter()
    out = Path(out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    (out / "recipes").mkdir(exist_ok=True)
    spec = D.load_spec()
    summary = {"schema": "aaa-foundry/phase2b22-component-benchmark/1", "spec": str(D.SPEC_PATH.relative_to(ROOT)).replace("\\", "/"),
               "labels": {"measured": "computed from generated geometry or Blender re-import in this run",
                          "manually_reviewed": "visual judgement with its basis; not a measurement"},
               "machine": {"platform": platform.platform(), "cpu_count": os.cpu_count(), "python": platform.python_version(),
                           "ram_gb": round(psutil.virtual_memory().total / 2 ** 30, 1)},
               "components": {}}
    bundle = Bundle()
    cands = {}
    for comp in spec["components"]:
        c = spec["components"][comp]
        F, _ = D.intent(comp, c)
        refs = D.reference_curves(comp, c, F)
        rc = {}
        for lane in "ABC":
            cpu0 = proc.cpu_times()
            t = time.perf_counter()
            cand = BL.LANES[lane](comp, c)
            wall = time.perf_counter() - t
            cpu1 = proc.cpu_times()
            m = measure(comp, c, cand, F, refs)
            m["construction_s"] = round(wall, 3)
            m["construction_cpu_s"] = round((cpu1.user - cpu0.user) + (cpu1.system - cpu0.system), 3)
            m["control"] = cand["control"]
            m["edit"] = edit_measure(comp, c, lane, cand, F)
            m["reusability"] = variant_measure(comp, spec, lane)
            if cand.get("recipe"):
                rp = out / "recipes" / f"{comp}_lane{lane}.json"
                rp.write_text(json.dumps(cand["recipe"], default=_js) + "\n", encoding="utf-8")
                m["recipe"] = _rel(rp)
                m["recipe_steps"] = len(cand["recipe"]["steps"])
            if cand.get("cage") is not None and cand["cage"].meta.get("fit"):
                m["fit"] = cand["cage"].meta["fit"]
            rc[lane] = m
            cands[(comp, lane)] = cand
            keys = []
            for k, mesh in cand["parts"].items():
                key = f"{comp}_{lane}_{k}"
                bundle.add_mesh(key, mesh, creases=False)
                keys.append({"key": key})
            cages = []
            if cand.get("cage") is not None:
                bundle.add_mesh(f"{comp}_{lane}_cage", cand["cage"], creases=False)
                cages.append({"key": f"{comp}_{lane}_cage"})
            for i, net in enumerate(cand.get("nets") or []):
                bundle.add_mesh(f"{comp}_{lane}_net{i}", control_net_mesh(net), creases=False)
                cages.append({"key": f"{comp}_{lane}_net{i}"})
            if renders:
                bundle.tasks.append({"type": "render", "name": f"{comp}_{lane}", "items": keys, "cages": cages, "camera": spec["cameras"][comp],
                                     "kinds": ["clay", "zebra", "wire"] + (["cage"] if cages else []), "res": [1200, 900]})
            bundle.tasks.append({"type": "export", "name": f"{comp}_{lane}", "items": keys})
            print(f"[phase2b22] {comp} lane {lane}: {m['triangles']} tris, valid={m['valid']}, sharp_off={m['continuity']['sharp_off_declared']}, "
                  f"excess_infl={m['curvature_defects']['excess_inflections']}, ref_rms={m['reference_agreement']['rms_mm']} mm, {m['construction_s']} s", flush=True)
        summary["components"][comp] = {"summary": c["summary"], "lanes": rc}
    summary["python_peak_rss_mb"] = round(getattr(proc.memory_info(), "peak_wset", proc.memory_info().rss) / 2 ** 20, 1)
    # subdivision cross-check against Blender on the four lane B cages
    bl = blender or find_blender()
    if bl:
        cages = {f"{comp}_B": cands[(comp, "B")]["cage"] for comp in spec["components"]}
        summary["subd_cross_check"] = subd_cross_check(cages, 3, out / "_subd_check", bl)
        t = time.perf_counter()
        r = run_blender(bundle, out / "renders", bl)
        summary["blender"] = {"ok": r["ok"], "seconds": r["seconds"]}
        if r["ok"]:
            summary["exports"] = r["result"]["exports"]
            for k, rep in summary["exports"].items():
                comp, lane = k.split("_")
                src_tri = summary["components"][comp]["lanes"][lane]["triangles"]
                re_tri = sum(o["triangles_after_reimport"] for o in rep["objects"].values())
                bad = sum(o["non_manifold_edges"] + o["zero_area_faces"] for o in rep["objects"].values())
                over = sum(o["self_overlap_pairs"] for o in rep["objects"].values())
                summary["components"][comp]["lanes"][lane]["export"] = {"glb_bytes": rep["bytes"], "triangles_source": src_tri,
                                                                        "triangles_reimport": re_tri, "triangles_match": src_tri == re_tri,
                                                                        "non_manifold_or_zero_area": bad, "bvh_self_overlap_pairs": over}
            if renders:
                summary["montages"] = make_montages(out / "renders", out / "comparisons", spec)
            # keep GLBs next to the renders' report; move them to exports/
            (out / "exports").mkdir(exist_ok=True)
            for g in (out / "renders").glob("*.glb"):
                g.replace(out / "exports" / g.name)
    summary["total_s"] = round(time.perf_counter() - t_all, 1)
    (out / "component_benchmark.json").write_text(json.dumps(summary, indent=1, default=_js) + "\n", encoding="utf-8")
    return summary


ARMOR_RECIPE = ROOT / "references/phase2b22/armor_panel_recipe.json"
ARMOR_VARIANT = {"length": 0.36, "r_front": 0.058, "r_rear": 0.072, "flare": 0.009, "spine_height": 0.006, "thickness": 0.004}


def generalization(out: Path, blender: str | None = None, renders: bool = True) -> dict:
    """Non-automotive hard-surface object built only from a JSON recipe of the same ops (no
    object-specific engine code): default dimensions and a variant, validated, assembled under an
    interface contract, rendered and exported."""
    from . import ops  # noqa: F401  (registers ops)
    from .blender_adapter import Bundle, find_blender, run as run_blender
    from .recipe import run as run_recipe
    out = Path(out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    rec = json.loads(ARMOR_RECIPE.read_text(encoding="utf-8"))
    rep = {"recipe": _rel(ARMOR_RECIPE), "ops_used": sorted(set(st["op"] for st in rec["steps"])), "steps": len(rec["steps"]),
           "engine_changes_for_this_object": "none (recipe data only); generic fixes found while building it are listed in the report", "builds": {}}
    bundle = Bundle()
    for label, over in (("default", None), ("variant", ARMOR_VARIANT)):
        t = time.perf_counter()
        r = run_recipe(rec, over)
        dt = time.perf_counter() - t
        if not r["ok"]:
            rep["builds"][label] = {"ok": False, "failed_step": r["failed_step"], "error": r["error"]}
            continue
        o = r["outputs"]
        A = o["assembly"]
        rep["builds"][label] = {"ok": True, "params": r["params"], "build_s": round(dt, 2),
                                "guard": {k: o["check_guard"][k] for k in ("topology", "quality", "self_intersections", "passed")},
                                "bracket": {k: o["check_bracket"][k] for k in ("topology", "quality", "self_intersections", "passed")},
                                "cage": {"vertices": len(o["cage"].verts), "faces": len(o["cage"].faces),
                                         "creased_edges": sum(1 for v in o["cage"].creases.values() if v > 0)},
                                "interfaces": A.report, "manifest": A.manifest()}
        keys = []
        for k, m in A.world().items():
            key = f"armor_{label}_{k}"
            bundle.add_mesh(key, m, creases=False)
            keys.append({"key": key})
        bundle.add_mesh(f"armor_{label}_cage", o["cage"], creases=False)
        L = r["params"]["length"]
        cams = [[[L * 0.5 + 0.38, 0.42, 0.36], [L * 0.5, 0.0, 0.05], 50], [[L * 0.5 - 0.30, -0.40, 0.30], [L * 0.5, 0.0, 0.05], 50]]
        if renders:
            bundle.tasks.append({"type": "render", "name": f"armor_{label}", "items": keys, "cages": [{"key": f"armor_{label}_cage"}], "camera": cams,
                                 "kinds": ["clay", "zebra", "wire", "cage"], "res": [1200, 900], "cage_wire": 0.0012, "wire": 0.0004})
        bundle.tasks.append({"type": "export", "name": f"armor_{label}", "items": keys})
    bl = blender or find_blender()
    if bl:
        r = run_blender(bundle, out, bl)
        rep["blender"] = {"ok": r["ok"], "seconds": r["seconds"]}
        if r["ok"]:
            rep["exports"] = r["result"]["exports"]
    (out / "generalization.json").write_text(json.dumps(rep, indent=1, default=_js) + "\n", encoding="utf-8")
    return rep


def make_montages(rdir: Path, cdir: Path, spec: dict) -> dict:
    from PIL import Image, ImageDraw, ImageFont
    cdir.mkdir(parents=True, exist_ok=True)
    try:
        font = ImageFont.truetype("arial.ttf", 26)
        small = ImageFont.truetype("arial.ttf", 20)
    except OSError:
        font = small = ImageFont.load_default()
    out = {}
    names = {"A": "A  current procedural (layout + displacement)", "B": "B  feature-driven subdivision (cage + creases)",
             "C": "C  hybrid precision surfaces (B-spline patches + trims)"}
    for comp in spec["components"]:
        for view in (0, 1):
            cols = ["clay", "zebra", "wire", "cage"]
            tw, th = 600, 450
            M = Image.new("RGB", (tw * 4 + 40, (th + 40) * 3 + 60), (245, 245, 243))
            dr = ImageDraw.Draw(M)
            dr.text((20, 14), f"{comp}: {spec['components'][comp]['summary']}  (view {view}; matched camera, neutral studio)", fill=(20, 20, 20), font=font)
            for r_, lane in enumerate("ABC"):
                y = 60 + r_ * (th + 40)
                dr.text((20, y), names[lane], fill=(20, 20, 20), font=small)
                for k, kind in enumerate(cols):
                    p = rdir / f"{comp}_{lane}_{kind}_v{view}.png"
                    x = 20 + k * tw
                    if p.exists():
                        M.paste(Image.open(p).convert("RGB").resize((tw - 10, th - 10)), (x, y + 30))
                    else:
                        dr.rectangle([x, y + 30, x + tw - 10, y + th + 20], outline=(180, 180, 180))
                        dr.text((x + 20, y + th / 2), "no control cage:\nlayout nodes + sculpt displacement", fill=(90, 90, 90), font=small)
            p = cdir / f"{comp}_v{view}.png"
            M.save(p, optimize=True)
            out[f"{comp}_v{view}"] = p.name
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Phase 2B.2.2 component benchmark")
    ap.add_argument("--out", default=str(OUT))
    ap.add_argument("--no-renders", action="store_true")
    ap.add_argument("--only", choices=["benchmark", "generalization", "all"], default="all")
    a = ap.parse_args(argv)
    if a.only in ("generalization", "all"):
        g = generalization(Path(a.out) / "generalization", renders=not a.no_renders)
        print(json.dumps({k: {"ok": v.get("ok"), "guard_passed": v.get("guard", {}).get("passed"),
                              "interfaces": v.get("interfaces", {}).get("violations")} for k, v in g["builds"].items()}, indent=1))
        if a.only == "generalization":
            return 0
    s = run(Path(a.out), renders=not a.no_renders)
    print(json.dumps({"total_s": s["total_s"], "blender": s.get("blender")}, indent=1))
    return 0
