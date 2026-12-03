"""Multi-view reference ingestion and calibration (system Python; needs Pillow).

Input: orthographic reference images (side, top, front) with a JSON sidecar each:

    {"view": "side", "front_at": "left", "known_dimensions": {"length_m": 4.48}}

The silhouette is the dark region (luminance < 0.35). Side and front views carry a mid-grey
ground line, which fixes Z = 0. Scale comes from the known dimension divided by the silhouette's
pixel extent along that axis. Output: profiles in metres in Foundry axes (+X forward, +Y left,
+Z up, origin at the footprint centre), detected wheel arches, cross-view consistency errors,
and metric reference masks for silhouette validation.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

from foundry.geometry.curves import fit_circle, moving_average
from foundry.geometry.silhouette import Grid, VIEWS


class CalibrationError(ValueError):
    pass


def _load(path: Path) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    im = np.asarray(Image.open(path).convert("RGB"), dtype=float) / 255.0
    lum = 0.2126 * im[..., 0] + 0.7152 * im[..., 1] + 0.0722 * im[..., 2]
    sat = im.max(axis=2) - im.min(axis=2)
    silhouette = lum < 0.35
    grey = (lum > 0.40) & (lum < 0.80) & (sat < 0.08)
    ink = float(np.percentile(lum[silhouette], 5)) if silhouette.any() else 0.0
    darkness = np.clip((1.0 - lum) / max(1.0 - ink, 1e-3), 0.0, 1.0)
    darkness[grey] = 0.0  # the ground line is not silhouette
    return silhouette, grey, darkness


def _run_edges(dark: np.ndarray, inside: np.ndarray) -> tuple[float, float]:
    """Sub-pixel start and end of the single dark run in a 1D profile, from anti-aliased coverage."""
    idx = np.nonzero(inside)[0]
    a, b = int(idx[0]), int(idx[-1])
    start = a - float(dark[max(0, a - 3):a].sum()) + (1.0 - float(dark[a]))
    end = b + 1 + float(dark[b + 1:b + 4].sum()) - (1.0 - float(dark[b]))
    return start, end


def _bbox(mask: np.ndarray) -> tuple[int, int, int, int]:
    rows = np.nonzero(mask.any(axis=1))[0]
    cols = np.nonzero(mask.any(axis=0))[0]
    if len(rows) == 0:
        raise CalibrationError("no silhouette found (expected dark pixels with luminance < 0.35)")
    return int(rows[0]), int(rows[-1]) + 1, int(cols[0]), int(cols[-1]) + 1


def _ground_row(grey: np.ndarray, silhouette: np.ndarray) -> float:
    # The ground line spans the whole sheet; anti-aliased silhouette edges never do.
    frac = grey.mean(axis=1)
    rows = np.nonzero(frac > 0.9)[0]
    if len(rows) == 0:
        raise CalibrationError("no ground line found (expected a mid-grey horizontal line spanning the image)")
    sil_bottom = _bbox(silhouette)[1]
    rows = rows[rows >= sil_bottom - 1]
    if len(rows) == 0:
        raise CalibrationError("ground line lies above the silhouette")
    return float(rows.min())  # top edge of the line is Z = 0


def ingest_view(image_path: Path, sidecar: dict[str, Any]) -> dict[str, Any]:
    view = sidecar["view"]
    sil, grey, dark = _load(image_path)
    r0, r1, c0, c1 = _bbox(sil)
    known = sidecar["known_dimensions"]
    if view in ("side", "top"):
        if "length_m" not in known:
            raise CalibrationError(f"{view} view needs known_dimensions.length_m")
        ppm = (c1 - c0) / float(known["length_m"])
    elif view == "front":
        if "width_m" not in known:
            raise CalibrationError("front view needs known_dimensions.width_m")
        ppm = (c1 - c0) / float(known["width_m"])
    else:
        raise CalibrationError(f"unknown view {view!r}")
    if sidecar.get("front_at", "left") != "left" and view in ("side", "top"):
        sil = sil[:, ::-1]
        grey = grey[:, ::-1]
        dark = dark[:, ::-1]
        r0, r1, c0, c1 = _bbox(sil)
    out: dict[str, Any] = {"view": view, "image": str(image_path), "px_per_m": ppm, "bbox_px": [r0, r1, c0, c1],
                           "mask": sil, "darkness": dark, "image_shape": list(sil.shape)}
    if view in ("side", "front"):
        out["ground_row"] = _ground_row(grey, sil)
    return out


def _side_envelopes(v: dict[str, Any], length_m: float, xs: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    sil, ppm, g = v["mask"], v["px_per_m"], v["ground_row"]
    r0, r1, c0, c1 = v["bbox_px"]
    cols = np.arange(c0, c1)
    x_col = length_m / 2.0 - (cols + 0.5 - c0) / ppm  # nose (+X) on the left
    edges = np.array([_run_edges(v["darkness"][:, c], sil[:, c]) for c in cols])
    top, bot = edges[:, 0], edges[:, 1]
    z_top = (g - top) / ppm
    z_bot = (g - bot) / ppm
    order = np.argsort(x_col)
    return np.interp(xs, x_col[order], z_top[order]), np.interp(xs, x_col[order], z_bot[order])


def _top_half_width(v: dict[str, Any], length_m: float, xs: np.ndarray) -> tuple[np.ndarray, float]:
    sil, ppm = v["mask"], v["px_per_m"]
    r0, r1, c0, c1 = v["bbox_px"]
    cols = np.arange(c0, c1)
    x_col = length_m / 2.0 - (cols + 0.5 - c0) / ppm
    edges = np.array([_run_edges(v["darkness"][:, c], sil[:, c]) for c in cols])
    lo, hi = edges[:, 0], edges[:, 1]
    half = (hi - lo) / 2.0 / ppm
    centre = (hi + lo) / 2.0
    asym = float(np.max(np.abs(centre - np.median(centre))) / ppm)
    order = np.argsort(x_col)
    return np.interp(xs, x_col[order], half[order]), asym


def _front_profile(v: dict[str, Any]) -> tuple[np.ndarray, np.ndarray]:
    sil, ppm, g = v["mask"], v["px_per_m"], v["ground_row"]
    r0, r1, c0, c1 = v["bbox_px"]
    rows = np.arange(r0, r1)
    z = (g - (rows + 0.5)) / ppm
    edges = np.array([_run_edges(v["darkness"][r], sil[r]) for r in rows])
    half = (edges[:, 1] - edges[:, 0]) / 2.0 / ppm
    order = np.argsort(z)
    return z[order], _smooth(half[order], 7)


def _smooth(y: np.ndarray, window: int, passes: int = 2) -> np.ndarray:
    """Repeated moving average (approximately Gaussian) that keeps the end values."""
    out = np.asarray(y, dtype=float)
    for _ in range(passes):
        out = moving_average(out, window)
    return out


def detect_arches(xs: np.ndarray, z_bottom: np.ndarray, min_rise_m: float = 0.05) -> tuple[list[dict[str, float]], np.ndarray]:
    """Find wheel-arch notches in the side-view bottom envelope, fit a circle to each, and return the
    arches plus the bottom envelope with the notches bridged (the rocker line)."""
    n = len(xs)
    edge = max(3, n // 20)
    # Rocker baseline: running low envelope over a wide window, which ignores the arch notches.
    win = max(5, n // 6)
    base = np.array([np.percentile(z_bottom[max(0, i - win):min(n, i + win + 1)], 10) for i in range(n)])
    rise = z_bottom - base
    inside = rise > min_rise_m
    inside[:edge] = False
    inside[-edge:] = False
    arches, bridged = [], z_bottom.copy()
    i = 0
    while i < n:
        if not inside[i]:
            i += 1
            continue
        j = i
        while j + 1 < n and inside[j + 1]:
            j += 1
        a, b = max(0, i - 1), min(n - 1, j + 1)
        pts = np.column_stack([xs[i:j + 1], z_bottom[i:j + 1]])
        if len(pts) >= 5:
            centre, r, resid = fit_circle(pts)
            arches.append({"x": round(float(centre[0]), 4), "z": round(float(centre[1]), 4), "radius": round(r, 4),
                           "fit_rms_m": round(resid, 5), "x_start": round(float(xs[a]), 4), "x_end": round(float(xs[b]), 4)})
            bridged[a:b + 1] = np.linspace(z_bottom[a], z_bottom[b], b - a + 1)
        i = j + 1
    return arches, bridged


def metric_mask(v: dict[str, Any], dims: dict[str, float], m_per_px: float = 0.01, margin_m: float = 0.15) -> tuple[np.ndarray, Grid]:
    """Resample a calibrated view's silhouette onto a metric grid matching silhouette.VIEWS."""
    view = v["view"]
    L, W = dims["length_m"], dims["width_m"]
    H = dims["height_m"]
    ha, va, sign = VIEWS[view]
    h_extent = {"side": L, "top": L, "front": W}[view]
    v_lo, v_hi = {"side": (0.0, H), "top": (-W / 2, W / 2), "front": (0.0, H)}[view]
    h0 = -h_extent / 2 - margin_m
    v0 = v_lo - margin_m
    width = int(np.ceil((h_extent + 2 * margin_m) / m_per_px))
    height = int(np.ceil((v_hi - v_lo + 2 * margin_m) / m_per_px))
    grid = Grid(h0, v0, m_per_px, width, height)
    cols = np.arange(width)
    rows = np.arange(height)
    hh = h0 + (cols + 0.5) * m_per_px
    vv = v0 + (height - rows - 0.5) * m_per_px
    sil, ppm = v["mask"], v["px_per_m"]
    r0, r1, c0, c1 = v["bbox_px"]
    world_h = sign * hh  # back to the world coordinate on the horizontal axis
    if view in ("side", "top"):
        img_c = c0 + (L / 2.0 - world_h) * ppm - 0.5
    else:
        img_c = (c0 + c1) / 2.0 + world_h * ppm - 0.5  # front view: +Y on the image right
    if view in ("side", "front"):
        img_r = v["ground_row"] - vv * ppm - 0.5
    else:
        img_r = (r0 + r1) / 2.0 - vv * ppm - 0.5
    C, R = np.meshgrid(np.rint(img_c).astype(int), np.rint(img_r).astype(int))
    ok = (C >= 0) & (C < sil.shape[1]) & (R >= 0) & (R < sil.shape[0])
    out = np.zeros((height, width), dtype=bool)
    out[ok] = sil[R[ok], C[ok]]
    return out, grid


