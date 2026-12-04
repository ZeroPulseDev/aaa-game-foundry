"""Phase 2B.2.3 independent benchmark: four original components from an independent spec.

The spec (``references/phase2b23/independent_benchmark_spec.json``) is generated from analytic
design functions that never touch lane geometry. Builders get construction curves and features;
reference deviation is measured against HELD-OUT validation curves. Every candidate is a recipe of
generic contract ops compiled from the component spec by one lane-generic compiler per lane
(no per-asset generator): Lane C = B-spline patches from sections (+ composite across folds) +
projected 3D outlines + nurbs.trimmed_openings; Lane B = feature-aligned cage from the same
sections + creases + limit fit + projected outlines + cage.open (+ cap / solidify for solids).

Run:  python -m foundry.modeling.phase2b23 [--no-renders] [--out DIR]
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

from . import validate as VV
from .geom import TriGrid
from .mesh import PolyMesh, merge
from .recipe import run as run_recipe
from .subd import evaluate

ROOT = Path(__file__).resolve().parents[2]
SPEC_PATH = ROOT / "references/phase2b23/independent_benchmark_spec.json"
OUT = ROOT / "benchmarks/v2/phase2b23"
PART_SUFFIX = ("_roll", "_wall", "_fillet", "_floor", "_inner")
LANE_NAMES = {"B": "B  feature-driven subdivision (cage + creases + limit fit)", "C": "C  hybrid precision surfaces (B-spline patches + conforming trims)"}

# Engine changes made in Phase 2B.2.3 and the components / variants that required them (recorded
# while building; see docs/phase2b23_report.md section 6).
ENGINE_CHANGES = {
    "trim.conform (conforming trim tessellation)": "all Lane C recesses (replaces the 2B.2.2 staircase band; repairs P2B22_TRIM_BAND_ZEBRA_STEPS / FINE_DENSITY_FOLDS)",
    "nurbs.trimmed_openings (several openings, one surface)": "fascia (4 openings), fender layout variant (2 vents), fascia layout variant (split grille)",
    "trim._mitre_monotone (mitre + floor fillet rows)": "door layout variant (mitred handle with floor fillet) - found while probing; offset rows overshot the mitre point",
    "nurbs.project_uv (3D outline -> uv)": "every Lane C opening (outlines are authored in 3D by the spec)",
    "trimmed_openings depth_direction (variable depth along a 3D direction)": "fender vent (18 -> 30 mm), fascia intakes",
    "nurbs.composite + seam-conforming tessellation": "door and fascia (G0 folds between patches)",
    "nurbs.move_to_target (exact surface edit)": "Lane C edits on every component (parity with cage.move_to_target)",
    "cage.project_uv (3D outline -> cage uv)": "every Lane B opening",
    "cage.cap (quad-strip crown cap)": "helmet (closed crown from latitude rings)",
    "cage.move_to_target / cage.crease_to_angle": "Lane B edits; crease control study",
    "trim.sample_loop / band removal / rim curvature in the 3D metric": "fender vent near the arch end, where the across-section parametrisation shears (false 27 deg corner, zipper failure, rim kinks)",
    "nurbs.swap_uv + across-section patch join (align_g1 ratio = section spacing ratio)": "fender: the arch-normal section fan is split where the panel border turns a corner",
    "nurbs.align_g1 free_ends / free_span (G1 blended out toward a border corner)": "fender: full G1 at a shared section that ends on a border corner overshot the panel edge by 55-67 mm",
    "cage.corner (declared corner vertices)": "fender Lane B: the fitted cage rounded the panel-border corners and overshot by 16 mm",
    "Lane B compiler: regular feature-aligned rows/columns across each opening": "fender vent lies oblique to the radial cage flow; too few faces inside it pinched the opening",
    "nurbs composite tessellation: samples within 1/4 spacing of a seam dropped (_with_breaks)": "fender dimensional variant: a grid sample 1e-6 from a seam made 114 zero-length-edge needles",
    "cage.open wall_mode='local' (per-vertex normals; floor follows the panel)": "helmet visor wraps 104 deg round the shell: one mean normal drove the walls through the shell (visor depth 18 mm vs 8 mm)",
    "cage.open seam-aware face selection on closed-u cages (meta closed_u)": "helmet: faces across the u seam averaged to u ~ 0.48 and were cut out with the front visor",
    "reference_validation excludes samples inside openings (+12 mm)": "fascia: held-out validation curves cross the grille and intakes (holes are not deviation)",
    "measurement: C1 gap/flush compares the two edges only over their common z interval": "fender/door: interpolation clamped beyond the door edge's lowest sample and reported 1.96 mm flush error on edges each within 0.17 mm of the (exactly flush) design",
    "measurement: declared-feature proximity uses distance to the curve (densified), not to its samples": "fascia C: 40 'off-declared' sharp edges lay 0.3 mm from the fold curve but 5-9 mm from its 13-30 mm-spaced samples",
    "trim floor zipper chooses the floor margin by 3D worst-triangle ratio": "door (2B.2.2 recipe, conforming trim): floor slivers; improves the choice but does not remove the 2 needles (see backlog P2B23_DOOR_CONFORM_FLOOR_SLIVERS)",
}


def load_spec(path: Path | None = None) -> dict:
    return json.loads(Path(path or SPEC_PATH).read_text(encoding="utf-8"))


def _js(o):
    if isinstance(o, np.ndarray):
        return o.tolist()
    if isinstance(o, (np.floating, np.integer)):
        return o.item()
    if isinstance(o, np.bool_):
        return bool(o)
    if isinstance(o, Path):
        return str(o)
    return str(o)


def _rel(p: Path) -> str:
    try:
        return str(Path(p).resolve().relative_to(ROOT)).replace("\\", "/")
    except ValueError:
        return Path(p).name


def is_panel_tag(t: str) -> bool:
    return not (t.endswith(PART_SUFFIX) or t == "rim")


def subset(m: PolyMesh, pred) -> PolyMesh:
    keep = [i for i, t in enumerate(m.face_tags) if pred(t)]
    return PolyMesh(m.verts, [m.faces[i] for i in keep], {}, {}, None, [m.face_tags[i] for i in keep]).compact()


# ======================================================================================== Lane C
def dense_outline(pts, step: float = 0.001) -> list:
    """Closed 3D outline resampled at `step` (m): projected to uv it then follows the true 3D curve
    across patch seams, where uv scales change (a straight uv chord across a seam is a kinked
    3D path)."""
    P = np.asarray(pts, float)
    if np.linalg.norm(P[0] - P[-1]) < 1e-12:
        P = P[:-1]
    Q = np.vstack([P, P[:1]])
    L = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(Q, axis=0), axis=1))])
    t = np.linspace(0, L[-1], max(int(L[-1] / step), 16), endpoint=False)
    return np.round(np.stack([np.interp(t, L, Q[:, k]) for k in range(3)], 1), 7).tolist()


def _probe_on_patch(p: dict, probe, pad: float = 0.02) -> bool:
    A = np.vstack([np.asarray(s, float) for s in p["sections"]])
    return bool(np.all(np.asarray(probe) >= A.min(0) - pad) and np.all(np.asarray(probe) <= A.max(0) + pad))


def recipe_c(cs: dict, name: str, budget: dict, edit: dict | None = None) -> dict:
    pats = cs["construction"]["patches"]
    if cs["construction"].get("patch_join") == "across_sections":
        return _recipe_c_across(cs, name, budget, edit)
    steps = []
    vp = None
    if len(pats) > 1:  # shared across-section parameters so the patches meet exactly along the fold
        seam = np.asarray(pats[0]["sections"])[:, -1]
        ch = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(seam, axis=0), axis=1))])
        vp = (ch / ch[-1]).tolist()
    for p in pats:
        a = {"sections": p["sections"], "samples": 12, "degree": 3, "name": p["name"]}
        if vp:
            a["v_params"] = vp
        steps.append({"id": p["name"], "op": "nurbs.from_sections", "args": a})
        if edit and _probe_on_patch(p, edit["probe"]):
            steps.append({"id": p["name"] + "_e", "op": "nurbs.move_to_target", "args": {"surface": "$" + p["name"], "radius": edit["radius"],
                          "targets": [{"point": edit["probe"], "target": (np.add(edit["probe"], edit["delta"])).tolist()}]}})
    pid = [p["name"] + ("_e" if edit and _probe_on_patch(p, edit["probe"]) else "") for p in pats]
    surf = "$" + pid[0]
    if len(pats) > 1:
        steps.append({"id": "surface", "op": "nurbs.composite", "args": {"surfaces": ["$" + i for i in pid], "name": name}})
        surf = "$surface"
    ops = []
    for o in cs["features"]["openings"]:
        steps.append({"id": f"uv_{o['name']}", "op": "nurbs.project_uv", "args": {"surface": surf, "points": dense_outline(o["outline_3d"]), "tol": 0.01}})
        d = {k: o[k] for k in ("name", "depth", "draft_deg", "entry_radius", "corner_mode", "depth_end", "depth_direction", "floor_radius", "through") if k in o}
        d["outline_uv"] = f"$uv_{o['name']}"
        ops.append(d)
    steps.append({"id": "result", "op": "nurbs.trimmed_openings", "args": {"surface": surf, "openings": ops, "max_edge": budget["max_edge_m"],
                                                                         "trim_max_edge": budget["trim_max_edge_m"], "tag": name}})
    return {"recipe": f"{name}_laneC", "schema": "aaa-foundry/modeling-recipe/1", "units": "m", "steps": steps,
            "outputs": {"mesh": "$result", "surface": surf}, "nets": pid}


def _openings_steps(cs, surf, budget, name):
    steps, ops = [], []
    for o in cs["features"]["openings"]:
        steps.append({"id": f"uv_{o['name']}", "op": "nurbs.project_uv", "args": {"surface": surf, "points": dense_outline(o["outline_3d"]), "tol": 0.01}})
        d = {k: o[k] for k in ("name", "depth", "draft_deg", "entry_radius", "corner_mode", "depth_end", "depth_direction", "floor_radius", "through") if k in o}
        d["outline_uv"] = f"$uv_{o['name']}"
        ops.append(d)
    steps.append({"id": "result", "op": "nurbs.trimmed_openings", "args": {"surface": surf, "openings": ops, "max_edge": budget["max_edge_m"],
                                                                         "trim_max_edge": budget["trim_max_edge_m"], "tag": name}})
    return steps


def _recipe_c_across(cs: dict, name: str, budget: dict, edit: dict | None) -> dict:
    """Section stacks split at a boundary corner: loft each, G1-align the second to the first
    across the shared section, swap u/v so the join runs along u, then composite."""
    pats = cs["construction"]["patches"]
    steps = []
    samples = 12
    up = np.linspace(0, 1, samples).tolist()  # identical along-section parameters: the shared section is the same curve in both
    ids = []
    for p in pats:
        steps.append({"id": p["name"], "op": "nurbs.from_sections", "args": {"sections": p["sections"], "samples": samples, "degree": 3,
                                                                             "name": p["name"], "u_params": up}})
        cur = p["name"]
        if edit and _probe_on_patch(p, edit["probe"]):
            steps.append({"id": cur + "_e", "op": "nurbs.move_to_target", "args": {"surface": "$" + cur, "radius": edit["radius"],
                          "targets": [{"point": edit["probe"], "target": np.add(edit["probe"], edit["delta"]).tolist()}]}})
            cur += "_e"
        ids.append(cur)
    for k in range(1, len(pats)):
        a, b = np.asarray(pats[k - 1]["sections"], float), np.asarray(pats[k]["sections"], float)
        ratio = float(np.clip(np.linalg.norm(b[1].mean(0) - b[0].mean(0)) / np.linalg.norm(a[-1].mean(0) - a[-2].mean(0)), 0.1, 10))
        steps.append({"id": ids[k] + "_g1", "op": "nurbs.align_g1", "args": {"a": "$" + ids[k - 1], "b": "$" + ids[k], "a_edge": "v1", "b_edge": "v0", "ratio": ratio,
                                                                                      "free_ends": ["end"], "free_span": 6}})  # sections end on the border corner
        ids[k] += "_g1"
    for i in ids:
        steps.append({"id": i + "_t", "op": "nurbs.swap_uv", "args": {"surface": "$" + i}})
    steps.append({"id": "surface", "op": "nurbs.composite", "args": {"surfaces": ["$" + i + "_t" for i in ids], "name": name}})
    steps += _openings_steps(cs, "$surface", budget, name)
    return {"recipe": f"{name}_laneC", "schema": "aaa-foundry/modeling-recipe/1", "units": "m", "steps": steps,
            "outputs": {"mesh": "$result", "surface": "$surface"}, "nets": ids}


# ======================================================================================== Lane B
def _domain(secs: list, pts: np.ndarray):
    """Approximate design-domain coordinates (s = fractional section index, t = arc fraction) of
    points near a stack of section polylines (used only to place feature-aligned cage rows)."""
    out = []
    for p in pts:
        best = []
        for i, S in enumerate(secs):
            seg = np.diff(S, axis=0)
            L = np.linalg.norm(seg, axis=1)
            w = np.clip(((p - S[:-1]) * seg).sum(1) / np.maximum(L ** 2, 1e-30), 0, 1)
            q = S[:-1] + seg * w[:, None]
            d = np.linalg.norm(q - p, axis=1)
            k = int(np.argmin(d))
            cum = np.concatenate([[0], np.cumsum(L)])
            best.append((d[k], i, (cum[k] + w[k] * L[k]) / cum[-1]))
        best.sort()
        (d0, i0, t0), (d1, i1, t1) = best[0], best[1]
        f = d0 / max(d0 + d1, 1e-12)
        out.append((i0 + f * (i1 - i0), t0 + f * (t1 - t0)))
    return np.array(out)


def _resample(S, n):
    S = np.asarray(S, float)
    L = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(S, axis=0), axis=1))])
    t = np.linspace(0, L[-1], n)
    return np.stack([np.interp(t, L, S[:, k]) for k in range(3)], 1)


def recipe_b(cs: dict, name: str, budget: dict, edit_vertex: int | None = None, edit_target=None) -> dict:
    levels = budget["subd_levels"]
    feats = cs["features"]
    steps = []
    if "rings" in cs["construction"]:  # closed solid from latitude rings
        con = cs["construction"]
        steps.append({"id": "cage0", "op": "cage.from_rows", "args": {"rows": con["rings"], "row_names": con["ring_names"], "closed_u": True, "tag": name}})
        steps.append({"id": "cage1", "op": "cage.cap", "args": {"mesh": "$cage0", "row": con["ring_names"][-1]}})
        phis = np.asarray(con["phi_columns"])
        front = [i for i, ph in enumerate(phis) if math.cos(ph) > math.cos(math.radians(75))]
        cr = [c for c in feats["creases"] if c["name"] in con["ring_names"]]
        cur = "$cage1"
        for c in cr:
            steps.append({"id": f"crease_{c['name']}", "op": "cage.crease", "args": {"mesh": cur, "path": [f"{c['name']}@{i}" for i in front], "sharpness": 10.0}})
            cur = f"$crease_{c['name']}"
    else:
        pats = cs["construction"]["patches"]
        secs = [np.asarray(s, float) for s in pats[0]["sections"]]
        fold = None
        if cs["construction"].get("patch_join") == "across_sections":  # one stack: the shared section once
            for p in pats[1:]:
                secs += [np.asarray(s, float) for s in p["sections"][1:]]
        elif len(pats) > 1:  # merge patches section by section; the fold becomes a cage row
            up = [np.asarray(s, float) for s in pats[1]["sections"]]
            fold = []
            for i in range(len(secs)):
                a = secs[i]
                La = np.linalg.norm(np.diff(a, axis=0), axis=1).sum()
                secs[i] = np.vstack([a, up[i][1:]])
                fold.append(La / np.linalg.norm(np.diff(secs[i], axis=0), axis=1).sum())
            fold = np.array(fold)
        n0 = len(secs)
        dom = {o["name"]: _domain(secs, np.asarray(o["outline_3d"])) for o in feats["openings"]}
        # feature-aligned columns: a regular column spacing (<= a quarter of the opening's extent)
        # across every opening and a margin around it, whatever its orientation to the sections
        keep = []

        def _fill(lo, hi, g, have, out, lim):
            for x in np.arange(lo, hi + 1e-9, g):
                if lim[0] < x < lim[1] and all(abs(x - y) >= 0.6 * g for y in list(have) + out):
                    out.append(float(round(x, 4)))
        for o in feats["openings"]:
            sv = dom[o["name"]][:, 0]
            lo, hi = sv.min(), sv.max()
            w = hi - lo
            if w >= 4:  # already >= 4 construction sections across the opening
                continue
            g = min(w / 4, 0.5)
            _fill(lo - 0.35 * w, hi + 0.35 * w, g, range(n0), keep, (0.05, n0 - 1.05))
        keep.sort()
        R = 61
        rs = [_resample(S, R) for S in secs]
        allpos = sorted([(float(k), rs[k]) for k in range(n0)] + [(x, (1 - (x - math.floor(x))) * rs[int(math.floor(x))] + (x - math.floor(x)) * rs[int(math.floor(x)) + 1]) for x in keep],
                        key=lambda a: a[0])
        pos = np.array([a[0] for a in allpos])
        sections = [a[1] for a in allpos]
        fold_at = None if fold is None else np.interp(pos, np.arange(n0), fold)
        # feature-aligned rows: base stations + rows inside / around every opening
        base = [0.0, 0.2, 0.4, 0.6, 0.8, 1.0] if fold is None else None
        rows_t = []
        for o in feats["openings"]:
            t = dom[o["name"]][:, 1]
            lo, hi = t.min(), t.max()
            sl, sh = dom[o["name"]][:, 0].min(), dom[o["name"]][:, 0].max()
            L_med = float(np.median([np.linalg.norm(np.diff(S, axis=0), axis=1).sum() for S in secs]))
            g = min(max((hi - lo) / 4, 0.8 * budget["max_edge_m"] / L_med), 0.1)  # never closer than ~the edge budget
            rows_t += [(float(x), sl, sh, g) for x in np.arange(lo - 0.35 * (hi - lo), hi + 0.35 * (hi - lo) + 1e-9, g)]
        stations = {}
        if fold is None:
            for k, t in enumerate(base):
                stations[f"r{k}"] = t
        else:
            for k, fr in enumerate((0.0, 0.35, 0.7)):
                stations[f"r{k}"] = (fr * fold_at).tolist()
            stations["fold"] = fold_at.tolist()
            stations["up1"] = (fold_at + 0.5 * (1 - fold_at)).tolist()
            stations["top"] = 1.0
        used = [np.atleast_1d(v) for v in stations.values()]
        sec_len = np.array([np.linalg.norm(np.diff(S, axis=0), axis=1).sum() for S in sections])
        min_gap = 0.8 * budget["max_edge_m"]  # rows closer than this across the opening would fold the fitted cage
        for k, (t, sl, sh, g) in enumerate(sorted(rows_t)):
            if not 0.02 < t < 0.98:
                continue
            near = (pos >= sl - 1.5) & (pos <= sh + 1.5)
            gaps = [np.broadcast_to(np.abs(np.asarray(u, float) - t), pos.shape) for u in used]  # per column
            if all(d.min() >= 0.6 * g and (d * sec_len)[near].min() > 0.6 * min_gap and (d * sec_len).min() > 0.25 * min_gap for d in gaps):
                stations[f"f{k}"] = float(t)
                used.append(np.atleast_1d(t))
        steps.append({"id": "cage0", "op": "cage.from_sections", "args": {"sections": [s.tolist() for s in sections], "stations": stations, "tag": name}})
        cur = "$cage0"
        if cs["construction"].get("patch_join") == "across_sections" and len(pats) > 1:
            # the shared sections end where the panel border turns a corner: keep that corner
            ends = np.cumsum([len(p["sections"]) - 1 for p in pats[:-1]])
            top = max(stations, key=lambda k: np.mean(stations[k]))
            cols = [int(np.argmin(np.abs(pos - e))) for e in ends]
            steps.append({"id": "border_corners", "op": "cage.corner", "args": {"mesh": cur, "vertices": [f"{top}@{c}" for c in cols]}})
            cur = "$border_corners"
        if fold is not None:
            steps.append({"id": "fold_path", "op": "cage.row_path", "args": {"mesh": cur, "row": "fold"}})
            steps.append({"id": "crease_fold", "op": "cage.crease", "args": {"mesh": cur, "path": "$fold_path", "sharpness": 10.0}})
            cur = "$crease_fold"
    steps.append({"id": "fit", "op": "cage.fit_limit", "args": {"mesh": cur, "levels": levels, "iterations": 40}})
    cur = "$fit"
    if edit_vertex is not None:
        steps.append({"id": "edit", "op": "cage.move_to_target", "args": {"mesh": cur, "targets": {str(edit_vertex): list(map(float, edit_target))},
                                                                        "radius": 0.25 if "rings" not in cs["construction"] else 0.06, "levels": levels}})
        cur = "$edit"
    for o in feats["openings"]:
        steps.append({"id": f"uv_{o['name']}", "op": "cage.project_uv", "args": {"mesh": cur, "points": dense_outline(o["outline_3d"], 0.002), "levels": 2, "tol": 0.012}})
        steps.append({"id": f"open_{o['name']}", "op": "cage.open", "args": {"mesh": cur, "shape": "cage", "outline_uv": f"$uv_{o['name']}",
                      "depth": 0.0 if o.get("through") else float(o["depth"] if o.get("depth_end") is None else 0.5 * (o["depth"] + o["depth_end"])),
                      "draft_deg": o.get("draft_deg", 6.0), "lip": max(o.get("entry_radius", 0.004), 0.003), "name": o["name"], "crease_rim": 2.0,
                      "wall_mode": "local"}})
        cur = f"$open_{o['name']}"
    if feats.get("thickness_m"):
        steps.append({"id": "shell", "op": "cage.solidify", "args": {"mesh": cur, "thickness": feats["thickness_m"], "crease_rim": 2.0}})
        cur = "$shell"
    steps.append({"id": "result", "op": "subd.evaluate", "args": {"mesh": cur, "levels": levels}})
    return {"recipe": f"{name}_laneB", "schema": "aaa-foundry/modeling-recipe/1", "units": "m", "steps": steps,
            "outputs": {"mesh": "$result", "cage": cur, "fitted": "$fit"}}


# ======================================================================================== measures
def _tri_mesh(m: PolyMesh) -> PolyMesh:
    T = m.triangles()
    if len(T) == len(m.faces):
        return m
    tags = []
    for f, t in zip(m.faces, m.face_tags):
        tags += [t] * (len(f) - 2)
    return PolyMesh(m.verts, [tuple(t) for t in T.tolist()], {}, {}, None, tags)


def edge_stats(m: PolyMesh) -> dict:
    E = m.edges()
    L = np.linalg.norm(m.verts[E[:, 0]] - m.verts[E[:, 1]], axis=1)
    return {"edges": int(len(L)), "p5_mm": round(float(np.percentile(L, 5)) * 1000, 3), "p50_mm": round(float(np.median(L)) * 1000, 3),
            "p95_mm": round(float(np.percentile(L, 95)) * 1000, 3), "max_over_min": round(float(L.max() / max(L.min(), 1e-12)), 2)}


def own_surface_depth(base: PolyMesh, m: PolyMesh, tag_suffix: str) -> dict | None:
    """Recess depth on the delivered mesh: distance from the floor faces' vertices to the lane's
    own surface before the opening was cut (each lane measured against itself)."""
    fl = sorted({i for f, t in zip(m.faces, m.face_tags) if t.endswith(tag_suffix) for i in f})
    if not fl:
        return None
    d = TriGrid(base.verts, base.triangles()).nearest(m.verts[fl])[2]
    P = m.verts[fl] - m.verts[fl].mean(0)
    ax = np.linalg.svd(P, full_matrices=False)[2]
    ext = P @ ax[:2].T
    return {"min_mm": round(float(d.min()) * 1000, 3), "max_mm": round(float(d.max()) * 1000, 3), "median_mm": round(float(np.median(d)) * 1000, 3),
            "floor_width_mm": round(float(np.ptp(ext[:, 1])) * 1000, 2), "floor_length_mm": round(float(np.ptp(ext[:, 0])) * 1000, 2)}


def near_vertices(m: PolyMesh, curves: list, tol: float = 0.006) -> set:
    if not curves:
        return set()
    # distance to the curve, not to its samples: landmark polylines can be 30 mm apart, so densify to tol / 4 first
    dense = []
    for c in curves:
        c = np.asarray(c, float)
        for a, b in zip(c[:-1], c[1:]):
            n = max(int(math.ceil(np.linalg.norm(b - a) / (0.25 * tol))), 1)
            dense.append(a + (b - a) * (np.arange(n)[:, None] / n))
        dense.append(c[-1:])
    P = np.vstack(dense)
    out = set()
    for a in range(0, len(m.verts), 2048):
        d = np.min(np.linalg.norm(m.verts[a:a + 2048, None] - P[None], axis=2), axis=1)
        out |= set((np.nonzero(d < tol)[0] + a).tolist())
    return out


def crease_fold_mesh(m: PolyMesh, crease_curves: list, tol: float = 0.004) -> dict | None:
    if not crease_curves:
        return None
    vs = near_vertices(m, crease_curves, tol)
    fn = m.face_normals()
    best = []
    for (a, b), fs in m.edge_faces().items():
        if len(fs) == 2 and a in vs and b in vs:
            best.append(math.degrees(math.acos(float(np.clip(fn[fs[0]] @ fn[fs[1]], -1, 1)))))
    if not best:
        return None
    return {"max_deg": round(max(best), 3), "p90_deg": round(float(np.percentile(best, 90)), 3), "edges": len(best),
            "note": "mesh dihedral across edges on the fold line (mesh continuity, not a surface-continuity claim)"}


def section_inflections(m: PolyMesh, cs: dict) -> dict:
    """Inflections of mesh sections at the held-out validation stations vs the validation curves."""
    from .validate import inflections, planar_curvature
    out = []
    for k, c in cs["validation"].items():
        c = np.asarray(c, float)
        if k.startswith("section_x"):
            nrm, off = np.array([1.0, 0, 0]), float(c[0, 0])
        elif k.startswith("ring_z"):
            nrm, off = np.array([0, 0, 1.0]), float(c[0, 2])
        else:
            continue
        ref_k = planar_curvature(c, nrm, 0.01)
        ref_i = inflections(ref_k[2:-2] if len(ref_k) > 8 else ref_k, 0.15)
        got = VV.sections(m, nrm, [off], 0.01)["sections"]
        mi = max((s["inflections"] for s in got), default=None)
        out.append({"curve": k, "design_inflections": int(ref_i), "mesh_inflections": mi})
    ex = sum(max(0, (o["mesh_inflections"] or 0) - o["design_inflections"]) for o in out)
    return {"sections": out, "excess_inflections": ex}


def _design_2d(cs: dict, P: np.ndarray, o: dict):
    """Design-domain 2D coordinates (metres) of 3D points and of an opening outline."""
    if "outline_xz" in o:
        return P[:, [0, 2]], np.asarray(o["outline_xz"], float)
    dp = cs["design_params"]
    R = 0.5 * (dp["a"] + dp["b"])
    phi = np.arctan2(P[:, 1] / dp["b"], P[:, 0] / dp["a"])
    out = np.asarray(o["outline_phi_z"], float)
    return np.stack([phi * R, P[:, 2]], 1), np.stack([out[:, 0] * R, out[:, 1]], 1)


def reference_validation(pm: PolyMesh, cs: dict, sample: float = 0.005, margin: float = 0.012) -> dict:
    """Distance from held-out validation curves to the delivered panel surface. Samples inside an
    opening (plus `margin`) are excluded - there is deliberately no panel there - and counted."""
    from .cage import resample_polyline
    from .trim import _dist_to_loop, _inside
    g = TriGrid(pm.verts, pm.triangles())
    out, allv, excl = {}, [], 0
    for name, c in cs["validation"].items():
        c = np.asarray(c, float)
        L = np.linalg.norm(np.diff(c, axis=0), axis=1).sum()
        p = resample_polyline(c, max(int(L / sample), 4))
        keep = np.ones(len(p), bool)
        for o in cs["features"]["openings"]:
            q2, o2 = _design_2d(cs, p, o)
            keep &= ~(_inside(o2, q2) | (_dist_to_loop(q2, o2) < margin))
        excl += int((~keep).sum())
        if not keep.any():
            continue
        d = g.nearest(p[keep])[2]
        allv.append(d)
        out[name] = {"max_mm": round(float(d.max() * 1000), 3), "rms_mm": round(float(np.sqrt((d ** 2).mean()) * 1000), 3), "samples": int(keep.sum())}
    a = np.concatenate(allv) if allv else np.zeros(1)
    return {"curves": out, "max_mm": round(float(a.max() * 1000), 3), "rms_mm": round(float(np.sqrt((a ** 2).mean()) * 1000), 3),
            "samples": int(len(a)), "excluded_inside_openings": excl, "margin_mm": margin * 1000}


def measure(cs: dict, lane: str, mesh: PolyMesh, base: PolyMesh, meta: dict) -> dict:
    tm = _tri_mesh(mesh)
    pm = subset(tm, is_panel_tag)
    ref = reference_validation(pm, cs)
    lmk = {k: v for k, v in cs["construction"]["landmarks"].items()}
    lm = VV.reference_deviation(tm, lmk)
    crease_curves = [lmk[c["landmark"]] for c in cs["features"]["creases"] if c.get("landmark") in lmk]
    rims = [o["outline_3d"] for o in cs["features"]["openings"]]
    declared = near_vertices(pm, crease_curves + rims, 0.008)
    dh = VV.dihedral(pm, 8.0, declared)
    q = VV.quality(tm)
    topo = VV.topology(mesh)
    sx = VV.self_intersections(tm)
    allc = np.vstack([np.vstack([np.asarray(s) for s in p["sections"]]) for p in cs["construction"].get("patches", [])] or
                     [np.vstack(cs["construction"]["rings"])])
    spec_ext = np.ptp(allc, 0)
    got_ext = np.ptp(pm.verts, 0)
    rec = {}
    for o in cs["features"]["openings"]:
        sfx = f"{o['name']}_floor"
        r = {"spec_depth_mm": round(o["depth"] * 1000, 2)}
        if o.get("depth_end") is not None:
            r["spec_depth_end_mm"] = round(o["depth_end"] * 1000, 2)
        if o.get("through"):
            r["through"] = True
        else:
            r["measured"] = own_surface_depth(base, mesh, sfx)
        rim = VV.reference_deviation(tm, {"o": o["outline_3d"]})
        r["outline_to_mesh_max_mm"] = rim["max_mm"]
        rec[o["name"]] = r
    if lane == "C":
        for o in meta.get("openings", []):
            if o["name"] in rec:
                rec[o["name"]]["lane_meta"] = {k: o[k] for k in ("depth_m", "depth_min_m", "depth_max_m", "trim_max_error_m", "min_effective_draft_deg",
                                                                  "rim_vertices_with_reduced_offset", "mitred_corners")}
    return {"triangles": int(len(tm.faces)), "quads": int(topo["quads"]), "vertices": int(len(mesh.verts)),
            "reference_validation": ref, "landmarks": lm,
            "dimensions": {"spec_extent_m": np.round(spec_ext, 4).tolist(), "mesh_extent_m": np.round(got_ext, 4).tolist(),
                           "max_abs_error_mm": round(float(np.abs(got_ext - spec_ext).max()) * 1000, 2)},
            "curvature_noise": VV.curvature_noise(pm), "continuity": {"sharp_off_declared": dh["sharp_off_declared"], "max_dihedral_deg": dh["max_dihedral_deg"],
                                                                      "p99_dihedral_deg": dh["p99_dihedral_deg"], "fold_line": crease_fold_mesh(pm, crease_curves)},
            "section_inflections": section_inflections(pm, cs), "self_intersections": {"hits": sx["hits"]},
            "quality": q, "topology": {k: topo[k] for k in ("non_manifold_edges", "inconsistent_winding_edges", "interior_poles")},
            "density": edge_stats(tm), "recesses": rec,
            "valid": bool(sx["hits"] == 0 and q["needles"] == 0 and q["degenerate"] == 0 and topo["non_manifold_edges"] == 0
                          and topo["inconsistent_winding_edges"] == 0)}


# ======================================================================================== build
def build(cs: dict, comp: str, lane: str, budget: dict, edit: dict | None = None, name: str | None = None) -> dict:
    import psutil
    from .nurbs import tessellate
    proc = psutil.Process()
    name = name or comp
    t0, c0 = time.perf_counter(), proc.cpu_times()
    if lane == "C":
        if "rings" in cs["construction"]:
            return {"ok": False, "lane": lane, "limitation": "closed shell: Lane C has single-direction composites only (patches joined along u); a crowned closed "
                                                            "helmet needs a multi-patch G1 network and a crown cap, not built in this phase"}
        rec = recipe_c(cs, name, budget, edit)
        r = run_recipe(rec)
        if not r["ok"]:
            return {"ok": False, "lane": lane, "recipe": rec, "error": r["error"], "failed_step": r["failed_step"]}
        mesh, surf = r["outputs"]["mesh"], r["outputs"]["surface"]
        base = tessellate(surf, budget["max_edge_m"], 4.0)
        meta = mesh.meta
        control = [r["env"][i] for i in rec["nets"]] if rec.get("nets") else [r["env"][p["name"] + ("_e" if edit else "")] for p in cs["construction"]["patches"]]
        extra = {"surface": surf, "nets": control, "seams": surf.seams() if hasattr(surf, "seams") else []}
    else:
        rec = recipe_b(cs, name, budget)
        if edit:  # exact edit at the cage vertex nearest the probe (its limit point moves by the delta)
            r0 = run_recipe(rec)
            if not r0["ok"]:
                return {"ok": False, "lane": lane, "recipe": rec, "error": r0["error"], "failed_step": r0["failed_step"]}
            fit = r0["env"]["fit"]
            lim = evaluate(fit, budget["subd_levels"]).verts[: len(fit.verts)]
            k = int(np.argmin(np.linalg.norm(lim - np.asarray(edit["probe"]), axis=1)))
            rec = recipe_b(cs, name, budget, k, (lim[k] + np.asarray(edit["delta"])).tolist())
            extra_edit = {"vertex": k, "probe_offset_mm": round(float(np.linalg.norm(lim[k] - np.asarray(edit["probe"]))) * 1000, 2)}
        r = run_recipe(rec)
        if not r["ok"]:
            return {"ok": False, "lane": lane, "recipe": rec, "error": r["error"], "failed_step": r["failed_step"]}
        mesh = r["outputs"]["mesh"]
        cage = r["outputs"]["cage"]
        fitted = r["env"]["edit"] if edit else r["outputs"]["fitted"]
        base = evaluate(fitted, budget["subd_levels"])
        meta = {"fit": r["outputs"]["fitted"].meta.get("fit"), "openings": {o["name"]: r["env"][f"open_{o['name']}"].meta.get("opening")
                                                                            for o in cs["features"]["openings"]}}
        extra = {"cage": cage}
        if edit:
            extra["edit_vertex"] = extra_edit
    t1, c1 = time.perf_counter(), proc.cpu_times()
    return {"ok": True, "lane": lane, "recipe": rec, "mesh": mesh, "base": base, "meta": meta, **extra,
            "time_s": round(t1 - t0, 3), "cpu_s": round((c1.user - c0.user) + (c1.system - c0.system), 3),
            "rss_mb": round(proc.memory_info().rss / 2 ** 20, 1)}


def edit_accuracy(cs: dict, comp: str, lane: str, budget: dict, base_cand: dict) -> dict:
    e = cs["edit"]
    ed = build(cs, comp, lane, budget, e, name=comp)
    if not ed["ok"]:
        return {"ok": False, "error": ed.get("error"), "failed_step": ed.get("failed_step")}
    tgt = np.asarray(e["probe"]) + np.asarray(e["delta"])
    m1 = _tri_mesh(ed["mesh"])
    d_t = float(TriGrid(m1.verts, m1.triangles()).nearest(tgt[None])[2][0])
    m0 = _tri_mesh(base_cand["mesh"])
    far = np.linalg.norm(m0.verts - np.asarray(e["probe"]), axis=1) > 2.0 * e["radius"]
    leak = float(TriGrid(m1.verts, m1.triangles()).nearest(m0.verts[far])[2].max()) if far.any() else 0.0
    out = {"ok": True, "edit": e["name"], "requested_mm": round(float(np.linalg.norm(e["delta"])) * 1000, 2),
           "target_to_mesh_mm": round(d_t * 1000, 4), "influence_beyond_2r_max_mm": round(leak * 1000, 4), "time_s": ed["time_s"],
           "valid": bool(VV.self_intersections(m1)["hits"] == 0)}
    if lane == "B":
        out["edited_at"] = ed.get("edit_vertex")
        out["note"] = "the exact target is applied at the cage vertex nearest the probe; probe_offset_mm is how far that vertex's limit point lies from the probe"
    return out


# ======================================================================================== contracts
def _edge_profile(m: PolyMesh, side: str, z_range):
    """Boundary vertices on the min_x / max_x edge of a side panel, sorted by z."""
    b = sorted({i for e in m.boundary_edges() for i in e})
    P = m.verts[b]
    x = P[:, 0]
    sel = x > x.max() - 0.004 if side == "max_x" else x < x.min() + 0.004
    P = P[sel]
    P = P[(P[:, 2] >= z_range[0]) & (P[:, 2] <= z_range[1])]
    return P[np.argsort(P[:, 2])]


def check_contracts(spec: dict, built: dict) -> list:
    out = []
    for c in spec["contracts"]:
        for lane in ("B", "C"):
            r = {"id": c["id"], "lane": lane, "kind": c["kind"], "reason": c["reason"]}
            try:
                if c["kind"] == "gap_flush":
                    A, B = built.get((c["a"], lane)), built.get((c["b"], lane))
                    if not (A and B and A["ok"] and B["ok"]):
                        r.update(status="not_evaluated", detail="a part was not built in this lane")
                        out.append(r)
                        continue
                    pa = _edge_profile(subset(A["mesh"], is_panel_tag), c["a_edge"], c["z_range"])
                    pb = _edge_profile(subset(B["mesh"], is_panel_tag), c["b_edge"], c["z_range"])
                    # compare only where both edges are sampled: np.interp clamps outside pb's z range (a false flush error on a crowned side)
                    zlo, zhi = max(pa[0, 2], pb[0, 2]), min(pa[-1, 2], pb[-1, 2])
                    pa = pa[(pa[:, 2] >= zlo) & (pa[:, 2] <= zhi)]
                    gap = np.interp(pa[:, 2], pb[:, 2], pb[:, 0]) - pa[:, 0]
                    flush = np.abs(np.interp(pa[:, 2], pb[:, 2], pb[:, 1]) - pa[:, 1])
                    na = np.diff(pa, axis=0)
                    nb_ = np.diff(pb, axis=0)
                    ta = na / np.linalg.norm(na, axis=1, keepdims=True)
                    tb = nb_ / np.linalg.norm(nb_, axis=1, keepdims=True)
                    ang_a = np.degrees(np.arctan2(ta[:, 1], ta[:, 2]))
                    ang_b = np.interp(0.5 * (pa[1:, 2] + pa[:-1, 2]), 0.5 * (pb[1:, 2] + pb[:-1, 2]), np.degrees(np.arctan2(tb[:, 1], tb[:, 2])))
                    dn = float(np.abs(ang_a - ang_b).max())
                    ok = c["gap_m"][0] <= gap.min() and gap.max() <= c["gap_m"][1] and flush.max() <= c["flush_max_m"] and dn <= c["normal_max_deg"]
                    r.update(status="pass" if ok else "fail", gap_mm=[round(float(gap.min()) * 1000, 3), round(float(gap.max()) * 1000, 3)],
                             flush_max_mm=round(float(flush.max()) * 1000, 3), edge_tangent_diff_max_deg=round(dn, 3), samples=int(len(pa)),
                             z_compared_m=[round(float(zlo), 4), round(float(zhi), 4)])
                elif c["kind"] in ("recess_clearance", "recess_depth"):
                    P = built.get((c["part"], lane))
                    if not (P and P["ok"]):
                        r.update(status="not_evaluated", detail="part not built in this lane")
                        out.append(r)
                        continue
                    mres = P["measures"]["recesses"].get(c["opening"], {}).get("measured")
                    if not mres:
                        r.update(status="fail", detail="no recess floor found")
                    elif c["kind"] == "recess_clearance":
                        ok = mres["min_mm"] / 1000 >= c["min_depth_m"] and mres["floor_width_mm"] / 1000 >= c["min_floor_width_m"]
                        r.update(status="pass" if ok else "fail", depth_min_mm=mres["min_mm"], floor_width_mm=mres["floor_width_mm"])
                    else:
                        lo, hi = c["depth_m"]
                        ok = lo * 1000 <= mres["median_mm"] <= hi * 1000
                        dr = None
                        lm = P["measures"]["recesses"][c["opening"]].get("lane_meta")
                        if lm:
                            dr = lm["min_effective_draft_deg"]
                            ok = ok and dr >= c["min_draft_deg"]
                        r.update(status="pass" if ok else "fail", depth_median_mm=mres["median_mm"], depth_range_mm=[mres["min_mm"], mres["max_mm"]],
                                 min_effective_draft_deg=dr if dr is not None else "not measured in this lane (cage.open draft is a construction parameter)")
                elif c["kind"] == "clearance_box":
                    P = built.get((c["part"], lane))
                    if not (P and P["ok"]):
                        r.update(status="not_evaluated", detail="part not built in this lane")
                        out.append(r)
                        continue
                    V = P["mesh"].verts
                    lo, hi = np.asarray(c["box_min"]), np.asarray(c["box_max"])
                    d = np.linalg.norm(np.maximum(np.maximum(lo - V, V - hi), 0), axis=1)
                    r.update(status="pass" if d.min() >= c["min_m"] else "fail", min_clearance_mm=round(float(d.min()) * 1000, 2))
                elif c["kind"] == "clearance_ellipsoid":
                    P = built.get((c["part"], lane))
                    if not (P and P["ok"]):
                        r.update(status="not_evaluated", detail="part not built in this lane")
                        out.append(r)
                        continue
                    m = P["mesh"]
                    inner = sorted({i for f, t in zip(m.faces, m.face_tags) if t.endswith("_inner") for i in f}) or list(range(len(m.verts)))
                    V = m.verts[inner] - np.asarray(c["center"])
                    V = V[V[:, 2] >= c["region_z_min"]]
                    rho = np.linalg.norm(V / np.asarray(c["radii"]), axis=1)
                    d = (rho - 1) * np.linalg.norm(V, axis=1) / np.maximum(rho, 1e-9)
                    r.update(status="pass" if d.min() >= c["min_m"] else "fail", min_clearance_mm=round(float(d.min()) * 1000, 2),
                             note="radial distance from the proxy ellipsoid to the inner shell (approximation of the true normal distance)")
            except Exception as ex:  # a contract that cannot be evaluated is reported, never hidden
                r.update(status="error", detail=f"{type(ex).__name__}: {ex}"[:300])
            out.append(r)
    return out


# ======================================================================================== run
def _lookat(center, normal, dist=0.42, lens=60):
    c = np.asarray(center, float)
    n = np.asarray(normal, float) / np.linalg.norm(normal)
    return [list(map(float, c + n * dist + np.array([0, 0, 0.05]))), list(map(float, c)), lens]


def trim_before_after(budget: dict) -> dict:
    """2B.2.2 intake and door: legacy staircase band (as published) vs conforming trim, same recipe."""
    from . import benchmark_design as D
    from . import benchmark_lanes as BL
    spec = D.load_spec()
    out = {}
    for comp in ("intake", "door"):
        c = spec["components"][comp]
        rec, _ = BL.recipe_c(comp, c)
        aim = None  # one camera per component, aimed at the recess floor of the first (legacy) build: matched cameras
        for mode in ("band", "conform"):
            r2 = json.loads(json.dumps(rec, default=_js))
            for st in r2["steps"]:
                if st["op"] == "nurbs.trimmed_recess":
                    st["args"]["trim"] = mode
            F, _ = D.intent(comp, c)
            r = run_recipe(r2, None, {"shape": F})
            if not r["ok"]:
                out[f"{comp}_{mode}"] = {"ok": False, "error": r["error"]}
                continue
            parts = {k: v for k, v in r["outputs"].items() if isinstance(v, PolyMesh)}
            rm = [v for v in parts.values() if "rim_xyz" in v.meta]
            m = rm[0] if rm else list(parts.values())[0]
            rim = np.asarray(m.meta.get("rim_xyz", m.verts))
            if aim is None:
                # aim at the recess (floor-face centroid), not the whole part; the normal from the panel next to it
                fl = sorted({i for f, t in zip(m.faces, m.face_tags) if t.endswith("_floor") for i in f})
                cen = m.verts[fl].mean(0) if fl else np.asarray(m.meta.get("rim_xyz", m.verts)).mean(0)
                pan = sorted({i for f, t in zip(m.faces, m.face_tags) if not t.split("_")[-1] in ("floor", "wall", "roll", "fillet") for i in f})
                near = pan[int(np.argmin(np.linalg.norm(m.verts[pan] - cen, axis=1)))]
                nrm = m.vertex_normals()[near]
                if nrm @ (np.asarray([0, 1, 0]) if comp != "hood" else np.asarray([0, 0, 1])) < 0:
                    nrm = -nrm
                aim = (cen, nrm)
            cen, nrm = aim
            sref = next((st["args"]["surface"] for st in r2["steps"] if st["op"] == "nurbs.trimmed_recess"), "")
            surf = r["env"].get(str(sref).lstrip("$"))
            if not (hasattr(surf, "U") and hasattr(surf, "pu")):  # the shading check needs the B-spline the recess was trimmed from
                surf = None
            sne = VV.shading_normal_error(m, surf) if surf is not None else None
            out[f"{comp}_{mode}"] = {"ok": True, "mesh": m, "camera": [_lookat(cen, nrm, 0.30, 55), _lookat(cen + [0.08, 0, 0.0], nrm + [0.6, 0, 0.2], 0.30, 55)],
                                     "faces": len(m.faces), "self_intersections": VV.self_intersections(_tri_mesh(m))["hits"], "quality": VV.quality(_tri_mesh(m)),
                                     "quality_note": "triangulated (as exported), like every other quality number in this benchmark",
                                     "shading_normal_error": sne, "rim_regularity": VV.loop_regularity(rim)}
    return out


def run(out: Path = OUT, renders: bool = True, blender: str | None = None) -> dict:
    import psutil
    from .blender_adapter import Bundle, find_blender, run as run_blender, subd_cross_check
    from .nurbs import control_net_mesh
    t_all = time.perf_counter()
    out = Path(out).resolve()
    (out / "recipes").mkdir(parents=True, exist_ok=True)
    spec = load_spec()
    budget = spec["budgets"]
    summary = {"schema": "aaa-foundry/phase2b23-independent-benchmark/1", "spec": _rel(SPEC_PATH), "budgets": budget,
               "labels": {"measured": "computed from generated geometry or Blender re-import in this run",
                          "construction": "a property guaranteed by how the op builds geometry (stated, not measured)",
                          "manually_reviewed": "visual judgement with its basis; not a measurement"},
               "continuity_note": "All continuity numbers are MESH quantities (dihedral angles, vertex-normal error) on the delivered triangles. "
                                  "Mathematical continuity is stated only where an op guarantees it by construction (e.g. the trim roll leaves the "
                                  "exact surface along its derivatives: tangent-continuous by construction; composite folds are G0 by design). "
                                  "No Class-A or G2 claim is made.",
               "machine": {"platform": platform.platform(), "cpu_count": os.cpu_count(), "python": platform.python_version(),
                           "ram_gb": round(psutil.virtual_memory().total / 2 ** 30, 1)},
               "engine_changes": ENGINE_CHANGES, "components": {}}
    bundle = Bundle()
    built = {}
    for comp, cs in spec["components"].items():
        res = {}
        for lane in ("C", "B"):
            cand = build(cs, comp, lane, budget)
            if cand.get("recipe"):
                rp = out / "recipes" / f"{comp}_lane{lane}.json"
                rp.write_text(json.dumps(cand["recipe"], default=_js) + "\n", encoding="utf-8")
            if not cand["ok"]:
                res[lane] = {k: cand[k] for k in ("limitation", "error", "failed_step") if k in cand}
                res[lane]["built"] = False
                print(f"[phase2b23] {comp} {lane}: NOT BUILT {res[lane]}", flush=True)
                built[(comp, lane)] = cand
                continue
            m = measure(cs, lane, cand["mesh"], cand["base"], cand["meta"])
            cand["measures"] = m
            m.update(built=True, construction_s=cand["time_s"], construction_cpu_s=cand["cpu_s"], process_rss_mb=cand["rss_mb"],
                     recipe=_rel(out / "recipes" / f"{comp}_lane{lane}.json"), recipe_steps=len(cand["recipe"]["steps"]))
            if lane == "C":
                m["patch_seams"] = cand["seams"]
                m["openings_meta"] = cand["meta"].get("openings")
            else:
                m["fit"] = cand["meta"]["fit"]
                m["openings_meta"] = cand["meta"]["openings"]
            m["edit"] = edit_accuracy(cs, comp, lane, budget, cand)
            res[lane] = m
            built[(comp, lane)] = cand
            key = f"{comp}_{lane}"
            bundle.add_mesh(key, cand["mesh"], creases=False)
            cages = []
            if lane == "B":
                bundle.add_mesh(key + "_cage", cand["cage"], creases=False)
                cages.append({"key": key + "_cage"})
            else:
                for i, net in enumerate(cand["nets"]):
                    bundle.add_mesh(f"{key}_net{i}", control_net_mesh(net), creases=False)
                    cages.append({"key": f"{key}_net{i}"})
            if renders:
                bundle.tasks.append({"type": "render", "name": key, "items": [{"key": key}], "cages": cages, "camera": spec["cameras"][comp],
                                     "kinds": ["clay", "zebra", "wire", "cage"], "res": [1200, 900]})
            bundle.tasks.append({"type": "export", "name": key, "items": [{"key": key}], "formats": ["glb", "fbx"],
                                 **({"reimport_render": {"camera": spec["cameras"][comp][:1], "res": [1000, 750]}} if renders else {})})
            print(f"[phase2b23] {comp} {lane}: {m['triangles']} tris valid={m['valid']} ref_rms={m['reference_validation']['rms_mm']} mm "
                  f"max={m['reference_validation']['max_mm']} mm excess_infl={m['section_inflections']['excess_inflections']} {m['construction_s']} s", flush=True)
        # variants: same compiler, regenerated spec
        var = {}
        for kind, v in spec["variants"][comp].items():
            var[kind] = {"description": v["description"]}
            for lane in ("C", "B"):
                cand = build(v["spec"], comp, lane, budget, name=comp)
                if not cand["ok"]:
                    var[kind][lane] = {"built": False, **{k: cand[k] for k in ("limitation", "error", "failed_step") if k in cand}}
                    continue
                mm = measure(v["spec"], lane, cand["mesh"], cand["base"], cand["meta"])
                var[kind][lane] = {"built": True, "valid": mm["valid"], "triangles": mm["triangles"], "reference_validation_rms_mm": mm["reference_validation"]["rms_mm"],
                                   "reference_validation_max_mm": mm["reference_validation"]["max_mm"], "self_intersections": mm["self_intersections"]["hits"],
                                   "quality": mm["quality"], "recesses": mm["recesses"], "construction_s": cand["time_s"],
                                   "code_changes_needed": "none (spec regenerated from changed parameters; same compiler)"}
                key = f"{comp}_{lane}_{kind}"
                bundle.add_mesh(key, cand["mesh"], creases=False)
                if renders:
                    bundle.tasks.append({"type": "render", "name": key, "items": [{"key": key}], "cages": [], "camera": spec["cameras"][comp][1:],
                                         "kinds": ["clay", "zebra"], "res": [1000, 750]})
                print(f"[phase2b23] {comp} {kind} {lane}: valid={mm['valid']} rms={mm['reference_validation']['rms_mm']} mm", flush=True)
        summary["components"][comp] = {"summary": cs["summary"], "lanes": res, "variants": var}
    summary["contracts"] = check_contracts(spec, built)
    # trim before / after (2B.2.2 components, matched cameras)
    ba = trim_before_after(budget)
    summary["trim_before_after"] = {k: {kk: vv for kk, vv in v.items() if kk not in ("mesh", "camera")} for k, v in ba.items()}
    for k, v in ba.items():
        if v.get("ok"):
            bundle.add_mesh(f"ba_{k}", v["mesh"], creases=False)
            if renders:
                bundle.tasks.append({"type": "render", "name": f"ba_{k}", "items": [{"key": f"ba_{k}"}], "cages": [], "camera": v["camera"],
                                     "kinds": ["zebra", "wire", "clay"], "res": [1000, 750]})
    # sharp vs rounded handle corners (door base vs layout variant, Lane C)
    summary["python_peak_rss_mb"] = round(getattr(psutil.Process().memory_info(), "peak_wset", psutil.Process().memory_info().rss) / 2 ** 20, 1)
    bl = blender or find_blender()
    if bl:
        cages = {f"{comp}_B": built[(comp, "B")]["cage"] for comp in spec["components"] if built[(comp, "B")]["ok"]}
        summary["subd_cross_check"] = subd_cross_check(cages, budget["subd_levels"], out / "_subd_check", bl)
        r = run_blender(bundle, out / "renders", bl)
        summary["blender"] = {"ok": r["ok"], "seconds": r["seconds"]}
        if r["ok"]:
            summary["exports"] = r["result"]["exports"]
            for k, rep in summary["exports"].items():
                comp, lane = k.split("_")[:2]
                L = summary["components"][comp]["lanes"][lane]
                fm = rep.get("formats", {})
                L["export"] = {f: {"bytes": x.get("bytes"), "triangles_reimport": sum(o["triangles_after_reimport"] for o in x["objects"].values()),
                                   "non_manifold_or_zero_area": sum(o["non_manifold_edges"] + o["zero_area_faces"] for o in x["objects"].values()),
                                   "bvh_self_overlap_pairs": sum(o["self_overlap_pairs"] for o in x["objects"].values()),
                                   "normals_vs_source": x.get("normals_vs_source")} for f, x in fm.items()}
                L["export"]["triangles_source"] = L["triangles"]
            (out / "exports").mkdir(exist_ok=True)
            for g in list((out / "renders").glob("*.glb")) + list((out / "renders").glob("*.fbx")):
                g.replace(out / "exports" / g.name)
    jpath = out / "independent_benchmark.json"
    jpath.write_text(json.dumps(summary, indent=1, default=_js) + "\n", encoding="utf-8")  # measurements are kept even if a sheet fails
    if renders:
        try:
            if bl and summary.get("blender", {}).get("ok"):
                summary["sheets"] = make_sheets(out / "renders", out / "comparisons", spec, summary)
            summary["sections_plots"] = section_plots(spec, built, out / "comparisons")
        except Exception as ex:  # reported, not hidden
            summary["sheets_error"] = f"{type(ex).__name__}: {ex}"[:300]
    summary["total_s"] = round(time.perf_counter() - t_all, 1)
    jpath.write_text(json.dumps(summary, indent=1, default=_js) + "\n", encoding="utf-8")
    return summary


# ======================================================================================== sheets
def _font(sz):
    from PIL import ImageFont
    try:
        return ImageFont.truetype("arial.ttf", sz)
    except OSError:
        return ImageFont.load_default()


def _sheet(rows, cols, cell, title, path, row_labels, col_labels):
    from PIL import Image, ImageDraw
    tw, th = cell
    ncol = cols if isinstance(cols, int) else len(cols)
    M = Image.new("RGB", (tw * ncol + 260, (th + 10) * len(rows) + 110), (245, 245, 243))
    dr = ImageDraw.Draw(M)
    dr.text((20, 14), title, fill=(20, 20, 20), font=_font(24))
    for k, cl in enumerate(col_labels):
        dr.text((250 + k * tw, 62), cl, fill=(40, 40, 40), font=_font(18))
    for r_, (row, lab) in enumerate(zip(rows, row_labels)):
        y = 90 + r_ * (th + 10)
        dr.text((14, y + th / 2 - 10), lab, fill=(20, 20, 20), font=_font(17))
        for k, p in enumerate(row):
            x = 250 + k * tw
            if p and Path(p).exists():
                M.paste(Image.open(p).convert("RGB").resize((tw - 8, th - 8)), (x, y))
            else:
                dr.rectangle([x, y, x + tw - 8, y + th - 8], outline=(180, 180, 180))
                dr.text((x + 16, y + th / 2 - 10), "not built (see report)", fill=(110, 110, 110), font=_font(16))
    M.save(path, optimize=True)
    return Path(path).name


def make_sheets(rdir: Path, cdir: Path, spec: dict, summary: dict) -> dict:
    cdir.mkdir(parents=True, exist_ok=True)
    out = {}
    kinds = ["clay", "zebra", "wire", "cage"]
    for comp in spec["components"]:
        for v in (0, 1):
            rows = [[rdir / f"{comp}_{lane}_{k}_v{v}.png" for k in kinds] for lane in ("C", "B")]
            out[f"{comp}_v{v}"] = _sheet(rows, kinds, (520, 390), f"{comp}: {spec['components'][comp]['summary'][:150]}  (view {v}, matched camera, neutral studio)",
                                         cdir / f"{comp}_v{v}.png", [LANE_NAMES["C"][:34], LANE_NAMES["B"][:34]],
                                         ["clay", "zebra", "wireframe", "control (cage / B-spline nets)"])
    rows, labels = [], []
    for comp in spec["components"]:
        for lane in ("C", "B"):
            rows.append([rdir / f"{comp}_{lane}_clay_v1.png", rdir / f"{comp}_{lane}_dimensional_clay_v0.png", rdir / f"{comp}_{lane}_layout_clay_v0.png"])
            labels.append(f"{comp} lane {lane}")
    out["variants"] = _sheet(rows, 3, (420, 315), "Variants: base | dimensional | feature-layout (clay; same compiler, regenerated spec)", cdir / "variants.png",
                             labels, ["base", "dimensional variant", "feature-layout variant"])
    rows, labels = [], []
    for comp in ("intake", "door"):
        for mode in ("band", "conform"):
            rows.append([rdir / f"ba_{comp}_{mode}_{k}_v0.png" for k in ("zebra", "wire", "clay")] + [rdir / f"ba_{comp}_{mode}_zebra_v1.png"])
            labels.append(f"2B.2.2 {comp}: {'legacy band' if mode == 'band' else 'conforming trim'}")
    out["trim_before_after"] = _sheet(rows, 4, (440, 330), "Trim band before / after (2B.2.2 recipes, identical except trim mode; matched cameras)",
                                      cdir / "trim_before_after.png", labels, ["zebra", "wireframe", "clay", "zebra (oblique)"])
    rows = [[rdir / f"door_C_zebra_v0.png", rdir / f"door_C_layout_zebra_v0.png", rdir / f"door_C_clay_v0.png", rdir / f"door_C_layout_clay_v0.png"]]
    out["sharp_vs_rounded"] = _sheet(rows, 4, (480, 360), "Door handle: rounded corners (base) vs sharp mitred front corners (layout variant), Lane C",
                                     cdir / "sharp_vs_rounded.png", ["door lane C"], ["rounded: zebra", "mitred: zebra", "rounded: clay", "mitred: clay"])
    rows = [[rdir / f"{comp}_{lane}_reimport_v0.png" for lane in ("C", "B")] for comp in spec["components"]]
    out["reimport"] = _sheet(rows, 2, (520, 390), "GLB re-import (Blender import of the exported file, clay)", cdir / "reimport.png",
                             list(spec["components"]), ["lane C", "lane B"])
    return out


def section_plots(spec: dict, built: dict, cdir: Path) -> dict:
    """Recess cross-sections through every opening centre (both lanes overlaid)."""
    from PIL import Image, ImageDraw
    cdir.mkdir(parents=True, exist_ok=True)
    out = {}
    cols = {"C": (30, 90, 200), "B": (210, 80, 30)}
    for comp, cs in spec["components"].items():
        for o in cs["features"]["openings"]:
            P = np.asarray(o["outline_3d"])
            cen = P.mean(0)
            nrm, axis = (np.array([0, 1.0, 0]), 0) if comp != "helmet" else (np.array([0, 1.0, 0]) if abs(cen[1]) < 0.03 else np.array([1.0, 0, 0]), 1)
            off = float(cen @ nrm) if comp == "helmet" else float(cen[0])
            plane_n = np.array([1.0, 0, 0]) if comp != "helmet" else nrm
            if comp == "helmet":
                off = float(cen @ plane_n)
            W, H = 900, 520
            img = Image.new("RGB", (W, H), (250, 250, 248))
            dr = ImageDraw.Draw(img)
            lines = {}
            for lane in ("C", "B"):
                c = built.get((comp, lane))
                if c and c.get("ok"):
                    lines[lane] = [ln for ln in VV.slice_mesh(_tri_mesh(c["mesh"]), plane_n, off) if len(ln) > 3]
            pts = [p for ls in lines.values() for ln in ls for p in ln]
            if not pts:
                continue
            Q = np.asarray(pts)
            ax2 = [k for k in range(3) if abs(plane_n[k]) < 0.5]
            win = 0.12
            c2 = cen[ax2]
            sc = (min(W, H) - 80) / (2 * win)

            def tp(p):
                return (W / 2 + (p[ax2[0]] - c2[0]) * sc, H / 2 - (p[ax2[1]] - c2[1]) * sc)
            for lane, ls in lines.items():
                for ln in ls:
                    ln = np.asarray(ln)
                    m = np.all(np.abs(ln[:, ax2] - c2) < win, axis=1)
                    if m.sum() > 1:
                        dr.line([tp(p) for p in ln[m]], fill=cols[lane], width=2)
            dr.text((12, 10), f"{comp} / {o['name']}: section plane {'xyz'[int(np.argmax(np.abs(plane_n)))]} = {off:.3f} m through the opening centre "
                              f"(window +-{win * 1000:.0f} mm); blue = lane C, orange = lane B", fill=(20, 20, 20), font=_font(15))
            dr.line([(W - 140, H - 30), (W - 140 + 0.05 * sc, H - 30)], fill=(0, 0, 0), width=2)
            dr.text((W - 140, H - 52), "50 mm", fill=(0, 0, 0), font=_font(14))
            p = cdir / f"section_{comp}_{o['name']}.png"
            img.save(p, optimize=True)
            out[f"{comp}_{o['name']}"] = p.name
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Phase 2B.2.3 independent benchmark")
    ap.add_argument("--out", default=str(OUT))
    ap.add_argument("--no-renders", action="store_true")
    ap.add_argument("--wait", type=float, default=0.0, help="seconds to wait for free resources before declining")
    a = ap.parse_args(argv)
    from ..resources import KNOWN_PEAKS_GB, guard
    g = guard("phase2b23 benchmark", KNOWN_PEAKS_GB["phase2b23_benchmark"], wait_s=a.wait)
    if not g["ok"]:
        print(json.dumps(g))
        return 3
    s = run(Path(a.out), renders=not a.no_renders)
    print(json.dumps({"total_s": s["total_s"], "components": list(s["components"])}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
