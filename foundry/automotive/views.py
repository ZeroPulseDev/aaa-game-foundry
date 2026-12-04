"""2B.1 design views drawn from the design specification (before any exterior mesh exists).

Produces a dimensioned orthographic sheet (side, top, front, rear; third-angle placement of the
end views around the side view, top view below) as SVG in millimetres at a declared scale, a
raster PNG of the same sheet, and a perspective line drawing of the 3-D design-curve network.

The SVG carries its scale (``data-scale``) and dimension annotations as text, which lets the
Phase 2A.2 ingestion pipeline be tested end to end on a sheet whose true dimensions are known.
"""

from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from .spec import T_LANDMARKS, DesignSpec


def _front_profile(spec: DesignSpec):
    cp = np.array(spec.data["front"]["center_profile"])  # (z, x)
    return cp[:, 1], cp[:, 0]


def _rear_profile(spec: DesignSpec):
    cp = np.array(spec.data["rear"]["center_profile"])
    return cp[:, 1], cp[:, 0]


def design_lines(spec: DesignSpec, field=None) -> dict[str, list[np.ndarray]]:
    """3-D polylines of the design-curve network (x forward, y left, z up), both sides."""
    f = field or spec.main_field(dx=0.01, n_per_seg=24)
    lines: dict[str, list[np.ndarray]] = {k: [] for k in ("silhouette", "landmark", "section", "wheel", "feature")}
    # Longitudinal landmark lines.
    for k, t in enumerate(T_LANDMARKS):
        pts = f(f.xs, np.full_like(f.xs, t))
        if k == 6:
            lines["silhouette"].append(pts)
        else:
            for sgn in (1, -1):
                lines["landmark"].append(pts * [1, sgn, 1])
    # Stations.
    for x in np.linspace(f.xs[0] + 0.05, f.xs[-1] - 0.05, 15):
        sec = f(np.full(120, x), np.linspace(0, 1, 120))
        lines["section"].append(np.vstack([sec, (sec * [1, -1, 1])[::-1]]))
    # Nose and tail centre profiles, bottom line.
    fx, fz = _front_profile(spec)
    lines["silhouette"].append(np.stack([fx, np.zeros_like(fx), fz], 1))
    rx, rz = _rear_profile(spec)
    lines["silhouette"].append(np.stack([rx, np.zeros_like(rx), rz], 1))
    # Wheels (tyre outlines in the side plane at the track).
    for name, c in spec.wheel_centres().items():
        tire = spec.tire_f if name[0] == "F" else spec.tire_r
        a = np.linspace(0, 2 * math.pi, 73)
        for r in (tire.radius, tire.rim_radius):
            lines["wheel"].append(np.stack([c[0] + r * np.cos(a), np.full_like(a, c[1] + math.copysign(tire.width / 2, c[1])), c[2] + r * np.sin(a)], 1))
    return lines


def _project(pts: np.ndarray, view: str) -> np.ndarray:
    if view == "side":  # looking at the left flank, nose to the left of the sheet? keep nose right
        return np.stack([pts[:, 0], pts[:, 2]], 1)
    if view == "top":
        return np.stack([pts[:, 0], pts[:, 1]], 1)
    if view == "front":  # looking rearward at the nose: vehicle +y appears on the sheet's right
        return np.stack([pts[:, 1], pts[:, 2]], 1)
    if view == "rear":
        return np.stack([-pts[:, 1], pts[:, 2]], 1)
    raise ValueError(view)


