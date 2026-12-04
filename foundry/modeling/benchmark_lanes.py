"""The three construction methods of the component benchmark.

* Lane A (current procedural method): the Phase 2B.2.1 surfacing library, unchanged - patch
  layout over the analytic base, sculpt-field displacement, ``recessed_opening``.
* Lane B (feature-driven subdivision): a JSON recipe of contract ops - cage rows placed on the
  feature lines, creases on designed lines, controlled openings / returns, limit-surface fit,
  Catmull-Clark level 3.
* Lane C (hybrid precision surfaces): a JSON recipe - B-spline patches through feature-aligned
  section curves, patches split (C0) at designed creases with shared boundaries, exact trims with
  tangent rolls / returns / drafted recesses, curvature-adaptive tessellation.

Lanes B and C never evaluate the intent field densely: they sample it only at their construction
points (listed in the recipe), so the surface between is their own.
"""

from __future__ import annotations

import math
import time

import numpy as np

from . import benchmark_design as D
from .lane_a import from_panel
from .mesh import PolyMesh
from .recipe import run as run_recipe


# ======================================================================================= lane A
def lane_a(comp: str, c: dict, edit: dict | None = None) -> dict:
    from ..automotive.layout import Layout
    from ..automotive.surfacing import examples as X
    from ..automotive.surfacing.openings import recessed_opening
    from ..automotive.surfacing.refine import feature_grid
    t0 = time.perf_counter()
    e = edit or {}
    parts = {}
    info = {}
    if comp == "fender":
        r = X.fender_panel(side=1, fuel_door=False, haunch_height=0.024 + e.get("delta_height", 0.0))
        parts["fender"] = from_panel(r["design"], "fender")
        info = {"layout_nodes": len(r["layout"].points), "patches": len(r["layout"].patches), "sculpt_features": len(r["sculpt"].features)}
    elif comp == "door":
        rise = 0.04 + e.get("delta_z_rear", 0.0) / c["base"]["height"]
        r = X.door_panel(crease_rise=rise)
        parts["door"] = from_panel(r["design"], "door")
        o = r["openings"]["void:handle"]
        parts["handle_walls"] = PolyMesh(o["walls"][0], [tuple(f) for f in np.asarray(o["walls"][1]).tolist()], face_tags=["handle_wall"] * len(o["walls"][1]))
        parts["handle_floor"] = PolyMesh(o["floor"][0], [tuple(f) for f in np.asarray(o["floor"][1]).tolist()], face_tags=["handle_floor"] * len(o["floor"][1]))
        info = {"layout_nodes": len(r["layout"].points), "patches": len(r["layout"].patches), "sculpt_features": len(r["sculpt"].features)}
    elif comp == "hood":
        F, sc = D.intent("hood", c, {"power_bulge": {"height": 0.016 + e.get("delta_height", 0.0)}})
        Fs = lambda a, b: F(b, a)  # noqa: E731  (library convention: rows along u)
        L = Layout("hood", Fs)
        b = 0.025
        cu = (0.14, 0.86)
        feature_grid(L, "h", [0.0, 0.22, 0.38, 1.0], [0.0, cu[0] - b, cu[0], cu[0] + b, 0.22, 0.33, 0.67, 0.78, cu[1] - b, cu[1], cu[1] + b, 1.0],
                     "hood", voids={}, target=0.014, tags={"bottom": "panel", "top": "panel", "left": "panel", "right": "panel"})
        pm = {p.label: p for p in L.mesh()}["hood"]
        parts["hood"] = from_panel(pm, "hood")
        info = {"layout_nodes": len(L.points), "patches": len(L.patches), "sculpt_features": len(sc.features)}
    elif comp == "intake":
        F, sc = D.intent("intake", c)
        L = Layout("intake", F)
        q = np.asarray(c["outline_uv"], float)  # q0 bottom-front, q1 bottom-rear, q2 top-rear, q3 top-front
        P = L.point
        for nm, uv in (("b00", (0, 0)), ("b10", (1, 0)), ("b11", (1, 1)), ("b01", (0, 1))):
            P(nm, *uv)
        for k in range(4):
            P(f"q{k}", *q[k])
        P("bq0", q[0][0], 0.0)
        P("bq1", q[1][0], 0.0)
        P("tq3", q[3][0], 1.0)
        P("tq2", q[2][0], 1.0)
        P("lq0", 0.0, q[0][1])
        P("lq3", 0.0, q[3][1])
        P("rq1", 1.0, q[1][1])
        P("rq2", 1.0, q[2][1])
        tg = 0.012
        L.patch("c00", ["b00", "bq0"], ["bq0", "q0"], ["lq0", "q0"], ["b00", "lq0"], "intake", tg)
        L.patch("c10", ["bq0", "bq1"], ["bq1", "q1"], ["q0", "q1"], ["bq0", "q0"], "intake", tg)
        L.patch("c20", ["bq1", "b10"], ["b10", "rq1"], ["q1", "rq1"], ["bq1", "q1"], "intake", tg)
        L.patch("c01", ["lq0", "q0"], ["q0", "q3"], ["lq3", "q3"], ["lq0", "lq3"], "intake", tg)
        L.patch("c11", ["q0", "q1"], ["q1", "q2"], ["q3", "q2"], ["q0", "q3"], "void:intake", tg)
        L.patch("c21", ["q1", "rq1"], ["rq1", "rq2"], ["q2", "rq2"], ["q1", "q2"], "intake", tg)
        L.patch("c02", ["lq3", "q3"], ["q3", "tq3"], ["b01", "tq3"], ["lq3", "b01"], "intake", tg)
        L.patch("c12", ["q3", "q2"], ["q2", "tq2"], ["tq3", "tq2"], ["q3", "tq3"], "intake", tg)
        L.patch("c22", ["q2", "rq2"], ["rq2", "b11"], ["tq2", "b11"], ["q2", "tq2"], "intake", tg)
        pms = {p.label: p for p in L.mesh()}
        parts["intake"] = from_panel(pms["intake"], "intake")
        depth = c["recess"]["depth"] + e.get("delta_depth", 0.0)
        ap = pms["void:intake"]
        o = recessed_opening(ap.verts, ap.faces, depth=depth, entry_radius=c["recess"]["entry_radius"], draft=math.tan(math.radians(c["recess"]["draft_deg"])))
        parts["intake_walls"] = PolyMesh(o["walls"][0], [tuple(f) for f in np.asarray(o["walls"][1]).tolist()], face_tags=["intake_wall"] * len(o["walls"][1]))
        parts["intake_floor"] = PolyMesh(o["floor"][0], [tuple(f) for f in np.asarray(o["floor"][1]).tolist()], face_tags=["intake_floor"] * len(o["floor"][1]))
        info = {"layout_nodes": len(L.points), "patches": len(L.patches), "sculpt_features": len(sc.features),
                "note": "the library's openings are layout cells: the raked outline is approximated by a straight-edged quad (no corner radii)"}
    for m in parts.values():
        m.meta["lane"] = "A"
    return {"lane": "A", "parts": parts, "cage": None, "nets": [], "recipe": None, "time_s": round(time.perf_counter() - t0, 3), "control": info}


