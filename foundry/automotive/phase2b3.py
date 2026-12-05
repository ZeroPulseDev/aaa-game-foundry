"""Phase 2B.3: Kestrel GT V3 exterior - build, measured validation against the prospective spec
contracts (V3_C1..C9 and the spec's interface contracts), Blender evidence (clay / neutral paint /
wire / zebra renders, close-ups, GLB + FBX export and re-import validation), design drawings,
control-net drawings and matched V1 / V2 / V3 comparisons.

Every number written here is measured from generated or re-imported geometry, or is a design input
labelled as such. No realism score is computed: visual acceptance belongs to the owner.

    python -m foundry.automotive.phase2b3 [--no-blender] [--skip-v12] [--wait 900]
"""

from __future__ import annotations

import argparse
import json
import math
import shutil
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from ..modeling import interface as SM
from ..modeling import validate as VV
from ..modeling.mesh import PolyMesh
from . import drawings as D
from . import interfaces as IF
from . import kestrel_v3 as K
from . import stance
from . import validate as V
from .assemble import save_bundle
from .intersect import find_intersections
from .phase2b import DEFAULT_BLENDER, ROOT, _rel, run_blender, side_by_side

OUT = ROOT / "benchmarks/v2/phase2b3"
WORK = ROOT / "workspace/phase2b3"
V12 = ROOT / "workspace/phase2b21"
MAIN_VIEWS = ["persp_front", "persp_rear", "side", "front", "rear", "top"]
CLOSE_VIEWS = ["close_front", "close_rear", "close_door", "close_fender_door", "close_roof", "close_wheel_front"]

# shut lines: (panel a, panel b, kind). "panel" seams carry the full V3_C1 criteria; the belt seam is
# the greenhouse base, a designed crease, so its normal angle is reported for owner review and not
# scored as tangent (it is not exempted from the gap / flush criteria).
SHUT_PAIRS = [(a, b, "panel") for a, b in (("fascia_front", "fender_L"), ("fender_L", "door_L"), ("door_L", "quarter_L"),
                                           ("quarter_L", "fascia_rear"), ("hood", "fender_L"), ("hood", "fascia_front"),
                                           ("decklid", "quarter_L"), ("decklid", "fascia_rear"))]
SHUT_PAIRS += [(a, b, "belt") for a, b in (("greenhouse", "hood"), ("greenhouse", "decklid"), ("greenhouse", "fender_L"),
                                           ("greenhouse", "door_L"), ("greenhouse", "quarter_L"))]


def _mirror_name(n):
    return n[:-2] + "_R" if n.endswith("_L") else n


def _js(o):
    if isinstance(o, (np.floating,)):
        return float(o)
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, np.ndarray):
        return o.tolist()
    if isinstance(o, set):
        return sorted(o)
    return str(o)


def _pm(c) -> PolyMesh:
    return PolyMesh(np.asarray(c.verts, float), [tuple(f) for f in c.faces])


def _tri(c) -> PolyMesh:
    from ..modeling.phase2b23 import _tri_mesh
    return _tri_mesh(_pm(c))


def _surface_normals(c) -> np.ndarray:
    """Vertex normals from the panel's own surface faces (the faces made before the edge roll and
    flange vertices were appended), so boundary normals are not tilted by the roll."""
    ns = int(c.meta.get("surface_vertices", len(c.verts)))
    F = [f for f in c.faces if max(f) < ns]
    return PolyMesh(np.asarray(c.verts, float), F).vertex_normals()


