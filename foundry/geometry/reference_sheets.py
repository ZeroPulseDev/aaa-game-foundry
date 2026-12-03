"""Draw orthographic reference sheets (side, top, front) from a design intent (system Python; Pillow).

The sheets stand in for a designer's blueprint. The geometry pipeline reads only the images and
their sidecars, never the design intent, so calibration and silhouette fitting are exercised for
real. An owner can replace the sheets with their own drawings in the same format.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw

from foundry.geometry.curves import pchip

GROUND = (150, 150, 150)
INK = (12, 12, 12)
PAPER = (255, 255, 255)


def _profile(spec: dict[str, Any], x: np.ndarray) -> np.ndarray:
    knots = np.asarray(spec["knots"], dtype=float)
    return pchip(knots[:, 0], knots[:, 1], x)


def bottom_with_arches(intent: dict[str, Any], x: np.ndarray) -> np.ndarray:
    zb = _profile(intent["side_bottom"], x)
    for arch in intent["wheel_arches"]:
        dx = x - arch["x"]
        inside = np.abs(dx) < arch["radius"]
        zc = arch["z"] + np.sqrt(np.maximum(arch["radius"] ** 2 - dx ** 2, 0.0))
        zb = np.where(inside, np.maximum(zb, zc), zb)
    return zb


def draw_sheets(intent: dict[str, Any], out_dir: Path, ppm: float = 250.0, ss: int = 4, margin_px: int = 60) -> dict[str, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    L, W, H = intent["dimensions"]["length_m"], intent["dimensions"]["width_m"], intent["dimensions"]["height_m"]
    k = ppm * ss
    m = margin_px * ss
    x = np.linspace(-L / 2, L / 2, 1600)
    written = {}

    # Side: nose (+X) on the left, ground line at Z = 0.
    w_px, h_px = int(L * k + 2 * m), int(H * k + 2 * m)
    img = Image.new("RGB", (w_px, h_px), PAPER)
    d = ImageDraw.Draw(img)
    g = h_px - m
    zt = _profile(intent["side_top"], x)
    zb = bottom_with_arches(intent, x)
    col = m + (L / 2 - x) * k
    poly = [(c, g - z * k) for c, z in zip(col, zt)] + [(c, g - z * k) for c, z in zip(col[::-1], zb[::-1])]
    d.polygon(poly, fill=INK)
    d.rectangle([0, g, w_px, g + 3 * ss], fill=GROUND)
    written["side"] = _save(img, ss, out_dir / "side.png")
    _sidecar(out_dir / "side.json", "side", {"length_m": L})

    # Top: nose on the left, +Y up.
    w_px, h_px = int(L * k + 2 * m), int(W * k + 2 * m)
    img = Image.new("RGB", (w_px, h_px), PAPER)
    d = ImageDraw.Draw(img)
    cy = h_px / 2
    hw = _profile(intent["top_half_width"], x)
    poly = [(c, cy - y * k) for c, y in zip(col, hw)] + [(c, cy + y * k) for c, y in zip(col[::-1], hw[::-1])]
    d.polygon(poly, fill=INK)
    written["top"] = _save(img, ss, out_dir / "top.png")
    _sidecar(out_dir / "top.json", "top", {"length_m": L})

    # Front: envelope of half-width over height, ground line at Z = 0.
    w_px, h_px = int(W * k + 2 * m), int(H * k + 2 * m)
    img = Image.new("RGB", (w_px, h_px), PAPER)
    d = ImageDraw.Draw(img)
    g = h_px - m
    cx = w_px / 2
    knots = np.asarray(intent["front_half_width"]["knots"], dtype=float)
    z = np.linspace(knots[0, 0], knots[-1, 0], 400)
    y = pchip(knots[:, 0], knots[:, 1], z)
    poly = [(cx + yy * k, g - zz * k) for zz, yy in zip(z, y)] + [(cx - yy * k, g - zz * k) for zz, yy in zip(z[::-1], y[::-1])]
    d.polygon(poly, fill=INK)
    d.rectangle([0, g, w_px, g + 3 * ss], fill=GROUND)
    written["front"] = _save(img, ss, out_dir / "front.png")
    _sidecar(out_dir / "front.json", "front", {"width_m": W})
    return written


def _save(img: Image.Image, ss: int, path: Path) -> Path:
    img.resize((img.width // ss, img.height // ss), Image.Resampling.LANCZOS).save(path)
    return path


def _sidecar(path: Path, view: str, known: dict[str, float]) -> None:
    path.write_text(json.dumps({"view": view, "front_at": "left", "known_dimensions": known}, indent=2) + "\n", encoding="utf-8")


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--intent", required=True, type=Path)
    p.add_argument("--out", required=True, type=Path)
    a = p.parse_args()
    intent = json.loads(a.intent.read_text(encoding="utf-8"))
    files = draw_sheets(intent, a.out)
    print("[REFERENCE_SHEETS_OK]", json.dumps({k: str(v) for k, v in files.items()}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
