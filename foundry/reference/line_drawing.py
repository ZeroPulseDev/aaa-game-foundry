"""Phase 2A.2 external reference ingestion: SVG and raster line drawings.

Pipeline (numpy + Pillow only, local):

1. Load an SVG (flattened and rasterised by :mod:`svg_raster`) or a raster image; normalise to
   dark lines on white (light-on-dark blueprints are inverted).
2. Classify the source as a line drawing or a continuous-tone image (photo / render). A
   continuous-tone or single unclassifiable view is *perspective concept* mode: recorded with
   provenance, never measured.
3. Remove sheet furniture (frames, title-block rules) and segment the sheet into views.
4. Per view: outer contour by closing gaps and flood-filling from outside, internal lines as the
   line pixels that are not on that contour, and a closing-radius uncertainty.
5. Identify orthographic views (side / top / front / rear) from aspect ratio, mirror symmetry,
   wheel circles and inter-view alignment, each with a confidence and the margin to the runner-up.
6. Resolve which end view is the front, the nose direction and the projection angle (first or
   third) from text labels, paired-lamp circles and view placement; anything unresolved stays
   ``undetermined`` unless a manual landmark file supplies it.
7. Scale: only from an explicit reference (manual landmark with a physical length, or an SVG whose
   manifest declares a drawing scale). Without one, measurements are reported in drawing units and
   ``physical_dimensions_reported`` is false.
8. Missing-view detection, cross-view consistency and provenance (URL, licence, author, hashes).

A missing view is reported as missing. Nothing is synthesised to fill it.
"""

from __future__ import annotations

import hashlib
import json
import math
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw

from .svg_raster import SvgDocument, load_svg, rasterize

REQUIRED_VIEWS = ("side", "top", "front", "rear")
SCHEMA = "aaa-foundry/line-drawing-ingestion/1"


# --------------------------------------------------------------------------- raster helpers

def otsu(gray: np.ndarray) -> float:
    hist = np.bincount(gray.ravel().astype(np.uint8), minlength=256).astype(float)
    p = hist / hist.sum()
    omega = np.cumsum(p)
    mu = np.cumsum(p * np.arange(256))
    with np.errstate(divide="ignore", invalid="ignore"):
        sb = (mu[-1] * omega - mu) ** 2 / (omega * (1 - omega))
    return float(np.nanargmax(sb))


def box_dilate(mask: np.ndarray, r: int) -> np.ndarray:
    if r <= 0:
        return mask.copy()
    m = mask.astype(np.int32)
    ii = np.pad(m, ((1, 0), (1, 0))).cumsum(0).cumsum(1)
    h, w = mask.shape
    y0 = np.clip(np.arange(h) - r, 0, h)
    y1 = np.clip(np.arange(h) + r + 1, 0, h)
    x0 = np.clip(np.arange(w) - r, 0, w)
    x1 = np.clip(np.arange(w) + r + 1, 0, w)
    s = ii[y1][:, x1] - ii[y0][:, x1] - ii[y1][:, x0] + ii[y0][:, x0]
    return s > 0


def box_erode(mask: np.ndarray, r: int) -> np.ndarray:
    return ~box_dilate(~mask, r)


def flood_outside(barrier: np.ndarray) -> np.ndarray:
    """Pixels reachable from the image border without crossing ``barrier`` (4-connected)."""
    h, w = barrier.shape
    free = ~barrier
    out = np.zeros_like(barrier)
    q: deque[int] = deque()
    for x in range(w):
        for y in (0, h - 1):
            if free[y, x] and not out[y, x]:
                out[y, x] = True
                q.append(y * w + x)
    for y in range(h):
        for x in (0, w - 1):
            if free[y, x] and not out[y, x]:
                out[y, x] = True
                q.append(y * w + x)
    flat_free = free.ravel()
    flat_out = out.ravel()
    while q:
        i = q.popleft()
        y, x = divmod(i, w)
        if x > 0 and flat_free[i - 1] and not flat_out[i - 1]:
            flat_out[i - 1] = True
            q.append(i - 1)
        if x < w - 1 and flat_free[i + 1] and not flat_out[i + 1]:
            flat_out[i + 1] = True
            q.append(i + 1)
        if y > 0 and flat_free[i - w] and not flat_out[i - w]:
            flat_out[i - w] = True
            q.append(i - w)
        if y < h - 1 and flat_free[i + w] and not flat_out[i + w]:
            flat_out[i + w] = True
            q.append(i + w)
    return flat_out.reshape(h, w)


def components(mask: np.ndarray) -> list[tuple[int, int, int, int, int]]:
    """8-connected components → list of (x0, y0, x1, y1, pixel_count), bbox inclusive."""
    h, w = mask.shape
    seen = np.zeros_like(mask)
    flat = mask.ravel()
    sflat = seen.ravel()
    out = []
    for start in np.flatnonzero(flat):
        if sflat[start]:
            continue
        sflat[start] = True
        q = deque([start])
        x0 = y0 = 10**9
        x1 = y1 = -1
        n = 0
        while q:
            i = q.popleft()
            y, x = divmod(int(i), w)
            n += 1
            x0, x1, y0, y1 = min(x0, x), max(x1, x), min(y0, y), max(y1, y)
            for dy in (-1, 0, 1):
                yy = y + dy
                if yy < 0 or yy >= h:
                    continue
                for dx in (-1, 0, 1):
                    xx = x + dx
                    if 0 <= xx < w:
                        j = yy * w + xx
                        if flat[j] and not sflat[j]:
                            sflat[j] = True
                            q.append(j)
        out.append((x0, y0, x1, y1, n))
    return out