def shut_lines(comps, spec) -> list:
    by = {c.name: c for c in comps}
    radius = spec["panel_edges"]["edge_radius_m"]
    want = spec["panel_edges"]["gap_m"] / 2 + radius
    cache = {}

    def edge(n):
        if n not in cache:
            c = by[n]
            lp = np.asarray(c.meta["edge_loop"], int)
            cache[n] = (np.asarray(c.verts, float)[lp], _surface_normals(c)[lp])
        return cache[n]
    out = []
    pairs = SHUT_PAIRS + [(_mirror_name(a), _mirror_name(b), k) for a, b, k in SHUT_PAIRS if (_mirror_name(a), _mirror_name(b)) != (a, b)]
    for a, b, kind in pairs:
        if a not in by or b not in by:
            continue
        EA, NA = edge(a)
        EB, NB = edge(b)
        r = SM.seam_metrics(EA, NA, EB, NB, radius, want, closed_a=True)
        shared = r["distance"] < 2 * want + 0.005  # the two panel edges along their common shut line
        if shared.sum() < 4:
            out.append({"a": a, "b": b, "kind": kind, "shared_points": int(shared.sum()), "note": "no common shut line found"})
            continue
        ds, vis, ang = r["distance"][shared], r["visible_gap"][shared], r["normal_angle_deg"][shared]
        fn, fs = r["flush_normal"][shared], r["flush_section"][shared]
        seg = np.linalg.norm(np.diff(EA[shared], axis=0), axis=1)
        out.append({"a": a, "b": b, "kind": kind, "shared_points": int(shared.sum()),
                    "length_m": round(float(seg[seg < 0.05].sum()), 3),
                    "edge_distance_m": {"min": float(ds.min()), "median": float(np.median(ds)), "max": float(ds.max())},
                    "visible_gap_m": {"p5": float(np.percentile(vis, 5)), "median": float(np.median(vis)), "p95": float(np.percentile(vis, 95)),
                                      "min": float(vis.min()), "max": float(vis.max())},
                    # flush_m: section flush (interface.seam_metrics; valid on tangent and crease seams). flush_normal_m: the
                    # original first-evaluation measurement (step along A's normal), kept for comparison.
                    "flush_m": {"median": float(np.median(fs)), "p95": float(np.percentile(fs, 95)), "max": float(fs.max())},
                    "flush_normal_m": {"median": float(np.median(fn)), "p95": float(np.percentile(fn, 95)), "max": float(fn.max())},
                    "normal_angle_deg": {"median": float(np.median(ang)), "p95": float(np.percentile(ang, 95)), "max": float(ang.max())}})
    return out


def wheel_coverage(comps, spec, shim) -> list:
    body = [c for c in comps if c.category == "body_panel" and c.name.split("_")[0] in ("fender", "quarter")]
    res = []
    for name, c in shim.wheel_centres().items():
        if name[1] != "L":
            continue
        front = name[0] == "F"
        a = spec["wheel_arches"]["front" if front else "rear"]
        tire = shim.tire_f if front else shim.tire_r
        outer = abs(c[1]) + tire.width / 2
        panel = next(b for b in body if b.name == ("fender_L" if front else "quarter_L"))
        Vb = np.asarray(panel.verts, float)
        rho = np.hypot(Vb[:, 0] - a["cx"], Vb[:, 2] - a["cz"])
        ang = np.degrees(np.arctan2(Vb[:, 2] - a["cz"], Vb[:, 0] - a["cx"]))
        rows = []
        for t in (70, 90, 110):
            sel = (np.abs(ang - t) < 3) & (rho < a["r"] + 0.03)
            lip = float(Vb[sel, 1].max()) if sel.any() else None
            rows.append({"angle_deg": t, "lip_y_m": lip, "tyre_outer_y_m": round(outer, 4), "coverage_m": None if lip is None else round(lip - outer, 4)})
        res.append({"wheel": name, "rows": rows})
    return res


def lens_flush(comps) -> dict:
    from types import SimpleNamespace as NS
    by = {c.name: c for c in comps}
    out = {}
    for c in comps:
        if not c.name.endswith("_lens"):
            continue
        host = by["fascia_front" if c.name.startswith("headlamp") else "fascia_rear"]
        pm = _pm(c)
        rim = np.asarray(pm.verts, float)[sorted({i for lp in pm.boundary_loops() for i in lp})]
        idx = stance.TriIndex([NS(name=host.name, verts=np.asarray(host.verts, float), faces=host.faces)], cell=0.05)
        d, _ = idx.nearest(rim, radius=0.05)
        out[c.name] = {"rim_vertices": int(len(rim)), "max_m": float(np.nanmax(d)), "median_m": float(np.nanmedian(d))}
    return out