# ======================================================================================= lane B
def _rows_from_stations(F, us, stations: dict):
    """rows[j][i] = F(u_i, v_j(u_i)); stations: {name: callable(u) or float} (ordered)."""
    names = list(stations)
    rows, uv = [], []
    for nm in names:
        s = stations[nm]
        v = np.array([s(u) if callable(s) else s for u in us], float)
        rows.append(F(np.asarray(us, float), v).tolist())
        uv.append(np.stack([us, v], 1))
    return names, rows, np.vstack(uv)


def recipe_b(comp: str, c: dict) -> tuple[dict, dict]:
    """Returns (recipe, context). Context carries the design-shape callable ``$shape``."""
    F, _ = D.intent(comp, c)
    ctx = {"shape": F}
    steps = []
    if comp == "fender":
        b, a = c["base"], c["arch"]
        th = math.acos((b["z0"] - a["center_z"]) / a["radius"])
        inner = D.arch_uv(c, a["radius"], np.linspace(-th, th, 121))
        inner[0, 1] = inner[-1, 1] = 0.0
        outer = np.array([[0.0, 0.0], [0.0, 1.0], [1.0, 1.0], [1.0, 0.0]])
        steps += [
            {"id": "cage0", "op": "cage.radial_band", "args": {"inner_uv": inner.tolist(), "outer_uv": outer.tolist(), "columns": 21,
                                                              "row_fracs": [0.0, 0.035, 0.09, 0.2, 0.36, 0.55, 0.77, 1.0],
                                                              "row_names": ["arch", "lip", "lip_out", "haunch_low", "haunch", "upper", "upper2", "border"],
                                                              "breaks": [[0.25, 1 / 3], [0.75, 2 / 3]], "shape": "$shape", "tag": "fender"}},
            {"id": "cage0o", "op": "cage.orient", "args": {"mesh": "$cage0", "outward": [0, 1, 0]}},
            {"id": "arch_path", "op": "cage.row_path", "args": {"mesh": "$cage0o", "row": "arch"}},
            {"id": "cage1", "op": "cage.extrude_boundary", "args": {"mesh": "$cage0o", "path": "$arch_path", "offset": [0.0, -a["return_depth"], 0.0],
                                                                   "segments": 2, "name": "ret"}},
            {"id": "cage2", "op": "cage.crease", "args": {"mesh": "$cage1", "path": "$arch_path", "sharpness": 2.0}},
            {"id": "cage", "op": "cage.fit_surface", "args": {"mesh": "$cage2", "shape": "$shape", "levels": 3, "smooth": 0.02, "fit_tags": ["fender"]}},
            {"id": "surface", "op": "subd.evaluate", "args": {"mesh": "$cage", "levels": 3}},
        ]
    elif comp == "door":
        cv = D.crease_v(c)
        h = c["handle"]
        us = [0.0, 0.15, 0.3, 0.45, h["u0"], 0.65, 0.7, 0.75, h["u1"], 0.9, 1.0]
        st = {"bottom": 0.0, "rocker_lo": 0.11, "rocker": 0.16, "rocker_hi": 0.21, "scallop_lo": lambda u: cv(u) - 0.21,
              "scallop": lambda u: cv(u) - 0.1, "crease_lo": lambda u: cv(u) - 0.03, "crease": lambda u: cv(u),
              "crease_hi": lambda u: cv(u) + 0.035, "handle_lo": lambda u: cv(u) + h["dv0"], "handle_mid": lambda u: cv(u) + 0.5 * (h["dv0"] + h["dv1"]),
              "handle_hi": lambda u: cv(u) + h["dv1"], "shoulder": 0.87, "top": 1.0}
        names, rows, uv = _rows_from_stations(F, us, st)
        hu0, hu1 = h["u0"] + 0.004, h["u1"] - 0.004
        hl = lambda u: cv(u) + h["dv0"] + 0.003  # noqa: E731
        hh = lambda u: cv(u) + h["dv1"] - 0.003  # noqa: E731
        outline = D.rounded_outline_metric([(hu0, hl(hu0)), (hu1, hl(hu1)), (hu1, hh(hu1)), (hu0, hh(hu0))], D.handle_corner_radius_m(c),
                                           (c["base"]["length"], c["base"]["height"]), per_corner=6)
        steps += [
            {"id": "cage0", "op": "cage.from_rows", "args": {"rows": rows, "row_names": names, "tag": "door"}},
            {"id": "uv", "op": "cage.set_uv", "args": {"mesh": "$cage0", "uv": uv.tolist()}},
            {"id": "uvo", "op": "cage.orient", "args": {"mesh": "$uv", "outward": [0, 1, 0]}},
            {"id": "crease_path", "op": "cage.row_path", "args": {"mesh": "$uvo", "row": "crease"}},
            {"id": "cage1", "op": "cage.crease", "args": {"mesh": "$uvo", "path": "$crease_path", "sharpness": 3.0}},
            {"id": "cage2", "op": "cage.open", "args": {"mesh": "$cage1", "shape": "$shape", "outline_uv": outline.tolist(), "depth": h["depth"],
                                                        "draft_deg": 6.0, "lip": 0.004, "name": "handle", "crease_rim": 2.0}},
            {"id": "cage", "op": "cage.fit_surface", "args": {"mesh": "$cage2", "shape": "$shape", "levels": 3, "smooth": 0.02, "fit_tags": ["door"]}},
            {"id": "surface", "op": "subd.evaluate", "args": {"mesh": "$cage", "levels": 3}},
        ]
    elif comp == "hood":
        cu = [f["u"] for f in c["features"] if f["type"] == "crease_u"]
        us = [0.0, 0.05, 0.1, cu[0], 0.18, 0.26, 0.34, 0.42, 0.5, 0.58, 0.66, 0.74, 0.82, cu[1], 0.9, 0.95, 1.0]
        vs = [0.0, 0.12, 0.25, 0.38, 0.5, 0.58, 0.66, 0.78, 0.9, 1.0]
        st = {f"x{j}": v for j, v in enumerate(vs)}
        names, rows, uv = _rows_from_stations(F, us, st)
        ci = [us.index(x) for x in cu]
        steps += [
            {"id": "cage0", "op": "cage.from_rows", "args": {"rows": rows, "row_names": names, "tag": "hood"}},
            {"id": "uv", "op": "cage.set_uv", "args": {"mesh": "$cage0", "uv": uv.tolist()}},
            {"id": "uvo", "op": "cage.orient", "args": {"mesh": "$uv", "outward": [0, 0, 1]}},
            {"id": "c1", "op": "cage.crease", "args": {"mesh": "$uvo", "path": [f"{n}@{ci[0]}" for n in names], "sharpness": 3.0}},
            {"id": "c2", "op": "cage.crease", "args": {"mesh": "$c1", "path": [f"{n}@{ci[1]}" for n in names], "sharpness": 3.0}},
            {"id": "cage", "op": "cage.fit_surface", "args": {"mesh": "$c2", "shape": "$shape", "levels": 3, "smooth": 0.02}},
            {"id": "surface", "op": "subd.evaluate", "args": {"mesh": "$cage", "levels": 3}},
        ]
    elif comp == "intake":
        us = [0.0, 0.1, 0.16, 0.22, 0.28, 0.34, 0.4, 0.46, 0.52, 0.58, 0.64, 0.7, 0.78, 0.86, 1.0]
        vs = [0.0, 0.15, 0.28, 0.36, 0.42, 0.48, 0.55, 0.62, 0.68, 0.74, 0.82, 0.9, 1.0]
        names, rows, uv = _rows_from_stations(F, us, {f"z{j}": v for j, v in enumerate(vs)})
        outline = D.rounded_outline(c["outline_uv"], c["corner_radius_uv"])
        r = c["recess"]
        steps += [
            {"id": "cage0", "op": "cage.from_rows", "args": {"rows": rows, "row_names": names, "tag": "intake"}},
            {"id": "uv", "op": "cage.set_uv", "args": {"mesh": "$cage0", "uv": uv.tolist()}},
            {"id": "uvo", "op": "cage.orient", "args": {"mesh": "$uv", "outward": [0, 1, 0]}},
            {"id": "cage1", "op": "cage.open", "args": {"mesh": "$uvo", "shape": "$shape", "outline_uv": outline.tolist(), "depth": "${depth}",
                                                        "draft_deg": r["draft_deg"], "lip": r["entry_radius"], "name": "intake", "crease_rim": 2.0}},
            {"id": "cage", "op": "cage.fit_surface", "args": {"mesh": "$cage1", "shape": "$shape", "levels": 3, "smooth": 0.02, "fit_tags": ["intake"]}},
            {"id": "surface", "op": "subd.evaluate", "args": {"mesh": "$cage", "levels": 3}},
        ]
    params = {"depth": c["recess"]["depth"]} if comp == "intake" else {}
    rec = {"schema": "aaa-foundry/modeling-recipe/1", "recipe": f"benchmark_{comp}_laneB", "units": "m", "params": params, "steps": steps,
           "outputs": {"surface": "$surface", "cage": "$cage"}, "context": {"shape": f"design intent of '{comp}' (benchmark_design.intent)"}}
    return rec, ctx


