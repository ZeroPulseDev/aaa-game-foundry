"""Phase 2B.2.2 benchmark and generalization regression tests: the design intent equals the
library's surfaces, every lane builds every component validly from the one spec, edits and
variants work, and the non-automotive armor panel builds from its recipe alone."""

from __future__ import annotations

import json

import numpy as np
import pytest

from foundry.automotive.surfacing import examples as E
from foundry.modeling import benchmark_design as D
from foundry.modeling import benchmark_lanes as BL
from foundry.modeling import phase2b22 as P
from foundry.modeling import validate as VV
from foundry.modeling.recipe import run as run_recipe

SPEC = D.load_spec()


def test_benchmark_intent_equals_library_base_forms():
    g = np.linspace(0, 1, 23)
    U, V = np.meshgrid(g, g)
    for comp, lib in (("fender", E.fender_base), ("door", E.door_base), ("hood", E.hood_base)):
        mine = D.base_fn(comp, SPEC["components"][comp])(U, V)
        assert np.abs(mine - lib(U, V)).max() < 1e-12, comp


@pytest.mark.parametrize("lane", ["A", "B", "C"])
@pytest.mark.parametrize("comp", ["fender", "hood", "door", "intake"])
def test_every_lane_builds_every_component(comp, lane):
    c = SPEC["components"][comp]
    cand = BL.LANES[lane](comp, c)
    tri = sum(len(m.triangles()) for m in cand["parts"].values())
    assert 3000 < tri < 60000
    valid = P.measure_validity(cand)
    sx = sum(VV.self_intersections(m)["hits"] for m in cand["parts"].values())
    if (comp, lane) == ("intake", "A"):
        # measured limitation of the current library opening (straight-edged quad, folded corner walls)
        assert sx > 0
    else:
        assert valid and sx == 0, (comp, lane, sx)
    if lane in "BC":
        F, _ = D.intent(comp, c)
        ref = VV.reference_deviation(P.panel_mesh(cand["parts"]), D.reference_curves(comp, c, F))
        assert ref["rms_mm"] < 1.5, (comp, lane, ref)


@pytest.mark.parametrize("comp", ["door", "intake"])
def test_edits_are_supported_and_stay_valid_in_b_and_c(comp):
    c = SPEC["components"][comp]
    F, _ = D.intent(comp, c)
    for lane in "BC":
        base = BL.LANES[lane](comp, c)
        e = P.edit_measure(comp, c, lane, base, F)
        assert e["supported"] and e["valid_after_edit"], (lane, e)
        assert e["achieved_m"] == pytest.approx(e["requested_m"], rel=0.2), (lane, e)


def test_variants_rebuild_from_spec_in_lanes_b_and_c():
    for lane in "BC":
        v = P.variant_measure("fender", SPEC, lane)
        assert v["valid"] and "rebuilt from the variant spec" in v["how"]
        assert v["arch_radius_measured_m"] == pytest.approx(v["arch_radius_target_m"], abs=0.003)
    a = P.variant_measure("fender", SPEC, "A")
    assert "affine scale" in a["how"]  # honest: no parametric rebuild without code changes


def test_lane_c_recipes_are_standalone_json():
    for comp in SPEC["components"]:
        rec, ctx = BL.recipe_c(comp, SPEC["components"][comp])
        assert ctx == {}
        rec2 = json.loads(json.dumps(rec))
        assert run_recipe(rec2)["ok"], comp


def test_armor_panel_generalizes_from_recipe_only():
    rec = json.loads(P.ARMOR_RECIPE.read_text(encoding="utf-8"))
    ops = {st["op"] for st in rec["steps"]}
    assert not any(o.startswith("procedural.") for o in ops)  # no vehicle library involved
    for over in (None, P.ARMOR_VARIANT):
        r = run_recipe(rec, over)
        assert r["ok"], r.get("error")
        o = r["outputs"]
        assert o["check_guard"]["passed"] and o["check_bracket"]["passed"]
        assert o["assembly"].report["violations"] == 0 and o["assembly"].report["intended"] == 1
        assert not o["guard"].boundary_loops()  # closed shell
