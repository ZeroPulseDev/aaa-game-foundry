"""Kestrel GT V3 exterior (Phase 2B.3) - built from the independent V3 design spec with reusable ops.

Routing (spec -> lanes):
  Lane C  body panels (fascias, fenders, doors, quarters, hood, decklid) as B-spline patches fitted to the
          spec's sampled grids, joined G1 across shut lines (network.build / enforce_g1), tessellated per
          panel with trimmed openings (grille, intakes, lamp housings, diffuser, door handle), then
          mesh.panel_edge (3.5 mm gap, rolled return flange); greenhouse = the Phase 2B.2.4 cabin
          network (ring + crowned roof + glazing openings) seated on the authored belt loop; glazing
          and lamp lenses = network.crown_surface + network.fill_loop on the opening outlines.
  Lane B  mirror housings (cage rows -> Catmull-Clark limit).
  Lane A  wheels, tyres, brake discs, calipers (automotive.parts), grille slats, intake slats, lamp
          projectors / light guides, splitter, diffuser strakes, exhaust tips, arch liners, floor.
  Lane E  assembly: component hierarchy, wheel spin / steer pivots, hinge axes, provenance, contracts.

    python -m foundry.automotive.kestrel_v3 [--no-renders]
"""
from __future__ import annotations

import argparse
import json
import math
import os
import time
from pathlib import Path

import numpy as np

from ..modeling import interface as IF
from ..modeling import network as NW
from ..modeling import radial as RA
from ..modeling import nurbs as N
from ..modeling import shell as SH
from ..modeling import validate as VV
from ..modeling.mesh import PolyMesh
from . import parts as P
from .assemble import Component

ROOT = Path(__file__).resolve().parents[2]
SPEC = ROOT / "references/phase2b3/kestrel_gt_v3/design_spec.json"
OUT = ROOT / "benchmarks/v2/phase2b3"
WORK = ROOT / "workspace/phase2b3"

BUDGET = {"max_edge_m": 0.030, "max_angle_deg": 4.0, "trim_max_edge_m": 0.008}
CTRL = {"side": (44, 16), "fascia": (40, 16), "top": (22, 22), "top_trimmed": (26, 22), "side_trimmed": (60, 16)}  # ring patches share v counts (G1 joins)


def load_spec(path: Path = SPEC) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


class SpecShim:
    """The small DesignSpec surface automotive.stance needs (wheel centres, tyres, arches, package)."""

    class _T:
        def __init__(self, t):
            self.width = t["width"]
            self.rim_radius = t["rim_in"] * 0.0254 / 2
            self.radius = self.rim_radius + t["width"] * t["aspect"]

    def __init__(self, spec):
        self.data = spec
        self.pk = spec["package"]
        self.tire_f, self.tire_r = self._T(spec["tires"]["front"]), self._T(spec["tires"]["rear"])
        d = spec["tires"]["static_deflection"]
        self.axle_z_f, self.axle_z_r = self.tire_f.radius - d, self.tire_r.radius - d

    def wheel_centres(self):
        pk = self.pk
        return {"FL": np.array([pk["front_axle_x"], pk["track_front"] / 2, self.axle_z_f]),
                "FR": np.array([pk["front_axle_x"], -pk["track_front"] / 2, self.axle_z_f]),
                "RL": np.array([pk["rear_axle_x"], pk["track_rear"] / 2, self.axle_z_r]),
                "RR": np.array([pk["rear_axle_x"], -pk["track_rear"] / 2, self.axle_z_r])}

    def arch(self, front):
        a = self.data["wheel_arches"]["front" if front else "rear"]
        return a["cx"], a["cz"], a["r"]


def comp(name, cat, mat, m: PolyMesh, **meta) -> Component:
    return Component(name, cat, mat, np.asarray(m.verts, float), [tuple(int(i) for i in f) for f in m.faces], meta)


def comp_vf(name, cat, mat, vf, **meta) -> Component:
    v, f = vf
    return Component(name, cat, mat, np.asarray(v, float), [tuple(int(i) for i in q) for q in f], meta)


def _mirror_grid(G):
    G = np.asarray(G, float)[::-1].copy()
    G[..., 1] *= -1
    return G


# ================================================================================ Lane C body

