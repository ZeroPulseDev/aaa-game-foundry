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
                 "void:grille", "void:plate", "rear_valance", "front_lip"}

MATERIAL_FOR = {
    "fender_front": "paint", "door": "paint", "sill": "paint", "quarter": "paint", "hood": "paint", "decklid": "paint",
    "front_bumper": "paint", "rear_bumper": "paint", "pillars": "paint", "roof": "gloss_black",
    "trim_belt": "gloss_black", "trim_b_pillar": "gloss_black", "trim_cowl": "satin_black",
    "glass_side": "glass", "glass_windshield": "glass", "glass_rear": "glass",
    "rear_valance": "carbon", "front_lip": "carbon",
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


def _seam_bisector(pms: list[PanelMesh], tol: float = 0.008):
    """Position -> mean unit normal of this panel and every other design panel with a boundary
    point within ``tol`` (nearest point per panel; regions are sampled independently, so seams
    across regions do not share vertices). Left half; the right half is looked up mirrored. Used
    so the return flanges on both sides of a seam run parallel along the bisector."""
    from .layout import boundary_edges
    BP, BN, BI = [], [], []
    for k, pm in enumerate(pms):
        n = vertex_normals(pm.verts, np.asarray(pm.faces))
        b = sorted({i for e in boundary_edges(pm.faces) for i in e})
        p = pm.verts[b].copy()
        nn = n[b].copy()
        neg = p[:, 1] < 0
        p[neg, 1] *= -1
        nn[neg, 1] *= -1
        BP.append(p)
        BN.append(nn)
        BI.append(np.full(len(b), k))
    BP, BN, BI = np.vstack(BP), np.vstack(BN), np.concatenate(BI)

    def look(P: np.ndarray) -> np.ndarray:
        Q = np.asarray(P, float).copy()
        sgn = np.where(Q[:, 1] < 0, -1.0, 1.0)
        Q[:, 1] = np.abs(Q[:, 1])
        out = np.full((len(Q), 3), np.nan)
        lo, hi = Q.min(0) - tol, Q.max(0) + tol
        m = np.all((BP >= lo) & (BP <= hi), axis=1)
        bp, bn, bi = BP[m], BN[m], BI[m]
        if not len(bp):
            return out
        d = np.linalg.norm(Q[:, None, :] - bp[None], axis=2)
        for r in range(len(Q)):
            near = np.nonzero(d[r] < tol)[0]
            if not len(near):
                continue
            acc, seen = np.zeros(3), set()
            for k in near[np.argsort(d[r, near])]:
                if bi[k] in seen:
                    continue
                seen.add(bi[k])
                acc += bn[k]
            if len(seen) > 1 and np.linalg.norm(acc) > 1e-9:
                out[r] = acc / np.linalg.norm(acc) * [1, sgn[r], 1]
        return out

    # Corners: boundary points where three or more panels meet.
    corner = []
    cell = {}
    for k, p in enumerate(BP):
        cell.setdefault(tuple(np.floor(p / tol).astype(int)), []).append(k)
    for k, p in enumerate(BP):
        g = np.floor(p / tol).astype(int)
        ids = set()
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for dz in (-1, 0, 1):
                    for j in cell.get((g[0] + dx, g[1] + dy, g[2] + dz), ()):
                        if np.linalg.norm(BP[j] - p) < tol:
                            ids.add(BI[j])
        if len(ids) >= 3:
            corner.append(p)
    corner = np.array(corner).reshape(-1, 3)

    def scale(P: np.ndarray, ramp: float = 0.03, floor: float = 0.2) -> np.ndarray:
        if not len(corner):
            return np.ones(len(P))
        Q = np.asarray(P, float).copy()
        Q[:, 1] = np.abs(Q[:, 1])
        d = np.linalg.norm(Q[:, None, :] - corner[None], axis=2).min(1)
        return np.clip(d / ramp, floor, 1.0)
    look.scale = scale
    look.corners = len(corner)
    return look


def build_body(spec: DesignSpec, timings: dict | None = None) -> tuple[list[Component], dict]:
    t0 = time.perf_counter()
    body = CoupeBody(spec)
    gap = spec.data["panels"]["gap"]
    rad = spec.data["panels"]["edge_radius"]
    fv2 = spec.data.get("fascia_v2")
    if fv2:
        # V2: openings get modelled recessed walls, so the panel only rolls a short return flange.
        def depth_for(tag: str, _base=globals()["depth_for"], _fd=fv2["flange_depth"],  # noqa: F811
                      _arch=spec.data["panels"].get("arch_flange_depth")) -> float:
            if tag.startswith("void:"):
                return _fd
            if tag == "arch" and _arch:
                return _arch  # V2: short arch flange so the tyre can tuck under the lip in bump
            return _base(tag)
    else:
        depth_for = globals()["depth_for"]
    layouts = [body.main_layout()]
    layouts.append(body.front_layout())
    layouts.append(body.rear_layout())
    report: dict = {"layouts": {}, "panels": {}}
    comps: list[Component] = []
    voids: dict[str, list[PanelMesh]] = {}
    design_panels: list[tuple[str, str, PanelMesh]] = []  # (region, label, unfinished left-half surface)
    meshed = []
    for L in layouts:
        counts = L.solve_counts()
        report["layouts"][L.name] = {"points": len(L.points), "edges": len(L.edges), "patches": len(L.patches),
                                     "segments_total": int(sum(counts.values()))}
        pms = L.mesh()
        for pm in pms:
            orient_outward(pm, outward_hint)
        meshed.append((L, pms))
    # V2 ``panels.flange_bisector_glass``: glazing takes part in the seam bisector, so a panel's
    # return flange against a glass edge runs along the bisector of the two surfaces instead of
    # diving under the glass along the panel's own normal (at the rail / pillar creases).
    excl = ("void:",) if spec.data["panels"].get("flange_bisector_glass") else ("glass", "void:")
    flange_normal = _seam_bisector([pm for _, pms in meshed for pm in pms if not pm.label.startswith(excl)])         if spec.data["panels"].get("flange_bisector") else None
    # V2 ``panels.trim_finish``: black trim parts (seals, cowl, B-pillar applique) get a crisp
    # moulded edge radius, and every panel takes ``glass_edge_gap`` against glazing.
    tf = spec.data["panels"].get("trim_finish")
    for L, pms in meshed:
        for pm in pms:
            pm.meta["surface"] = L.surface  # lets inserts sample the exact design surface
            design_panels.append((L.name, pm.label, pm))
            centre = pm.label in CENTRE_LABELS
            if centre:
                snap_tol = spec.data["panels"].get("mirror_snap_tol")
                pm = mirror_weld(pm, tol=snap_tol, snap=True) if snap_tol else mirror_weld(pm)
            if pm.label.startswith("void:"):
                voids.setdefault(pm.label, []).append(pm)
                if not centre:
                    voids[pm.label].append(mirror_copy(pm, pm.label))
                continue
            glass = pm.label.startswith("glass")
            if glass:
                n = vertex_normals(pm.verts, np.asarray(pm.faces))
                pm.verts = pm.verts - n * 0.004  # glazing sits just inside the body surface
                if spec.data["panels"].get("glass_clear_flange"):
                    # V2: the glass edge stops inside the aperture flange (bonded behind it) instead
                    # of running through the neighbouring panels' return flanges.
                    fin = finish_panel(pm, gap + 2 * rad + 0.004, 0.001, lambda tag: 0.004)
                else:
                    fin = finish_panel(pm, gap * 0.6, 0.001, lambda tag: 0.004)
            else:
                trim = bool(tf) and pm.label in tf.get("labels", ())
                gfor = None
                if tf:
                    gg = float(tf.get("glass_edge_gap", gap))
                    gfor = (lambda tag, _g=gap, _gg=gg: _gg if tag.startswith("glass") else _g)
                fin = finish_panel(pm, gap, float(tf["edge_radius"]) if trim else rad, depth_for, flange_normal=flange_normal,
                                   flange_scale=flange_normal.scale if flange_normal is not None else None,
                                   fold_guard=bool(spec.data["panels"].get("shrink_fold_guard")), gap_for=gfor,
                                   seam_clearance=float(spec.data["panels"].get("flange_seam_clearance", 0.0)))
                if "fold_guard" in fin.meta:
                    report.setdefault("fold_guard", {})[pm.label] = fin.meta["fold_guard"]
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


def _skin_ceiling(comps: list, cell: float = 0.02):
    """Height map of the outer skin (max z of body-panel vertices per (x, y) cell) used to keep
    wheel-arch liners under the bonnet/deck."""
    pts = np.vstack([c.verts for c in comps if c.category in ("body_panel",) and not c.name.endswith("_R")])
    key = np.floor(pts[:, :2] / cell).astype(int)
    top: dict = {}
    for (i, j), z in zip(map(tuple, key), pts[:, 2]):
        if z > top.get((i, j), -1.0):
            top[(i, j)] = z

    def ceil(x, y):
        i, j = int(np.floor(x / cell)), int(np.floor(abs(y) / cell))
        # Inboard neighbours and the cell itself only: on the curved fender, outboard cells hold just
        # the low arch-lip part of the skin, which is not over the liner.
        zs = [top[(i + a, j + b)] for a in (-1, 0, 1) for b in (-1, 0) if (i + a, j + b) in top]
        return min(zs) if zs else np.inf
    return ceil


def _swept_radius(tire, sus: dict, front: bool):
    """Liner radius per direction (x-z angle about the static wheel centre): the furthest point of
    the tyre envelope swept over bump travel and, for steered wheels, +-lock (vertical steer axis,
    as in :mod:`stance`), plus ``liner_clearance``. Returns a function of the angle (radians)."""
    from .stance import tyre_envelope
    env = tyre_envelope(tire.radius, tire.width)
    bump = sus["front_bump" if front else "rear_bump"]
    lock = sus["steer_lock_deg"] if front else 0.0
    pts = []
    for st in np.linspace(-lock, lock, 9 if front else 1):
        a = math.radians(st)
        Rz = np.array([[math.cos(a), -math.sin(a), 0], [math.sin(a), math.cos(a), 0], [0, 0, 1]])
        for bz in np.linspace(0, bump, 4):
            pts.append(env @ Rz.T + [0, 0, bz])
    pts = np.vstack(pts)
    ang = np.arctan2(pts[:, 2], pts[:, 0])
    rad = np.hypot(pts[:, 0], pts[:, 2])
    bins = np.linspace(-math.pi, math.pi, 181)
    need = np.full(len(bins), tire.radius)
    k = np.clip(np.searchsorted(bins, ang), 0, len(bins) - 1)
    np.maximum.at(need, k, rad)
    # Widen each bin's demand by +-4 degrees so the liner never dips between samples.
    need = np.max([np.roll(need, s) for s in range(-2, 3)], axis=0) + sus["liner_clearance"]
    return lambda phi: float(np.interp(phi, bins, need))


def liners_v2(spec: DesignSpec, body, panels: list) -> list[Component]:
    """Wheel-arch liners sized for the suspension envelope: the tub's inner radius is the tyre
    radius plus bump travel plus clearance, from the arch rim inboard to the tub wall, and every
    point is kept ``skin_gap`` under the outer skin (bonnet / deck)."""
    sus = spec.data["suspension"]
    ceil = _skin_ceiling(panels)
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
        # V2 ``suspension.liner_bumper_end_trim_deg``: the tub stops this many degrees short of
        # the arch's rocker-level end on the bumper side, where the front lip / rear valance
        # underside closes the arch (the tub end otherwise runs through that underside).
        a1 += (1.0 if front else -1.0) * float(sus.get("liner_bumper_end_trim_deg", 0.0))
        uv = body.arc(front, a0, a1, 72)
        rim = body.S(uv[:, 0], uv[:, 1])
        gap_in = sus["liner_inboard_gap"]["front" if front else "rear"]
        y_in = track / 2 - tire.width / 2 - gap_in
        y_tyre = track / 2 + tire.width / 2
        rl_of = _swept_radius(tire, sus, front)
        rows = []
        # Row 0: just inside the arch lip at the opening radius; row 1: a radial flange out to the
        # tub radius, outboard of the tyre's outer face; then the tub at rl across to the inner wall.
        ys = [None, None] + list(np.linspace(0, 1, 6))
        nrow = len(ys)
        for r_i, yy in enumerate(ys):
            ring = []
            for p in rim:
                d = _unit(np.array([p[0] - cx, 0, p[2] - cz]))
                rl = max(R + 0.006, rl_of(math.atan2(d[2], d[0])))
                y_lip = p[1] - sus["lip_inset"]
                y_out = min(y_lip, max(y_tyre + sus["liner_clearance"], y_lip - 0.03))
                if r_i == 0:
                    rad, y = R + 0.004, y_lip
                elif r_i == 1:
                    rad, y = rl, y_out
                else:
                    rad, y = rl, y_out + (y_in - y_out) * yy
                q = np.array([cx, 0, cz]) + d * rad + np.array([0, y, 0])
                q[2] = min(q[2], ceil(q[0], q[1]) - sus["skin_gap"])
                ring.append(q)
            rows.append(ring)
        v = np.array(rows).reshape(-1, 3)
        f = P.grid_faces(nrow, len(rim))
        ring_idx = list(range((nrow - 1) * len(rim), nrow * len(rim)))
        cen = np.array([cx, y_in, cz - 0.05])
        v, fc = P.cap(v, ring_idx, cen)
        nm = "front" if front else "rear"
        out.append(_comp(f"liner_{nm}_L", "liner", "underbody", (v, P.flip_faces(f) + fc)))
        out.append(_comp(f"liner_{nm}_R", "liner", "underbody", (v * [1, -1, 1], f + P.flip_faces(fc))))
    return out


def liners_and_floor(spec: DesignSpec, body, panels: list | None = None) -> list[Component]:
    out = []
    if spec.data.get("suspension") and panels is not None:
        out += liners_v2(spec, body, panels)
    for front in (() if out else (True, False)):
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
    clear = spec.data.get("underbody_clear_liners")
    if clear and spec.data.get("suspension"):
        # V2: the floor pan stops at the wheel tubs instead of running through them: between the
        # arch ends its half-width is held inboard of the liner's inner wall by ``clear``.
        sus = spec.data["suspension"]
        for front in (True, False):
            cx, _, R = spec.arch(front)
            tire = spec.tire_f if front else spec.tire_r
            track = spec.pk["track_front" if front else "track_rear"]
            y_in = track / 2 - tire.width / 2 - sus["liner_inboard_gap"]["front" if front else "rear"]
            lim = y_in - float(clear)
            m = np.abs(v[:, 0] - cx) <= R + 0.06
            v[m, 1] = v[m, 1] * min(1.0, lim / 0.60)  # scale the rows (no collapsed faces)
    out.append(_comp("underbody_centre", "underbody", "underbody", (v, P.flip_faces(P.grid_faces(len(ys), len(xs))))))
    xs2 = np.linspace(-0.92, 0.92, 24)
    for sgn, nm in ((1, "L"), (-1, "R")):
        ys2 = np.linspace(0.60, 0.83, 4) * sgn
        v = np.array([[x, y, 0.135] for y in ys2 for x in xs2])
        f = P.grid_faces(len(ys2), len(xs2))
        out.append(_comp(f"underbody_side_{nm}", "underbody", "underbody", (v, P.flip_faces(f) if sgn > 0 else f)))
    return out


def _clip_polyline_y(W: np.ndarray, y_lim: float) -> np.ndarray:
    """Part of a polyline starting on the centreline with |y| <= y_lim (end point interpolated)."""
    out = [W[0]]
    for a, b in zip(W[:-1], W[1:]):
        if abs(b[1]) <= y_lim:
            out.append(b)
            continue
        t = (y_lim - abs(a[1])) / max(abs(b[1]) - abs(a[1]), 1e-12)
        out.append(a + (b - a) * t)
        break
    return np.array(out)


def _box_clear_wheels(spec: DesignSpec, box, margin: float = 0.03):
    """Narrow a placeholder box (verts, faces) so that, where it overlaps a wheel's x range, it
    stays inboard of the wheel-arch liner's inner wall (V2 packaging check)."""
    v, f = box
    v = np.array(v, float)
    sus = spec.data["suspension"]
    for front in (True, False):
        cx = spec.pk["front_axle_x" if front else "rear_axle_x"]
        tire = spec.tire_f if front else spec.tire_r
        gap_in = sus["liner_inboard_gap"]["front" if front else "rear"]
        y_in = spec.pk["track_front" if front else "track_rear"] / 2 - tire.width / 2 - gap_in - margin
        reach = tire.radius + sus["liner_clearance"] + 0.06
        if v[:, 0].max() > cx - reach and v[:, 0].min() < cx + reach:
            v[:, 1] = np.clip(v[:, 1], -y_in, y_in)
    return v, f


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
    if d["aero"].get("side_skirt_respect_ground_clearance"):
        # V2: compress the blade's drop so its lowest edge stays at or above the spec ground
        # clearance (V1's blade hung 28 mm below the sill, under the stated clearance).
        gc = spec.pk["ground_clearance"]
        rows = []
        for p in base:
            k = min(1.0, max(0.0, (p[2] + 0.01 - gc) / 0.036))
            rows.append([p + np.array([0, a, 0.01 + (b - 0.01) * k]) for a, b in sec])
    else:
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
    Wr = np.asarray(rear_info["W"][0])
    if dfz.get("clear_wheels"):
        # V2: the ramp spans only the width between the rear tyres' inner faces (less a
        # clearance); V1's ramp ran under the bumper ends straight into the tyres.
        y_lim = spec.pk["track_rear"] / 2 - spec.tire_r.width / 2 - dfz["clear_wheels"]
        Wr = _clip_polyline_y(Wr, y_lim)
    Wr = _resample(Wr, 30)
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
    if "exhaust" not in d.get("fascia_v2", {}):  # V2: tips sit inside modelled bumper apertures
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
    if spec.data.get("suspension"):
        tub = [_box_clear_wheels(spec, b) for b in tub]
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


def _needle_faces(v: np.ndarray, faces: list, needle: float) -> list[int]:
    """Indices of faces that are needles by the validate.polygon_quality rule (vectorised for
    triangles and quads; a quad counts when its better diagonal still gives a needle)."""
    from .validate import polygon_quality
    bad = []
    tri = [k for k, f in enumerate(faces) if len(f) == 3]
    quad = [k for k, f in enumerate(faces) if len(f) == 4]

    def ratio(a, b, c):
        ar = 0.5 * np.linalg.norm(np.cross(b - a, c - a), axis=1)
        L = np.maximum(np.maximum(np.linalg.norm(a - b, axis=1), np.linalg.norm(b - c, axis=1)), np.linalg.norm(c - a, axis=1))
        return ar / np.maximum(L * L, 1e-30)
    if tri:
        F = np.array([faces[k] for k in tri])
        r = ratio(v[F[:, 0]], v[F[:, 1]], v[F[:, 2]])
        bad += [tri[i] for i in np.nonzero(r < needle)[0]]
    if quad:
        F = np.array([faces[k] for k in quad])
        a, b, c, d = (v[F[:, i]] for i in range(4))
        best = np.maximum(np.minimum(ratio(a, b, c), ratio(a, c, d)), np.minimum(ratio(a, b, d), ratio(b, c, d)))
        cand = np.nonzero(best < needle * 4)[0]
        bad += [quad[i] for i in cand if polygon_quality(v, [faces[quad[i]]])["needles"]]
    for k, f in enumerate(faces):
        if len(f) > 4 and polygon_quality(v, [f])["needles"]:
            bad.append(k)
    return sorted(bad)


def remove_slivers(c: Component, needle: float = 1e-3, collapse_below: float = 5e-4) -> Component:
    """V2 export hygiene after :func:`clean_component`: a needle face with an edge shorter than
    ``collapse_below`` has that edge collapsed (its two vertices merged at their midpoint, so
    neighbours stay connected); a needle with no short edge is a zero-width fold and is dropped.
    Counts are recorded in ``meta["slivers"]`` so the report can state them."""
    v = c.verts.copy()
    faces = [tuple(f) for f in c.faces]
    bad = _needle_faces(v, faces, needle)
    if not bad:
        return c
    parent = list(range(len(v)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    collapsed = 0
    for k in bad:
        f = faces[k]
        e = min(((f[i], f[(i + 1) % len(f)]) for i in range(len(f))), key=lambda ab: np.linalg.norm(v[ab[0]] - v[ab[1]]))
        if np.linalg.norm(v[e[0]] - v[e[1]]) < collapse_below:
            a, b = find(e[0]), find(e[1])
            if a != b:
                v[a] = 0.5 * (v[a] + v[b])
                parent[b] = a
                collapsed += 1
    nf = []
    for f in faces:
        q = []
        for i in f:
            j = find(i)
            if not q or q[-1] != j:
                q.append(j)
        if len(q) > 1 and q[0] == q[-1]:
            q.pop()
        if len(set(q)) >= 3:
            nf.append(tuple(q))
    cc = clean_component(Component(c.name, c.category, c.material, v, nf, c.meta))
    still = set(_needle_faces(cc.verts, list(cc.faces), needle))
    faces2 = [f for k, f in enumerate(cc.faces) if k not in still]
    meta = dict(c.meta, slivers={"collapsed_edges": collapsed, "dropped_folded_faces": len(still)})
    return Component(c.name, c.category, c.material, cc.verts, faces2, meta)


def build_all(spec: DesignSpec) -> tuple[list[Component], dict]:
    comps, info = build_body(spec)
    body = info["body"]
    comps += wheel_parts(spec)
    if spec.data.get("fascia_v2"):
        from .fascia import fascia_parts_v2
        gap, rad = spec.data["panels"]["gap"], spec.data["panels"]["edge_radius"]
        parts_v2, info["fascia_report"] = fascia_parts_v2(spec, info["voids"], rim_inset=gap / 2 + rad + 0.0012)
        comps += parts_v2
    else:
        comps += opening_parts(spec, info["voids"])
    comps += liners_and_floor(spec, body, comps)
    comps += aero_and_details(spec, body, body.front_info, body.rear_info)
    comps = [clean_component(c) for c in comps]
    if spec.data["panels"].get("export_sliver_pass"):
        comps = [remove_slivers(c) for c in comps]
        info["slivers"] = {c.name: c.meta["slivers"] for c in comps if "slivers" in c.meta}
    return comps, info
