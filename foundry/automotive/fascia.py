"""V2 fascia inserts (Phase 2B.2.1): every opening is modelled with real depth.

Each ``void:<kind>`` aperture from the front/rear layouts becomes a recessed opening built by
:func:`foundry.automotive.surfacing.openings.recessed_opening`: an entry roll just inside the
body panel's rolled edge, drafted walls down to a floor, and layers (lens, slats, blades, tips)
placed at explicit depths behind the outer surface. Nothing is a flat overlay or decal: lamp
lenses sit ``lens_setback`` metres inside a housing, light guides are tubes inside that housing,
grille slats and intake blades are solid blades between the walls, exhaust tips sit inside their
apertures.
"""

from __future__ import annotations

import numpy as np

from . import parts as P
from .curves import unit
from .layout import PanelMesh, vertex_normals
from .surfacing.openings import recessed_opening


def _rect(w, h):
    return np.array([(-w / 2, -h / 2), (w / 2, -h / 2), (w / 2, h / 2), (-w / 2, h / 2)])


def _flip(f):
    return [tuple(reversed(q)) for q in f]


def _surf_strip(pm: PanelMesh, sw_points, depth: float, section=None, radius: float = 0.004, n: int = 48):
    """Blade or tube along a path in the aperture's normalised (s, w) box, evaluated on the exact
    region surface (``pm.meta["surface"]``) and held ``depth`` behind it. For a mirror-welded
    centre aperture s runs across the full width (0 = right edge, 1 = left edge); a mirrored copy
    is reflected to the right side."""
    from .coupe import _outward
    F = pm.meta["surface"]
    mir = pm.meta.get("mirrored")
    uv = pm.uv
    s0, s1 = float(uv[:, 0].min()), float(uv[:, 0].max())
    w0, w1 = float(uv[:, 1].min()), float(uv[:, 1].max())
    key = np.asarray(sw_points, float)
    d = np.linalg.norm(np.diff(key, axis=0), axis=1)
    cum = np.concatenate([[0], np.cumsum(d)])
    tq = np.linspace(0, cum[-1], n)
    sn, wn = np.interp(tq, cum, key[:, 0]), np.interp(tq, cum, key[:, 1])
    if mir == "welded":
        u = 2 * sn - 1
        ss, sgn = s0 + np.abs(u) * (s1 - s0), np.where(u < 0, -1.0, 1.0)
    else:
        ss, sgn = s0 + sn * (s1 - s0), np.full(n, -1.0 if mir == "copy" else 1.0)
    ww = w0 + wn * (w1 - w0)
    h = 1e-3
    p = F(ss, ww)
    nrm = np.cross(F(ss + h, ww) - F(ss - h, ww), F(ss, ww + h) - F(ss, ww - h))
    nrm /= np.maximum(np.linalg.norm(nrm, axis=1, keepdims=True), 1e-30)
    nrm *= np.sign((nrm * _outward(p)).sum(1, keepdims=True))
    p[:, 1] *= sgn
    nrm[:, 1] *= sgn
    path = p - nrm * depth
    if section is None:
        section = np.array([(radius * np.cos(a), radius * np.sin(a)) for a in np.linspace(0, 2 * np.pi, 10, endpoint=False)])
    return P.sweep(path, section, up=unit(nrm.mean(0)))


def _comp(name, cat, mat, vf, **meta):
    from .assemble import Component  # local import: assemble imports this module
    v, f = vf
    return Component(name, cat, mat, np.asarray(v, float), [tuple(int(i) for i in q) for q in f], meta)