def steer_bump_envelope(comps, spec, shim) -> dict:
    """V3_C4 on the swept wheel envelope (package.envelope_states): every corner through the full steering range
    about the spec kingpin axis (front) and rebound..bump, against body panels, liners, trim, aero and underbody
    parts within 0.7 m of the wheel. Both sides are measured (the build is not assumed symmetric)."""
    from ..modeling import package as PKG
    sus = spec["suspension"]
    obstacle_cats = {"body_panel", "liner", "trim", "aero", "underbody"}
    out = {"model": {"steer_axis": "kingpin (inclination %.1f deg, caster %.1f deg, scrub %.0f mm)" % (sus["kingpin"]["inclination_deg"], sus["kingpin"]["caster_deg"], sus["kingpin"]["scrub_radius_m"] * 1000),
                     "steer_lock_deg": sus["steer_lock_deg"], "bump_m": {"front": sus["front_bump"], "rear": sus["rear_bump"]},
                     "rebound_m": {"front": sus.get("front_rebound"), "rear": sus.get("rear_rebound")}, "obstacles": sorted(obstacle_cats),
                     "limits": PKG.LIMITS}, "wheels": {}}
    worst = None
    for name, c in shim.wheel_centres().items():
        front = name[0] == "F"
        side = 1 if name[1] == "L" else -1
        t = shim.tire_f if front else shim.tire_r
        obs = []
        for comp_ in comps:
            if comp_.category not in obstacle_cats:
                continue
            V = np.asarray(comp_.verts, float)
            if np.min(np.linalg.norm(V - c, axis=1)) > 0.7:
                continue
            pm = _pm(comp_)
            keep = [f for f in pm.faces if np.min(np.linalg.norm(V[list(f)] - c, axis=1)) < 0.7]
            obs.append((comp_.name, PolyMesh(V, keep)))
        st = PKG.envelope_states(c, t.radius, t.width, t.rim_radius, side, sus["steer_lock_deg"] if front else 0.0,
                                 sus["front_bump" if front else "rear_bump"], sus.get("front_rebound" if front else "rear_rebound", 0.0),
                                 sus["kingpin"] if front else None, front, 9, 5, 96)
        rep = PKG.envelope_clearance_report(st, obs, sus["min_clearance"])
        worst_states = sorted(rep["states"], key=lambda r: r["min_clearance_m"])[:5]
        out["wheels"][name] = {"min_clearance_m": rep["min_clearance_m"], "worst": rep["worst"], "states": len(rep["states"]), "worst_states": worst_states}
        if worst is None or rep["min_clearance_m"] < worst["min_clearance_m"]:
            worst = dict(rep["worst"], wheel=name)
    out["min_clearance_m"] = worst["min_clearance_m"] if worst else None
    out["worst"] = worst
    return out


def clearances(comps, spec) -> list:
    """Prospective clearance contracts (spec "clearances"): smallest distance from every vertex of part a to
    the surface of part b, per matching pair; for contracts with max_m (lens rims) also the largest rim
    distance. Crossings between the pair are caught by the intersection scan (no contact contract covers them)."""
    import fnmatch
    from ..modeling.interface import TriGrid
    grids = {}
    by = {c.name: c for c in comps}
    out = []
    for ct in spec.get("clearances", []):
        for a in sorted(by):
            if not fnmatch.fnmatch(a, ct["a"]):
                continue
            for b in sorted(by):
                if not fnmatch.fnmatch(b, ct["b"]) or a == b:
                    continue
                if b not in grids:
                    grids[b] = TriGrid.of(_pm(by[b]), 0.02)
                ca = by[a]
                Va = np.asarray(ca.verts, float)
                lo, hi = grids[b].T.min((0, 1)) - 0.06, grids[b].T.max((0, 1)) + 0.06
                if not np.any(np.all((Va >= lo) & (Va <= hi), axis=1)):
                    continue  # pattern matched a part on the other side / end of the car
                d, _ = grids[b].nearest(Va, radius=0.06)
                rec = {"contract": ct["name"], "a": a, "b": b, "min_m": float(d.min()), "required_min_m": ct["min_m"]}
                ok = bool(d.min() >= ct["min_m"])
                if "max_m" in ct:
                    pm = _pm(ca)
                    rim = sorted({i for lp in pm.boundary_loops() for i in lp})
                    rec["rim_max_m"] = float(np.max(d[rim]))
                    rec["required_max_m"] = ct["max_m"]
                    ok = ok and rec["rim_max_m"] <= ct["max_m"]
                rec["pass"] = ok
                out.append(rec)
    return out