def body_patches(spec):
    pats, kinds = {}, {}
    for name, p in spec["panels"].items():
        G = np.asarray(p["grid"], float)
        if p["kind"] == "top":
            G = G[:, ::-1]  # outward (+z) orientation
        nu, nv = CTRL[p["kind"]]
        nu = min(nu, G.shape[0] - 6)  # never more controls than the samples support
        u, v = np.linspace(0, 1, G.shape[0]), np.linspace(0, 1, G.shape[1])
        pats[name] = N.fit_grid(G, u, v, nu, nv, 3, name=name)
        kinds[name] = p["kind"]
        if p.get("mirror"):
            rn = name[:-2] + "_R"
            pats[rn] = N.fit_grid(_mirror_grid(G), u, v, nu, nv, 3, name=rn)
            kinds[rn] = p["kind"]
    return pats, kinds


def body_network(pats):
    J = [("fascia_front", "u1", "fender_L", "u0"), ("fender_L", "u1", "door_L", "u0"), ("door_L", "u1", "quarter_L", "u0"),
         ("quarter_L", "u1", "fascia_rear", "u0"), ("fascia_rear", "u1", "quarter_R", "u0"), ("quarter_R", "u1", "door_R", "u0"),
         ("door_R", "u1", "fender_R", "u0"), ("fender_R", "u1", "fascia_front", "u0")]
    ring = ["fascia_front", "fender_L", "door_L", "quarter_L", "fascia_rear", "quarter_R", "door_R", "fender_R"]
    joins = [{"a": a, "a_edge": ae, "b": b, "b_edge": be, "continuity": "G1"} for a, ae, b, be in J]
    net = NW.build([pats[k] for k in ring], joins, open_edges=[[k, e] for k in ring for e in ("v0", "v1")])
    raw = [{"join": j["join"], "gap_m": j["gap_max_m"], "normal_jump_max_deg": j["normal_jump_max_deg"]} for j in net.meta["joins"]]
    net = NW.enforce_g1(net, free_span=0)
    return net, raw


def _mirror_pts(pts):
    q = np.asarray(pts, float).copy()
    q[:, 1] *= -1
    return q[::-1]


def _handle_outline(f, surf):
    cx, cz = f["outline_x_z_centre"]
    w, h = f["size"]
    r = f["corner_radius"]
    pts = []
    cs = [(cx + w / 2 - r, cz - h / 2 + r, -90), (cx + w / 2 - r, cz + h / 2 - r, 0), (cx - w / 2 + r, cz + h / 2 - r, 90), (cx - w / 2 + r, cz - h / 2 + r, 180)]
    for k, (a, b, a0) in enumerate(cs):
        for i in range(20):
            t = math.radians(a0 + 90 * i / 20)
            pts.append((a + r * math.cos(t), b + r * math.sin(t)))
        na, nb = cs[(k + 1) % 4][:2]
        t1 = math.radians(a0 + 90)
        p0 = (a + r * math.cos(t1), b + r * math.sin(t1))
        p1 = (na + r * math.cos(t1), nb + r * math.sin(t1))
        for i in range(1, 12):
            pts.append((p0[0] + (p1[0] - p0[0]) * i / 12, p0[1] + (p1[1] - p0[1]) * i / 12))
    xz = np.array(pts)
    # project onto the door surface along y: solve S(u,v).xz = (x,z) by Gauss-Newton (exact, no sample jitter)
    from foundry.modeling.trim import frame, project_points
    seed = np.stack([xz[:, 0], np.full(len(xz), float(surf.points(np.array([[0.5, 0.5]]))[0, 1])), xz[:, 1]], 1)
    uv, _ = project_points(surf, seed)
    for _ in range(30):
        P, Su, Sv, _n = frame(surf, uv)
        r = xz - P[:, [0, 2]]
        J = np.stack([Su[:, [0, 2]], Sv[:, [0, 2]]], 2)
        step = np.linalg.solve(J + 1e-12 * np.eye(2), r[..., None])[..., 0]
        uv = np.clip(uv + step, 0.0, 1.0)
        if np.abs(step).max() < 1e-13:
            break
    P = frame(surf, uv)[0]
    assert np.abs(P[:, [0, 2]] - xz).max() < 1e-6, "handle outline is off the door surface"
    return P


