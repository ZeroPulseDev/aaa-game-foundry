"""Assemble the exterior: mesh every region, mirror, cut panel gaps, roll edges, add parts.

Output is a component list (name, category, material, verts, faces) written to an ``.npz``
bundle that the Blender stage turns into objects, renders and exports.
"""

from __future__ import annotations

import json
import math
import time
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from .coupe import CoupeBody
from .layout import PanelMesh, finish_panel, mirror_copy, mirror_weld, orient_outward, vertex_normals
from .spec import DesignSpec

CENTRE_LABELS = {"glass_windshield", "roof", "glass_rear", "trim_cowl", "hood", "decklid", "front_bumper", "rear_bumper",
                 "void:grille", "void:plate"}

MATERIAL_FOR = {
    "fender_front": "paint", "door": "paint", "sill": "paint", "quarter": "paint", "hood": "paint", "decklid": "paint",
    "front_bumper": "paint", "rear_bumper": "paint", "pillars": "paint", "roof": "gloss_black",
    "trim_belt": "gloss_black", "trim_b_pillar": "gloss_black", "trim_cowl": "satin_black",
    "glass_side": "glass", "glass_windshield": "glass", "glass_rear": "glass",
}

FLANGE_DEPTH = {"arch": 0.042, "underside": 0.016, "panel": 0.009, "open": 0.010,
                "void:grille": 0.050, "void:intake": 0.055, "void:headlamp": 0.022, "void:taillamp": 0.022, "void:plate": 0.014}


@dataclass
class Component:
    name: str
    category: str
    material: str
    verts: np.ndarray
    faces: list
    meta: dict = field(default_factory=dict)


def outward_hint(v: np.ndarray) -> np.ndarray:
    c = np.stack([np.clip(v[:, 0], -1.25, 1.25), np.zeros(len(v)), np.full(len(v), 0.55)], 1)
    return v - c


def depth_for(tag: str) -> float:
    if tag.startswith("glass"):
        return 0.012
    return FLANGE_DEPTH.get(tag, 0.009)


def _faces_list(f):
    return [tuple(int(x) for x in q) for q in f]


def build_body(spec: DesignSpec, timings: dict | None = None) -> tuple[list[Component], dict]:
    t0 = time.perf_counter()
    body = CoupeBody(spec)
    gap = spec.data["panels"]["gap"]
    rad = spec.data["panels"]["edge_radius"]
    layouts = [body.main_layout()]
    layouts.append(body.front_layout())
    layouts.append(body.rear_layout())
    report: dict = {"layouts": {}, "panels": {}}
    comps: list[Component] = []
    voids: dict[str, list[PanelMesh]] = {}
    design_panels: list[tuple[str, str, PanelMesh]] = []  # (region, label, unfinished left-half surface)
    for L in layouts:
        counts = L.solve_counts()
        report["layouts"][L.name] = {"points": len(L.points), "edges": len(L.edges), "patches": len(L.patches),
                                     "segments_total": int(sum(counts.values()))}
        for pm in L.mesh():
            orient_outward(pm, outward_hint)
            design_panels.append((L.name, pm.label, pm))
            centre = pm.label in CENTRE_LABELS
            if centre:
                pm = mirror_weld(pm)
            if pm.label.startswith("void:"):
                voids.setdefault(pm.label, []).append(pm)
                if not centre:
                    voids[pm.label].append(mirror_copy(pm, pm.label))
                continue
            glass = pm.label.startswith("glass")
            if glass:
                n = vertex_normals(pm.verts, np.asarray(pm.faces))
                pm.verts = pm.verts - n * 0.004  # glazing sits just inside the body surface
                fin = finish_panel(pm, gap * 0.6, 0.001, lambda tag: 0.004)
            else:
                fin = finish_panel(pm, gap, rad, depth_for)
            mat = MATERIAL_FOR.get(pm.label, "paint")
            cat = "glass" if glass else ("trim" if mat != "paint" else "body_panel")
            if centre:
                comps.append(Component(pm.label, cat, mat, fin.verts, _faces_list(fin.faces), {"region": L.name}))
            else:
                comps.append(Component(pm.label + "_L", cat, mat, fin.verts, _faces_list(fin.faces), {"region": L.name}))
                mc = mirror_copy(fin, pm.label + "_R")
                comps.append(Component(pm.label + "_R", cat, mat, mc.verts, _faces_list(mc.faces), {"region": L.name}))
    report["build_body_s"] = round(time.perf_counter() - t0, 2)
    return comps, {"body": body, "voids": voids, "report": report, "design_panels": design_panels}