def calibrate_reference_set(ref_dir: Path, out_dir: Path, samples: int = 400) -> dict[str, Any]:
    """Ingest side/top/front views from ref_dir (each <view>.png + <view>.json) and write
    reference_profile.json plus metric masks (<view>_mask.npy, grids in the JSON) to out_dir."""
    ref_dir, out_dir = Path(ref_dir), Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    views = {}
    for name in ("side", "top", "front"):
        img, side = ref_dir / f"{name}.png", ref_dir / f"{name}.json"
        if not img.is_file() or not side.is_file():
            raise CalibrationError(f"missing {name}.png or {name}.json in {ref_dir}")
        views[name] = ingest_view(img, json.loads(side.read_text(encoding="utf-8")))

    L = float(json.loads((ref_dir / "side.json").read_text())["known_dimensions"]["length_m"])
    W = float(json.loads((ref_dir / "front.json").read_text())["known_dimensions"]["width_m"])
    xs = np.linspace(-L / 2 + 1e-4, L / 2 - 1e-4, samples)
    z_top, z_bot_raw = _side_envelopes(views["side"], L, xs)
    half_w, asym = _top_half_width(views["top"], L, xs)
    fz, fw = _front_profile(views["front"])
    arches, z_bot = detect_arches(xs, z_bot_raw)
    # Smooth after arch detection, so the notch walls used for the circle fit stay sharp.
    z_top = _smooth(z_top, 5)
    z_bot = _smooth(z_bot, 5)
    half_w = _smooth(half_w, 5)
    H_side = float(z_top.max())
    H_front = float(fz.max())
    W_top = float(2 * half_w.max())
    consistency = {
        "height_side_vs_front_m": round(H_side - H_front, 4),
        "width_top_vs_front_m": round(W_top - W, 4),
        "top_view_centreline_asymmetry_m": round(asym, 4),
        "scale_px_per_m": {k: round(v["px_per_m"], 3) for k, v in views.items()},
    }
    tol = 0.02
    consistent = abs(consistency["height_side_vs_front_m"]) <= tol and abs(consistency["width_top_vs_front_m"]) <= tol and asym <= tol
    dims = {"length_m": L, "width_m": W, "height_m": round(max(H_side, H_front), 4)}

    masks = {}
    for name, v in views.items():
        mask, grid = metric_mask(v, dims)
        np.save(out_dir / f"{name}_mask.npy", mask)
        Image.fromarray((~mask * 255).astype(np.uint8)).save(out_dir / f"{name}_mask.png")
        masks[name] = {"mask_npy": f"{name}_mask.npy", "grid": grid.as_dict()}

    profile = {
        "schema_version": "2.0.0",
        "source": {k: Path(v["image"]).name for k, v in views.items()},
        "axes": {"forward": "+X", "left": "+Y", "up": "+Z", "units": "m", "origin": "footprint centre on the ground"},
        "dimensions": dims,
        "x": np.round(xs, 5).tolist(),
        "z_top": np.round(z_top, 5).tolist(),
        "z_bottom": np.round(z_bot, 5).tolist(),
        "z_bottom_with_arches": np.round(z_bot_raw, 5).tolist(),
        "half_width": np.round(half_w, 5).tolist(),
        "front_profile": {"z": np.round(fz, 5).tolist(), "half_width": np.round(fw, 5).tolist()},
        "arches": arches,
        "consistency": consistency,
        "views_consistent": bool(consistent),
        "reference_masks": masks,
    }
    (out_dir / "reference_profile.json").write_text(json.dumps(profile, indent=1) + "\n", encoding="utf-8")
    return profile
