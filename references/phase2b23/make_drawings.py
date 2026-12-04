"""Orthographic line drawings of the Phase 2B.2.3 independent benchmark spec (visual references).

Drawn only from the spec JSON: construction curves (grey), held-out validation curves (blue,
dashed), landmark curves and opening outlines (black), creases (red). Three views per component
(front, side, top) on a 10 cm grid. Writes references/phase2b23/drawings/<component>.png.

Run:  python references/phase2b23/make_drawings.py
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
SPEC = HERE / "independent_benchmark_spec.json"
OUT = HERE / "drawings"
VIEWS = (("front  (y-z)", 1, 2), ("side  (x-z)", 0, 2), ("top  (x-y)", 0, 1))
CELL = 560
PAD = 36


def _font(sz):
    try:
        return ImageFont.truetype("arial.ttf", sz)
    except OSError:
        return ImageFont.load_default()


def _curves(cs):
    con = cs["construction"]
    cons = [np.asarray(s) for p in con.get("patches", []) for s in p["sections"]] + [np.asarray(r) for r in con.get("rings", [])]
    if con.get("rings"):
        cons += [np.vstack([r, r[:1]]) for r in map(np.asarray, con["rings"])]
    val = [np.asarray(v) for v in cs["validation"].values()]
    crease_lm = {c.get("landmark") for c in cs["features"]["creases"]}
    lms = [(np.asarray(v), k in crease_lm) for k, v in con["landmarks"].items()]
    outs = [np.vstack([np.asarray(o["outline_3d"]), np.asarray(o["outline_3d"])[:1]]) for o in cs["features"]["openings"]]
    return cons, val, lms, outs


def _dashed(d, pts, fill, width=1, dash=6):
    acc = 0.0
    for a, b in zip(pts[:-1], pts[1:]):
        seg = np.linalg.norm(np.subtract(b, a))
        if int(acc // dash) % 2 == 0:
            d.line([tuple(a), tuple(b)], fill=fill, width=width)
        acc += seg


def draw(name, cs):
    cons, val, lms, outs = _curves(cs)
    allp = np.vstack(cons + val + [c for c, _ in lms] + outs)
    lo, hi = allp.min(0), allp.max(0)
    span = float(np.max(hi - lo)) * 1.08
    mid = (lo + hi) / 2
    sc = (CELL - 2 * PAD) / span
    img = Image.new("RGB", (3 * CELL, CELL + 60), "white")
    d = ImageDraw.Draw(img)
    f, fs = _font(18), _font(13)
    d.text((12, 8), f"{name}: {cs['summary'][:150]}", fill=(0, 0, 0), font=fs)
    for vi, (title, a, b) in enumerate(VIEWS):
        ox = vi * CELL
        oy = 40

        def P(p):
            return (ox + CELL / 2 + (p[a] - mid[a]) * sc * (-1 if (name == "fascia" and a == 1) else 1), oy + CELL / 2 - (p[b] - mid[b]) * sc)
        g0 = np.floor((mid - span / 2) * 10) / 10
        for k in range(int(span * 10) + 3):  # 10 cm grid
            x = g0[a] + 0.1 * k
            y = g0[b] + 0.1 * k
            px = P(np.where(np.arange(3) == a, x, mid))[0]
            py = P(np.where(np.arange(3) == b, y, mid))[1]
            if ox < px < ox + CELL:
                d.line([(px, oy), (px, oy + CELL)], fill=(236, 236, 236))
            if oy < py < oy + CELL:
                d.line([(ox, py), (ox + CELL, py)], fill=(236, 236, 236))
        for c in cons:
            d.line([P(p) for p in c], fill=(170, 170, 170), width=1)
        for c in val:
            _dashed(d, [P(p) for p in c], (40, 90, 220), 1)
        for c, is_crease in lms:
            if len(c) > 1:
                d.line([P(p) for p in c], fill=(200, 30, 30) if is_crease else (0, 0, 0), width=2)
        for c in outs:
            d.line([P(p) for p in c], fill=(0, 0, 0), width=2)
        d.rectangle([ox + 2, oy, ox + CELL - 2, oy + CELL], outline=(120, 120, 120))
        d.text((ox + 10, oy + 6), title, fill=(0, 0, 0), font=f)
    d.text((12, CELL + 42), "grey: construction  blue dashed: held-out validation  black: landmarks / opening outlines  red: crease  grid: 10 cm",
           fill=(60, 60, 60), font=fs)
    OUT.mkdir(exist_ok=True)
    img.save(OUT / f"{name}.png", optimize=True)


def main():
    spec = json.loads(SPEC.read_text(encoding="utf-8"))
    for name, cs in spec["components"].items():
        draw(name, cs)
    print("wrote", sorted(p.name for p in OUT.glob("*.png")))


if __name__ == "__main__":
    main()