def orthographic_outlines(spec: DesignSpec, field=None) -> dict[str, dict[str, list[np.ndarray]]]:
    f = field or spec.main_field(dx=0.01, n_per_seg=24)
    xs = f.xs
    out: dict[str, dict[str, list[np.ndarray]]] = {v: {"outline": [], "detail": []} for v in ("side", "top", "front", "rear")}
    # --- side silhouette: top profile + nose/tail profiles + body bottom
    top = f(xs, np.ones_like(xs))
    bottom = f(xs, np.zeros_like(xs))
    fx, fz = _front_profile(spec)
    rx, rz = _rear_profile(spec)
    side_top = np.stack([xs, top[:, 2]], 1)
    nose = np.stack([fx, fz], 1)[::-1]
    tail = np.stack([rx, rz], 1)
    lower = np.stack([xs, bottom[:, 2]], 1)[::-1]
    out["side"]["outline"].append(np.vstack([tail[::-1], side_top, nose, lower]))
    for k in (1, 3, 4, 5):
        p = f(xs, np.full_like(xs, T_LANDMARKS[k]))
        out["side"]["detail"].append(p[:, [0, 2]])
    # --- plan: widest line, greenhouse rail, base
    wid = np.array([f(np.full(200, x), np.linspace(0, 0.5, 200))[:, 1].max() for x in xs])
    plan = np.stack([xs, wid], 1)
    nose_pl = np.stack([np.full(20, fx.max()), np.linspace(wid[-1], -wid[-1], 20)], 1)
    out["top"]["outline"].append(np.vstack([plan, nose_pl, (plan * [1, -1])[::-1], np.stack([np.full(20, rx.min()), np.linspace(-wid[0], wid[0], 20)], 1)]))
    gh = spec.data["greenhouse"]
    x_gh0, x_gh1 = gh["backlight_base_x"]["corner"], gh["windshield_base_x"]["corner"]
    for k in (3, 4, 5):
        p = f(xs, np.full_like(xs, T_LANDMARKS[k]))
        if k == 5:
            # The rail landmark is the greenhouse edge only between backlight base and windshield
            # base; outside that span it is an internal parameter line, not a visible feature.
            p = p[(xs >= x_gh0) & (xs <= x_gh1)]
        out["top"]["detail"] += [p[:, :2], p[:, :2] * [1, -1]]
    # --- end views: envelope of all sections
    secs = np.stack([f(np.full(160, x), np.linspace(0, 1, 160)) for x in xs])  # (nx, 160, 3)
    zgrid = np.linspace(secs[..., 2].min(), secs[..., 2].max(), 160)
    env = []
    for z in zgrid:
        m = np.abs(secs[..., 2] - z) < 0.006
        env.append(secs[..., 1][m].max() if m.any() else np.nan)
    env = np.array(env)
    ok = ~np.isnan(env)
    half = np.stack([env[ok], zgrid[ok]], 1)
    full = np.vstack([half, (half * [-1, 1])[::-1]])
    for v in ("front", "rear"):
        out[v]["outline"].append(full)
        # Greenhouse outline at the cabin station with the widest roof.
        xg = -0.55
        gh = f(np.full(80, xg), np.linspace(T_LANDMARKS[4], 1, 80))
        out[v]["detail"].append(np.vstack([gh[:, 1:], (gh[:, 1:] * [-1, 1])[::-1]]))
    # Wheels in each view.
    for name, c in spec.wheel_centres().items():
        tire = spec.tire_f if name[0] == "F" else spec.tire_r
        a = np.linspace(0, 2 * math.pi, 73)
        if c[1] > 0:
            out["side"]["outline"].append(np.stack([c[0] + tire.radius * np.cos(a), c[2] + tire.radius * np.sin(a)], 1))
            out["side"]["detail"].append(np.stack([c[0] + tire.rim_radius * np.cos(a), c[2] + tire.rim_radius * np.sin(a)], 1))
        y0, y1 = c[1] - tire.width / 2, c[1] + tire.width / 2
        rect = np.array([[y0, 0], [y1, 0], [y1, 2 * c[2]], [y0, 2 * c[2]], [y0, 0]])
        out["front" if name[0] == "F" else "rear"]["outline"].append(rect if name[0] == "F" else rect * [-1, 1])
        out["top"]["detail"].append(np.array([[c[0] - tire.radius, y0], [c[0] + tire.radius, y0], [c[0] + tire.radius, y1], [c[0] - tire.radius, y1], [c[0] - tire.radius, y0]]))
    return out