def _rounded_quad_uv(corners, r):
    return D.rounded_outline(corners, r, per_corner=6)


def lane_b(comp: str, c: dict, edit: dict | None = None, recipe_only: bool = False) -> dict:
    t0 = time.perf_counter()
    rec, ctx = recipe_b(comp, c)
    if edit and comp == "intake":
        res = run_recipe(rec, {"depth": c["recess"]["depth"] + edit["delta_depth"]}, ctx)
    else:
        res = run_recipe(rec, None, ctx)
    if not res["ok"]:
        raise RuntimeError(f"lane B recipe failed: {res['failed_step']} {res['error']}")
    cage = res["outputs"]["cage"]
    surf = res["outputs"]["surface"]
    edit_info = None
    if edit and comp != "intake":
        cage, edit_info = _edit_cage(comp, c, cage, edit)
        from .subd import evaluate
        surf = evaluate(cage, 3)
    surf.meta["lane"] = "B"
    return {"lane": "B", "parts": {comp: surf}, "cage": cage, "nets": [], "recipe": rec, "log": res["log"],
            "time_s": round(time.perf_counter() - t0, 3), "edit": edit_info,
            "control": {"cage_vertices": len(cage.verts), "cage_faces": len(cage.faces), "creased_edges": sum(1 for s in cage.creases.values() if s > 0)}}