def largest_component(mask: np.ndarray) -> np.ndarray:
    comps = components(mask)
    if len(comps) <= 1:
        return mask
    x0, y0, x1, y1, _ = max(comps, key=lambda c: c[4])
    h, w = mask.shape
    # Re-flood from one pixel of the largest component to get its exact pixels.
    sub = np.zeros_like(mask)
    ys, xs = np.nonzero(mask[y0 : y1 + 1, x0 : x1 + 1])
    seeds = [(y0 + ys[i], x0 + xs[i]) for i in range(len(xs))]
    best = None
    for sy, sx in seeds[:1]:
        best = (sy, sx)
    q = deque([best[0] * w + best[1]])
    flat = mask.ravel()
    out = sub.ravel()
    out[q[0]] = True
    while q:
        i = q.popleft()
        y, x = divmod(i, w)
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                yy, xx = y + dy, x + dx
                if 0 <= yy < h and 0 <= xx < w:
                    j = yy * w + xx
                    if flat[j] and not out[j]:
                        out[j] = True
                        q.append(j)
    res = out.reshape(h, w)
    if res.sum() < max(c[4] for c in comps):  # seed fell in a different component of the bbox
        return mask
    return res


# --------------------------------------------------------------------------- data model

@dataclass
class View:
    bbox: tuple[int, int, int, int]  # x0, y0, x1, y1 in sheet pixels (inclusive)
    lines: np.ndarray  # bool crop of line pixels
    silhouette: np.ndarray | None = None
    contour: np.ndarray | None = None
    internal: np.ndarray | None = None
    closing_radius_px: int = 0
    label: str = "unclassified"
    confidence: float = 0.0
    scores: dict[str, float] | None = None
    circles: list[dict] | None = None

    @property
    def size(self) -> tuple[int, int]:
        return self.bbox[2] - self.bbox[0] + 1, self.bbox[3] - self.bbox[1] + 1


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


# --------------------------------------------------------------------------- loading

def load_source(path: Path, px_per_unit: float | None = None, target_px: int = 1600):
    """Return (line_mask bool HxW, meta). SVGs are rasterised; rasters are binarised."""
    data = path.read_bytes()
    meta: dict[str, Any] = {"file": path.name, "bytes": len(data), "sha256": sha256_bytes(data),
                            "sha1": hashlib.sha1(data).hexdigest()}
    if path.suffix.lower() == ".svg":
        doc = load_svg(str(path))
        x0, y0, x1, y1 = doc.bounds()
        ppu = px_per_unit or target_px / max(x1 - x0, y1 - y0)
        img, tf = rasterize(doc, ppu, margin_px=10, min_width_px=1.0)
        gray = np.asarray(img, dtype=np.uint8)
        meta.update({"format": "svg", "svg_units": doc.unit, "svg_view_box": list(doc.view_box),
                     "stroke_count": len(doc.strokes), "ignored_elements": doc.ignored_elements,
                     "texts": doc.texts, "raster_transform": tf, "continuous_tone": False})
        meta["_doc"] = doc
        return gray < 128, gray, meta
    im = Image.open(path)
    meta.update({"format": (im.format or path.suffix.lstrip(".")).lower(), "source_size_px": list(im.size)})
    gray = np.asarray(im.convert("L"), dtype=np.uint8)
    scale = 1.0
    if max(gray.shape) > target_px * 1.5:
        scale = target_px / max(gray.shape)
        gray = np.asarray(Image.fromarray(gray).resize((int(gray.shape[1] * scale), int(gray.shape[0] * scale)), Image.LANCZOS))
    meta["raster_resample"] = scale
    # Continuous tone vs line art: line art is dominated by two tones (paper and ink).
    hist = np.bincount(gray.ravel(), minlength=256) / gray.size
    t = otsu(gray)
    lo, hi = gray[gray <= t], gray[gray > t]
    paper_is_dark = lo.size > hi.size
    paper = lo if paper_is_dark else hi
    ink = hi if paper_is_dark else lo
    paper_spread = float(np.percentile(np.abs(paper.astype(float) - np.median(paper)), 90)) if paper.size else 255.0
    mid_tone_fraction = float(hist[40:216].sum())
    # Line art is thin strokes: a 2-px erosion removes nearly all ink. Photos and renders keep
    # large solid regions of non-paper tone.
    inkmask = (gray > t) if paper_is_dark else (gray <= t)
    inkmask = inkmask | ((np.abs(gray.astype(int) - int(np.median(paper))) > 40) if paper.size else inkmask)
    survive = float(box_erode(inkmask, 2).sum() / max(1, inkmask.sum()))
    meta["ink_erosion_survival"] = round(survive, 4)
    continuous = paper_spread > 18 or mid_tone_fraction > 0.35 or survive > 0.35
    meta.update({"polarity": "light_lines_on_dark" if paper_is_dark else "dark_lines_on_light",
                 "otsu_threshold": t, "paper_spread": round(paper_spread, 2),
                 "mid_tone_fraction": round(mid_tone_fraction, 4), "continuous_tone": bool(continuous),
                 "ink_fraction": round(ink.size / gray.size, 4)})
    if paper_is_dark:
        gray = 255 - gray
        t = 255 - t
    return gray < t, gray, meta