def write_sheet(spec: DesignSpec, out_dir: Path, scale: float = 20.0, field=None) -> dict:
    """Dimensioned orthographic sheet. ``scale`` = 1:scale; SVG user unit = 1 mm on paper."""
    out_dir.mkdir(parents=True, exist_ok=True)
    o = orthographic_outlines(spec, field)
    pk = spec.pk
    s = 1000.0 / scale  # paper mm per vehicle metre
    L, W, H = pk["length"], pk["width_body"], pk["height"]
    gap = 22.0
    # Third-angle layout: front view right of the side view (beside the nose), rear view left;
    # top view below the side view.
    side_x0 = 20 + W * s + gap
    side_y0 = 20
    pos = {
        "side": (side_x0 - spec.x_rear * s, side_y0 + H * s, 1, -1),
        "rear": (20 + W * s / 2, side_y0 + H * s, 1, -1),
        "front": (side_x0 + L * s + gap + W * s / 2, side_y0 + H * s, 1, -1),
        "top": (side_x0 - spec.x_rear * s, side_y0 + H * s + gap + 12 + W * s / 2, 1, 1),
    }
    page_w = side_x0 + L * s + gap + W * s + 20
    page_h = side_y0 + H * s + gap + 12 + W * s + 40
    svg = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{page_w:.1f}mm" height="{page_h:.1f}mm" viewBox="0 0 {page_w:.2f} {page_h:.2f}" data-scale="1:{scale:g}" data-units="mm">',
           f'<title>{spec.data["name"]} design views (1:{scale:g})</title>',
           '<rect x="0" y="0" width="100%" height="100%" fill="#ffffff"/>']

    def tr(view, pts):
        ox, oy, sx, sy = pos[view]
        if view == "top":
            return np.stack([ox + pts[:, 0] * s, oy - pts[:, 1] * s], 1)
        return np.stack([ox + pts[:, 0] * s * sx, oy + pts[:, 1] * s * sy], 1)

    def poly(pts, w, col="#000"):
        d = " ".join(f"{p[0]:.2f},{p[1]:.2f}" for p in pts)
        svg.append(f'<polyline points="{d}" fill="none" stroke="{col}" stroke-width="{w}"/>')

    for v, parts in o.items():
        for pts in parts["outline"]:
            poly(tr(v, pts), 0.5)
        for pts in parts["detail"]:
            poly(tr(v, pts), 0.25, "#444")
    # Dimensions (text carries the value in mm).
    def dim(view, a, b, off, label, vertical=False):
        A, B = tr(view, np.array([a])), tr(view, np.array([b]))
        A, B = A[0], B[0]
        if vertical:
            xline = max(A[0], B[0]) + off
            svg.append(f'<line x1="{xline:.2f}" y1="{A[1]:.2f}" x2="{xline:.2f}" y2="{B[1]:.2f}" stroke="#000" stroke-width="0.2"/>')
            svg.append(f'<text x="{xline + 1.5:.2f}" y="{(A[1] + B[1]) / 2:.2f}" font-size="3.2" data-dim-mm="{label}">{label}</text>')
        else:
            yline = max(A[1], B[1]) + off
            svg.append(f'<line x1="{A[0]:.2f}" y1="{yline:.2f}" x2="{B[0]:.2f}" y2="{yline:.2f}" stroke="#000" stroke-width="0.2"/>')
            svg.append(f'<text x="{(A[0] + B[0]) / 2 - 4:.2f}" y="{yline + 4:.2f}" font-size="3.2" data-dim-mm="{label}">{label}</text>')

    dim("side", (spec.x_rear, 0), (spec.x_front, 0), 6, f"{L * 1000:.0f}")
    dim("side", (pk["rear_axle_x"], 0), (pk["front_axle_x"], 0), 12, f"{pk['wheelbase'] * 1000:.0f}")
    dim("side", (spec.x_front, 0), (spec.x_front, H), 4, f"{H * 1000:.0f}", vertical=True)
    dim("top", (spec.x_front, -W / 2), (spec.x_front, W / 2), 4, f"{W * 1000:.0f}", vertical=True)
    svg.append(f'<text x="20" y="{page_h - 12:.1f}" font-size="4">{spec.data["name"]} · original ZeroPulse design · scale 1:{scale:g} · third-angle projection · dimensions in mm</text>')
    svg.append("</svg>")
    svg_path = out_dir / "design_views_orthographic.svg"
    svg_path.write_text("\n".join(svg), encoding="utf-8")
    # Raster of the same sheet (8 px per paper mm).
    ppm = 8
    img = Image.new("L", (int(page_w * ppm), int(page_h * ppm)), 255)
    dr = ImageDraw.Draw(img)
    for v, parts in o.items():
        for pts in parts["outline"]:
            dr.line([tuple(p) for p in (tr(v, pts) * ppm).tolist()], fill=0, width=4)
        for pts in parts["detail"]:
            dr.line([tuple(p) for p in (tr(v, pts) * ppm).tolist()], fill=90, width=2)
    png_path = out_dir / "design_views_orthographic.png"
    img.save(png_path, optimize=True)
    drawn = {}
    for v, parts in o.items():
        allp = np.vstack(parts["outline"] + parts["detail"])
        a, b = (allp[:, 0].ptp(), allp[:, 1].ptp())
        if v == "side":
            drawn.update(side_length=a, side_height=b)
        elif v == "top":
            drawn.update(top_length=a, top_width=b)
        else:
            drawn.update({f"{v}_width": a, f"{v}_height": b})
    truth = {"scale": f"1:{scale:g}",
             "drawn_extents_mm": {k: round(float(val) * 1000, 2) for k, val in drawn.items()},
             "note": "spec dimensions (length/width/height_mm) are design inputs; drawn_extents_mm are the extents of the lines "
                     "actually drawn per view (tyres touch below z = 0 by the static deflection; the section field may exceed the "
                     "spec width slightly) and are what an ingestion round trip must recover", "paper_mm_per_m": s, "raster_px_per_paper_mm": ppm,
             "length_mm": L * 1000, "width_mm": W * 1000, "height_mm": H * 1000, "wheelbase_mm": pk["wheelbase"] * 1000,
             "side_dim_line_px": [list(map(float, tr("side", np.array([[spec.x_rear, 0]]))[0] * ppm)), list(map(float, tr("side", np.array([[spec.x_front, 0]]))[0] * ppm))]}
    (out_dir / "design_views_truth.json").write_text(json.dumps(truth, indent=2), encoding="utf-8")
    return {"svg": svg_path, "png": png_path, "truth": truth}


