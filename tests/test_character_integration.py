"""Tier 2: character / animation component integration - Python vs JavaScript character runtime conformance, the
renderer-free character fixture self-test (Node), input -> controller -> animator, navigation -> NPC, the character
recipes / workflow, the generated fixture data and the glTF character export round trip. Node-dependent tests skip
(deferred, never passed) when Node.js is missing."""
from __future__ import annotations

import json
import math
import shutil
import subprocess
from pathlib import Path

import pytest

from foundry.agent import discovery as D
from foundry.agent import workflow
from foundry.production import animation as A
from foundry.production import characters as CH
from foundry.production import conformance as C
from foundry.production import fixtures as FX
from foundry.production import gameplay, gltf, gltf_character as GC, locomotion as L, navigation as N, runtime_fixture as F
from foundry.production.rig import Rig

ROOT = Path(__file__).resolve().parents[1]
NODE = shutil.which("node")


@pytest.mark.skipif(not NODE, reason="deferred (not passed): Node.js not found")
def test_python_and_js_character_runtime_agree():
    r = C.character_vs_js()
    assert r["status"] == "pass", r
    assert len(r["sections"]) == 14 and all(v["max_abs_diff"] <= 1e-9 for v in r["sections"].values())


@pytest.mark.skipif(not NODE, reason="deferred (not passed): Node.js not found")
def test_character_fixture_simulation_selftest_in_node():
    p = subprocess.run([NODE, str(ROOT / "runtime/threejs/character/sim_selftest.mjs")], capture_output=True, text=True, timeout=120)
    assert p.returncode == 0, p.stderr[-1500:]
    rep = json.loads(p.stdout)
    failed = {k: v for k, v in rep["checks"].items() if not v["ok"]}
    assert rep["pass"] and not failed and len(rep["checks"]) == 13, failed
    assert abs(rep["checks"]["jump_apex_m"]["value"] - 1.1) < 5e-3 and rep["checks"]["target_selected"]["value"]


def test_input_controller_animator_pipeline():
    """Device input -> on-foot input map -> camera-relative controller -> animator parameters -> states and events."""
    ch = CH.build({})
    rig, clips = Rig(ch["skeleton"]), A.procedural_clips(ch, fps=30)
    an = A.Animator(rig, clips, FX.LOCOMOTION_GRAPH)
    p, s = L.params_with_defaults({}), L.new_state()
    script = [{"keyboard:W": 1}] * 90 + [{"keyboard:W": 1, "keyboard:Shift": 1}] * 30 + [{"keyboard:Space": 1}] + [{}] * 120
    states, events, gaits = [], [], set()
    for k, pressed in enumerate(script):
        a = gameplay.resolve_input(FX.INPUT_MAP_ON_FOOT, "on_foot", pressed)
        ev = L.controller_step(p, s, {"move": [a["move_x"], a["move_y"]], "sprint": a["sprint"], "walk": a["walk"], "jump": a["jump"]}, FX.ARENA, 1 / 60, 0.0)
        upd = {"speed": math.hypot(s["vel"][0], s["vel"][1]), "grounded": s["grounded"], "vertical_speed": s["vel"][2]}
        if "jump" in ev:
            upd.update(jump=True, grounded=True)
        r = an.step(upd, 1 / 60)
        states.append(r["state"])
        events += ev + r["events"]
        gaits.add(s["gait"])
    assert {"walk", "run", "sprint", "jump", "fall", "idle"} <= gaits
    assert "jump" in states and states[-1] == "locomotion" and {"jump", "land", "enter:jump", "footstep_L", "takeoff"} <= set(events)
    assert an.params["speed"] < 0.2  # stopped after landing (decel)


def test_navigation_drives_npc_around_obstacles():
    grid = F.arena_grid(FX.ARENA)
    nav = N.grid_path(grid, [3, 21], [21, 3])
    pts = L.grid_path_to_world(nav["path"], 1.0, (-12.0, -12.0))
    r = L.follow_path({}, pts, FX.ARENA)
    assert r["reached"] and math.hypot(r["final"][0] - pts[-1][0], r["final"][1] - pts[-1][1]) < 0.3
    for x, y, _ in r["trajectory"]:  # the capsule centre never enters an obstacle footprint
        assert not any(b["min"][0] < x < b["max"][0] and b["min"][1] < y < b["max"][1] for b in FX.ARENA["boxes"])


@pytest.mark.parametrize("name", ["character_animation", "third_person_gameplay"])
def test_character_recipes_execute(name, tmp_path):
    rec = json.loads((ROOT / f"foundry/production/recipes/{name}.json").read_text(encoding="utf-8"))
    assert D.recipe_validate(rec)["valid"]
    rep = D.recipe_run(rec, tmp_path / "rep.json")
    assert rep["ok"], rep
    o = rep["outputs"]
    if name == "character_animation":
        assert o["weights_valid"] and o["ik_reached"] and o["feet_reached"] and o["gltf_valid"] and o["gltf_deformation_error_m"] < 1e-5 and not o["retarget_unmapped"]
    else:
        assert o["npc_reached"] and o["input_map_valid"] and o["camera_obstructed"] > 0 and o["input"]["sprint"]


def test_character_workflow_runs_and_resumes(tmp_path):
    wf = json.loads((ROOT / "foundry/production/recipes/workflows/character_production.json").read_text(encoding="utf-8"))
    r1 = workflow.run(wf, runs_dir=tmp_path)
    assert r1["ok"] and r1["ran"] == ["character_locomotion", "character_animation", "third_person_gameplay"]
    assert workflow.run(wf, runs_dir=tmp_path)["ran"] == []


def test_character_fixture_data_in_sync_and_valid():
    assert F.in_sync()
    data = json.loads((ROOT / "runtime/threejs/character/data/character.json").read_text(encoding="utf-8"))
    assert data["quality"] == "prototype" and data["label"].startswith("PROTOTYPE")
    assert data["gltf_report"]["valid"] and data["gltf_report"]["deformation_max_error_m"] < 1e-5 and len(data["clips"]) == 7
    doc = json.loads((ROOT / "runtime/threejs/character/data/mannequin.gltf").read_text(encoding="utf-8"))
    assert gltf.validate_doc(doc)["valid"]


def test_gltf_character_round_trip_matches_lbs_for_every_clip():
    """Export validation and deformation are separate: re-skin from the exported accessors / samplers only."""
    ch = CH.build(FX.CHAR_SHORT)
    clips = A.procedural_clips(ch, fps=15, which=("walk", "jump", "turn_left"))
    mesh = CH.build_mesh(ch, sides=8, rings=3)
    doc = GC.export_character(ch, mesh, clips)["gltf"]
    assert gltf.validate_doc(doc)["valid"]
    chk = GC.deformation_check(ch, mesh, clips, doc, times_per_clip=4)
    assert chk["max_error_m"] < 1e-5 and len(chk["samples"]) >= 12 and max(s["max_displacement_m"] for s in chk["samples"]) > 0.1
