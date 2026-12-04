"""Deterministic demonstration panels for the surfacing library.

Three distinct panel configurations, each built only from library calls:

* ``door_panel``: a tumblehome door skin with a character-line crease over a concave scallop,
  a lower rocker ridge and a recessed door-handle pocket (opening with depth, roll and floor).
* ``fender_panel``: a rear quarter with a convex haunch, a flared wheel-arch lip whose arch is a
  layout boundary, and an asymmetric fuel-filler door (present on the left side only).
* ``hood_panel``: a hood with a central power bulge, two edge creases running lengthwise and two
  recessed vents with louvre layers.

Each returns a dict with the base and sculpted surfaces, the panel meshes (design surface and
finished panel with rolled edges), the declared feature lines and the validation reports, so the
tests can sweep parameters and check that every variation is still valid geometry.
"""

from __future__ import annotations

import math

import numpy as np

from ..layout import Layout
from .contracts import mesh_report, require
from .continuity import classify_sharp_edges, line_continuity
from .edges import RolledEdge
from .fields import Bump, Crease, Ridge, SculptField
from .openings import recessed_opening
from .refine import feature_grid, refine_patches, set_adaptive


def _finish(layout: Layout, sculpt: SculptField, F, label: str, edge: RolledEdge, openings: dict, side: int = 1) -> dict:
    pms = {pm.label: pm for pm in layout.mesh()}
    require(label in pms, f"layout produced no {label} panel")
    design = pms[label]
    finished = edge.apply(design)
    fl = sculpt.feature_lines()
    fl = [f for f in fl if f["side"] == "both" or (f["side"] == "left") == (side > 0)]
    cls = classify_sharp_edges(design.verts, design.faces, design.uv, fl)
    creases = {}
    for f in fl:
        p = np.asarray(f["path"], float)
        t = np.linspace(0.06, 0.94, 25)
        uv = np.stack([np.interp(t, np.linspace(0, 1, len(p)), p[:, 0]), np.interp(t, np.linspace(0, 1, len(p)), p[:, 1])], 1)
        d = p[-1] - p[0]
        across = np.array([-d[1], d[0]]) / np.linalg.norm(d)
        r = line_continuity(F, uv, across)
        creases[f["name"]] = {"declared_kink_deg": f["kink_deg"], "measured_g1_mean_deg": round(r["g1_mean_deg"], 2),
                              "measured_g1_max_deg": round(r["g1_max_deg"], 2), "g0_max": r["g0_max"]}
    opened = {}
    for vid, depth in openings.items():
        ap = pms.get(vid)
        require(ap is not None, f"layout produced no {vid} aperture")
        opened[vid] = recessed_opening(ap.verts, ap.faces, depth=depth, entry_radius=min(0.003, depth / 4), draft=0.2)
    reports = {"design": mesh_report(design.verts, design.faces), "finished": mesh_report(finished.verts, finished.faces),
               "sharp_edges": cls, "crease_g1": creases}
    for vid, o in opened.items():
        reports[vid + ":walls"] = mesh_report(*o["walls"])
        reports[vid + ":floor"] = mesh_report(*o["floor"])
    return {"design": design, "finished": finished, "apertures": {k: pms[k] for k in openings}, "openings": opened,
            "feature_lines": fl, "reports": reports}


# ----------------------------------------------------------------------------------------- door
def door_base(u, v):
    u, v = np.asarray(u, float), np.asarray(v, float)
    x = 1.10 * u
    z = 0.25 + 0.70 * v
    # Plan bow along the length and tumblehome above the shoulder (v ~ 0.62).
    y = 0.885 + 0.022 * np.sin(np.pi * u) - 0.10 * (v - 0.45) ** 2 - 0.05 * np.clip(v - 0.62, 0, None) ** 2
    return np.stack([x, y, z], -1)


