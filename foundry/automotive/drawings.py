"""Orthographic design drawings and control-cage views (Phase 2B.2.1), numpy + Pillow only.

The drawings are generated from the same meshes as the exports, never traced or painted:

* Faces of every component are projected orthographically, flat-shaded by category (paint,
  glass, lamps, openings, tyres, trim) and depth-sorted (painter's algorithm).
* Panel lines are the boundaries of the design panels (the shut lines the mesher produced) and
  of every opening (lamp, grille, intake, plate, exhaust apertures). They are drawn in the same
  depth sort with a small bias toward the viewer, so lines behind the body are hidden.
* Dimension lines show values measured from the generated mesh (``validate.measure_package``).
* The control-cage view draws the patch-layout network (layout edges sampled on the surface):
  the low-density cage the mesher fills, over the shaded body.

Images are rendered at 2x and downsampled (antialiasing).
"""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

CAT_RGB = {
    "body_panel": (196, 198, 202), "trim": (70, 72, 76), "glass": (120, 150, 170), "lamp": (235, 232, 215),
    "grille": (40, 42, 45), "intake": (40, 42, 45), "exhaust": (120, 120, 125), "aero": (55, 57, 60),
    "wheel": (60, 60, 62), "liner": (35, 35, 36), "underbody": (45, 45, 47), "mirror": (196, 198, 202),
    "interior_placeholder": (30, 30, 32),
}
MAT_RGB = {"lens_red": (190, 50, 45), "tail_emit": (220, 70, 60), "drl": (250, 250, 245), "rim": (150, 150, 155),
           "tyre": (38, 38, 40), "carbon": (55, 57, 60), "plate": (230, 230, 225)}

# view: (right axis, up axis, toward-viewer axis) as world unit vectors
VIEWS = {
    "side": (np.array([-1.0, 0, 0]), np.array([0, 0, 1.0]), np.array([0, 1.0, 0])),
    "front": (np.array([0, 1.0, 0]), np.array([0, 0, 1.0]), np.array([1.0, 0, 0])),
    "rear": (np.array([0, -1.0, 0]), np.array([0, 0, 1.0]), np.array([-1.0, 0, 0])),
    "top": (np.array([-1.0, 0, 0]), np.array([0, -1.0, 0]), np.array([0, 0, 1.0])),
}


def view_axes(name: str):
    if name in VIEWS:
        return VIEWS[name]
    if name == "three_quarter_front":
        f = np.array([0.78, 0.55, 0.30])
    elif name == "three_quarter_rear":
        f = np.array([-0.78, 0.55, 0.32])
    else:
        raise KeyError(name)
    f = f / np.linalg.norm(f)
    r = np.cross([0, 0, 1.0], f)
    r /= np.linalg.norm(r)
    r = -r
    u = np.cross(f, r) * -1
    return r, u / np.linalg.norm(u), f


def _tris(c):
    v = np.asarray(c.verts, float)
    t = []
    for f in c.faces:
        for k in range(1, len(f) - 1):
            t.append((f[0], f[k], f[k + 1]))
    t = np.array(t, int).reshape(-1, 3)
    return v[t]


def _boundary_segments(pm):
    from .layout import boundary_edges
    e = boundary_edges(pm.faces)
    return np.array([(pm.verts[a], pm.verts[b]) for a, b in e]).reshape(-1, 2, 3)