def save_bundle(comps: list[Component], path: Path, extra: dict | None = None) -> None:
    arrays = {}
    index = []
    for i, c in enumerate(comps):
        sizes = np.array([len(f) for f in c.faces], np.int32)
        flat = np.array([x for f in c.faces for x in f], np.int64)
        arrays[f"v{i}"] = c.verts.astype(np.float64)
        arrays[f"fs{i}"] = sizes
        arrays[f"fi{i}"] = flat
        index.append({"i": i, "name": c.name, "category": c.category, "material": c.material, "meta": c.meta,
                      "verts": int(len(c.verts)), "faces": int(len(c.faces))})
    arrays["index"] = np.frombuffer(json.dumps({"components": index, "extra": extra or {}}).encode(), dtype=np.uint8)
    np.savez_compressed(path, **arrays)


# ====================================================================== parts
from . import parts as P  # noqa: E402
from .curves import resample as _resample, unit as _unit  # noqa: E402
from .spec import T_LANDMARKS as _T  # noqa: E402


def _comp(name, cat, mat, vf, **meta):
    v, f = vf
    return Component(name, cat, mat, np.asarray(v, float), [tuple(int(i) for i in q) for q in f], meta)


def wheel_parts(spec: DesignSpec) -> list[Component]:
    out = []
    for name, c in spec.wheel_centres().items():
        front = name[0] == "F"
        left = name[1] == "L"
        tire = spec.tire_f if front else spec.tire_r
        rim_w = tire.width * 0.9
        spin, carrier = f"wheel_{name}", (f"steer_{name}" if front else f"susp_{name}")
        meta_spin = {"group": spin, "pivot": c.tolist(), "group_parent": carrier, "smooth_angle": 50}
        meta_carrier = {"group": carrier, "pivot": c.tolist(), "smooth_angle": 50}

        def put(vf, mirror=not left):
            v, f = vf
            v2 = P.place(v, c, mirror)
            return (v2, P.flip_faces(f) if mirror else f)
        out.append(_comp(f"tyre_{name}", "wheel", "rubber", put(P.tyre(tire.width, tire.rim_radius, tire.radius)), **meta_spin))
        out.append(_comp(f"rim_{name}", "wheel", "dark_alloy", put(P.rim(tire.rim_radius, rim_w, spec.data["wheels"]["spokes"], spec.data["wheels"]["dish"])), **meta_spin))
        dv, df = P.brake_disc(tire.rim_radius - 0.045, 0.105, 0.034)
        dv = dv + np.array([0, -0.012, 0])
        out.append(_comp(f"brake_disc_{name}", "brake", "brake_disc", put((dv, df)), **meta_spin))
        cv, cf = P.caliper(tire.rim_radius - 0.045, 0.034, 62, 150 if front else 30)
        cv = cv + np.array([0, -0.012, 0])
        out.append(_comp(f"caliper_{name}", "brake", "caliper", put((cv, cf)), **meta_carrier))
    return out