def evaluate(spec, comps, info) -> dict:
    t0 = time.perf_counter()
    shim = K.SpecShim(spec)
    T = {}
    t = time.perf_counter()
    quality, selfx = {}, {}
    for c in comps:
        tm = _tri(c)
        q = VV.quality(tm)
        quality[c.name] = q
        if c.category in ("body_panel", "glass", "lamp", "trim", "liner", "aero"):
            selfx[c.name] = VV.self_intersections(tm)["hits"]
    T["quality_s"] = round(time.perf_counter() - t, 1)
    t = time.perf_counter()
    contracts = IF.load_contracts(shim)
    isect = find_intersections(comps, contracts=contracts)
    T["intersections_s"] = round(time.perf_counter() - t, 1)
    t = time.perf_counter()
    st = steer_bump_envelope(comps, spec, shim)
    T["stance_s"] = round(time.perf_counter() - t, 1)
    t = time.perf_counter()
    sl = shut_lines(comps, spec)
    T["shut_lines_s"] = round(time.perf_counter() - t, 1)
    cov = wheel_coverage(comps, spec, shim)
    lf = lens_flush(comps)
    t = time.perf_counter()
    clr = clearances(comps, spec)
    T["clearances_s"] = round(time.perf_counter() - t, 1)
    body_like = [c for c in comps if c.category not in ("wheel", "brake")]
    ground = float(min(np.asarray(c.verts)[:, 2].min() for c in body_like))
    C = {c["id"]: c for c in spec["contracts"]}
    checks = []

    def add(cid, measured, ok, note=""):
        checks.append({"contract": cid, "measured": measured, "pass": bool(ok), "note": note})
    c1 = C["V3_C1_shut_lines"]
    pan = [s for s in sl if s.get("kind") == "panel" and "visible_gap_m" in s]
    belt = [s for s in sl if s.get("kind") == "belt" and "visible_gap_m" in s]
    gmin = min(s["visible_gap_m"]["p5"] for s in pan + belt)
    gmax = max(s["visible_gap_m"]["p95"] for s in pan + belt)
    fl = max(s["flush_m"]["p95"] for s in pan + belt)
    fl_normal = max(s["flush_normal_m"]["p95"] for s in pan + belt)
    nmax = max(s["normal_angle_deg"]["p95"] for s in pan)
    add("V3_C1_shut_lines", {"visible_gap_p5_min_m": gmin, "visible_gap_p95_max_m": gmax, "flush_p95_max_m": fl, "flush_normal_p95_max_m (original measurement)": fl_normal,
                             "panel_seam_normal_p95_max_deg": nmax,
                             "belt_seam_normal_p95_deg": {f"{s['a']}~{s['b']}": round(s["normal_angle_deg"]["p95"], 2) for s in belt},
                             "missing_pairs": [f"{s['a']}~{s['b']}" for s in sl if "visible_gap_m" not in s]},
        c1["gap_m"][0] <= gmin and gmax <= c1["gap_m"][1] and fl <= c1["flush_max_m"] and nmax <= c1["normal_max_deg"]
        and all("visible_gap_m" in s for s in sl),
        "p5 / p95 over every shared shut-line point; belt seams (greenhouse base, a designed crease) are held to the gap and flush "
        "criteria; their normal angle is reported for owner review, not scored. Flush is the section flush "
        "(interface.seam_metrics, validated on synthetic coplanar / crease fixtures); the original step-along-normal value, which "
        "adds inset x sin(theta) on a crease, is reported beside it")
    add("V3_C2_cabin_seat", {"belt_seat_max_m": info["greenhouse"]["belt_seat_max_m"]}, info["greenhouse"]["belt_seat_max_m"] <= C["V3_C2_cabin_seat"]["max_gap_m"])
    covs = [r["coverage_m"] for w in cov for r in w["rows"]]
    add("V3_C3_wheel_coverage", {"min_coverage_m": min(x for x in covs if x is not None) if any(x is not None for x in covs) else None, "wheels": cov},
        all(x is not None and x >= C["V3_C3_wheel_coverage"]["min_m"] for x in covs), "lip half-width minus static tyre outer face, in plan")
    add("V3_C4_steer_bump", {"min_clearance_m": st.get("min_clearance_m"), "worst": st.get("worst"),
                             "per_wheel_min_m": {k: v["min_clearance_m"] for k, v in st["wheels"].items()}, "model": st["model"]},
        st.get("min_clearance_m") is not None and st["min_clearance_m"] >= C["V3_C4_steer_bump"]["min_clearance_m"],
        "swept envelope: kingpin steering over the full lock range combined with rebound..bump, all four corners; "
        "vertical travel is a straight translation (no linkage camber gain), tyre rigid")
    add("V3_C5_ground", {"lowest_body_z_m": ground}, ground >= C["V3_C5_ground"]["min_m"])
    gop = info["greenhouse"]["openings"]
    add("V3_C6_glazing", {"openings": gop}, all(o["depth_m"] >= C["V3_C6_glazing"]["min_flange_depth_m"] and o["trim_max_error_m"] <= C["V3_C6_glazing"]["outline_max_m"] for o in gop))
    hd = {k: v["handle"] for k, v in info["panels"].items() if "handle" in v}
    c7 = C["V3_C7_handle"]
    add("V3_C7_handle", hd, bool(hd) and all(h["flat_floor_width_m"] is not None and h["flat_floor_width_m"] >= c7["min_floor_width_m"]
                                            and h["depth_m"] >= c7["min_depth_m"] for h in hd.values()))
    lamp_clr = [c for c in clr if "lamp" in c["a"]]
    add("V3_C8_lamps", {"lens_rim_to_surface": lf, "lamp_assembly_clearances": lamp_clr},
        bool(lf) and all(v["max_m"] <= C["V3_C8_lamps"]["max_m"] for v in lf.values()) and bool(lamp_clr) and all(c["pass"] for c in lamp_clr),
        "lens rim distance to the host fascia (contract limit) and the prospective lamp-assembly clearance contracts (spec 'clearances')")
    needles = sum(q["needles"] for q in quality.values())
    degen = sum(q["degenerate"] for q in quality.values())
    sx = sum(selfx.values())
    unint = isect["unintended_pairs"]
    other_clr = [c for c in clr if "lamp" not in c["a"]]
    add("V3_C9_quality", {"needles": needles, "degenerate": degen, "self_intersections": sx, "unintended_intersection_pairs": unint,
                          "clearance_contracts": other_clr,
                          "components_with_needles": sorted(k for k, q in quality.items() if q["needles"]),
                          "components_with_self_intersections": sorted(k for k, v in selfx.items() if v)},
        needles == 0 and degen == 0 and sx == 0 and unint == 0 and all(c["pass"] for c in other_clr))
    T["total_s"] = round(time.perf_counter() - t0, 1)
    return {"design_id": spec["design_id"], "components": len(comps), "faces": int(sum(len(c.faces) for c in comps)),
            "vertices": int(sum(len(c.verts) for c in comps)), "checks": checks, "failed": [c["contract"] for c in checks if not c["pass"]],
            "quality": quality, "self_intersections": selfx, "intersections": isect, "stance": st, "shut_lines": sl, "clearances": clr,
            "mirror_symmetry": V.mirror_symmetry(comps), "package": V.measure_package(comps, shim), "timings_s": T}