def _edit_cage(comp, c, cage, edit):
    from .cage import move, offset_rows
    F, _ = D.intent(comp, c)
    if comp == "door":
        # raise the shoulder-line band (crease_lo .. handle_hi rows, plus the handle recess built
        # inside it) with a linear ramp along the door: 0 at the front, delta at the rear. The
        # opening removed some row vertices, so the band is selected by construction uv, not by row
        # landmarks.
        from .cage import set_positions
        cv = D.crease_v(c)
        h = c["handle"]
        n0 = len(cage.uv) if cage.uv is not None else 0
        u = cage.verts[:, 0] / c["base"]["length"]
        sel = np.zeros(len(cage.verts), bool)
        if n0:
            uu, vv = cage.uv[:, 0], cage.uv[:, 1]
            sel[:n0] = (vv >= cv(uu) - 0.031) & (vv <= cv(uu) + h["dv1"] + 0.001)
        hv = [i for k, i in cage.landmarks.items() if k.startswith("handle_wall") or k.startswith("handle_floor") or k.startswith("handle_rim")]
        sel[hv] = True
        idx = np.nonzero(sel)[0]
        P = cage.verts[idx] + np.outer(np.clip(u[idx], 0, 1), [0, 0, edit["delta_z_rear"]])
        out = set_positions(cage, {int(i): p for i, p in zip(idx, P.tolist())})
        return out, {"op": "cage.set_positions (shoulder band, linear ramp)", "inputs_changed": 1, "vertices_moved": int(len(idx))}
    p = F(*edit["probe_uv"])
    d = np.linalg.norm(cage.verts - p, axis=1)
    near = [int(i) for i in np.argsort(d)[:1]]
    delta = [0, edit["delta_height"], 0] if comp == "fender" else [0, 0, edit["delta_height"]]
    radius = 0.30 if comp == "fender" else 0.32
    out = move(cage, near, delta, radius)
    return out, {"op": "cage.move", "inputs_changed": 1, "vertices_moved": out.meta["last_edit"]["moved_vertices"]}