def opening_parts(spec: DesignSpec, voids: dict) -> list[Component]:
    out = []
    rect = lambda w, h: np.array([(-w / 2, -h / 2), (w / 2, -h / 2), (w / 2, h / 2), (-w / 2, h / 2)])  # noqa: E731
    for label, pms in voids.items():
        kind = label.split(":", 1)[1]
        for k, pm in enumerate(pms):
            side = "" if len(pms) == 1 else ("_L" if k == 0 else "_R")
            nm = f"{kind}{side}"
            if kind == "headlamp":
                ins = P.opening_insert(pm, 0.10, 0.0015)
                out.append(_comp(f"{nm}_lens", "lamp", "lens", ins["lens"]))
                out.append(_comp(f"{nm}_housing", "lamp", "lamp_housing", P.merge(ins["walls"], ins["back"])))
                out.append(_comp(f"{nm}_drl", "lamp", "drl", P.merge(
                    P.strip_along(pm, [(0.04, 0.80), (0.70, 0.78), (0.93, 0.70), (0.95, 0.30)], 0.012, radius=0.0045),
                    P.strip_along(pm, [(0.10, 0.62), (0.55, 0.60)], 0.016, radius=0.003))))
                # Two projector modules: chrome bowls behind the lens.
                bowls = []
                for s_ in (0.30, 0.55):
                    path = P.strip_along(pm, [(s_ - 0.06, 0.38), (s_ + 0.06, 0.38)], 0.04, radius=0.024, n=6)
                    bowls.append(path)
                out.append(_comp(f"{nm}_projectors", "lamp", "reflector", P.merge(*bowls)))
            elif kind == "taillamp":
                ins = P.opening_insert(pm, 0.07, 0.0015)
                out.append(_comp(f"{nm}_lens", "lamp", "lens_red", ins["lens"]))
                out.append(_comp(f"{nm}_housing", "lamp", "lamp_housing", P.merge(ins["walls"], ins["back"])))
                out.append(_comp(f"{nm}_light_guides", "lamp", "tail_emit", P.merge(
                    P.strip_along(pm, [(0.02, 0.72), (0.97, 0.66)], 0.010, radius=0.004),
                    P.strip_along(pm, [(0.80, 0.30), (0.97, 0.45)], 0.012, radius=0.0035),
                    P.strip_along(pm, [(0.62, 0.30), (0.78, 0.45)], 0.012, radius=0.0035))))
            elif kind == "grille":
                ins = P.opening_insert(pm, 0.07, None)
                out.append(_comp(f"{nm}_surround", "grille", "grille_mesh", P.merge(ins["walls"], ins["back"])))
                slats = [P.strip_along(pm, [(0.02, w), (0.98, w)], 0.022, section=rect(0.003, 0.016), frame="yz") for w in np.linspace(0.12, 0.88, 8)]
                out.append(_comp(f"{nm}_slats", "grille", "gloss_black", P.merge(*slats)))
            elif kind == "intake":
                ins = P.opening_insert(pm, 0.08, None)
                out.append(_comp(f"{nm}_duct", "intake", "grille_mesh", P.merge(ins["walls"], ins["back"])))
                fins = [P.strip_along(pm, [(0.02, w), (0.98, w)], 0.018, section=rect(0.004, 0.03), frame="yz") for w in (0.36, 0.66)]
                out.append(_comp(f"{nm}_fins", "intake", "carbon", P.merge(*fins)))
            elif kind == "plate":
                ins = P.opening_insert(pm, 0.016, None)
                out.append(_comp(f"{nm}_recess", "trim", "satin_black", P.merge(ins["walls"], ins["back"])))
                v, f = ins["back"]
                cen = v.mean(0)
                nrm = vertex_normals(v, np.asarray(f)).mean(0)
                out.append(_comp(f"{nm}_plate", "trim", "plate", (cen + (v - cen) * 0.86 + _unit(nrm) * 0.003, f)))
    return out


def liners_and_floor(spec: DesignSpec, body) -> list[Component]:
    out = []
    for front in (True, False):
        cx, cz, R = spec.arch(front)
        tire = spec.tire_f if front else spec.tire_r
        track = spec.pk["track_front" if front else "track_rear"]
        if front:
            a0 = body.arch_angle_at_t(True, 0.0, 150, 260)
            a1 = body.arch_angle_at_t(True, 0.0, -60, 30)
        else:
            a0 = body.arch_angle_at_t(False, 0.0, 30, -80)
            a1 = body.arch_angle_at_t(False, 0.0, 150, 250)
        uv = body.arc(front, a0, a1, 72)
        rim = body.S(uv[:, 0], uv[:, 1])
        y_in = track / 2 - tire.width / 2 - 0.075
        rl = max(R + 0.006, tire.radius + 0.055)
        rows = []
        for yy in np.linspace(0, 1, 7):
            ring = []
            for p in rim:
                d = _unit(np.array([p[0] - cx, 0, p[2] - cz]))
                y_out = p[1] - 0.030
                q = np.array([cx, 0, cz]) + d * (R + 0.004 + (rl - R - 0.004) * min(1, yy * 3)) + np.array([0, y_out + (y_in - y_out) * yy, 0])
                # Inboard rows sit under the bonnet/deck, whose surface drops toward the centre:
                # cap them below the arch crown so the tub never pierces the outer skin.
                q[2] = min(q[2], cz + R + 0.004 - 0.055 * min(1.0, yy * 3))
                ring.append(q)
            rows.append(ring)
        v = np.array(rows).reshape(-1, 3)
        f = P.grid_faces(7, len(rim))
        # Inner wall closing the tub.
        ring_idx = list(range(6 * len(rim), 7 * len(rim)))
        cen = np.array([cx, y_in, cz - 0.05])
        v, fc = P.cap(v, ring_idx, cen)
        nm = "front" if front else "rear"
        # Visible faces look toward the wheel (the arch centre).
        out.append(_comp(f"liner_{nm}_L", "liner", "underbody", (v, P.flip_faces(f) + fc)))
        vr = v * [1, -1, 1]
        out.append(_comp(f"liner_{nm}_R", "liner", "underbody", (vr, f + P.flip_faces(fc))))
    # Underbody: centre floor plus side floors between the arches.
    xs = np.linspace(-1.95, 2.0, 40)
    ys = np.linspace(-0.60, 0.60, 13)
    v = np.array([[x, y, 0.135] for y in ys for x in xs])
    out.append(_comp("underbody_centre", "underbody", "underbody", (v, P.flip_faces(P.grid_faces(len(ys), len(xs))))))
    xs2 = np.linspace(-0.92, 0.92, 24)
    for sgn, nm in ((1, "L"), (-1, "R")):
        ys2 = np.linspace(0.60, 0.83, 4) * sgn
        v = np.array([[x, y, 0.135] for y in ys2 for x in xs2])
        f = P.grid_faces(len(ys2), len(xs2))
        out.append(_comp(f"underbody_side_{nm}", "underbody", "underbody", (v, P.flip_faces(f) if sgn > 0 else f)))
    return out