# ------------------------------------------------------------------------------- drawings
def _segs(P, closed=True):
    P = np.asarray(P, float)
    Q = np.vstack([P, P[:1]]) if closed else P
    return np.stack([Q[:-1], Q[1:]], 1)


def _mirror_segs(S):
    return S * np.array([1, -1, 1])


def make_drawings(spec, comps, out: Path) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    shut = np.vstack([_segs(np.asarray(c.verts)[np.asarray(c.meta["edge_loop"])]) for c in comps if "edge_loop" in c.meta])
    glz = [_segs(g["outline_3d"]) for g in spec["cabin"]["glazing"]]
    feats = []
    for n, f in spec["features"].items():
        if "outline_3d" in f:
            s = _segs(f["outline_3d"])
            feats += [s, _mirror_segs(s)] if n.endswith("_L") else [s]
    design = [_segs(spec["cabin"]["belt_loop"]), _segs(spec["cabin"]["roof_loop"])] if "roof_loop" in spec["cabin"] else [_segs(spec["cabin"]["belt_loop"])]
    sections = [_segs(v, closed=False) for v in spec.get("validation", {}).values() if isinstance(v, list) and len(v) > 2 and len(np.shape(v)) == 2]
    lines = [(shut, (0, 0, 0), 1.6), (np.vstack(glz), (40, 90, 200), 1.3), (np.vstack(feats), (200, 40, 40), 1.3),
             (np.vstack(design), (120, 120, 125), 1.0)]
    if sections:
        lines.append((np.vstack(sections), (30, 150, 60), 1.0))
    body = [c for c in comps if c.category in ("body_panel", "trim", "glass")]
    allv = np.vstack([c.verts for c in body])
    tyres = {c.name: np.asarray(c.verts) for c in comps if c.name.startswith("tyre_")}
    xmn, xmx, ymx, zmx = allv[:, 0].min(), allv[:, 0].max(), allv[:, 1].max(), allv[:, 2].max()
    fa, ra = tyres["tyre_FL"][:, 0].mean(), tyres["tyre_RL"][:, 0].mean()
    tf = tyres["tyre_FL"][:, 1].mean() - tyres["tyre_FR"][:, 1].mean()
    mm = lambda v: f"{v * 1000:.0f} mm"  # noqa: E731
    dims = {"side": [(f"length {mm(xmx - xmn)}", np.array([xmn, 0, -0.05]), np.array([xmx, 0, -0.05]), 0.12),
                     (f"wheelbase {mm(fa - ra)}", np.array([ra, 0, 0.0]), np.array([fa, 0, 0.0]), 0.06),
                     (f"height {mm(zmx)}", np.array([xmn - 0.25, 0, 0]), np.array([xmn - 0.25, 0, zmx]), 0.0)],
            "front": [(f"body width {mm(2 * ymx)}", np.array([0, -ymx, -0.16]), np.array([0, ymx, -0.16]), 0.0),
                      (f"track {mm(tf)}", np.array([0, -tf / 2, -0.06]), np.array([0, tf / 2, -0.06]), 0.0)],
            "rear": [(f"body width {mm(2 * ymx)}", np.array([0, ymx, -0.16]), np.array([0, -ymx, -0.16]), 0.0)],
            "top": [(f"length {mm(xmx - xmn)}", np.array([xmn, ymx + 0.08, 0]), np.array([xmx, ymx + 0.08, 0]), 0.0)]}
    rep = {}
    for v in ("side", "front", "rear", "top"):
        rep[v] = D.render_view(comps, v, out / f"v3_drawing_{v}.png", line_sets=lines, dims=dims[v],
                               title=f"{spec['design_id']} - {v} orthographic. Black: panel shut lines (built edges); blue: glazing outlines; "
                                     "red: feature outlines (spec); grey: belt / roof loops (spec); green: held-out validation sections (spec). "
                                     "Dimensions measured from the generated mesh.")
    # control representation: control polygons of the fitted Lane C patches (both sides) over the shaded body
    pats, _ = K.body_patches(spec)
    cs = []
    for p in pats.values():
        Pc = np.asarray(p.P, float)[..., :3]
        for i in range(Pc.shape[0]):
            cs.append(_segs(Pc[i], closed=False))
        for j in range(Pc.shape[1]):
            cs.append(_segs(Pc[:, j], closed=False))
    cage = [(np.vstack(cs), (225, 110, 20), 0.8)]
    for v in ("persp_front", "side", "top"):
        dv = {"persp_front": "three_quarter_front"}.get(v, v)
        rep[f"control_{v}"] = D.render_view([c for c in comps if c.category in ("body_panel", "glass", "wheel")], dv, out / f"v3_control_net_{v}.png",
                                            line_sets=cage, title=f"{spec['design_id']} - control polygons of the {len(pats)} fitted Lane C body patches "
                                                                  "(orange) over the shaded body; greenhouse network controls not drawn")
    for r in rep.values():
        r["path"] = _rel(Path(r["path"]))
    return rep