# ======================================================================================= lane C
def recipe_c(comp: str, c: dict) -> tuple[dict, dict]:
    F, _ = D.intent(comp, c)
    steps = []
    if comp == "fender":
        n_s, n_p = 27, 26
        us = np.linspace(0, 1, n_s)
        vv = np.linspace(0, 1, n_p)
        secs = [F(np.full(n_p, u), vv).tolist() for u in us]
        b, a = c["base"], c["arch"]
        th = math.acos((b["z0"] - a["center_z"]) / a["radius"])
        arch = D.arch_uv(c, a["radius"], np.linspace(-th - 0.05, th + 0.05, 120))
        outline = np.vstack([arch, [[arch[-1, 0], -0.2], [arch[0, 0], -0.2]]])
        outline_p = outline[:, ::-1]  # patch uv = (v, u)
        steps += [
            {"id": "patch", "op": "nurbs.from_sections", "args": {"sections": secs, "samples": n_p, "degree": 3, "name": "fender",
                                                                 "u_params": vv.tolist(), "v_params": us.tolist()}},
            {"id": "surface", "op": "nurbs.trimmed_return", "args": {"surface": "$patch", "outline_uv": outline_p.tolist(), "roll_radius": a["roll_radius"],
                                                                     "return_depth": a["return_depth"], "max_edge": 0.012, "max_angle_deg": 3.0, "tag": "fender"}},
        ]
        nets = ["$patch"]
    elif comp == "door":
        cv = D.crease_v(c)
        h = c["handle"]
        n_s = 15
        us = np.linspace(0, 1, n_s)
        nl, nu_ = 18, 14
        lo = [F(np.full(nl, u), np.linspace(0, cv(u), nl)).tolist() for u in us]
        up = [F(np.full(nu_, u), np.linspace(cv(u), 1, nu_)).tolist() for u in us]
        # shared samples along the door length, locally denser across the handle (both patches use them: conforming seam)
        vs = _dense_window(_shared_samples(0.012), h["u0"], h["u1"], 0.006 / c["base"]["length"])
        # handle outline in the upper patch's (u_p, v_p) = ((v - c(u)) / (1 - c(u)), u)
        hu0, hu1 = h["u0"], h["u1"]
        quad = []
        for (uu, dv) in ((hu0, h["dv0"]), (hu1, h["dv0"]), (hu1, h["dv1"]), (hu0, h["dv1"])):
            quad.append(((dv) / (1 - cv(uu)), uu))
        # corners in (u_p, v_p): order must be counter-clockwise in that plane; corner radius in metres
        # (u_p spans (1 - c(u)) * H metres, v_p spans L)
        outline = D.rounded_outline_metric(quad[::-1], D.handle_corner_radius_m(c), ((1 - cv(0.7)) * c["base"]["height"], c["base"]["length"]))
        steps += [
            {"id": "lower", "op": "nurbs.from_sections", "args": {"sections": lo, "samples": nl, "name": "door_lower",
                                                                 "u_params": np.linspace(0, 1, nl).tolist(), "v_params": us.tolist()}},
            {"id": "upper", "op": "nurbs.from_sections", "args": {"sections": up, "samples": nu_, "name": "door_upper",
                                                                 "u_params": np.linspace(0, 1, nu_).tolist(), "v_params": us.tolist()}},
            {"id": "m_lower", "op": "nurbs.tessellate", "args": {"surface": "$lower", "max_edge": 0.012, "max_angle_deg": 3.0, "v_samples": vs, "tag": "door_lower"}},
            {"id": "m_upper", "op": "nurbs.trimmed_recess", "args": {"surface": "$upper", "outline_uv": outline.tolist(), "depth": h["depth"], "draft_deg": 6.0,
                                                                     "entry_radius": 0.004, "max_edge": 0.012, "max_angle_deg": 3.0, "v_samples": vs, "tag": "door_upper",
                                                                     "trim_max_edge": 0.006, "trim": "band"}},
            {"id": "surface", "op": "mesh.join", "args": {"meshes": ["$m_lower", "$m_upper"], "weld_tol": 1e-6}},
        ]
        nets = ["$lower", "$upper"]
    elif comp == "hood":
        cu = [f["u"] for f in c["features"] if f["type"] == "crease_u"]
        n_s = 15
        vs_ = np.linspace(0, 1, n_s)
        seg = [(0.0, cu[0], 8), (cu[0], cu[1], 26), (cu[1], 1.0, 8)]
        steps_p, nets = [], []
        vsamp = _shared_samples(0.014)
        for k, (u0, u1, n) in enumerate(seg):
            secs = [F(np.linspace(u0, u1, n), np.full(n, v)).tolist() for v in vs_]
            nm = ["side_R", "centre", "side_L"][k]
            steps_p.append({"id": nm, "op": "nurbs.from_sections", "args": {"sections": secs, "samples": n, "name": f"hood_{nm}",
                                                                             "u_params": np.linspace(0, 1, n).tolist(), "v_params": vs_.tolist()}})
            steps_p.append({"id": f"m_{nm}", "op": "nurbs.tessellate", "args": {"surface": f"${nm}", "max_edge": 0.014, "max_angle_deg": 3.0,
                                                                                 "v_samples": vsamp, "tag": f"hood_{nm}"}})
            nets.append(f"${nm}")
        steps += steps_p + [{"id": "surface", "op": "mesh.join", "args": {"meshes": ["$m_side_R", "$m_centre", "$m_side_L"], "weld_tol": 1e-6}}]
    elif comp == "intake":
        n_s, n_p = 15, 16
        us = np.linspace(0, 1, n_s)
        vv = np.linspace(0, 1, n_p)
        secs = [F(np.full(n_p, u), vv).tolist() for u in us]
        outline = D.rounded_outline(c["outline_uv"], c["corner_radius_uv"])[:, ::-1][::-1]
        r = c["recess"]
        steps += [
            {"id": "patch", "op": "nurbs.from_sections", "args": {"sections": secs, "samples": n_p, "name": "intake",
                                                                 "u_params": vv.tolist(), "v_params": us.tolist()}},
            {"id": "surface", "op": "nurbs.trimmed_recess", "args": {"surface": "$patch", "outline_uv": outline.tolist(), "depth": "${depth}",
                                                                     "draft_deg": r["draft_deg"], "entry_radius": r["entry_radius"], "max_edge": 0.012,
                                                                     "max_angle_deg": 3.0, "tag": "intake", "trim_max_edge": 0.009, "trim": "band"}},
        ]
        nets = ["$patch"]
    params = {"depth": c["recess"]["depth"]} if comp == "intake" else {}
    rec = {"schema": "aaa-foundry/modeling-recipe/1", "recipe": f"benchmark_{comp}_laneC", "units": "m", "params": params, "steps": steps,
           "outputs": {"surface": "$surface", "nets": nets}}
    return rec, {}