# --------------------------------------------------------------------------- segmentation

def remove_sheet_furniture(mask: np.ndarray) -> tuple[np.ndarray, list[str]]:
    """Drop frame borders and long straight rules (title blocks, grid labels' frames)."""
    h, w = mask.shape
    notes = []
    out = mask.copy()
    rows = mask.mean(axis=1)
    cols = mask.mean(axis=0)
    long_rows = np.flatnonzero(rows > 0.6)
    long_cols = np.flatnonzero(cols > 0.6)
    if len(long_rows) or len(long_cols):
        out[long_rows, :] = False
        out[:, long_cols] = False
        notes.append(f"removed {len(long_rows)} full-width rows and {len(long_cols)} full-height columns (sheet frame/rules)")
    return out, notes


def segment_views(mask: np.ndarray, min_frac: float = 0.004) -> list[tuple[int, int, int, int]]:
    """Group line pixels into view regions: coarse dilation, connected components, merge."""
    h, w = mask.shape
    f = max(1, int(math.ceil(max(h, w) / 420)))
    small = mask[: h // f * f, : w // f * f].reshape(h // f, f, w // f, f).any(axis=(1, 3))
    r = max(2, int(round(min(small.shape) * 0.012)))
    grown = box_dilate(small, r)
    comps = components(grown)
    area_min = min_frac * small.size
    boxes = []
    for x0, y0, x1, y1, n in comps:
        if (x1 - x0 + 1) * (y1 - y0 + 1) < area_min:
            continue
        boxes.append([max(0, (x0 + r) * f - f), max(0, (y0 + r) * f - f), min(w - 1, (x1 - r + 1) * f + f), min(h - 1, (y1 - r + 1) * f + f)])
    # Tighten to the real line pixels inside each box.
    out = []
    for x0, y0, x1, y1 in boxes:
        sub = mask[y0 : y1 + 1, x0 : x1 + 1]
        ys, xs = np.nonzero(sub)
        if len(xs) < 30:
            continue
        out.append((x0 + int(xs.min()), y0 + int(ys.min()), x0 + int(xs.max()), y0 + int(ys.max())))
    split = []
    for b in out:
        split += xy_cut(mask, b, min_gap=max(4, int(0.006 * max(h, w))))
    return sorted(split, key=lambda b: (b[1], b[0]))


def xy_cut(mask: np.ndarray, bbox, min_gap: int, depth: int = 0) -> list[tuple[int, int, int, int]]:
    """Recursively split a region at blank column/row bands (views drawn close together)."""
    x0, y0, x1, y1 = bbox
    sub = mask[y0 : y1 + 1, x0 : x1 + 1]
    if depth > 6 or sub.sum() < 30:
        return [bbox] if sub.sum() >= 30 else []
    for axis in (0, 1):  # 0: split by empty columns, 1: by empty rows
        occ = sub.any(axis=axis)
        gaps, run, start = [], 0, 0
        for i, o in enumerate(occ):
            if not o:
                if run == 0:
                    start = i
                run += 1
            else:
                if run >= min_gap and start > 0:
                    gaps.append((start, i))
                run = 0
        if gaps:
            cuts = [0] + [g for ab in gaps for g in ab] + [len(occ)]
            parts = []
            for a, b in zip(cuts[0::2], cuts[1::2]):
                if axis == 0:
                    nb = (x0 + a, y0, x0 + b - 1, y1)
                else:
                    nb = (x0, y0 + a, x1, y0 + b - 1)
                s2 = mask[nb[1] : nb[3] + 1, nb[0] : nb[2] + 1]
                ys, xs = np.nonzero(s2)
                if len(xs) < 30:
                    continue
                tight = (nb[0] + int(xs.min()), nb[1] + int(ys.min()), nb[0] + int(xs.max()), nb[1] + int(ys.max()))
                parts += xy_cut(mask, tight, min_gap, depth + 1)
            return parts
    return [bbox]


def extract_view(mask: np.ndarray, bbox) -> View:
    x0, y0, x1, y1 = bbox
    pad = 6
    crop = np.pad(mask[y0 : y1 + 1, x0 : x1 + 1], pad)
    v = View(bbox=bbox, lines=crop)
    area_prev = None
    chosen = None
    # Increase the closing radius until the silhouette stops growing: a gap smaller than the
    # radius is bridged; the radius used is reported as contour uncertainty.
    for r in (1, 2, 3, 4, 6, 8):
        outside = flood_outside(box_dilate(crop, r))
        sil = ~box_dilate(outside, r) | crop  # morphological closing of the drawing's interior
        area = int(sil.sum())
        chosen = (r, sil)
        if area_prev is not None and area <= area_prev * 1.02:
            break
        area_prev = area
    r, sil = chosen
    sil = ~flood_outside(sil)  # fill enclosed pinholes
    sil = largest_component(sil)  # drop detached dimension/extension-line fragments
    contour = sil & ~box_erode(sil, 1)
    near_contour = box_dilate(contour, max(2, r))
    internal = crop & ~near_contour & sil
    v.silhouette, v.contour, v.internal, v.closing_radius_px = sil, contour, internal, r
    return v


# --------------------------------------------------------------------------- classification

def _mirror_score(sil: np.ndarray, axis: int) -> float:
    ys, xs = np.nonzero(sil)
    if len(xs) == 0:
        return 0.0
    s = sil[ys.min() : ys.max() + 1, xs.min() : xs.max() + 1]
    m = s[:, ::-1] if axis == 1 else s[::-1, :]
    inter = (s & m).sum()
    union = (s | m).sum()
    return float(inter / union) if union else 0.0


def svg_circles(doc: SvgDocument | None, tf: dict | None, bbox, pad: int = 6) -> list[dict]:
    """Closed, near-circular strokes inside a view (wheels, lamps) in view-crop pixels."""
    if doc is None or tf is None:
        return []
    out = []
    o = np.array(tf["origin"])
    k = tf["px_per_unit"]
    m = tf["margin_px"]
    x0, y0, x1, y1 = bbox
    for s in doc.strokes:
        p = (s.points - o) * k + m
        if len(p) < 12:
            continue
        if np.linalg.norm(p[0] - p[-1]) > 0.02 * np.ptp(p, axis=0).max() + 1:
            continue
        c = p.mean(axis=0)
        rr = np.linalg.norm(p - c, axis=1)
        if rr.mean() < 3 or rr.std() / rr.mean() > 0.04:
            continue
        if not (x0 <= c[0] <= x1 and y0 <= c[1] <= y1):
            continue
        out.append({"cx": float(c[0] - x0 + pad), "cy": float(c[1] - y0 + pad), "r": float(rr.mean())})
    return out


def classify_views(views: list[View]) -> None:
    for v in views:
        ys, xs = np.nonzero(v.silhouette)
        w = xs.ptp() + 1
        h = ys.ptp() + 1
        aspect = w / h
        lr = _mirror_score(v.silhouette, 1)
        tb = _mirror_score(v.silhouette, 0)
        circles = v.circles or []
        big = [c for c in circles if c["r"] > 0.08 * h]
        # Wheels: big circles in the lower half of a wide, non-symmetric view.
        wheel_like = len({round(c["cx"] / max(1.0, 0.1 * w)) for c in big if c["cy"] > ys.min() + 0.45 * h})
        bell = lambda x, mu, sd: math.exp(-0.5 * ((x - mu) / sd) ** 2)  # noqa: E731
        scores = {
            "side": bell(aspect, 3.0, 0.7) * (1 - 0.6 * max(lr, 0) ** 4) * (1.0 if wheel_like >= 2 else 0.7) * (1 - 0.5 * tb ** 4),
            "top": bell(aspect, 2.3, 0.6) * (0.3 + 0.7 * tb) * (1 - 0.4 * lr ** 4),
            "end": bell(aspect, 1.2, 0.4) * (0.3 + 0.7 * lr),
        }
        v.scores = {k: round(s, 4) for k, s in scores.items()}
        best = sorted(scores.items(), key=lambda kv: -kv[1])
        v.label = best[0][0] if best[0][1] > 0.15 else "unclassified"
        v.confidence = round(float(best[0][1] - best[1][1]) / max(best[0][1], 1e-9), 3) if best[0][1] > 0 else 0.0
        v.scores.update({"aspect": round(float(aspect), 4), "mirror_lr": round(lr, 4), "mirror_tb": round(tb, 4),
                         "wheel_circles": wheel_like})
    # One side and one top per row of the sheet (a comparison sheet may repeat a whole row):
    # keep the strongest, demote the rest.
    for row in group_rows(views):
        for lab in ("side", "top"):
            cands = sorted([v for v in row if v.label == lab], key=lambda v: -v.scores[lab])
            for v in cands[1:]:
                v.label = "end" if v.scores["end"] > 0.1 else "unclassified"
                v.confidence = round(v.confidence * 0.5, 3)
        for v in row:
            if v.label == "unclassified" and v.scores["side"] >= 0.5 * max(v.scores["top"], 1e-9) and v.scores["wheel_circles"] >= 2                     and not any(o.label == "side" for o in row):
                v.label, v.confidence = "side", round(v.scores["side"], 3)


def group_rows(views: list[View]) -> list[list[View]]:
    rows: list[list[View]] = []
    for v in sorted(views, key=lambda v: (v.bbox[1] + v.bbox[3]) / 2):
        cy = (v.bbox[1] + v.bbox[3]) / 2
        for row in rows:
            r = row[0]
            if abs((r.bbox[1] + r.bbox[3]) / 2 - cy) < 0.25 * (r.bbox[3] - r.bbox[1] + 1):
                row.append(v)
                break
        else:
            rows.append([v])
    return rows


def resolve_ends(views: list[View], texts: list[dict], tf: dict | None, manual: dict) -> dict[str, Any]:
    """Decide front/rear end views, nose direction and projection angle."""
    result: dict[str, Any] = {"nose_direction_in_side_view": "undetermined", "projection": "undetermined", "evidence": []}
    side = next((v for v in views if v.label == "side"), None)
    ends = [v for v in views if v.label == "end"]
    # Cue 1: paired large circles (headlamps) symmetric in an end view → front.
    for v in ends:
        ys, xs = np.nonzero(v.silhouette)
        w = xs.ptp() + 1
        h = ys.ptp() + 1
        cx_mid = xs.min() + w / 2
        lamps = [c for c in (v.circles or []) if 0.06 * w < c["r"] < 0.2 * w]
        pair = any(abs((a["cx"] - cx_mid) + (b["cx"] - cx_mid)) < 0.05 * w and abs(a["cy"] - b["cy"]) < 0.05 * h and abs(a["r"] - b["r"]) < 0.15 * a["r"] and abs(a["cx"] - b["cx"]) > 0.3 * w
                   for i, a in enumerate(lamps) for b in lamps[i + 1 :])
        v.scores["paired_lamp_circles"] = bool(pair)
    for row in group_rows(ends):
        paired = [v for v in row if v.scores.get("paired_lamp_circles")]
        if len(row) == 2 and len(paired) == 1:
            paired[0].label = "front"
            other = row[0] if row[1] is paired[0] else row[1]
            other.label = "rear"
            paired[0].confidence = other.confidence = 0.6
            result["evidence"].append("front/rear: in a pair of end views exactly one has a symmetric pair of large circles (headlamps); heuristic, confidence 0.6")
    # Manual landmarks override anything automatic.
    for key, lab in (manual.get("view_labels") or {}).items():
        idx = int(key)
        if 0 <= idx < len(views):
            views[idx].label, views[idx].confidence = lab, 1.0
            result["evidence"].append(f"view {idx} labelled '{lab}' by manual landmark")
    if manual.get("nose_direction_in_side_view"):
        result["nose_direction_in_side_view"] = manual["nose_direction_in_side_view"]
        result["evidence"].append("nose direction from manual landmark")
    # Cue 2: a known projection angle plus the nose direction fixes the end views placed in the
    # side view's row: third angle puts the front view beside the nose, first angle opposite it.
    proj = manual.get("projection")
    nose = result["nose_direction_in_side_view"]
    if side is not None and proj in ("first_angle", "third_angle") and nose in ("left", "right"):
        sy0, sy1 = side.bbox[1], side.bbox[3]
        scx = (side.bbox[0] + side.bbox[2]) / 2
        for v in views:
            if v.label != "end":
                continue
            vcy = (v.bbox[1] + v.bbox[3]) / 2
            if not (sy0 <= vcy <= sy1 + 0.5 * (sy1 - sy0)):
                continue
            beside_nose = ("right" if (v.bbox[0] + v.bbox[2]) / 2 > scx else "left") == nose
            v.label = "front" if beside_nose == (proj == "third_angle") else "rear"
            v.confidence = 0.9
            result["evidence"].append(f"end view {v.label}: {proj.replace('_', ' ')} projection (manual) with the nose {nose} places the "
                                      f"{'front' if proj == 'third_angle' else 'rear'} view beside the nose")
    front = next((v for v in views if v.label == "front"), None)
    rear = next((v for v in views if v.label == "rear"), None)
    # Projection: needs the side view plus an end view at the same height band beside it.
    labels_txt = {t["text"].strip().lower() for t in texts}
    if side is not None and front is not None:
        sy = (side.bbox[1] + side.bbox[3]) / 2
        fy = (front.bbox[1] + front.bbox[3]) / 2
        same_band = abs(sy - fy) < 0.5 * (side.bbox[3] - side.bbox[1])
        front_right = (front.bbox[0] + front.bbox[2]) / 2 > (side.bbox[0] + side.bbox[2]) / 2
        nose = result["nose_direction_in_side_view"]
        if same_band and nose in ("left", "right"):
            adjacent = (nose == "right") == front_right
            result["projection"] = "third_angle" if adjacent else "first_angle"
            result["evidence"].append(f"front view sits {'beside the nose' if adjacent else 'opposite the nose'} in the side view's row → {result['projection']}")
        elif not same_band:
            result["projection"] = "sheet_layout"
            result["evidence"].append("end views are not in the side view's row (blueprint sheet layout): projection angle is not defined by placement")
    if manual.get("projection"):
        result["projection"] = manual["projection"]
        result["evidence"].append("projection angle from manual landmark")
    if labels_txt & {"1", "first angle", "first-angle"} or labels_txt & {"3", "third angle", "third-angle"}:
        result["text_labels"] = sorted(labels_txt)
    return result


def resolve_ends_by_row(views: list[View], texts: list[dict], tf: dict | None) -> list[dict]:
    """Sheets that show the same views twice (projection comparisons): resolve each row."""
    rows = {int(np.mean([(v.bbox[1] + v.bbox[3]) / 2 for v in row])): row for row in group_rows(views)}
    out = []
    o = np.array(tf["origin"]) if tf else np.zeros(2)
    k = tf["px_per_unit"] if tf else 1.0
    m = tf["margin_px"] if tf else 0
    for yk, row in sorted(rows.items()):
        side = next((v for v in row if v.label == "side"), None)
        front = next((v for v in row if v.label == "front"), None)
        rear = next((v for v in row if v.label == "rear"), None)
        lab = None
        best = 1e18
        for t in texts:
            ty = (t["y"] - o[1]) * k + m
            d = abs(ty - yk)
            if d < best and d < 0.8 * (row[0].bbox[3] - row[0].bbox[1]):
                best, lab = d, t["text"].strip()
        proj = None
        if lab:
            l = lab.lower()
            proj = "first_angle" if l in ("1", "first angle", "first-angle", "1st angle") else "third_angle" if l in ("3", "third angle", "third-angle", "3rd angle") else None
        nose = None
        if proj and side and front:
            front_right = front.bbox[0] > side.bbox[0]
            # Third angle: the front view sits beside the nose; first angle: on the far side.
            nose = ("right" if front_right else "left") if proj == "third_angle" else ("left" if front_right else "right")
        out.append({"row_center_px": yk, "projection_from_label": proj, "nose_direction_deduced": nose, "views": [v.label for v in sorted(row, key=lambda v: v.bbox[0])], "text_label": lab,
                    "front_position": None if not (side and front) else ("right_of_side" if front.bbox[0] > side.bbox[0] else "left_of_side"),
                    "rear_position": None if not (side and rear) else ("right_of_side" if rear.bbox[0] > side.bbox[0] else "left_of_side")})
    return out


# --------------------------------------------------------------------------- measurement

def measure(views: list[View], scale: dict | None) -> dict[str, Any]:
    by = {v.label: v for v in views if v.label in REQUIRED_VIEWS}
    meas: dict[str, Any] = {"units": "drawing_px", "values": {}, "cross_view_consistency": {}}

    def stroke_px(v) -> float:
        # Mean ink width: area / (boundary length / 2). The silhouette's outer extent runs to the
        # outer edge of the outline stroke, so one stroke width is removed to measure between
        # stroke centrelines (where a drawn line actually is).
        ink = v.lines
        boundary = int((ink & ~box_erode(ink, 1)).sum())
        return float(np.clip(2.0 * ink.sum() / max(boundary, 1), 1.0, 12.0))

    def ext(v):
        ys, xs = np.nonzero(v.silhouette)
        w = stroke_px(v)
        v.scores["stroke_width_px"] = round(w, 2)
        return float(xs.ptp() + 1 - w), float(ys.ptp() + 1 - w)

    if "side" in by:
        L, H = ext(by["side"])
        meas["values"]["side_length"] = L
        meas["values"]["side_height"] = H
        wheels = sorted({(round(c["cx"]), round(c["cy"]), round(c["r"])) for c in (by["side"].circles or [])}, key=lambda c: -c[2])
        if wheels:
            rmax = wheels[0][2]
            big = [c for c in wheels if c[2] > 0.8 * rmax]
            xs_ = sorted({c[0] for c in big})
            if len(xs_) >= 2 and xs_[-1] - xs_[0] > 0.3 * L:
                meas["values"]["wheelbase"] = float(xs_[-1] - xs_[0])
                meas["values"]["wheel_outer_radius"] = float(rmax)
    if "top" in by:
        L2, W = ext(by["top"])
        meas["values"]["top_length"], meas["values"]["top_width"] = L2, W
    for e in ("front", "rear"):
        if e in by:
            W2, H2 = ext(by[e])
            meas["values"][f"{e}_width"], meas["values"][f"{e}_height"] = W2, H2
    vals = meas["values"]

    def rel(a, b):
        return round(abs(vals[a] - vals[b]) / max(vals[a], vals[b]), 4)

    for a, b in (("side_length", "top_length"), ("top_width", "front_width"), ("top_width", "rear_width"),
                 ("side_height", "front_height"), ("side_height", "rear_height"), ("front_width", "rear_width")):
        if a in vals and b in vals:
            meas["cross_view_consistency"][f"{a}_vs_{b}"] = rel(a, b)
    if scale:
        k = scale["mm_per_px"]
        u = scale["relative_uncertainty"]
        sw = max([v.scores.get("stroke_width_px", 1.0) for v in by.values()] or [1.0])
        # Uncertainty: scale-pick error, pick tolerance, half a stroke (centreline estimate) and
        # one raster pixel of quantisation.
        meas["physical_mm"] = {key: {"value": round(val * k, 1), "uncertainty": round(val * k * u + scale["line_width_mm"] + (0.5 * sw + 1.0) * k, 1)}
                               for key, val in vals.items()}
        meas["stroke_width_px"] = round(sw, 2)
        meas["units"] = "drawing_px (physical mm under 'physical_mm')"
    return meas


def calibrate_scale(manual: dict, sheet_px_per_source_px: float) -> dict | None:
    ref = manual.get("scale_reference")
    if not ref:
        return None
    p0 = np.array(ref["p0_px"], float) * sheet_px_per_source_px
    p1 = np.array(ref["p1_px"], float) * sheet_px_per_source_px
    d = float(np.linalg.norm(p1 - p0))
    if d <= 0 or ref.get("length_mm", 0) <= 0:
        raise ValueError("scale_reference needs two distinct points and a positive length_mm")
    k = ref["length_mm"] / d
    pick = float(ref.get("pick_uncertainty_px", 1.5)) * sheet_px_per_source_px
    return {"mm_per_px": k, "relative_uncertainty": 2 * pick / d, "line_width_mm": pick * k,
            "source": ref.get("source", "manual landmark"), "reference_length_mm": ref["length_mm"], "reference_px": d}


# --------------------------------------------------------------------------- top level

def ingest(source: Path, out_dir: Path, provenance: dict | None = None, manual: dict | None = None,
           mode_hint: str | None = None) -> dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    manual = manual or {}
    mask, gray, meta = load_source(source)
    doc = meta.pop("_doc", None)
    report: dict[str, Any] = {"schema": SCHEMA, "source": meta, "provenance": provenance or {}, "notes": [],
                              "manual_landmarks_used": sorted(manual.keys())}
    # Manual coordinates are in source units: pixels of the original raster, or SVG user units.
    tf = meta.get("raster_transform")
    if tf:
        sheet_px_per_source_px = float(tf["px_per_unit"])

        def to_px(pt):
            return [(pt[0] - tf["origin"][0]) * tf["px_per_unit"] + tf["margin_px"], (pt[1] - tf["origin"][1]) * tf["px_per_unit"] + tf["margin_px"]]
    else:
        sheet_px_per_source_px = float(meta.get("raster_resample", 1.0))

        def to_px(pt):
            return [pt[0] * sheet_px_per_source_px, pt[1] * sheet_px_per_source_px]
    if meta.get("continuous_tone") and mode_hint != "line_drawing":
        report.update({"mode": "perspective_concept", "views": [], "missing_views": list(REQUIRED_VIEWS),
                       "measurements": None, "physical_dimensions_reported": False,
                       "status": "recorded_not_measured"})
        report["notes"].append("continuous-tone image (photo or render): kept as a qualitative visual target only; no contour, view or dimension is extracted")
        _write(report, out_dir)
        return report
    mask, notes = remove_sheet_furniture(mask)
    report["notes"] += notes
    manual_boxes = manual.get("view_boxes")
    if manual_boxes:
        # Manual correction: automatic segmentation is replaced, contours are still extracted.
        boxes = []
        for mb in manual_boxes:
            b = [int(round(c)) for c in to_px(mb["bbox_px"][:2]) + to_px(mb["bbox_px"][2:])]
            sub = mask[b[1] : b[3] + 1, b[0] : b[2] + 1]
            ys, xs = np.nonzero(sub)
            boxes.append((b[0] + int(xs.min()), b[1] + int(ys.min()), b[0] + int(xs.max()), b[1] + int(ys.max())))
        report["notes"].append(f"automatic view segmentation replaced by {len(boxes)} manual view boxes")
    else:
        boxes = segment_views(mask)
    views = [extract_view(mask, b) for b in boxes]
    for v in views:
        v.circles = svg_circles(doc, meta.get("raster_transform"), v.bbox)
    classify_views(views)
    if manual_boxes:
        manual.setdefault("view_labels", {})
        for i, mb in enumerate(manual_boxes):
            if mb.get("label"):
                manual["view_labels"][str(i)] = mb["label"]
    if len(views) == 1 and views[0].label not in ("side", "top", "end") or (mode_hint == "perspective_concept"):
        mode = "perspective_concept"
    else:
        mode = None
    ends = resolve_ends(views, meta.get("texts", []), meta.get("raster_transform"), manual)
    rows = resolve_ends_by_row(views, meta.get("texts", []), meta.get("raster_transform"))
    deduced = {r["nose_direction_deduced"] for r in rows if r.get("nose_direction_deduced")}
    if deduced:
        ends["nose_direction_from_projection_labels"] = sorted(deduced)
        ends["projection_label_rows_consistent"] = len(deduced) == 1
        if len(deduced) == 1 and not manual.get("nose_direction_in_side_view"):
            ends["nose_direction_in_side_view"] = next(iter(deduced))
            ends["evidence"].append("nose direction deduced from the sheet's first/third-angle labels and front-view placement; every labelled row agrees")
    labels = [v.label for v in views]
    present = [r for r in REQUIRED_VIEWS if r in labels]
    unresolved_ends = labels.count("end")
    missing = [r for r in REQUIRED_VIEWS if r not in labels]
    if unresolved_ends:
        # Two end views whose front/rear identity is unknown are not counted as missing views.
        missing = [r for r in missing if r not in ("front", "rear")][:]
        report["notes"].append(f"{unresolved_ends} end view(s) could not be identified as front or rear")
    if mode is None:
        mode = "complete_orthographic" if not missing and not unresolved_ends else "partial_orthographic"
    scale = calibrate_scale(manual, sheet_px_per_source_px)
    meas = measure(views, scale) if mode != "perspective_concept" else None
    if scale and manual.get("annotated_dimension_lines"):
        # Every annotated dimension line implies its own scale; their spread says whether the
        # sheet is drawn to one consistent scale.
        rows_ = []
        for dl in manual["annotated_dimension_lines"]:
            d = float(np.linalg.norm(np.subtract(dl["p1_px"], dl["p0_px"]))) * sheet_px_per_source_px
            k = dl["length_mm"] / d
            rows_.append({"name": dl["name"], "view": dl["view"], "implied_mm_per_px": round(k, 4),
                          "deviation_from_reference": round(k / scale["mm_per_px"] - 1, 4)})
        spread = max(abs(r["deviation_from_reference"]) for r in rows_)
        scale["annotation_consistency"] = rows_
        scale["annotation_scale_spread"] = round(spread, 4)
        scale["single_consistent_scale"] = spread <= 0.02
        if spread > 0.02:
            report["notes"].append(f"annotated dimension lines imply scales up to {spread:.1%} apart: the sheet is not drawn to one consistent scale, so physical values outside the reference view carry that extra uncertainty")
    if meas and scale and manual.get("annotated_checks_mm"):
        checks = {}
        for key, target in manual["annotated_checks_mm"].items():
            got = meas["physical_mm"].get(key)
            if not got:
                checks[key] = {"status": "unverified", "reason": "not measured"}
                continue
            err = got["value"] - target
            checks[key] = {"annotated_mm": target, "measured_mm": got["value"], "error_mm": round(err, 1),
                           "uncertainty_mm": got["uncertainty"], "status": "pass" if abs(err) <= got["uncertainty"] else "fail"}
        meas["annotation_checks"] = checks
    report.update({
        "mode": mode,
        "views": [{"index": i, "label": v.label, "confidence": v.confidence, "bbox_px": list(map(int, v.bbox)),
                   "closing_radius_px": v.closing_radius_px, "contour_uncertainty_px": v.closing_radius_px,
                   "outer_contour_px": int(v.contour.sum()), "internal_line_px": int(v.internal.sum()),
                   "internal_line_fraction": round(float(v.internal.sum() / max(1, v.lines.sum())), 4),
                   "scores": v.scores, "circles_found": len(v.circles or [])} for i, v in enumerate(views)],
        "views_present": present,
        "missing_views": missing,
        "end_view_resolution": ends,
        "rows": rows,
        "scale": scale or {"status": "unavailable", "reason": "the source gives no physical dimension or drawing scale"},
        "physical_dimensions_reported": bool(scale),
        "measurements": meas,
        "independent_validation_views": present,
        "fabricated_views": [],
        "status": "ingested",
    })
    if mode == "partial_orthographic":
        report["notes"].append("partial set: may satisfy partial-ingestion checks only; cannot establish complete multi-view reconstruction accuracy")
    if not scale:
        report["notes"].append("no reliable physical scale: dimensions are drawing units only; no physical accuracy is claimed")
    _overlay(gray, views, out_dir / "ingestion_overlay.png")
    report["artifacts"] = {"overlay": "ingestion_overlay.png", "report": "ingestion_report.json"}
    _write(report, out_dir)
    return report


def _overlay(gray: np.ndarray, views: list[View], path: Path) -> None:
    base = Image.fromarray(np.full_like(gray, 255)).convert("RGB")
    arr = np.asarray(base).copy()
    colors = {"side": (200, 30, 30), "top": (30, 120, 200), "front": (20, 150, 60), "rear": (170, 90, 10), "end": (120, 60, 160)}
    for v in views:
        pad = 6
        x0, y0 = v.bbox[0] - pad, v.bbox[1] - pad
        for m, col in ((v.internal, (150, 170, 220)), (v.contour, colors.get(v.label, (60, 60, 60)))):
            ys, xs = np.nonzero(m)
            yy, xx = ys + y0, xs + x0
            ok = (yy >= 0) & (yy < arr.shape[0]) & (xx >= 0) & (xx < arr.shape[1])
            arr[yy[ok], xx[ok]] = col
    img = Image.fromarray(arr)
    dr = ImageDraw.Draw(img)
    for i, v in enumerate(views):
        dr.rectangle(v.bbox, outline=(160, 160, 160))
        dr.text((v.bbox[0] + 4, v.bbox[1] + 4), f"{i}: {v.label} ({v.confidence:.2f})", fill=(0, 0, 0))
    img.save(path, optimize=True)


def _write(report: dict, out_dir: Path) -> None:
    def clean(o):
        if isinstance(o, dict):
            return {k: clean(v) for k, v in o.items()}
        if isinstance(o, (list, tuple)):
            return [clean(v) for v in o]
        if isinstance(o, (np.floating,)):
            return float(o)
        if isinstance(o, (np.integer,)):
            return int(o)
        if isinstance(o, np.bool_):
            return bool(o)
        return o
    (out_dir / "ingestion_report.json").write_text(json.dumps(clean(report), indent=2), encoding="utf-8")