def door_panel(lip: float = 0.0028, depth: float = 0.009, crease_v: float = 0.62, crease_rise: float = 0.04,
               handle_depth: float = 0.022, target: float = 0.012, rocker_height: float = 0.004) -> dict:
    crease = lambda u: crease_v + crease_rise * np.asarray(u, float)  # noqa: E731
    sculpt = SculptField([
        Crease(name="character_line", path=[(-0.05, crease(-0.05)), (1.05, crease(1.05))], lip=lip, above_width=0.05,
               depth=depth, below_width=0.20),
        Ridge(name="rocker_ridge", path=[(0.0, 0.16), (1.0, 0.16)], width=0.07, height=rocker_height, end_taper=0.05),
    ], outward=lambda p: np.tile([0.0, 1.0, 0.0], (len(p), 1)))
    F = sculpt.wrap(door_base)
    L = Layout("door", F)
    hb = lambda u: crease(u) + 0.075  # noqa: E731
    ht = lambda u: crease(u) + 0.125  # noqa: E731
    g = feature_grid(L, "d", [0.0, 0.60, 0.80, 1.0], [0.0, crease, hb, ht, 1.0], "door",
                     voids={(1, 2): "void:handle"}, target=target,
                     tags={"bottom": "underside", "top": "open", "left": "panel", "right": "panel"})
    return dict(_finish(L, sculpt, F, "door", RolledEdge(), {"void:handle": handle_depth}), sculpt=sculpt, surface=F,
                base=door_base, layout=L, grid=g)


# --------------------------------------------------------------------------------------- fender
ARCH_C = (0.60, 0.33)  # (x, z) metres
ARCH_R = 0.37
FENDER_Z0, FENDER_H = 0.33, 0.62  # skin from the arch-centre height (the sill cover is its own panel) up 620 mm


def fender_base(u, v):
    u, v = np.asarray(u, float), np.asarray(v, float)
    x = 1.20 * u
    z = FENDER_Z0 + FENDER_H * v
    y = 0.90 + 0.015 * np.sin(np.pi * u) - 0.10 * (v - 0.35) ** 2
    return np.stack([x, y, z], -1)


def _circ_uv(r: float, ang: float) -> tuple[float, float]:
    """Point on a circle about the arch centre; ang in radians from the top, negative = forward."""
    return ((ARCH_C[0] + r * math.sin(ang)) / 1.20, (ARCH_C[1] + r * math.cos(ang) - FENDER_Z0) / FENDER_H)


def _circ_edge(L: Layout, a: str, b: str, r: float, a0: float, a1: float, n: int = 48) -> None:
    pts = np.array([_circ_uv(r, t) for t in np.linspace(a0, a1, n)])
    pts[0], pts[-1] = L.points[a], L.points[b]
    L.edge(a, b, pts)