# ------------------------------------------------------------------------------- comparisons
def triptych(paths, labels, out: Path, height=420) -> Path:
    ims = [Image.open(p).convert("RGB") for p in paths]
    ims = [im.resize((int(im.size[0] * height / im.size[1]), height)) for im in ims]
    W = sum(im.size[0] for im in ims) + 12 * (len(ims) - 1)
    o = Image.new("RGB", (W, height + 30), (255, 255, 255))
    x = 0
    d = ImageDraw.Draw(o)
    for im, lab in zip(ims, labels):
        o.paste(im, (x, 30))
        d.text((x + 6, 9), lab, fill=(0, 0, 0))
        x += im.size[0] + 12
    out.parent.mkdir(parents=True, exist_ok=True)
    o.save(out, optimize=True)
    return out


def blender_jobs(blender, bundles: dict, build: Path) -> dict:
    bt = {}
    for tag, bpath in bundles.items():
        jobs = [(f"{tag}_main", ["--renders", "clay,zebra" + (",paint,wire" if tag == "v3" else ""), "--views", ",".join(MAIN_VIEWS)] + (["--export"] if tag == "v3" else [])),
                (f"{tag}_close", ["--renders", "clay,zebra" + (",paint" if tag == "v3" else ""), "--views", ",".join(CLOSE_VIEWS)])]
        for name, extra in jobs:
            t = time.perf_counter()
            rc = run_blender(blender, ["foundry/automotive/blender_build.py", "--", "--bundle", str(bpath), "--out", str(build / tag), "--res", "1600x900",
                                       "--prefix", f"{tag}_", *extra], build / f"blender_{name}.log")
            if rc != 0:
                raise RuntimeError(f"Blender job {name} failed (see {build / f'blender_{name}.log'})")
            bt[name] = round(time.perf_counter() - t, 1)
    return bt


