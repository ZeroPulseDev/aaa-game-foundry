"""Phase 2A.2 regression tests: SVG/raster line-drawing ingestion, view identification,
projection handling, missing-view detection, scale calibration and refusal rules."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest
from PIL import Image, ImageDraw

from foundry.reference.line_drawing import calibrate_scale, ingest, otsu
from foundry.reference.svg_raster import load_svg, parse_path_d, parse_transform, rasterize

REPO = Path(__file__).resolve().parents[1]
FX = REPO / "references" / "phase2a2" / "fixtures"


def test_path_parser_covers_commands():
    polys = parse_path_d("M0 0 L10 0 H20 V10 C20 20 10 20 10 10 S0 0 0 5 Q5 5 5 10 T10 15 A5 5 0 0 1 20 15 Z m30 0 l5 5")
    assert len(polys) == 2
    pts, closed = polys[0]
    assert closed and np.allclose(pts[0], [0, 0])
    assert np.allclose(polys[1][0][0], [30, 0])  # relative moveto after Z starts from the subpath start
    with pytest.raises(ValueError):
        parse_path_d("M0 0 Z 5 5")


def test_transform_composition():
    m = parse_transform("translate(10,0) scale(2) rotate(90)")
    p = m @ np.array([1.0, 0.0, 1.0])
    assert np.allclose(p[:2], [10, 2])


def test_svg_refuses_entities():
    with pytest.raises(Exception):
        load_svg('<?xml version="1.0"?><!DOCTYPE svg [<!ENTITY x "y">]><svg xmlns="http://www.w3.org/2000/svg">&x;</svg>')


def test_rasterize_numpy_points_do_not_hang():
    doc = load_svg('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 50"><path d="M5 5 L95 45" stroke="#000"/></svg>')
    img, tf = rasterize(doc, 4.0)
    a = np.asarray(img)
    assert a.min() < 128 and tf["px_per_unit"] == 4.0


def test_otsu_separates_two_levels():
    g = np.concatenate([np.full(500, 20), np.full(500, 230)]).astype(np.uint8)
    t = otsu(g)
    assert ((g <= t) == (g == 20)).all()  # threshold convention: ink is <= t


def _synthetic_sheet(path: Path, views=("side", "top", "front", "rear")):
    img = Image.new("L", (1400, 900), 255)
    d = ImageDraw.Draw(img)
    if "side" in views:  # long low body with two wheels, nose to the right
        d.polygon([(400, 300), (1300, 300), (1300, 230), (1000, 160), (700, 150), (500, 230), (400, 240)], outline=0, width=3)
        for cx in (550, 1150):
            d.ellipse([cx - 55, 245, cx + 55, 355], outline=0, width=3)
    if "top" in views:
        d.rounded_rectangle([400, 450, 1300, 760], radius=80, outline=0, width=3)
    if "front" in views:
        d.rounded_rectangle([60, 150, 330, 355], radius=40, outline=0, width=3)
    if "rear" in views:
        d.rounded_rectangle([60, 520, 330, 725], radius=40, outline=0, width=3)
    img.save(path)


def test_missing_view_detected_never_fabricated(tmp_path):
    src = tmp_path / "partial.png"
    _synthetic_sheet(src, views=("side", "front", "rear"))
    r = ingest(src, tmp_path / "out")
    assert "top" in r["missing_views"]
    assert r["mode"] == "partial_orthographic"
    assert r["fabricated_views"] == []
    assert "top" not in r["independent_validation_views"]


def test_no_scale_means_no_physical_dimensions(tmp_path):
    src = tmp_path / "sheet.png"
    _synthetic_sheet(src)
    r = ingest(src, tmp_path / "out")
    assert r["physical_dimensions_reported"] is False
    assert r["scale"]["status"] == "unavailable"
    assert "physical_mm" not in (r["measurements"] or {})


def test_scale_calibration_explicit_units():
    s = calibrate_scale({"scale_reference": {"p0_px": [0, 0], "p1_px": [400, 0], "length_mm": 4000, "pick_uncertainty_px": 2}}, 1.0)
    assert s["mm_per_px"] == pytest.approx(10.0)
    assert s["relative_uncertainty"] == pytest.approx(0.01)
    with pytest.raises(ValueError):
        calibrate_scale({"scale_reference": {"p0_px": [1, 1], "p1_px": [1, 1], "length_mm": 10}}, 1.0)


def test_continuous_tone_kept_as_concept(tmp_path):
    rng = np.random.default_rng(0)
    yy, xx = np.mgrid[0:400, 0:600]
    g = (120 + 80 * np.sin(xx / 40.0) * np.cos(yy / 55.0) + rng.normal(0, 6, xx.shape)).clip(0, 255).astype(np.uint8)
    src = tmp_path / "render.png"
    Image.fromarray(g).save(src)
    r = ingest(src, tmp_path / "out")
    assert r["mode"] == "perspective_concept"
    assert r["physical_dimensions_reported"] is False


def test_cobra_blueprint_fixture():
    prov = json.loads((FX / "PROVENANCE.json").read_text(encoding="utf-8"))
    ids = {f["id"]: f for f in prov["fixtures"]}
    assert ids["cobra_blueprint"]["license"].startswith("CC0")
    proj = ids["cobra_projection"]
    assert "CC BY-SA 4.0" in proj["license"] and proj["attribution_required"] is True
    assert proj["derived_from"] == "cobra_blueprint" and "NOT independent" in proj["role"]
    for f in prov["fixtures"]:
        assert f["sha1_matches_commons"] is True


def test_cobra_ingestion_complete_and_unscaled(tmp_path):
    manual = json.loads((FX / "cobra_blueprint.landmarks.json").read_text(encoding="utf-8"))
    r = ingest(FX / "shelby_cobra_blueprint_i_01.svg", tmp_path / "cobra", manual=manual)
    assert r["mode"] == "complete_orthographic"
    assert set(r["views_present"]) == {"side", "top", "front", "rear"}
    assert r["physical_dimensions_reported"] is False
    for v in r["measurements"]["cross_view_consistency"].values():
        assert v < 0.05


def test_projection_fixture_partial_with_angles(tmp_path):
    r = ingest(FX / "projection_shelby_cobra.svg", tmp_path / "proj")
    assert r["mode"] == "partial_orthographic"
    assert "top" in r["missing_views"]
    angles = {row.get("projection_from_label") for row in r["rows"]}
    assert {"first_angle", "third_angle"} <= angles
    assert r["end_view_resolution"].get("projection_label_rows_consistent") is True