def aero_and_details(spec: DesignSpec, body, front_info, rear_info) -> list[Component]:
    out = []
    d = spec.data
    # --- side skirts: blade swept along the sill bottom between the arches
    x0 = body.main_nodes["FB"][0] - 0.03
    x1 = body.main_nodes["RB"][0] + 0.03
    xs = np.linspace(x0, x1, 60)
    base = body.S(xs, np.zeros_like(xs))
    depth = d["aero"]["side_skirt_depth"]
    sec = np.array([(-0.01, 0.01), (depth * 0.6, -0.004), (depth, -0.016), (depth * 0.95, -0.026), (-0.01, -0.024)])
    rows = [[p + np.array([0, a, b]) for a, b in sec] for p in base]
    v = np.array(rows).reshape(-1, 3)
    f = P.grid_faces(len(base), len(sec), wrap_c=True)
    out.append(_comp("side_skirt_L", "aero", "carbon", (v, f)))
    out.append(_comp("side_skirt_R", "aero", "carbon", (v * [1, -1, 1], P.flip_faces(f))))
    # --- front splitter: plate following the nose bottom curve
    sp = d["front"]["splitter"]
    W0 = _resample(np.asarray(front_info["W"][0]), 40)
    full = np.vstack([(W0 * [1, -1, 1])[::-1], W0[1:]])
    tang = np.gradient(full, axis=0)
    outward = _unit(np.cross(tang, [0, 0, 1.0]))
    if outward[len(full) // 2][0] < 0:
        outward = -outward
    inner = full.copy()
    inner[:, 2] = min(sp["z"], float(full[:, 2].min()) - 0.001)
    inner = inner - outward * 0.03
    outer = inner + outward * (sp["depth"] + 0.03)
    layers = [inner, outer, outer - [0, 0, sp["thickness"]], inner - [0, 0, sp["thickness"]]]
    v = np.array(layers).transpose(1, 0, 2).reshape(-1, 3)
    f = P.grid_faces(len(full), 4, wrap_c=True)
    out.append(_comp("front_splitter", "aero", "carbon", (v, f)))
    # --- rear diffuser ramp with strakes, and exhausts
    dfz = d["rear"]["diffuser"]
    Wr = _resample(np.asarray(rear_info["W"][0]), 30)
    fullr = np.vstack([(Wr * [1, -1, 1])[::-1], Wr[1:]])
    ramp_front = fullr.copy()
    ramp_front[:, 0] = fullr[:, 0] + dfz["depth"]
    ramp_front[:, 2] = dfz["z_bottom"]
    rows = [fullr + (ramp_front - fullr) * k for k in np.linspace(0, 1, 8)]
    v = np.array(rows).reshape(-1, 3)
    f = P.grid_faces(8, len(fullr))
    out.append(_comp("rear_diffuser", "aero", "carbon", (v, f)))
    strakes = []
    ymax = float(np.abs(fullr[:, 1]).max()) * 0.62
    for yy in np.linspace(-ymax, ymax, dfz["strakes"]):
        k = int(np.argmin(np.abs(fullr[:, 1] - yy)))
        top = _resample(np.array([fullr[k] + [0.004, 0, 0], ramp_front[k]]), 10)
        top[:, 1] = yy
        bot = top.copy()
        bot[:, 2] = np.minimum(top[:, 2] - 0.012, dfz["z_bottom"] - 0.004)
        sv, sf = [], []
        for off in (-0.0025, 0.0025):
            sv += list(top + [0, off, 0]) + list(bot + [0, off, 0])
        sv = np.array(sv)
        m = len(top)
        quads = []
        for i in range(m - 1):
            A, B, C, D = i, i + 1, m + i + 1, m + i                 # side -y
            quads.append((A, D, C, B))
            A2, B2, C2, D2 = 2 * m + i, 2 * m + i + 1, 3 * m + i + 1, 3 * m + i
            quads.append((A2, B2, C2, D2))
            quads.append((m + i, 3 * m + i, 3 * m + i + 1, m + i + 1))   # bottom
        quads.append((0, 2 * m, 3 * m, m))
        strakes.append((sv, quads))
    out.append(_comp("diffuser_strakes", "aero", "carbon", P.merge(*strakes)))
    ex = d["rear"]["exhaust"]
    tips = []
    xb = float(fullr[:, 0].min()) + 0.02
    for yy in ex["y"]:
        for sgn in (1, -1):
            c = np.array([xb, sgn * yy, ex["z"] - 0.02])
            prof = np.array([(ex["r"] - 0.006, -0.10), (ex["r"], -0.10), (ex["r"], 0.03), (ex["r"] - 0.004, 0.035), (ex["r"] - 0.009, 0.02), (ex["r"] - 0.009, -0.08)])
            tips.append(P.lathe(prof, 32, c, np.array([-1.0, 0, 0]), np.array([0, 0, 1.0])))
    out.append(_comp("exhaust_tips", "exhaust", "exhaust", P.merge(*tips), smooth_angle=60))
    # --- mirrors
    m = d["mirrors"]
    T4, T5 = _T[4], _T[5]
    root = body.S(np.array([m["x"] + 0.05]), np.array([_T[3] + 0.02]))[0]
    pod_c = np.array([m["x"], m["y_out"] - m["width"] / 2, m["z"]])
    secs = []
    ys = np.linspace(-m["width"] / 2, m["width"] / 2, 12)
    rr = P.rounded_rect(m["depth"], m["height"], 0.035, 5)
    for yy in ys:
        e = abs(yy) / (m["width"] / 2)
        sc = math.sqrt(max(0.0, 1 - e ** 6)) * 0.9 + 0.1
        secs.append([pod_c + np.array([a * sc, yy, b * (0.6 + 0.4 * sc)]) for a, b in rr])
    v = np.array(secs).reshape(-1, 3)
    f = P.grid_faces(len(ys), len(rr), wrap_c=True)
    stalk_path = np.array([root + np.array([0, -0.012, 0]), pod_c + np.array([0.012, -m["width"] / 2 + 0.035, -m["height"] * 0.25])])
    stalk = P.sweep(_resample(stalk_path, 6), P.rounded_rect(0.06, 0.018, 0.008, 3), up=np.array([1.0, 0, 0]))
    pv, pf = P.merge((v, f), stalk)
    glass = P.rounded_rect(m["width"] * 0.82, m["height"] * 0.74, 0.03, 4)
    gv = np.array([pod_c + np.array([-m["depth"] / 2 + 0.004, a, b]) for a, b in glass])
    gv, gf = P.cap(gv, list(range(len(glass))), gv.mean(0))
    out.append(_comp("mirror_L", "mirror", "paint", (pv, pf)))
    out.append(_comp("mirror_R", "mirror", "paint", (pv * [1, -1, 1], P.flip_faces(pf))))
    out.append(_comp("mirror_glass_L", "mirror", "reflector", (gv, P.flip_faces(gf))))
    out.append(_comp("mirror_glass_R", "mirror", "reflector", (gv * [1, -1, 1], gf)))
    # --- flush door handles
    xh = d["panels"]["rear_door_cut_x"] + 0.24
    th = _T[3] - 0.035
    p0 = body.S(np.array([xh]), np.array([th]))[0]
    nrm = _unit(np.cross(body.S(np.array([xh + 0.01]), np.array([th]))[0] - body.S(np.array([xh - 0.01]), np.array([th]))[0],
                         body.S(np.array([xh]), np.array([th + 0.01]))[0] - body.S(np.array([xh]), np.array([th - 0.01]))[0]))
    if nrm[1] < 0:
        nrm = -nrm
    path = np.array([p0 + np.array([-0.085, 0, 0]) + nrm * 0.0015, p0 + np.array([0.085, 0, 0]) + nrm * 0.0015])
    hv, hf = P.sweep(_resample(path, 8), P.rounded_rect(0.004, 0.026, 0.0019, 3)[:, ::-1] * [1, 1], up=nrm)
    out.append(_comp("door_handle_L", "trim", "aluminium", (hv, hf)))
    out.append(_comp("door_handle_R", "trim", "aluminium", (hv * [1, -1, 1], P.flip_faces(hf))))
    # --- placeholder cabin tub (2B.5 not started): dark volumes so the glazing shows depth
    tub = [P.box((-0.25, 0, 0.22), (1.5, 1.42, 0.03)), P.box((0.42, 0, 0.66), (0.28, 1.36, 0.16)),
           P.box((-0.60, 0.36, 0.42), (0.55, 0.50, 0.14)), P.box((-0.86, 0.36, 0.72), (0.12, 0.48, 0.62)),
           P.box((-0.60, -0.36, 0.42), (0.55, 0.50, 0.14)), P.box((-0.86, -0.36, 0.72), (0.12, 0.48, 0.62)),
           P.box((-1.10, 0, 0.62), (0.05, 1.40, 0.70)), P.box((-0.20, 0, 0.42), (0.9, 0.22, 0.28))]
    out.append(_comp("cabin_placeholder", "interior_placeholder", "interior_dark", P.merge(*tub), smooth_angle=20))
    return out


def _tri_ratio(v, a, b, c) -> float:
    ar = 0.5 * np.linalg.norm(np.cross(v[b] - v[a], v[c] - v[a]))
    L = max(np.linalg.norm(v[a] - v[b]), np.linalg.norm(v[b] - v[c]), np.linalg.norm(v[c] - v[a]))
    return ar / max(L * L, 1e-30)


def clean_component(c: Component, weld_tol: float = 1e-7, split_below: float = 5e-3) -> Component:
    """Export hygiene: weld coincident vertices, drop repeated indices and collapsed faces, and
    split any quad whose worse diagonal would give a needle along its better diagonal, so no
    exporter triangulation can create a needle or zero-area triangle."""
    v = c.verts
    key = np.round(v / weld_tol).astype(np.int64)
    _, first, inv = np.unique(key, axis=0, return_index=True, return_inverse=True)
    inv = inv.reshape(-1)
    # Keep first-occurrence order so mirrored _L/_R partners stay index-aligned.
    order = np.argsort(first)
    rank = np.empty_like(order)
    rank[order] = np.arange(len(order))
    inv = rank[inv]
    nv = v[first[order]]
    faces = []
    for f in c.faces:
        q = []
        for i in f:
            j = int(inv[i])
            if not q or q[-1] != j:
                q.append(j)
        if len(q) > 1 and q[0] == q[-1]:
            q.pop()
        if len(set(q)) < 3:
            continue
        if len(q) == 4:
            a, b, cc, d = q
            d1 = min(_tri_ratio(nv, a, b, cc), _tri_ratio(nv, a, cc, d))
            d2 = min(_tri_ratio(nv, a, b, d), _tri_ratio(nv, b, cc, d))
            if min(d1, d2) < split_below:
                faces += [(a, b, cc), (a, cc, d)] if d1 >= d2 else [(a, b, d), (b, cc, d)]
                continue
        faces.append(tuple(q))
    faces = [f for f in faces if len(f) != 3 or _tri_ratio(nv, *f) > 1e-9]
    return Component(c.name, c.category, c.material, nv, faces, c.meta)


def build_all(spec: DesignSpec) -> tuple[list[Component], dict]:
    comps, info = build_body(spec)
    body = info["body"]
    comps += wheel_parts(spec)
    comps += opening_parts(spec, info["voids"])
    comps += liners_and_floor(spec, body)
    comps += aero_and_details(spec, body, body.front_info, body.rear_info)
    comps = [clean_component(c) for c in comps]
    return comps, info