def render_view(comps, view: str, out: Path, line_sets=None, width_px: int = 2400, title: str = "",
                dims: list | None = None, margin: float = 0.18, line_bias: float = 0.004, light=None,
                shade_cats: set | None = None) -> dict:
    """``line_sets``: [(segments (n, 2, 3), rgb, width_px)]. ``dims``: [(label, p0, p1, offset_m)]
    drawn as dimension lines in the view plane. Returns a small report."""
    R, U, F = view_axes(view)
    tri_all, col_all = [], []
    L = light if light is not None else (F * 0.75 + np.array([0.2, 0.3, 0.6]))
    L = L / np.linalg.norm(L)
    for c in comps:
        if shade_cats is not None and c.category not in shade_cats:
            continue
        T = _tris(c)
        if not len(T):
            continue
        base = np.array(MAT_RGB.get(c.material, CAT_RGB.get(c.category, (160, 160, 160))), float)
        n = np.cross(T[:, 1] - T[:, 0], T[:, 2] - T[:, 0])
        nn = np.linalg.norm(n, axis=1, keepdims=True)
        n = n / np.maximum(nn, 1e-30)
        lam = np.abs(n @ L)
        k = (0.50 + 0.50 * lam)[:, None]
        tri_all.append(T)
        col_all.append(np.clip(base[None] * k, 0, 255))
    T = np.vstack(tri_all)
    C = np.vstack(col_all)
    pu, pv, pd = T @ R, T @ U, T @ F
    lo_u, hi_u, lo_v, hi_v = pu.min(), pu.max(), pv.min(), pv.max()
    span_u, span_v = hi_u - lo_u, hi_v - lo_v
    S = 2  # supersample
    W = width_px * S
    scale = W / (span_u * (1 + 2 * margin))
    H = int(span_v * scale + 2 * margin * span_u * scale * 0.55) + int(90 * S)
    ox = margin * span_u * scale - lo_u * scale
    oy = H - (margin * span_u * scale * 0.55) + lo_v * scale - int(40 * S)

    def P(u, v):
        return ox + u * scale, oy - v * scale

    img = Image.new("RGB", (W, H), (250, 250, 248))
    dr = ImageDraw.Draw(img)
    prims = []  # (depth, kind, index)
    depth_f = pd.mean(1)
    for i in range(len(T)):
        prims.append((depth_f[i], 0, i))
    segs_all = []
    for si, (segs, rgb, wpx) in enumerate(line_sets or []):
        if not len(segs):
            continue
        d = (segs @ F).max(1) + line_bias
        for j in range(len(segs)):
            prims.append((d[j], 1, len(segs_all)))
            segs_all.append((segs[j], rgb, wpx))
    prims.sort(key=lambda p: p[0])
    for d, kind, i in prims:
        if kind == 0:
            xy = [P(pu[i, k], pv[i, k]) for k in range(3)]
            col = tuple(int(x) for x in C[i])
            dr.polygon(xy, fill=col, outline=col)
        else:
            sg, rgb, wpx = segs_all[i]
            a, b = sg
            dr.line([P(a @ R, a @ U), P(b @ R, b @ U)], fill=rgb, width=max(1, int(wpx * S)))
    # dimensions
    try:
        font = ImageFont.truetype("arial.ttf", 13 * S)
        font_t = ImageFont.truetype("arial.ttf", 17 * S)
    except OSError:
        font = font_t = ImageFont.load_default()
    for label, p0, p1, off in (dims or []):
        a = np.array([p0 @ R, p0 @ U])
        b = np.array([p1 @ R, p1 @ U])
        dvec = b - a
        nrm = np.array([-dvec[1], dvec[0]]) / max(np.linalg.norm(dvec), 1e-9)
        a2, b2 = a + nrm * off, b + nrm * off
        for q, q2 in ((a, a2), (b, b2)):
            dr.line([P(*q), P(*(q2 + nrm * np.sign(off) * 0.02))], fill=(90, 90, 90), width=S)
        dr.line([P(*a2), P(*b2)], fill=(30, 30, 30), width=S)
        for q, sgn in ((a2, 1), (b2, -1)):
            t = dvec / max(np.linalg.norm(dvec), 1e-9) * sgn
            tip = np.array(P(*q))
            for rot in (0.35, -0.35):
                ca, sa = math.cos(rot), math.sin(rot)
                tt = np.array([t[0] * ca - t[1] * sa, t[0] * sa + t[1] * ca]) * np.array([1, -1])
                dr.line([tuple(tip), tuple(tip + tt * 12 * S)], fill=(30, 30, 30), width=S)
        mid = np.array(P(*((a2 + b2) / 2)))
        dr.text(tuple(mid + np.array([4 * S, -18 * S])), label, fill=(20, 20, 20), font=font)
    if title:
        dr.text((24 * S, 18 * S), title, fill=(20, 20, 20), font=font_t)
    # scale bar: 1 m
    x0, y0 = 24 * S, H - 30 * S
    dr.line([(x0, y0), (x0 + scale, y0)], fill=(20, 20, 20), width=2 * S)
    for k in range(11):
        xx = x0 + scale * k / 10
        dr.line([(xx, y0), (xx, y0 - (8 if k % 5 == 0 else 4) * S)], fill=(20, 20, 20), width=S)
    dr.text((x0 + scale + 8 * S, y0 - 16 * S), "1 m", fill=(20, 20, 20), font=font)
    img = img.resize((W // S, H // S), Image.LANCZOS)
    out.parent.mkdir(parents=True, exist_ok=True)
    img.save(out)
    return {"view": view, "path": str(out), "faces": int(len(T)), "lines": len(segs_all), "px_per_m": round(scale / S, 2)}


def panel_line_sets(design_panels, mirror: bool = True):
    """Design-panel shut lines and opening outlines (both halves)."""
    shut, openings, glass = [], [], []
    for region, label, pm in design_panels:
        segs = _boundary_segments(pm)
        if len(segs):
            segs = segs[~np.all(np.abs(segs[:, :, 1]) < 1e-4, axis=1)]  # the mirror plane is not a panel line
        tgt = openings if label.startswith("void:") else glass if label.startswith("glass") else shut
        tgt.append(segs)
        if mirror:
            tgt.append(segs * np.array([1, -1, 1]))
    cat = lambda xs: np.vstack(xs) if xs else np.zeros((0, 2, 3))  # noqa: E731
    return [(cat(shut), (20, 20, 22), 1.2), (cat(glass), (20, 40, 70), 1.2), (cat(openings), (150, 20, 20), 1.4)]


def cage_line_sets(layouts, mirror: bool = True, stride: int = 6):
    """Patch-layout network: every layout edge (its parameter polyline, decimated) evaluated on
    its region's surface. Returns (line_sets, node positions)."""
    segs, nodes = [], []
    for L in layouts:
        for e in L.edges.values():
            uv = np.asarray(e.uv, float)
            idx = sorted(set(list(range(0, len(uv), stride)) + [len(uv) - 1]))
            uv = uv[idx]
            p = L.surface(uv[:, 0], uv[:, 1])
            s = np.stack([p[:-1], p[1:]], 1)
            segs.append(s)
            if mirror:
                segs.append(s * np.array([1, -1, 1]))
            nodes += [p[0], p[-1]]
    return [(np.vstack(segs), (205, 70, 20), 1.6)], np.array(nodes)