def panel_openings(spec, pats):
    """Opening dicts per panel from the spec features (left features mirrored to the right)."""
    ops = {}
    for name, f in spec["features"].items():
        panel = f["panel"]
        base = {"depth": f["depth"], "draft_deg": f["draft_deg"], "entry_radius": f["entry_radius"], "through": f["kind"] == "through"}
        if f.get("floor_radius"):
            base.update(floor_radius=f["floor_radius"], floor_rows=3)
        if name.startswith("door_handle"):
            for side in ("L", "R"):
                pn = f"door_{side}"
                ol = _handle_outline(f, pats["door_L"])
                if side == "R":
                    ol = _mirror_pts(ol)
                ops.setdefault(pn, []).append(dict(base, name=f"door_handle_{side}", outline_3d=ol.tolist()))
            continue
        ol = np.asarray(f["outline_3d"], float)
        b_l = dict(base, draw_direction=list(f["draw_direction"])) if f.get("draw_direction") else base
        ops.setdefault(panel, []).append(dict(b_l, name=name, outline_3d=ol.tolist()))
        if name.endswith("_L"):
            b_r = dict(base, draw_direction=[f["draw_direction"][0], -f["draw_direction"][1], f["draw_direction"][2]]) if f.get("draw_direction") else base
            ops[panel].append(dict(b_r, name=name[:-2] + "_R", outline_3d=_mirror_pts(ol).tolist()))
    return ops


def panel_outline(spec, name):
    """Authored trim loop of a trimmed panel (right-hand panels mirror the left loop), or None."""
    p = spec["panels"].get(name)
    if p is not None:
        return p.get("outline_3d")
    if name.endswith("_R") and name[:-2] + "_L" in spec["panels"]:
        ol = spec["panels"][name[:-2] + "_L"].get("outline_3d")
        return None if ol is None else _mirror_pts(ol)[::-1].tolist()
    return None


def tessellate_panel(net, name, openings, outline=None):
    if outline is not None:  # trimmed design-surface panel: the boundary is exactly the authored shut-line loop
        return NW.fill_loop(net.patches[name], outline, BUDGET["max_edge_m"], BUDGET["max_angle_deg"], tag=name)
    sub = NW.PatchNetwork({name: net.patches[name]}, [], [[name, e] for e in ("u0", "u1", "v0", "v1")], {})
    groups = [{"patches": [name], "openings": openings}] if openings else []
    return NW.tessellate(sub, BUDGET["max_edge_m"], BUDGET["max_angle_deg"], groups=groups, trim_max_edge=BUDGET["trim_max_edge_m"], tag=name)


def _outer_loop_index(m):
    loops = m.boundary_loops()
    per = [np.linalg.norm(np.diff(m.verts[lp + lp[:1]], axis=0), axis=1).sum() for lp in loops]
    return int(np.argmax(per)), loops


# ================================================================================ greenhouse

def cabin_adapter(spec):
    c = spec["cabin"]
    return {"construction": {"ring": c["ring"], "ring_order": c["params"]["ring_order"], "roof_crown_point": c["roof_crown_point"],
                             # denser ring controls: the 2B.2.4 defaults (9 / 18 x 12) leave the belt row 2.0 mm off the loop
                             "fit": {"corner": [15, 16], "face": [36, 16]}},
            "glazing": c["glazing"], "budget": dict(BUDGET, trim_max_edge_m=0.010), "belt_loop": c["belt_loop"]}


def _fit_axis(loop):
    Q = np.asarray(loop) - np.mean(loop, 0)
    n = np.linalg.svd(Q, full_matrices=False)[2][-1]
    return "xyz"[int(np.argmax(np.abs(n)))], n


def pane(loop, inward, name, tag, controls=(10, 10)):
    """Glass / lens pane: crowned surface through the loop pushed `inward` along the loop's mean normal, filled."""
    L = np.asarray(loop, float)
    ax, n = _fit_axis(L)
    c = L.mean(0)
    if np.dot(n, c - np.array([0.0, 0.0, 0.55])) < 0:
        n = -n
    Lp = L - n * inward
    s = NW.crown_surface(Lp.tolist(), None, axis=ax, controls=list(controls), name=name)
    m = NW.fill_loop(s, Lp.tolist(), 0.02, 4.0, tag=tag)
    fill = m.meta["fill"]
    if float(np.mean(m.face_normals() @ n)) < 0:  # orient outward; keep the fill report
        m = PolyMesh(m.verts, [f[::-1] for f in m.faces], face_tags=m.face_tags, meta=dict(m.meta))
    return m, {"axis": ax, "fit": s.fit_report, "fill": fill}


# ================================================================================ Lane A / B parts