def run(out=OUT, blender=DEFAULT_BLENDER, skip_v12=False) -> dict:
    t0 = time.perf_counter()
    out.mkdir(parents=True, exist_ok=True)
    WORK.mkdir(parents=True, exist_ok=True)
    spec = K.load_spec()
    import hashlib
    summary = {"schema": "aaa-foundry/phase2b3-summary/1", "spec": _rel(K.SPEC), "spec_sha256": hashlib.sha256(K.SPEC.read_bytes()).hexdigest(),
               "labels": {"measured": "computed by this run from generated geometry or re-imported exports",
                          "design_input": "a value chosen in the design spec", "manually_reviewed": "a judgement recorded with its basis"}}
    t = time.perf_counter()
    comps, info = K.build(spec)
    summary["build_s"] = round(time.perf_counter() - t, 1)
    save_bundle(comps, WORK / "v3.npz", {"design_id": spec["design_id"]})
    (out / "v3_build_info.json").write_text(json.dumps(info, indent=1, default=_js) + "\n", encoding="utf-8")
    print("[phase2b3] built", len(comps), "components in", summary["build_s"], "s", flush=True)
    ev = evaluate(spec, comps, info)
    (out / "vehicle_validation_v3.json").write_text(json.dumps(ev, indent=1, default=_js) + "\n", encoding="utf-8")
    print("[phase2b3] checks", json.dumps([[c["contract"], c["pass"]] for c in ev["checks"]]), flush=True)
    summary["validation"] = {"checks": [{k: c[k] for k in ("contract", "pass", "note")} for c in ev["checks"]], "failed": ev["failed"],
                             "file": "vehicle_validation_v3.json", "intersections": {k: ev["intersections"][k] for k in ev["intersections"] if k != "pairs"},
                             "components": ev["components"], "faces": ev["faces"], "vertices": ev["vertices"]}
    summary["drawings"] = make_drawings(spec, comps, out / "drawings")
    if blender:
        from ..resources import KNOWN_PEAKS_GB, guard
        g = guard("phase2b3 blender renders", KNOWN_PEAKS_GB["blender_render_batch"], wait_s=900)
        if not g["ok"]:
            summary["renders"] = {"status": "deferred by the resource guard", "guard": g}
        else:
            build = WORK / "blender"
            build.mkdir(parents=True, exist_ok=True)
            bundles = {"v3": WORK / "v3.npz"}
            if not skip_v12:
                bundles.update({"v1": V12 / "v1.npz", "v2": V12 / "v2.npz"})
            bt = blender_jobs(blender, bundles, build)
            rd = out / "renders"
            rd.mkdir(parents=True, exist_ok=True)
            for tag in bundles:
                for p in sorted((build / tag).glob("*.png")):
                    shutil.copy2(p, rd / p.name)
            assets = out / "assets"
            assets.mkdir(parents=True, exist_ok=True)
            for ext in ("glb", "fbx"):
                shutil.copy2(build / "v3" / f"exterior.{ext}", assets / f"zp_kestrel_gt_v3_exterior.{ext}")
            t = time.perf_counter()
            rc = run_blender(blender, ["foundry/automotive/blender_validate.py", "--", "--glb", str(build / "v3" / "exterior.glb"), "--fbx",
                                       str(build / "v3" / "exterior.fbx"), "--bundle", str(WORK / "v3.npz"), "--out", str(out / "export_validation.json")],
                             build / "blender_validate.log")
            if rc != 0:
                raise RuntimeError("export validation failed")
            bt["export_validation"] = round(time.perf_counter() - t, 1)
            exv = json.loads((out / "export_validation.json").read_text(encoding="utf-8"))
            summary["exports"] = {k: {"file": f"assets/zp_kestrel_gt_v3_exterior.{k}", "pass": exv[k]["pass"], "needle_triangles": exv[k]["needle_triangles"],
                                      "zero_area_triangles": exv[k]["zero_area_triangles"], "missing_components": len(exv[k]["missing_components"]),
                                      "mesh_objects": exv[k]["mesh_objects"], "triangles": exv[k]["triangles"], "label": "measured (re-imported)"}
                                  for k in ("glb", "fbx")}
            made = []
            if not skip_v12:
                for kind in ("clay", "zebra"):
                    for view in MAIN_VIEWS + CLOSE_VIEWS:
                        ps = [rd / f"{t_}_{kind}_{view}.png" for t_ in ("v1", "v2", "v3")]
                        if all(p.exists() for p in ps):
                            made.append(_rel(triptych(ps, [f"V1 (immutable): {kind} {view}", f"V2 (immutable): {kind} {view}", f"V3: {kind} {view}"],
                                                      out / "comparisons" / f"v1_v2_v3_{kind}_{view}.png")))
            summary["renders"] = {"dir": _rel(rd), "files": sorted(p.name for p in rd.glob("*.png")), "blender_s": bt,
                                  "lighting": "neutral studio (blender_build.py): grey gradient world, white area lights, matte ground; identical "
                                              "cameras and lights for V1, V2 and V3; no HDRI, fog, depth of field, motion blur or post-processing",
                                  "paint_pass": "preliminary neutral material render (V3 only); not final lookdev"}
            summary["comparisons"] = {"files": made, "label": "matched cameras and lighting; visual judgement belongs to the owner"}
            priv_dir = ROOT / "references/private_visual_targets"
            priv = {}
            if priv_dir.exists():
                pairing = {"ref_05.webp": "v3_paint_persp_front.png", "ref_06.webp": "v3_paint_persp_rear.png", "ref_07.png": "v3_clay_side.png",
                           "ref_01_hr.webp": "v3_clay_persp_front.png", "ref_03_hr.webp": "v3_clay_persp_rear.png"}
                for ref, ours in pairing.items():
                    rp, mine = priv_dir / ref, rd / ours
                    if rp.exists() and mine.exists():
                        try:
                            side_by_side(rp, mine, priv_dir / "comparisons" / f"{rp.stem}_vs_phase2b3.png", ("private visual target (not licence-clear)", ours))
                            priv[ref] = {"compared_with": ours, "comparison_published": False}
                        except Exception as exc:  # noqa: BLE001 - recorded, not fatal
                            priv[ref] = {"status": f"not compared: {type(exc).__name__}"}
            summary["private_visual_targets"] = {"entries": priv, "note": "comparison sheets stay in the gitignored folder"}
    else:
        summary["renders"] = {"status": "skipped (--no-blender)"}
    summary["visual_acceptance"] = {"status": "pending owner review (V3 exterior checkpoint)", "label": "manually_reviewed",
                                    "note": "no realism score is computed"}
    summary["timings_s"] = {"total": round(time.perf_counter() - t0, 1)}
    (out / "phase2b3_summary.json").write_text(json.dumps(summary, indent=1, default=_js) + "\n", encoding="utf-8")
    return summary


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Phase 2B.3 Kestrel GT V3 exterior evidence")
    ap.add_argument("--no-blender", action="store_true")
    ap.add_argument("--skip-v12", action="store_true", help="do not re-render V1 / V2 for the matched comparisons")
    ap.add_argument("--wait", type=float, default=600)
    a = ap.parse_args(argv)
    from ..resources import KNOWN_PEAKS_GB, guard
    g = guard("phase2b3 build + validation", KNOWN_PEAKS_GB["vehicle_v3_build"], wait_s=a.wait)
    if not g["ok"]:
        print(json.dumps(g))
        return 3
    s = run(blender=None if a.no_blender else DEFAULT_BLENDER, skip_v12=a.skip_v12)
    print(json.dumps({"failed": s["validation"]["failed"], "timings": s["timings_s"]}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