def fascia_parts_v2(spec, voids: dict, rim_inset: float) -> tuple[list, dict]:
    """Returns (components, report). ``rim_inset``: how far inside the design rim the walls start
    (half panel gap + edge radius + clearance, so they clear the panel's rolled edge)."""
    cfg = spec.data["fascia_v2"]
    out, rep = [], {}
    for label, pms in voids.items():
        kind = label.split(":", 1)[1]
        c = cfg.get(kind)
        if c is None:
            continue
        for k, pm in enumerate(pms):
            side = "" if len(pms) == 1 else ("_L" if k == 0 else "_R")
            nm = f"{kind}{side}"
            o = recessed_opening(pm.verts, pm.faces, depth=c["depth"], entry_radius=c["entry_radius"], rim_inset=rim_inset,
                                 draft=c["draft"], round_corners=bool(cfg.get("round_corners")))
            W, wf = o["walls"]
            fv, ff = o["floor"]
            rep[nm] = {"depth_m": c["depth"], "entry_radius_m": c["entry_radius"], "draft": c["draft"], "rim_vertices": len(o["rim_loop"])}
            if kind == "headlamp":
                out.append(_comp(f"{nm}_housing", "lamp", "lamp_housing", P.merge((W, wf), (fv, _flip(ff)))))
                lv, lf = o["layer"](c["lens_setback"])
                out.append(_comp(f"{nm}_lens", "lamp", "lens", (lv, lf)))
                dg = c["lens_setback"] + 0.012
                out.append(_comp(f"{nm}_drl", "lamp", "drl", P.merge(
                    _surf_strip(pm, [(0.08, 0.76), (0.70, 0.72), (0.90, 0.60)], dg, radius=0.004),
                    _surf_strip(pm, [(0.14, 0.32), (0.50, 0.30)], dg, radius=0.003))))
                bowls = [_surf_strip(pm, [(s_ - 0.05, 0.50), (s_ + 0.05, 0.50)], dg + 0.02, radius=0.019, n=6) for s_ in (0.30, 0.52)]
                out.append(_comp(f"{nm}_projectors", "lamp", "reflector", P.merge(*bowls)))
                rep[nm]["lens_setback_m"] = c["lens_setback"]
            elif kind == "taillamp":
                out.append(_comp(f"{nm}_housing", "lamp", "lamp_housing", P.merge((W, wf), (fv, _flip(ff)))))
                lv, lf = o["layer"](c["lens_setback"])
                out.append(_comp(f"{nm}_lens", "lamp", "lens_red", (lv, lf)))
                dg = c["lens_setback"] + 0.012
                out.append(_comp(f"{nm}_light_guides", "lamp", "tail_emit", P.merge(
                    _surf_strip(pm, [(0.06, 0.68), (0.94, 0.62)], dg, radius=0.0035),
                    _surf_strip(pm, [(0.70, 0.28), (0.92, 0.42)], dg, radius=0.003),
                    _surf_strip(pm, [(0.50, 0.28), (0.68, 0.42)], dg, radius=0.003))))
                rep[nm]["lens_setback_m"] = c["lens_setback"]
            elif kind == "grille":
                out.append(_comp(f"{nm}_bezel", "grille", "gloss_black", (W, wf)))
                out.append(_comp(f"{nm}_back_mesh", "grille", "grille_mesh", (fv, _flip(ff))))
                slats = [_surf_strip(pm, [(0.035, w), (0.965, w)], c["slat_depth"], section=_rect(0.004, 0.022), n=64)
                         for w in np.linspace(0.16, 0.84, c["slats"])]
                struts = [_surf_strip(pm, [(s_, 0.07), (s_, 0.93)], c["slat_depth"] + 0.01, section=_rect(0.006, 0.018), n=16)
                          for s_ in (0.32, 0.68)]
                out.append(_comp(f"{nm}_slats", "grille", "gloss_black", P.merge(*slats, *struts)))
                rep[nm]["slats"] = c["slats"]
            elif kind == "intake":
                out.append(_comp(f"{nm}_duct", "intake", "satin_black", (W, wf)))
                out.append(_comp(f"{nm}_mesh", "intake", "grille_mesh", (fv, _flip(ff))))
                blades = [_surf_strip(pm, [(s_, 0.08), (s_, 0.92)], c["blade_depth"], section=_rect(0.004, 0.030), n=16)
                          for s_ in np.linspace(0.22, 0.78, c["blades"])]
                out.append(_comp(f"{nm}_blades", "intake", "carbon", P.merge(*blades)))
                rep[nm]["blades"] = c["blades"]
            elif kind == "plate":
                out.append(_comp(f"{nm}_recess", "trim", "satin_black", P.merge((W, wf), (fv, _flip(ff)))))
                cen = fv.mean(0)
                nrm = unit(vertex_normals(fv, np.asarray(ff)).mean(0))
                out.append(_comp(f"{nm}_plate", "trim", "plate", (cen + (fv - cen) * 0.88 + nrm * 0.004, ff)))
            elif kind == "exhaust":
                out.append(_comp(f"{nm}_recess", "exhaust", "satin_black", P.merge((W, wf), (fv, _flip(ff)))))
                rim = pm.verts[o["rim_loop"]]
                cen = rim.mean(0)
                ax = -unit(vertex_normals(pm.verts, np.asarray(pm.faces)).mean(0))
                span_y = float(np.ptp(rim[:, 1]))
                span_z = float(np.ptp(rim[:, 2]))
                n_tips = int(c.get("tips", 2))
                r = min(span_z * 0.5 - rim_inset - 0.012, span_y / (2 * n_tips) - rim_inset - 0.006)
                tips = []
                for t in range(n_tips):
                    yy = cen[1] + (t - (n_tips - 1) / 2) * span_y / n_tips
                    ctr = np.array([cen[0], yy, cen[2]]) + ax * c["tip_inset"]
                    prof = np.array([(r - 0.005, -0.095), (r, -0.095), (r, 0.0), (r - 0.003, 0.004), (r - 0.007, -0.004), (r - 0.007, -0.085)])
                    tips.append(P.lathe(prof, 32, ctr, -ax, np.array([0, 0, 1.0])))
                out.append(_comp(f"{nm}_tips", "exhaust", "exhaust", P.merge(*tips), smooth_angle=60))
                rep[nm].update(tips=n_tips, tip_radius_m=round(r, 4), tip_inset_m=c["tip_inset"])
    return out, rep