def _dense_window(samples, a: float, b: float, step: float, margin: float = 0.25) -> list:
    """Insert parameters so spacing within [a, b] (widened by margin of its span) is <= step."""
    s = np.asarray(samples, float)
    w = (b - a) * margin
    lo, hi = max(0.0, a - w), min(1.0, b + w)
    extra = np.linspace(lo, hi, int(math.ceil((hi - lo) / step)) + 1)
    keep = s[(s < lo - 1e-9) | (s > hi + 1e-9)]
    return np.unique(np.round(np.concatenate([keep, extra]), 12)).tolist()


def _shared_samples(max_edge: float) -> list:
    """Shared parameter samples across patches along the common direction (conforming seams)."""
    n = max(int(math.ceil(1.0 / max_edge * 0.9)), 8)
    return np.linspace(0, 1, n + 1).tolist()


def lane_c(comp: str, c: dict, edit: dict | None = None) -> dict:
    t0 = time.perf_counter()
    rec, ctx = recipe_c(comp, c)
    edit_info = None
    if edit and comp != "intake":
        rec, edit_info = _edit_recipe_c(comp, c, rec, edit)
    over = {"depth": c["recess"]["depth"] + edit["delta_depth"]} if (edit and comp == "intake") else None
    res = run_recipe(rec, over, ctx)
    if not res["ok"]:
        raise RuntimeError(f"lane C recipe failed: {res['failed_step']} {res['error']}")
    surf = res["outputs"]["surface"]
    surf.meta["lane"] = "C"
    nets = res["outputs"]["nets"]
    return {"lane": "C", "parts": {comp: surf}, "cage": None, "nets": nets, "recipe": rec, "log": res["log"],
            "time_s": round(time.perf_counter() - t0, 3), "edit": edit_info,
            "control": {"patches": len(nets), "control_points": int(sum(n.P.shape[0] * n.P.shape[1] for n in nets)),
                        "degrees": sorted({(n.pu, n.pv) for n in nets})}}