def lamp_contents(host, outline, draw, depth, name, la, surface_tag, lens=None):
    """Lamp internals placed from the real pocket (interface.seat_loop on the host fascia): a light-guide tube
    (radial.sweep, closed path) `la["guide_depth_frac"]` x depth down the draw direction with
    `la["guide_wall_clearance_m"]` surface clearance to the pocket walls, and two projectors (radial.revolve)
    on the draw axis. Returns parts and the seating report."""
    D = np.asarray(draw, float) / np.linalg.norm(draw)
    out, rep = [], {}
    r_tube = la["guide_radius_m"]
    G, rg = IF.seat_loop_points(host, outline, depth * la["guide_depth_frac"], r_tube + la["guide_wall_clearance_m"], D,
                                surface_tag=surface_tag, smooth=20)
    G = G[:: max(1, len(G) // 180)]
    sec = np.stack([r_tube * np.cos(np.linspace(0, 2 * np.pi, 12, endpoint=False)), r_tube * np.sin(np.linspace(0, 2 * np.pi, 12, endpoint=False))], 1)
    v, f, sw = RA.sweep_vf(G, sec, closed_path=True, up=D)
    out.append((f"{name}_light_guide", "lamp", "lens", (v, f)))
    rep["light_guide"] = {"seat": rg, "sweep": sw}
    if la.get("projectors"):
        O = np.asarray(outline, float)
        c = O.mean(0)
        Q = O - c
        Q = Q - np.outer(Q @ D, D)
        ax = np.linalg.svd(Q, full_matrices=False)[2][0]
        span = float(np.ptp(Q @ ax))
        base = c + D * float(np.max((O - c) @ D))  # outline's outermost station along the draw axis
        for k, off in enumerate((-0.18, 0.18)):
            pc = base + ax * span * off - D * depth * la["projector_depth_frac"]
            prof = np.array([[0.0, 0.0], [0.020, 0.0], [0.022, 0.012], [0.018, 0.026], [0.0, 0.030]])
            ref = np.cross(D, [0, 0, 1.0]) if abs(D[2]) < 0.9 else np.array([1.0, 0, 0])
            v, f, rr = RA.revolve_vf(prof, 32, pc, D, ref / np.linalg.norm(ref))
            shift = 0.0
            if lens is not None:  # set back along the draw axis until the face is the nominal gap behind the real lens
                gl = IF.TriGrid.of(lens, 0.02)
                for _ in range(12):
                    dl, _ = gl.nearest(v, radius=0.08)
                    gap = float(dl.min())
                    crossing = len(VV.cross_hits(PolyMesh(v, f), lens)) > 0
                    if not crossing and abs(gap - la["projector_lens_gap_m"]) < 5e-4:
                        break
                    step = la["projector_lens_gap_m"] - gap + (0.030 if crossing else 0.0)  # < 0 moves it forward again
                    v = v - D * step
                    shift += step
                rr["lens_gap_m"] = float(gl.nearest(v, radius=0.08)[0].min())
            rr["set_back_m"] = shift
            out.append((f"{name}_projector_{k}", "lamp", "chrome", (v, f)))
            rep[f"projector_{k}"] = rr
    return out, rep


def mirror_parts(spec):
    """Lane B: mirror housing from a cage of elliptic rings (Catmull-Clark limit) + stalk, on each door's front-top corner."""
    from ..modeling.cage import from_rows
    from ..modeling.subd import evaluate
    # explicit housing rings in the mirror's local frame (x forward, y outboard, z up)
    rows = []
    for x, a, b in [(0.030, 0.004, 0.003), (0.022, 0.060, 0.036), (0.000, 0.085, 0.050), (-0.040, 0.090, 0.054), (-0.070, 0.082, 0.050), (-0.078, 0.070, 0.044)]:
        th = np.linspace(0, 2 * np.pi, 16, endpoint=False)
        rows.append(np.stack([np.full(16, x), 0.10 + a * np.cos(th), b * np.sin(th)], 1))
    from ..modeling.cage import cap as cage_cap
    names = [f"r{i}" for i in range(len(rows))]
    cage = cage_cap(cage_cap(from_rows(rows, row_names=names, closed_u=True, tag="mirror"), names[0]), names[-1])
    lim = evaluate(cage, 2)
    out = []
    belt = np.asarray(spec["cabin"]["belt_loop"])
    x0 = spec["seams"]["door_f"] - 0.12
    for side in (1, -1):
        cand = belt[(np.sign(belt[:, 1]) == side)]
        k = int(np.argmin(np.abs(cand[:, 0] - x0)))
        base = cand[k] + np.array([0.0, 0.0, 0.03])
        V = lim.verts.copy()
        V[:, 1] *= side
        V = V + base
        F = [tuple(f) if side > 0 else tuple(f[::-1]) for f in lim.faces]
        out.append(Component(f"mirror_housing_{'L' if side > 0 else 'R'}", "trim", "paint", V, F, {"lane": "B", "evaluator": "foundry.modeling.subd level 2"}))
        dz = spec.get("assembly", {}).get("mirror", {}).get("stalk_z_offset_m", -0.005)
        sv, sf = P.box(base + np.array([-0.04, side * 0.045, dz]), (0.05, 0.13, 0.014))  # root 20 mm into the greenhouse base
        out.append(Component(f"mirror_stalk_{'L' if side > 0 else 'R'}", "trim", "satin_black", sv, [tuple(q) for q in sf], {"lane": "A"}))
    return out


def slats(host: PolyMesh, outline, draw, n, back, name, embed=0.002, thick=0.004, chord=0.022):
    """Horizontal slats across a through duct (interface.span_aperture on the real duct walls, ends embedded
    `embed` = a bonded joint of declared depth), swept with radial.sweep and capped."""
    paths, rep = IF.span_aperture_paths(host, outline, draw, [(k + 1) / (n + 1) for k in range(n)], back, embed, 24)
    sec = np.array([[-thick / 2, -chord / 2], [thick / 2, -chord / 2], [thick / 2, chord / 2], [-thick / 2, chord / 2]])
    out = []
    for k, path in enumerate(paths):
        v, f, _ = RA.sweep_vf(path, sec, closed_path=False, up=np.array([0, 0, 1.0]), caps=True)
        out.append((f"{name}_slat_{k}", "trim", "satin_black", (v, f)))
    return out, rep


def splitter(fascia_bottom: np.ndarray, sp):
    """Front splitter: a thin ribbon following the fascia's bottom edge, protruding forward."""
    B = np.asarray(fascia_bottom, float)
    B = B[np.argsort(B[:, 1])]
    c = np.array([1.34, 0.0])
    path = []
    for p in B[:: max(1, len(B) // 60)]:
        d = p[:2] - c
        d /= np.linalg.norm(d)
        path.append([p[0] + d[0] * sp["protrusion_m"] * 0.5, p[1] + d[1] * sp["protrusion_m"] * 0.2, sp["lip_z"] - sp["thickness_m"] / 2])
    sec = np.array([[-0.05, -sp["thickness_m"] / 2], [sp["protrusion_m"], -sp["thickness_m"] / 2], [sp["protrusion_m"], sp["thickness_m"] / 2], [-0.05, sp["thickness_m"] / 2]])
    return P.sweep(np.array(path), sec, up=np.array([0, 0, 1.0]), closed_section=True)


def _arch_lip(spec, front):
    """Arch trim points of the left side skin (x, y, z) from the panel's authored trim loop."""
    L = np.asarray(spec["panels"]["fender_L" if front else "quarter_L"]["outline_3d"], float)
    a = spec["wheel_arches"]["front" if front else "rear"]
    rho = np.hypot(L[:, 0] - a["cx"], L[:, 2] - a["cz"])
    return L[(rho < a["r"] + 0.002) & (L[:, 2] > a["cz"] - 0.01)], a


def liners(spec, shim):
    """Arch liners (Lane A) from the spec's envelope-driven profile (spec "liners", revision 8): a band about the
    arch axis whose radius per angle clears the swept wheel envelope and sits outside the skin's rolled arch edge,
    from the authored inboard edge to 2 mm inboard of the skin's return-flange end (no overlap with the skin)."""
    out = {}
    out = []
    flange = spec["panel_edges"]["flange_depth_m"]
    for name, c in shim.wheel_centres().items():
        front = name[0] == "F"
        key = "front" if front else "rear"
        L = spec["liners"][key]
        lip, a = _arch_lip(spec, front)
        side = 1 if name[1] == "L" else -1
        ang = np.asarray(L["angles_deg"], float)
        Rr = np.asarray(L["radius_m"], float)
        th = np.radians(np.linspace(ang[0], ang[-1], 4 * (len(ang) - 1) + 1))
        R = np.interp(np.degrees(th), ang, Rr)
        ang_lip = np.degrees(np.arctan2(lip[:, 2] - a["cz"], lip[:, 0] - a["cx"]))
        o = np.argsort(ang_lip)
        y_lip = np.interp(np.degrees(th), ang_lip[o], lip[o, 1])  # arch-leg ends held at the lowest lip point
        y_out = y_lip - flange - 0.002
        y_in = L["y_in_m"]
        V, F = [], []
        nj = 6
        for i, t in enumerate(th):
            for j, w in enumerate(np.linspace(0, 1, nj)):
                y = y_in + (y_out[i] - y_in) * w
                V.append([a["cx"] + R[i] * math.cos(t), side * y, a["cz"] + R[i] * math.sin(t)])
        for i in range(len(th) - 1):
            for j in range(nj - 1):
                q = (i * nj + j, i * nj + j + 1, (i + 1) * nj + j + 1, (i + 1) * nj + j)
                F.append(q if side < 0 else q[::-1])
        out.append(Component(f"liner_{name}", "liner", "satin_black", np.array(V), F, {"lane": "A", "recipe": ["package.arch_requirement (spec liners)"]}))
    return out


def floor_part(spec):
    """Flat underbody tray: full width between the arches, narrowed between the wheels (clear of the tyres at
    full steering lock)."""
    z = spec["package"]["ground_clearance"] + 0.012
    V, F = [], []
    for (x0, x1, hw) in ((-0.88, 0.88, 0.775), (0.88, 1.95, 0.45), (-1.95, -0.88, 0.50)):
        v, f = P.box(((x0 + x1) / 2, 0.0, z), (x1 - x0, 2 * hw, 0.012))
        F += [tuple(int(i) + len(V) for i in q) for q in f]
        V += list(v)
    return Component("floor", "underbody", "satin_black", np.array(V), F, {"lane": "A"})


def wheels(spec, shim):
    out = []
    for name, c in shim.wheel_centres().items():
        front = name[0] == "F"
        left = name[1] == "L"
        tire = shim.tire_f if front else shim.tire_r
        rim_w = tire.width * 0.9
        spin, carrier = f"wheel_{name}", (f"steer_{name}" if front else f"susp_{name}")
        ms = {"group": spin, "pivot": c.tolist(), "group_parent": carrier, "lane": "A"}
        mc = {"group": carrier, "pivot": c.tolist(), "lane": "A"}

        def put(vf):
            v, f = vf
            return (P.place(v, c, not left), P.flip_faces(f) if not left else f)
        out.append(comp_vf(f"tyre_{name}", "wheel", "rubber", put(P.tyre(tire.width, tire.rim_radius, tire.radius)), **ms))
        out.append(comp_vf(f"rim_{name}", "wheel", "dark_alloy", put(P.rim(tire.rim_radius, rim_w, spec["wheels"]["spokes"], spec["wheels"]["dish"], collapse_poles=True)), **ms))
        dv, df = P.brake_disc(tire.rim_radius - 0.045, 0.105, 0.034)
        out.append(comp_vf(f"brake_disc_{name}", "brake", "brake_disc", put((dv + np.array([0, -0.012, 0]), df)), **ms))
        cv, cf = P.caliper(tire.rim_radius - 0.045, 0.034, 62, 150 if front else 30)
        out.append(comp_vf(f"caliper_{name}", "brake", "caliper", put((cv + np.array([0, -0.012, 0]), cf)), **mc))
    return out


# ================================================================================ build

def build(spec) -> tuple[list[Component], dict]:
    from ..modeling import phase2b24 as P24
    t0 = time.perf_counter()
    info = {"timings_s": {}, "lanes": {}, "ops": set()}
    pats, kinds = body_patches(spec)
    info["fit"] = {k: {"control": list(p.P.shape[:2])} for k, p in pats.items()}
    net, raw = body_network(pats)
    info["body_joins"] = {"raw": raw, "after_enforce_g1": [{"join": j["join"], "gap_m": j["gap_max_m"], "normal_jump_max_deg": j["normal_jump_max_deg"]}
                                                           for j in net.meta["joins"]]}
    for k in kinds:
        if k not in net.patches:
            net.patches[k] = pats[k]
    info["ops"] |= {"nurbs.fit_grid", "network.build", "network.enforce_g1"}
    info["timings_s"]["fit_network"] = round(time.perf_counter() - t0, 2)
    opens = panel_openings(spec, pats)
    comps, panel_meshes, report = [], {}, {}
    pe = spec["panel_edges"]
    for name in kinds:
        t1 = time.perf_counter()
        ol = panel_outline(spec, name)
        m = tessellate_panel(net, name, opens.get(name, []), ol)
        k, loops = _outer_loop_index(m)
        me = SH.panel_edge(m, pe["gap_m"], pe["edge_radius_m"], pe["flange_depth_m"], 3, loops=[k])
        panel_meshes[name] = (m, me)
        hfloor = [i for f, t in zip(m.faces, m.face_tags) if t.endswith("_floor") and "door_handle" in t for i in f]
        report[name] = {"faces": len(me.faces), "openings": [{kk: o.get(kk) for kk in ("name", "depth_m", "trim_max_error_m")} for o in (m.meta.get("openings") or [])],
                        "panel_edge": me.meta["panel_edge"]["loops"], "s": round(time.perf_counter() - t1, 2)}
        if hfloor:
            fh = spec["features"]["door_handle_L"]
            Fv = m.verts[sorted(set(hfloor))]
            cx = fh["outline_x_z_centre"][0]
            mid = Fv[np.abs(Fv[:, 0] - cx) < 0.010]
            report[name]["handle"] = {"flat_floor_width_m": float(np.ptp(mid[:, 2])) if len(mid) else None,
                                      "floor_length_m": float(np.ptp(Fv[:, 0])), "depth_m": (m.meta.get("openings") or [{}])[0].get("depth_m"),
                                      "method": "z extent of the floor-tagged (flat) faces within 10 mm of the handle centre station"}
        mat = "paint"
        comps.append(comp(name, "body_panel", mat, me, lane="C", edge_loop=[int(i) for i in loops[k]], surface_vertices=len(m.verts), recipe=[x for x in ["nurbs.fit_grid", "network.enforce_g1" if ol is None else None,
                                                                                   "network.fill_loop (exact shut-line loop)" if ol is not None else "network.tessellate",
                                                                                   "nurbs.trimmed_openings" if opens.get(name) else None, "mesh.panel_edge"] if x]))
        if ol is not None:
            report[name]["fill"] = m.meta["fill"]
    info["ops"] |= {"network.tessellate", "nurbs.trimmed_openings", "mesh.panel_edge"}
    info["panels"] = report
    info["timings_s"]["panels"] = round(time.perf_counter() - t0, 2)
    # greenhouse (the 2B.2.4 cabin network, V3 parameters)
    t1 = time.perf_counter()
    cs = cabin_adapter(spec)
    cb = P24.cabin_build(cs)
    cm = cb["mesh"]
    belt_k = int(np.argmin([cm.verts[lp][:, 2].mean() for lp in cm.boundary_loops()]))
    cme = SH.panel_edge(cm, pe["gap_m"], pe["edge_radius_m"], pe["flange_depth_m"], 3, loops=[belt_k])
    belt_lp = cm.boundary_loops()[belt_k]
    seat = P24._poly_dist(cm.verts[list(belt_lp)], np.asarray(spec["cabin"]["belt_loop"], float))
    comps.append(comp("greenhouse", "body_panel", "paint", cme, lane="C", edge_loop=[int(i) for i in belt_lp], surface_vertices=len(cm.verts), recipe=["phase2b24.cabin_build (network ring + crown roof + glazing openings)", "mesh.panel_edge"]))
    info["greenhouse"] = {"faces": len(cme.faces), "joins": [{"join": j["join"], "normal_jump_max_deg": j["normal_jump_max_deg"]} for j in cb["net"].meta["joins"]],
                          "belt_seat_max_m": float(seat.max()), "roof_fit": cb["roof"].fit_report, "openings": [{kk: o.get(kk) for kk in ("name", "depth_m", "trim_max_error_m")} for o in cb["ring"].meta.get("openings", [])],
                          "s": round(time.perf_counter() - t1, 2)}
    info["ops"] |= {"network.crown_surface", "network.fill_loop"}
    # glazing panes: seated inside each aperture (interface.seat_loop on the greenhouse), not pushed along a mean normal
    asm = spec["assembly"]
    gl_info = {}
    for g in spec["cabin"]["glazing"]:
        face_tag = next((t for t in cm.face_tags if t == g["face"]), g["face"])
        loop, sr = IF.seat_loop_points(cm, g["outline_3d"], asm["glazing"]["seat_depth_m"], asm["glazing"]["clearance_m"], None,
                                       surface_tag=face_tag, smooth=5)
        gm, gi = pane(loop, 0.0, g["name"], "glass_" + g["name"])
        comps.append(comp(f"glass_{g['name']}", "glass", "glass", gm, lane="C", recipe=["interface.seat_loop", "network.crown_surface", "network.fill_loop"]))
        gi["seat"] = sr
        gl_info[g["name"]] = gi
    info["glazing"] = gl_info
    # lamp lenses + contents, inserts (all placed from the real pockets / ducts)
    fascias = {k: panel_meshes[k][0] for k in ("fascia_front", "fascia_rear")}
    lam = {}
    for pn, olist in opens.items():
        for o in olist:
            nm = o["name"]
            feat = spec["features"].get(nm) or spec["features"].get(nm[:-2] + "_L") or {}
            fm = fascias.get(pn)
            if feat.get("lens"):
                la = asm["lamps"]
                loop, sr = IF.seat_loop_points(fm, o["outline_3d"], la["lens_seat_depth_m"], la["lens_clearance_m"], o["draw_direction"],
                                               surface_tag=pn, smooth=5)
                lm, li = pane(loop, 0.0, nm + "_lens", "lens_" + nm, controls=(8, 8))
                comps.append(comp(f"{nm}_lens", "lamp", "lens" if "head" in nm else "lens_red", lm, lane="C", recipe=["interface.seat_loop", "network.crown_surface", "network.fill_loop"]))
                li["seat"] = sr
                parts_, rep_ = lamp_contents(fm, o["outline_3d"], o["draw_direction"], o["depth"], nm, dict(la, projectors="head" in nm), pn, lens=lm)
                for cname, cat, mat, vf in parts_:
                    comps.append(comp_vf(cname, cat, mat, vf, lane="A", recipe=["interface.seat_loop", "radial.sweep"] if "guide" in cname else ["radial.revolve"]))
                li["contents"] = rep_
                lam[nm] = li
            elif feat.get("insert") and fm is not None and ("grille" in nm or "intake" in nm):
                sl = asm["slats"]
                parts_, rep_ = slats(fm, o["outline_3d"], o["draw_direction"], 6 if "grille" in nm else 4, sl["back_m"], nm, sl["embed_m"])
                for cname, cat, mat, vf in parts_:
                    comps.append(comp_vf(cname, cat, mat, vf, lane="A", recipe=["interface.span_aperture", "radial.sweep"]))
                lam[nm] = {"slats": rep_}
    info["lamps"] = lam
    # aero
    fb = panel_meshes["fascia_front"][0]
    bottom = fb.verts[[i for lp in [fb.boundary_loops()[_outer_loop_index(fb)[0]]] for i in lp]]
    bottom = bottom[bottom[:, 2] < bottom[:, 2].min() + 0.01]
    comps.append(comp_vf("splitter", "aero", "carbon", splitter(bottom, spec["aero"]["splitter"]), lane="A"))
    shim = SpecShim(spec)
    comps += liners(spec, shim)
    comps.append(floor_part(spec))
    comps += mirror_parts(spec)
    comps += wheels(spec, shim)
    info["ops"] |= {"automotive.parts.tyre/rim/brake_disc/caliper", "radial.revolve", "radial.sweep", "interface.seat_loop", "interface.span_aperture",
                    "cage.from_rows", "subd.evaluate"}
    info["timings_s"]["total"] = round(time.perf_counter() - t0, 2)
    info["ops"] = sorted(info["ops"])
    return comps, info


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Kestrel GT V3 exterior build")
    ap.add_argument("--no-renders", action="store_true")
    a = ap.parse_args(argv)
    from ..resources import KNOWN_PEAKS_GB, guard
    g = guard("kestrel v3 build", KNOWN_PEAKS_GB["vehicle_v3_build"], wait_s=600)
    if not g["ok"]:
        print(json.dumps(g))
        return 3
    spec = load_spec()
    comps, info = build(spec)
    WORK.mkdir(parents=True, exist_ok=True)
    from .assemble import save_bundle
    save_bundle(comps, WORK / "v3.npz", {"design_id": spec["design_id"]})
    (WORK / "v3_info.json").write_text(json.dumps(info, indent=1, default=str), encoding="utf-8")
    print(json.dumps({"components": len(comps), "timings": info["timings_s"]}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
