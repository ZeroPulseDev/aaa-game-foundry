"""Phase 2B.2.4 bounded remediation: evidence and readiness checkpoint.

A. conforming trim integrity (door needles) - matched before / after renders
B. Lane C closed surface networks - compact cabin-roof fixture from an independent spec
   (references/phase2b24/cabin_roof_spec.json), contracts C7-C11, validation deviation, shell
C. Lane B shell-aware geometry - the 2B.2.3 helmet re-shelled with mesh.shell (stays invalid
   unless its own checks pass)
D. door handle clearance - revised design (references/phase2b24/door_handle_revision.json),
   C2 unchanged, measured in Lanes C and B
E. subdivision evaluator provenance per Lane B asset

Run:  python -m foundry.modeling.phase2b24 [--no-renders] [--skip helmet,handle] [--wait S]
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import time
from pathlib import Path

import numpy as np

from . import network as NW
from . import nurbs as N
from . import shell as SH
from . import validate as VV
from .geom import TriGrid
from .mesh import PolyMesh

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "benchmarks/v2/phase2b24"
CABIN_SPEC = ROOT / "references/phase2b24/cabin_roof_spec.json"
DOOR_REV = ROOT / "references/phase2b24/door_handle_revision.json"
TRIM_BEFORE = OUT / "evidence/trim_2b23_conform_meshes.npz"

ENGINE_CHANGES = [
    {"area": "trim (conforming recess walls)", "change": "wall / roll rows keep an arc-length-spaced subset of the previous row (>= 0.45 x the LOCAL rim spacing, "
     "mitre corners always kept; dropped vertices close with fan triangles); the floor ring and footprint follow the kept subset",
     "why": "inward offset rows bunch at tight slot ends (0.15-0.26 mm floor-ring edges): every triangulation of the floor then held a needle "
            "(door conform: 2 needles, worst area ratio 0.00033). A first version used one global spacing and removed the curvature-refined "
            "rows at graded corners (8 mm fan triangles across a 3 mm roll; the cabin shell folded there) - the threshold is now local."},
    {"area": "network (new module, Lane C)", "change": "network.build / cap / enforce_g1 / tessellate / measure / crown_surface / fill_loop",
     "why": "closed multi-patch construction: shared-edge sampling per chain of joined edges, snapped G0, aligned G1 (measured), "
            "Coons caps, trimmed crown caps for n-sided loops, seam-spanning openings, watertight weld"},
    {"area": "mesh.shell (new op, any lane)", "change": "local thickness <= frac x offset-side radius (2-ring quadric curvature), slope-limited, "
     "plus a measured guard on the actual offset (no inner edge shorter than 20 % of its outer edge or reversed); min_thickness floor; strict mode",
     "why": "a uniform offset folds where the surface curves toward the offset side tighter than the thickness (2B.2.3 helmet: 833 self-intersections); "
            "an edge-difference curvature estimate is fooled by short edges and a quadric fit smooths a 3 mm roll, so the final check is measured"},
    {"area": "resources", "change": "foundry.resources.guard: Foundry-owned heavy jobs check system free memory / CPU and wait or decline",
     "why": "shared machine; Foundry never inspects or touches other processes"},
]


def _js(o):
    if isinstance(o, (np.floating, np.integer)):
        return o.item()
    if isinstance(o, np.ndarray):
        return o.tolist()
    return str(o)


def _rel(p: Path) -> str:
    try:
        return Path(p).resolve().relative_to(ROOT).as_posix()
    except ValueError:
        return Path(p).name


def _tri(m: PolyMesh) -> PolyMesh:
    from .phase2b23 import _tri_mesh
    return _tri_mesh(m)


def _weld(meshes: list, tol: float = 1e-6) -> PolyMesh:
    from .cage import _orient_consistent
    V, F, T, off = [], [], [], 0
    for m in meshes:
        V.append(m.verts)
        F += [tuple(int(i) + off for i in f) for f in m.faces]
        T += list(m.face_tags)
        off += len(m.verts)
    V = np.vstack(V)
    key = np.round(V / tol).astype(np.int64)
    _, first, inv = np.unique(key, axis=0, return_index=True, return_inverse=True)
    inv = inv.reshape(-1)
    F2 = [tuple(int(inv[i]) for i in f) for f in F]
    F2 = [f for f in F2 if len(set(f)) == len(f)]
    return _orient_consistent(PolyMesh(V[first], F2, {}, {}, None, T).compact())


def _topology(m: PolyMesh) -> dict:
    ef = m.edge_faces()
    tm = _tri(m)
    return {"faces": len(m.faces), "triangles": len(tm.faces), "vertices": len(m.verts),
            "boundary_edges": sum(1 for v in ef.values() if len(v) == 1), "non_manifold_edges": sum(1 for v in ef.values() if len(v) > 2),
            "boundary_loops": len(m.boundary_loops()), "euler_characteristic": NW.euler_characteristic(m),
            "quality_triangulated": VV.quality(tm), "self_intersections": VV.self_intersections(tm)["hits"]}


def _poly_dist(P: np.ndarray, Q: np.ndarray, closed: bool = True, chunk: int = 2000) -> np.ndarray:
    """Distance from points P to the polyline Q (closed by default)."""
    A = Q
    B = np.roll(Q, -1, 0) if closed else Q[1:]
    A = A if closed else Q[:-1]
    d = B - A
    L2 = np.maximum((d * d).sum(1), 1e-30)
    out = np.empty(len(P))
    for s in range(0, len(P), chunk):
        p = P[s:s + chunk, None, :]
        t = np.clip(((p - A[None]) * d[None]).sum(2) / L2[None], 0, 1)
        c = A[None] + t[..., None] * d[None]
        out[s:s + chunk] = np.sqrt(((p - c) ** 2).sum(2).min(1))
    return out


# ============================================================================ B: cabin roof

def load_cabin_spec(path: Path = CABIN_SPEC) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def cabin_network(spec: dict):
    """Eight ring patches (four faces + four rounded pillar strips) fitted to the spec's sampled
    construction grids, joined end to end along u (G1), open at the belt (v0) and roof (v1)."""
    R = spec["construction"]["ring"]
    order = spec["construction"]["ring_order"]
    fit = spec["construction"].get("fit") or {}  # optional (V3): control counts per segment kind; 2B.2.4 defaults unchanged
    pats = []
    for seg in order:
        S = np.asarray(R[seg]["grid"])
        nu, nv = fit.get("corner" if seg.startswith("corner") else "face", (9 if seg.startswith("corner") else 18, 12))
        pats.append(N.fit_grid(S, np.linspace(0, 1, S.shape[0]), np.linspace(0, 1, S.shape[1]), nu, nv, 3, name=seg))
    J = [{"a": order[k], "a_edge": "u1", "b": order[(k + 1) % len(order)], "b_edge": "u0", "continuity": "G1"} for k in range(len(order))]
    net = NW.build(pats, J, open_edges=[[s, e] for s in order for e in ("v0", "v1")])
    raw = [{"join": j["join"], "gap_m": j["gap_max_m"], "normal_jump_max_deg": j["normal_jump_max_deg"]} for j in net.meta["joins"]]
    net = NW.enforce_g1(net, free_span=0)
    return net, raw


def _opening(g: dict) -> dict:
    return {"name": g["name"], "outline_3d": g["outline_3d"], "depth": g["flange_depth"], "through": True,
            "draft_deg": g["draft_deg"], "entry_radius": g["entry_radius"]}


def cabin_build(spec: dict) -> dict:
    t0 = time.perf_counter()
    b = spec["budget"]
    net, raw = cabin_network(spec)
    gl = {g["name"]: g for g in spec["glazing"]}
    groups = []
    for g in spec["glazing"]:
        groups.append({"patches": g["face"].split("+"), "openings": [_opening(g)]})
    ring = NW.tessellate(net, b["max_edge_m"], b["max_angle_deg"], groups=groups, trim_max_edge=b["trim_max_edge_m"], tag="cabin")
    t_ring = time.perf_counter() - t0
    top = NW.boundary_loop_xyz(ring, "top")
    L = ring.verts[top]
    roof = NW.crown_surface(L.tolist(), spec["construction"]["roof_crown_point"], controls=[12, 12], name="roof")
    cap = NW.fill_loop(roof, L.tolist(), b["max_edge_m"], b["max_angle_deg"], tag="roof")
    M = _weld([ring, cap])
    return {"net": net, "raw_joins": raw, "ring": ring, "roof": roof, "cap": cap, "mesh": M, "glazing": gl,
            "time_s": round(time.perf_counter() - t0, 2), "ring_time_s": round(t_ring, 2)}


def closed_variant(spec: dict, net) -> dict:
    """C11: the same network without openings, with the roof cap and a floor cap at the belt."""
    b = spec["budget"]
    ring = NW.tessellate(net, b["max_edge_m"], b["max_angle_deg"], tag="cabin")
    top = ring.verts[NW.boundary_loop_xyz(ring, "top")]
    bot = ring.verts[NW.boundary_loop_xyz(ring, "bottom")]
    roof = NW.crown_surface(top.tolist(), spec["construction"]["roof_crown_point"], controls=[12, 12], name="roof")
    floor = NW.crown_surface(bot.tolist(), None, controls=[6, 6], name="floor")
    caps = [NW.fill_loop(roof, top.tolist(), b["max_edge_m"], b["max_angle_deg"], tag="roof"),
            NW.fill_loop(floor, bot.tolist(), b["max_edge_m"], b["max_angle_deg"], tag="floor")]
    M = _weld([ring] + caps)
    return {"mesh": M, "roof_fit": roof.fit_report, "floor_fit": floor.fit_report, "fill": [c.meta["fill"] for c in caps]}


def _seam_angles(M: PolyMesh, a_pred, b_pred) -> dict:
    """Face-normal angle across every edge shared by a face of group a and a face of group b."""
    fn = M.face_normals()
    ang = []
    for e, fs in M.edge_faces().items():
        if len(fs) != 2:
            continue
        ta, tb = M.face_tags[fs[0]], M.face_tags[fs[1]]
        if (a_pred(ta) and b_pred(tb)) or (a_pred(tb) and b_pred(ta)):
            ang.append(float(np.degrees(np.arccos(np.clip(fn[fs[0]] @ fn[fs[1]], -1, 1)))))
    if not ang:
        return {"edges": 0}
    a = np.sort(ang)
    return {"edges": len(a), "max_deg": round(float(a[-1]), 3), "p95_deg": round(float(a[int(0.95 * (len(a) - 1))]), 3),
            "median_deg": round(float(np.median(a)), 3)}


def cabin_measure(spec: dict, cb: dict, closed: dict, shell: PolyMesh) -> dict:
    M, ring = cb["mesh"], cb["ring"]
    res = {"topology_open": _topology(M), "build_s": cb["time_s"]}
    res["g1_joins"] = {"raw": cb["raw_joins"], "after_enforce_g1": [{"join": j["join"], "gap_m": j["gap_max_m"], "normal_jump_max_deg": j["normal_jump_max_deg"],
                                                                     "normal_jump_p95_deg": j.get("normal_jump_p95_deg")} for j in cb["net"].meta["joins"]],
                       "label": "measured on the evaluated network along each join (G1 = aligned cross-boundary tangents; no G2 claim)"}
    res["roof_seam"] = dict(_seam_angles(M, lambda t: t.startswith("roof"), lambda t: not t.startswith("roof")),
                            design="designed G0 seam: separate roof panel meets the cabin ring (covered by a seal / drip moulding); angle reported, not claimed G1")
    res["roof_fit"] = cb["roof"].fit_report
    res["roof_fill"] = cb["cap"].meta["fill"]
    res["openings"] = cb["ring"].meta.get("openings")
    res["network_sampling"] = cb["ring"].meta.get("network")
    contracts = []
    by = {c["id"]: c for c in spec["contracts"]}
    # C7 belt seat: lower boundary vs the spec belt loop, both directions
    c = by["C7_belt_seat"]
    loops = M.boundary_loops()
    belt = min(loops, key=lambda lp: float(M.verts[list(lp)][:, 2].mean()))
    Pm = M.verts[list(belt)]
    Q = np.asarray(spec["belt_loop"])
    d1 = _poly_dist(Pm, Q)
    d2 = _poly_dist(Q, Pm)
    g = float(max(d1.max(), d2.max()))
    contracts.append({"id": c["id"], "status": "pass" if g <= c["max_gap_m"] else "fail", "max_gap_mm": round(g * 1000, 4),
                      "mesh_to_spec_max_mm": round(float(d1.max()) * 1000, 4), "spec_to_mesh_max_mm": round(float(d2.max()) * 1000, 4),
                      "samples": [len(Pm), len(Q)], "reason": c["reason"]})
    # C8 glazing: outline on the mesh (independent nearest-surface distance) + flange depth (meta) + flange-end distance from the outline
    c = by["C8_glazing_flange"]
    tg = TriGrid(M.verts, M.triangles())
    om = {o["name"]: o for o in (res["openings"] or [])}
    rows = []
    others = [lp for lp in loops if lp is not belt]
    for name, g_ in cb["glazing"].items():
        O = np.asarray(g_["outline_3d"])
        dist = tg.nearest(O)[2]
        lp = min(others, key=lambda lp: float(np.median(_poly_dist(M.verts[list(lp)], O))))
        fl = _poly_dist(M.verts[list(lp)], O)
        meta = om.get(name, {})
        ok = dist.max() <= c["outline_max_m"] and meta.get("depth_m", 0) >= c["min_flange_depth_m"] and fl.min() >= c["min_flange_depth_m"]
        rows.append({"opening": name, "status": "pass" if ok else "fail", "outline_to_mesh_max_mm": round(float(dist.max()) * 1000, 4),
                     "trim_rim_error_max_mm": round(meta.get("trim_max_error_m", float("nan")) * 1000, 4), "flange_depth_mm": round(meta.get("depth_m", 0) * 1000, 3),
                     "flange_end_to_outline_min_mm": round(float(fl.min()) * 1000, 3), "spans_patch_seams": g_.get("spans_seams", 0)})
    contracts.append({"id": c["id"], "status": "pass" if all(r["status"] == "pass" for r in rows) else "fail", "openings": rows, "reason": c["reason"]})
    # C9 head clearance to the inner shell (nearest-surface distance from dense ellipsoid samples)
    c = by["C9_head_clearance"]
    hp = spec["head_proxy"]
    u = np.random.default_rng(7).normal(size=(20000, 3))
    u /= np.linalg.norm(u, axis=1, keepdims=True)
    E = np.asarray(hp["centre"]) + u * np.asarray(hp["radii"])
    inner = [f for f, t in zip(shell.faces, shell.face_tags) if t.endswith("_inner")]
    im = PolyMesh(shell.verts, inner)
    di = TriGrid(im.verts, im.triangles()).nearest(E)[2]
    contracts.append({"id": c["id"], "status": "pass" if di.min() >= c["min_m"] else "fail", "min_clearance_mm": round(float(di.min()) * 1000, 2),
                      "samples": len(E), "note": "nearest-surface distance from 20 000 ellipsoid surface samples to the inner shell faces; "
                                                  "head proxy position as authored in the spec", "reason": c["reason"]})
    # C10 shell
    c = by["C10_shell"]
    st = _topology(shell)
    sm = shell.meta["shell"]
    ok = sm["min_m"] >= c["min_m"] - 1e-9 and st["self_intersections"] == 0 and st["boundary_edges"] == 0 and st["quality_triangulated"]["needles"] == 0
    contracts.append({"id": c["id"], "status": "pass" if ok else "fail", "shell": sm, "topology": st,
                      "note": "nominal 2.5 mm; thinned locally (never below 1.5 mm) where the 3 mm glazing entry rolls / pillar curvature require it; "
                              "meets_requested_thickness is false for the thinned fraction (reported, not hidden)", "reason": c["reason"]})
    # C11 closed variant
    c = by["C11_closed_variant"]
    ct = _topology(closed["mesh"])
    ok = ct["boundary_edges"] == 0 and ct["non_manifold_edges"] == 0 and ct["euler_characteristic"] == c["euler_characteristic"] and ct["self_intersections"] == 0
    contracts.append({"id": c["id"], "status": "pass" if ok else "fail", "topology": ct, "roof_fit": closed["roof_fit"], "floor_fit": closed["floor_fit"],
                      "reason": c["reason"]})
    res["contracts"] = contracts
    # held-out validation curves against the untrimmed surfaces (closed variant: no openings)
    tgc = TriGrid(closed["mesh"].verts, closed["mesh"].triangles())
    val = {}
    for name, pts in spec["validation"].items():
        d = tgc.nearest(np.asarray(pts))[2]
        val[name] = {"points": len(pts), "max_mm": round(float(d.max()) * 1000, 3), "rms_mm": round(float(np.sqrt((d * d).mean())) * 1000, 3)}
    res["validation_deviation"] = dict(val, label="held-out analytic curves vs the network surfaces (closed variant: same patches, roof cap; no openings)")
    return res


# ============================================================================ C: Lane B helmet shell

def helmet_status(shell_meta: dict, topo: dict) -> str:
    """Benchmark verdict worded from the measurements (never a fixed sentence)."""
    probs = []
    if not shell_meta["meets_requested_thickness"]:
        probs.append(f"the requested {shell_meta['requested_m'] * 1000:.1f} mm wall is not held everywhere "
                     f"({shell_meta['thinned_vertices']} vertices thinned, min {shell_meta['min_m'] * 1000:.2f} mm)")
    if topo["self_intersections"]:
        probs.append(f"{topo['self_intersections']} self-intersection hits remain in the shell")
    if topo["quality_triangulated"]["needles"]:
        probs.append(f"{topo['quality_triangulated']['needles']} needle triangles")
    if topo["boundary_edges"]:
        probs.append(f"{topo['boundary_edges']} open boundary edges")
    if not probs:
        return "valid: the requested wall is met everywhere, closed, with no self-intersection or needles"
    return "invalid: " + "; ".join(probs) + "; the helmet benchmark stays INVALID against its spec"


def helmet_shell(budget: dict) -> dict:
    from . import phase2b23 as P23
    from .recipe import run as run_recipe
    from .subd import evaluate
    spec = P23.load_spec()
    cs = spec["components"]["helmet"]
    rec = P23.recipe_b(cs, "helmet", budget)
    steps = []
    for st in rec["steps"]:
        if st["op"] in ("cage.solidify", "subd.evaluate"):
            break
        steps.append(st)
    last = steps[-1]["id"]
    t0 = time.perf_counter()
    r = run_recipe(dict(rec, steps=steps, outputs={"open": "$" + last}))
    if not r["ok"]:
        return {"ok": False, "error": r["error"]}
    cage = r["outputs"]["open"]
    lim = evaluate(cage, budget["subd_levels"])
    c = lim.verts.mean(0)
    if float(((lim.verts - c) * lim.vertex_normals()).sum(1).mean()) < 0:
        lim = PolyMesh(lim.verts, [f[::-1] for f in lim.faces], {}, {}, None, lim.face_tags)
    thick = 0.004
    out = {"ok": True, "requested_thickness_m": thick, "evaluator": "foundry.modeling.subd (numpy Catmull-Clark limit, level %d)" % budget["subd_levels"],
           "limit_surface": {"faces": len(lim.faces), "boundary_loops": len(lim.boundary_loops())}}
    try:
        SH.shell(lim, thick, "inside", "strict")
        out["strict"] = {"ok": True}
    except Exception as ex:  # noqa: BLE001
        out["strict"] = {"ok": False, "error": str(ex)[:300]}
    sh = SH.shell(lim, thick, "inside", "clamp")
    t = _topology(sh)
    out.update(shell=sh.meta["shell"], topology=t, time_s=round(time.perf_counter() - t0, 1),
               baseline_2b23={"op": "cage.solidify (uniform 4 mm on the cage)", "self_intersections": 833})
    meets = sh.meta["shell"]["meets_requested_thickness"] and t["self_intersections"] == 0 and t["quality_triangulated"]["needles"] == 0 and t["boundary_edges"] == 0
    out["benchmark_status"] = helmet_status(sh.meta["shell"], t)
    out["_mesh"] = sh
    return out


# ============================================================================ D: handle clearance

def handle_clearance(budget: dict) -> dict:
    from . import phase2b23 as P23
    rev = json.loads(DOOR_REV.read_text(encoding="utf-8"))
    cs = rev["component"]
    c = rev["contract"]
    out = {"revision": _rel(DOOR_REV), "changed": rev["changed"], "prospective": rev["prospective_calculation"], "contract": c, "lanes": {}}
    for lane in ("C", "B"):
        b = P23.build(cs, "door", lane, budget)
        if not b["ok"]:
            out["lanes"][lane] = {"built": False, "error": b.get("error") or b.get("limitation")}
            continue
        m = P23.measure(cs, lane, b["mesh"], b["base"], b["meta"])
        rr = m["recesses"].get(c["opening"], {})
        mres = rr.get("measured")
        ok = bool(mres) and mres["min_mm"] / 1000 >= c["min_depth_m"] and mres["floor_width_mm"] / 1000 >= c["min_floor_width_m"]
        out["lanes"][lane] = {"built": True, "status": "pass" if ok else "fail", "depth_min_mm": mres and mres["min_mm"],
                              "floor_width_mm": mres and mres["floor_width_mm"], "self_intersections": m["self_intersections"]["hits"],
                              "quality": m["quality"], "lane_meta": rr.get("lane_meta"), "build_s": b["time_s"]}
    out["baseline_2b23"] = {"C": {"floor_width_mm": 21.54, "status": "fail"}, "note": "2B.2.3 Lane C measurement with the 45 mm outline (historical, unchanged)"}
    return out


# ============================================================================ A: trim before / after

def _load_before() -> dict:
    out = {}
    if not TRIM_BEFORE.exists():
        return out
    z = np.load(TRIM_BEFORE, allow_pickle=False)
    for case in ("intake_conform", "door_conform"):
        fl = z[f"{case}_fl"]
        fi = z[f"{case}_fi"]
        F, k = [], 0
        for n_ in fl:
            F.append(tuple(int(i) for i in fi[k:k + n_]))
            k += n_
        out[case] = PolyMesh(z[f"{case}_v"], F, {}, {}, None, [str(t) for t in z[f"{case}_tags"]])
    return out


def trim_evidence(budget: dict) -> dict:
    from .phase2b23 import trim_before_after
    now = trim_before_after(budget)
    before = _load_before()
    res = {}
    for comp in ("intake", "door"):
        band, conf = now.get(f"{comp}_band", {}), now.get(f"{comp}_conform", {})
        row = {"camera": band.get("camera")}
        for label, d in (("legacy_band", band), ("after_2b24", conf)):
            if d.get("ok"):
                row[label] = {"mesh": d["mesh"], "faces": d["faces"], "quality": d["quality"], "self_intersections": d["self_intersections"],
                              "shading_normal_error": d["shading_normal_error"], "trims": d["mesh"].meta.get("trims")}
        if f"{comp}_conform" in before:
            bm = before[f"{comp}_conform"]
            tm = _tri(bm)
            row["before_2b23"] = {"mesh": bm, "faces": len(bm.faces), "quality": VV.quality(tm), "self_intersections": VV.self_intersections(tm)["hits"],
                                  "source": _rel(TRIM_BEFORE) + " (conform meshes generated by the 2B.2.3 commit b5cce4a)"}
        res[comp] = row
    return res


# ============================================================================ E: evaluator provenance

def evaluator_provenance() -> dict:
    p23 = ROOT / "benchmarks/v2/phase2b23/independent_benchmark.json"
    sub = json.loads(p23.read_text(encoding="utf-8")).get("subd_cross_check", {}) if p23.exists() else {}
    rows = []
    for k, v in (sub.get("cages") or {}).items():
        parity = v["max_rel_to_size"] <= 1e-5
        rows.append({"asset": k, "produced_by": "foundry.modeling.subd (numpy Catmull-Clark core)", "cross_check": "Blender 5.3 Subdivision Surface (OpenSubdiv), level %d" % sub.get("levels", 3),
                     "max_dist_m": v["max_dist_m"], "creased_edges": v["creased_edges"], "parity": "proven for this cage" if parity else "NOT proven",
                     "authoritative_evaluator": "either (parity measured)" if parity else "Blender/OpenSubdiv (numpy result not accepted for this asset)",
                     "accepted_asset": False if k in ("fascia_B", "helmet_B") else None})
    return {"policy": "Where numpy-vs-OpenSubdiv parity is not measured within 1e-5 x part size, Blender/OpenSubdiv is the authoritative evaluator and "
                      "the asset records which evaluator produced it. Fractional-crease parity (P2B23_SUBD_FRACTIONAL_CREASE) and the fascia mismatch "
                      "(P2B23_SUBD_MISMATCH_FASCIA) stay open; the invalid Lane B fascia and helmet are not accepted assets.",
            "source": _rel(p23), "assets": rows,
            "phase2b24_assets": [{"asset": "cabin_roof (Lane C)", "produced_by": "B-spline network tessellation (no subdivision)", "subdivision": "none"},
                                 {"asset": "helmet_B shell study", "produced_by": "foundry.modeling.subd limit (parity measured 1e-7 for helmet_B cage in 2B.2.3) + mesh.shell",
                                  "subdivision": "numpy core; Blender parity measured for this cage"}]}


# ============================================================================ run

def _cabin_cams():
    return {"cabin": [[[-1.75, -2.05, 1.05], [0.95, 0.0, 0.17], 45], [[3.55, 2.05, 1.15], [0.95, 0.0, 0.17], 45], [[0.95, -3.4, 0.25], [0.95, 0.0, 0.2], 40]],
            "close": [[[0.30, -1.05, 0.30], [0.62, -0.64, 0.12], 55], [[2.35, 0.95, 0.75], [1.68, 0.40, 0.22], 55]]}


def run(out: Path = OUT, renders: bool = True, skip: tuple = (), blender: str | None = None) -> dict:
    import psutil
    from .blender_adapter import Bundle, find_blender, run as run_blender
    from .nurbs import control_net_mesh
    out.mkdir(parents=True, exist_ok=True)
    t_all = time.perf_counter()
    spec = load_cabin_spec()
    p23 = json.loads((ROOT / "references/phase2b23/independent_benchmark_spec.json").read_text(encoding="utf-8"))
    budget = p23["budgets"]
    s = {"schema": "aaa-foundry/phase2b24-readiness/1", "cabin_spec": _rel(CABIN_SPEC),
         "labels": {"measured": "computed from generated geometry or Blender re-import in this run",
                    "construction": "guaranteed by how an op builds geometry (stated, not measured)"},
         "continuity_note": "Join continuity numbers are measured on evaluated surfaces / delivered triangles. G1 means aligned cross-boundary "
                            "tangents within the measured angle; no G2 or Class-A claim is made.",
         "machine": {"platform": platform.platform(), "cpu_count": os.cpu_count(), "python": platform.python_version(),
                     "ram_gb": round(psutil.virtual_memory().total / 2 ** 30, 1)},
         "engine_changes": ENGINE_CHANGES}
    bundle = Bundle()
    # ---- B cabin
    t0 = time.perf_counter()
    cb = cabin_build(spec)
    sh = SH.shell(cb["mesh"], spec["budget"]["shell_thickness_m"], "inside", "clamp", 0.8, spec["budget"]["shell_min_thickness_m"])
    closed = closed_variant(spec, cb["net"])
    s["cabin"] = cabin_measure(spec, cb, closed, sh)
    s["cabin"]["total_s"] = round(time.perf_counter() - t0, 1)
    print("[phase2b24] cabin", json.dumps([(c["id"], c["status"]) for c in s["cabin"]["contracts"]]), flush=True)
    cams = _cabin_cams()
    bundle.add_mesh("cabin", cb["mesh"], creases=False)
    bundle.add_mesh("cabin_shell", sh, creases=False)
    bundle.add_mesh("cabin_closed", closed["mesh"], creases=False)
    nets = []
    for name, p in cb["net"].patches.items():
        bundle.add_mesh(f"cabin_net_{name}", control_net_mesh(p), creases=False)
        nets.append(f"cabin_net_{name}")
    if renders:
        bundle.tasks.append({"type": "render", "name": "cabin", "items": [{"key": "cabin"}], "cages": [{"key": k} for k in nets], "camera": cams["cabin"],
                             "kinds": ["clay", "wire", "zebra", "cage"], "res": [1400, 1000]})
        bundle.tasks.append({"type": "render", "name": "cabin_close", "items": [{"key": "cabin"}], "cages": [], "camera": cams["close"],
                             "kinds": ["clay", "wire", "zebra"], "res": [1200, 900]})
        bundle.tasks.append({"type": "render", "name": "cabin_shell", "items": [{"key": "cabin_shell"}], "cages": [], "camera": cams["close"][:1],
                             "kinds": ["clay", "wire"], "res": [1200, 900]})
    bundle.tasks.append({"type": "export", "name": "cabin_roof", "items": [{"key": "cabin_shell"}], "formats": ["glb", "fbx"],
                         "reimport_render": {"camera": cams["cabin"][:1], "res": [1000, 720]} if renders else None})
    # ---- A trim
    if "trim" not in skip:
        te = trim_evidence(budget)
        s["trim_before_after"] = {}
        for comp, row in te.items():
            s["trim_before_after"][comp] = {k: ({kk: vv for kk, vv in v.items() if kk != "mesh"} if isinstance(v, dict) else v) for k, v in row.items() if k != "camera"}
            for label in ("before_2b23", "after_2b24", "legacy_band"):
                if label in row:
                    key = f"trim_{comp}_{label}"
                    bundle.add_mesh(key, row[label]["mesh"], creases=False)
                    if renders and row.get("camera"):
                        bundle.tasks.append({"type": "render", "name": key, "items": [{"key": key}], "cages": [], "camera": row["camera"],
                                             "kinds": ["clay", "wire", "zebra"], "res": [1000, 750]})
        print("[phase2b24] trim", json.dumps({c: {k: v.get("quality") for k, v in r.items() if isinstance(v, dict)} for c, r in s["trim_before_after"].items()}), flush=True)
    # ---- C helmet
    if "helmet" not in skip:
        hs = helmet_shell(budget)
        hm = hs.pop("_mesh", None)
        s["helmet_shell"] = hs
        print("[phase2b24] helmet", hs.get("benchmark_status"), flush=True)
        if hm is not None:
            bundle.add_mesh("helmet_shell", hm, creases=False)
            if renders:
                bundle.tasks.append({"type": "render", "name": "helmet_shell", "items": [{"key": "helmet_shell"}], "cages": [], "camera": p23["cameras"]["helmet"],
                                     "kinds": ["clay", "wire"], "res": [1000, 750]})
    # ---- D handle
    if "handle" not in skip:
        s["handle_clearance"] = handle_clearance(budget)
        print("[phase2b24] handle", json.dumps({k: v.get("status") for k, v in s["handle_clearance"]["lanes"].items()}), flush=True)
    # ---- E provenance
    s["evaluator_provenance"] = evaluator_provenance()
    s["python_peak_rss_mb"] = round(getattr(psutil.Process().memory_info(), "peak_wset", psutil.Process().memory_info().rss) / 2 ** 20, 1)
    bl = blender or find_blender()
    if bl:
        from ..resources import KNOWN_PEAKS_GB, guard
        g = guard("phase2b24 blender batch", KNOWN_PEAKS_GB["blender_render_batch"], wait_s=600)
        if g["ok"]:
            r = run_blender(bundle, out / "renders", bl)
            s["blender"] = {"ok": r["ok"], "seconds": r.get("seconds"), "error": r.get("error")}
            if r["ok"]:
                s["exports"] = r["result"]["exports"]
                s["renders"] = r["result"]["renders"]
        else:
            s["blender"] = {"ok": False, "deferred": g["reason"]}
    else:
        s["blender"] = {"ok": False, "error": "Blender not found"}
    s["total_s"] = round(time.perf_counter() - t_all, 1)
    (out / "readiness.json").write_text(json.dumps(s, indent=1, default=_js) + "\n", encoding="utf-8")
    return s


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Phase 2B.2.4 remediation evidence and readiness checkpoint")
    ap.add_argument("--out", default=str(OUT))
    ap.add_argument("--no-renders", action="store_true")
    ap.add_argument("--skip", default="", help="comma list of trim,helmet,handle")
    ap.add_argument("--wait", type=float, default=0.0)
    a = ap.parse_args(argv)
    from ..resources import guard
    g = guard("phase2b24 readiness", 2.5, wait_s=a.wait)
    if not g["ok"]:
        print(json.dumps(g))
        return 3
    s = run(Path(a.out), renders=not a.no_renders, skip=tuple(x for x in a.skip.split(",") if x))
    print(json.dumps({"total_s": s["total_s"], "blender": s.get("blender")}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