def _edit_recipe_c(comp, c, rec, edit):
    """Lane C edits move control points of the patches (nurbs.move_controls steps inserted after
    each patch construction) - a direct control-net edit, not a rebuild from a new intent."""
    F, _ = D.intent(comp, c)
    rec = {**rec, "steps": list(rec["steps"])}
    patch_ids = [s["id"] for s in rec["steps"] if s["op"] == "nurbs.from_sections"]
    new_steps = []
    for s in rec["steps"]:
        new_steps.append(s)
        if s["id"] in patch_ids:
            if comp == "door":
                arg = {"surface": f"${s['id']}", "center": F(0.5, D.crease_v(c)(0.5)).tolist(), "radius": 0.07, "delta": [0, 0, edit["delta_z_rear"]],
                       "ramp_axis": 0, "ramp_range": [0.0, c["base"]["length"]], "falloff_axis": 2}
            else:
                p = F(*edit["probe_uv"]).tolist()
                arg = {"surface": f"${s['id']}", "center": p, "radius": 0.30 if comp == "fender" else 0.32,
                       "delta": [0, edit["delta_height"], 0] if comp == "fender" else [0, 0, edit["delta_height"]]}
            new_steps.append({"id": s["id"] + "_e", "op": "nurbs.move_controls", "args": arg})
    # downstream references to the patch ids now point to the edited patches
    ren = {f"${pid}": f"${pid}_e" for pid in patch_ids}
    fixed = []
    for s in new_steps:
        if s["op"] != "nurbs.move_controls":
            s = {**s, "args": {k: (ren.get(v, v) if isinstance(v, str) else v) for k, v in s["args"].items()}}
        fixed.append(s)
    rec["steps"] = fixed
    rec["outputs"] = {**rec["outputs"], "nets": [ren.get(n, n) for n in rec["outputs"]["nets"]]}
    return rec, {"op": "nurbs.move_controls", "inputs_changed": 1, "patches_edited": len(patch_ids)}


LANES = {"A": lane_a, "B": lane_b, "C": lane_c}