def fender_panel(side: int = 1, haunch_height: float = 0.024, lip_height: float = 0.006, fuel_door: bool = True,
                 target: float = 0.012, lip_offset: float = 0.055, adapt: float = 0.0, refine_band: float = 0.6,
                 split_deg: float = 45.0) -> dict:
    """Arch topology: a band of cells between the arch edge and the lip line (split radially at
    -split, 0, +split degrees), cells above the lip bounded by vertical columns from the split
    points, and an upper strip carrying the (left-only) fuel door. No cell has a corner below
    ~45 degrees, so transfinite interiors cannot fold."""
    require(side in (1, -1), "side must be +1 (left) or -1 (right)")
    require(0.03 <= lip_offset <= 0.09, "lip_offset must be 30-90 mm")
    require(20.0 <= split_deg <= 70.0, "split_deg must be 20-70")
    R, Rl = ARCH_R, ARCH_R + lip_offset
    th_a = math.acos((FENDER_Z0 - ARCH_C[1]) / R)  # where arch / lip meet the panel bottom
    th_l = math.acos((FENDER_Z0 - ARCH_C[1]) / Rl)
    sp = math.radians(split_deg)
    feats = [
        Bump(name="haunch", center=(0.62, 0.66), radii=(0.42, 0.20), height=haunch_height),
        # The lip path runs past the panel edge so it has no end effects on the panel.
        Ridge(name="arch_lip", path=[_circ_uv(R + 0.015, t) for t in np.linspace(-th_a - 0.35, th_a + 0.35, 71)], width=0.06,
              height=lip_height),
        Bump(name="fuel_door_dish", center=(0.87, 0.90), radii=(0.075, 0.075), height=-0.002, side="left"),
    ]
    sculpt = SculptField(feats, outward=lambda p: np.tile([0.0, 1.0, 0.0], (len(p), 1)))
    F = sculpt.wrap(fender_base, side)
    L = Layout(f"fender_{'L' if side > 0 else 'R'}", F)
    angs = [-sp, 0.0, sp]
    # Upper strip (v 0.80 .. 1.0) with columns at the lip split points and the fuel-door columns.
    ucols = [0.0] + [_circ_uv(Rl, a)[0] for a in angs] + [0.82, 0.92, 1.0]
    want_door = fuel_door and side > 0
    g = feature_grid(L, "fu", ucols, [0.80, 0.90, 1.0], "fender", voids={(4, 0): "void:fuel_door"} if want_door else {},
                     target=target, tags={"top": "panel", "left": "panel", "right": "panel"})
    P = L.point
    P("b0", 0.0, 0.0)
    P("b1", 1.0, 0.0)
    P("bL", *_circ_uv(Rl, -th_l)); L.points["bL"][1] = 0.0
    P("bR", *_circ_uv(Rl, th_l)); L.points["bR"][1] = 0.0
    P("aL", *_circ_uv(R, -th_a)); L.points["aL"][1] = 0.0
    P("aR", *_circ_uv(R, th_a)); L.points["aR"][1] = 0.0
    for k, a in enumerate(angs):
        P(f"l{k}", *_circ_uv(Rl, a))
        P(f"a{k}", *_circ_uv(R, a))
    # Lip and arch edges.
    lip_nodes = ["bL", "l0", "l1", "l2", "bR"]
    arch_nodes = ["aL", "a0", "a1", "a2", "aR"]
    la = [-th_l] + angs + [th_l]
    aa = [-th_a] + angs + [th_a]
    for k in range(4):
        _circ_edge(L, lip_nodes[k], lip_nodes[k + 1], Rl, la[k], la[k + 1])
        _circ_edge(L, arch_nodes[k], arch_nodes[k + 1], R, aa[k], aa[k + 1])
    # Band cells (arch -> lip).
    band = []
    for k in range(4):
        nm = f"band{k}"
        L.patch(nm, [arch_nodes[k], arch_nodes[k + 1]], [arch_nodes[k + 1], lip_nodes[k + 1]], [lip_nodes[k], lip_nodes[k + 1]],
                [arch_nodes[k], lip_nodes[k]], "fender", target)
        band.append(nm)
        L._get(arch_nodes[k], arch_nodes[k + 1])[0].tag = "arch"
    L._get("aL", "bL")[0].tag = "underside"
    L._get("aR", "bR")[0].tag = "underside"
    # Cells above the lip, up to the strip's bottom row.
    L.patch("A1", ["b0", "bL", "l0"], ["l0", "fu1_0"], ["fu0_0", "fu1_0"], ["b0", "fu0_0"], "fender", target)
    L.patch("A2", ["l0", "l1"], ["l1", "fu2_0"], ["fu1_0", "fu2_0"], ["l0", "fu1_0"], "fender", target)
    L.patch("B2", ["l1", "l2"], ["l2", "fu3_0"], ["fu2_0", "fu3_0"], ["l1", "fu2_0"], "fender", target)
    L.patch("B1", ["l2", "bR", "b1"], ["b1", "fu6_0"], ["fu3_0", "fu4_0", "fu5_0", "fu6_0"], ["l2", "fu3_0"], "fender", target)
    L._get("b0", "bL")[0].tag = "underside"
    L._get("bR", "b1")[0].tag = "underside"
    L._get("b0", "fu0_0")[0].tag = "panel"
    L._get("b1", "fu6_0")[0].tag = "panel"
    if adapt > 0:
        set_adaptive(L, [(lip_nodes[k], lip_nodes[k + 1]) for k in range(4)] + [(arch_nodes[k], arch_nodes[k + 1]) for k in range(4)], adapt)
    if refine_band < 1.0:
        refine_patches(L, band, refine_band)
    openings = {"void:fuel_door": 0.012} if want_door else {}
    return dict(_finish(L, sculpt, F, "fender", RolledEdge(), openings, side), sculpt=sculpt, surface=F, base=fender_base,
                layout=L, grid=g)