def write_perspective(spec: DesignSpec, out_path: Path, field=None, az_deg: float = 35, el_deg: float = 14, size=(1600, 900)) -> Path:
    lines = design_lines(spec, field)
    az, el = math.radians(az_deg), math.radians(el_deg)
    eye_d = 9.0
    target = np.array([0.0, 0.0, 0.55])
    eye = target + eye_d * np.array([math.cos(el) * math.cos(az), math.cos(el) * math.sin(az), math.sin(el)])
    fwd = (target - eye) / np.linalg.norm(target - eye)
    right = np.cross(fwd, [0, 0, 1.0])
    right /= np.linalg.norm(right)
    up = np.cross(right, fwd)
    flen = 2.4

    def proj(p):
        d = p - eye
        z = d @ fwd
        return np.stack([size[0] / 2 + (d @ right) / z * flen * size[0] / 2.4, size[1] / 2 - (d @ up) / z * flen * size[0] / 2.4], 1)

    img = Image.new("RGB", size, (250, 250, 248))
    dr = ImageDraw.Draw(img)
    style = {"section": ((175, 185, 200), 1), "landmark": ((60, 90, 140), 2), "silhouette": ((10, 10, 10), 3), "wheel": ((40, 40, 40), 2), "feature": ((180, 40, 40), 2)}
    for k in ("section", "wheel", "landmark", "silhouette"):
        col, w = style[k]
        for pts in lines[k]:
            dr.line([tuple(q) for q in proj(pts).tolist()], fill=col, width=w)
    dr.text((20, size[1] - 30), f"{spec.data['name']} - design-curve network (perspective), generated from the spec before meshing", fill=(0, 0, 0))
    img.save(out_path, optimize=True)
    return out_path