# ----------------------------------------------------------------------------------------- hood
def hood_base(u, v):
    u, v = np.asarray(u, float), np.asarray(v, float)
    y = -0.75 + 1.50 * u
    x = 1.10 * v
    z = 0.74 + 0.055 * (1 - (2 * u - 1) ** 2) + 0.075 * v - 0.02 * v * v
    return np.stack([x, y, z], -1)


def hood_panel(bulge: float = 0.016, crease_lip: float = 0.002, crease_depth: float = 0.004, vent_depth: float = 0.03,
               target: float = 0.014, crease_band: float = 0.025, band_refine: float = 0.5) -> dict:
    """``crease_band``: half-width (u) of the feature-aligned strips flanking each crease, meshed at
    ``band_refine`` x the panel target (local refinement where the crease shoulders curve hardest)."""
    require(0.01 <= crease_band <= 0.06, "crease_band must be 0.01-0.06")
    cu = (0.14, 0.86)
    feats = [
        Bump(name="power_bulge", center=(0.5, 0.58), radii=(0.24, 0.42), height=bulge),
        # Edge creases run lengthwise (columns u = cu); the scallop faces the fender side.
        Crease(name="hood_crease_R", path=[(cu[0], -0.05), (cu[0], 1.05)], lip=crease_lip, above_width=0.06,
               depth=crease_depth, below_width=0.12),
        Crease(name="hood_crease_L", path=[(cu[1], 1.05), (cu[1], -0.05)], lip=crease_lip, above_width=0.06,
               depth=crease_depth, below_width=0.12),
    ]
    sculpt = SculptField(feats, outward=lambda p: np.tile([0.0, 0.0, 1.0], (len(p), 1)))
    F = sculpt.wrap(hood_base)
    # Columns are u lines: build the grid in (v, u) by swapping parameters.
    Fs = lambda a, b: F(b, a)  # noqa: E731
    L = Layout("hood", Fs)
    b = crease_band
    g = feature_grid(L, "h", [0.0, 0.22, 0.38, 1.0],
                     [0.0, cu[0] - b, cu[0], cu[0] + b, 0.22, 0.33, 0.67, 0.78, cu[1] - b, cu[1], cu[1] + b, 1.0], "hood",
                     voids={(1, 4): "void:vent_R", (1, 6): "void:vent_L"}, target=target,
                     tags={"bottom": "panel", "top": "panel", "left": "panel", "right": "panel"})
    if band_refine < 1.0:
        refine_patches(L, [g["cells"][(i, j)] for i in range(3) for j in (1, 2, 8, 9)], band_refine)
    # Declared lines are swapped into the layout's (v, u) parameter order for classification.
    out = _finish_swapped(L, sculpt, Fs, "hood", {"void:vent_R": vent_depth, "void:vent_L": vent_depth})
    louvres = {}
    for vid, o in out["openings"].items():
        louvres[vid] = [o["layer"](vent_depth * f) for f in (0.35, 0.6)]
    return dict(out, sculpt=sculpt, surface=F, base=hood_base, layout=L, grid=g, louvres=louvres)


def _finish_swapped(L, sculpt, Fs, label, openings):
    class _Swapped:
        def feature_lines(self):
            return [dict(f, path=[(b, a) for a, b in f["path"]]) for f in sculpt.feature_lines()]
    return _finish(L, _Swapped(), Fs, label, RolledEdge(), openings)


EXAMPLES = {"door": door_panel, "fender": fender_panel, "hood": hood_panel}
