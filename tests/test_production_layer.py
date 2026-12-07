"""Tier 1: production-department ops, capability inventory, discovery, planner, workflows and the MCP adapter."""
import io
import json
import math
from pathlib import Path

import pytest

from foundry.agent import discovery as D
from foundry.agent import mcp_server, planner, workflow
from foundry.modeling import ops  # noqa: F401
from foundry.modeling.registry import REGISTRY, OpError, call
from foundry.production import character as C
from foundry.production import fixtures as FX
from foundry.production import gameplay as G
from foundry.production import materials as M
from foundry.production import world as W

ROOT = Path(__file__).resolve().parents[1]


# ------------------------------------------------------------------------------------------ materials
def test_material_validation_physics_and_schema():
    ok = M.validate_material(FX.MATERIALS[1])
    assert ok["valid"] and not ok["warnings"]
    dark_metal = M.validate_material({"name": "m", "base_color": "#202020", "metallic": 1.0, "roughness": 0.4})
    assert dark_metal["valid"] and [w["code"] for w in dark_metal["warnings"]] == ["W_METAL_DARK"]
    bad = M.validate_material({"name": "bad name", "base_color": [0.5, 0.5, 0.5], "metallic": 0.0, "roughness": 1.4, "opacity": 0.5})
    assert not bad["valid"] and {e["code"] for e in bad["errors"]} == {"E_NAME", "E_RANGE", "E_ALPHA"}
    assert all(e["hint"] for e in bad["errors"])
    with pytest.raises(OpError) as e:
        M.validate_material({"name": "x", "base_color": [1, 1, 1], "metallic": 0})
    assert e.value.code == "E_SCHEMA"


def test_srgb_roundtrip_and_engine_exports():
    for v in (0.0, 0.02, 0.2, 0.5, 1.0):
        assert M.linear_to_srgb(M.srgb_to_linear(v)) == pytest.approx(v, abs=1e-9)
    t = M.to_threejs(FX.MATERIALS[2])
    assert t["params"]["color"] == "#3a3a3a" and t["textures"]["roughnessMap"]["channel"] == "g"
    u = M.to_unreal(FX.MATERIALS[3])
    assert u["blend_mode"] == "BLEND_Translucent" and u["scalar"]["Opacity"] == 0.15
    with pytest.raises(OpError):
        M.to_unreal({"name": "x", "base_color": [2, 0, 0], "metallic": 0, "roughness": 0.5})


# --------------------------------------------------------------------------------- character / animation
def test_skeleton_validation_detects_structural_errors():
    sk = FX.humanoid()
    r = C.validate_skeleton_dict(sk)
    assert r["valid"] and r["root"] == "root" and r["mirrored_pairs"] == 7 and not r["warnings"]
    broken = json.loads(json.dumps(sk))
    broken["joints"][0]["parent"] = "head"  # cycle, no root
    broken["joints"][7]["tail"] = broken["joints"][7]["head"]
    codes = {e["code"] for e in C.validate_skeleton_dict(broken)["errors"]}
    assert {"E_ROOT", "E_CYCLE", "E_ZERO_BONE"} <= codes
    asym = json.loads(json.dumps(sk))
    asym["joints"][6]["head"][2] += 0.05
    assert any(w["code"] == "W_ASYMMETRIC" for w in C.validate_skeleton_dict(asym)["warnings"])


def test_retarget_map_resolves_aliases_and_reports_gaps():
    r = C.retarget_map(FX.humanoid("mixamorig:", "Left"), FX.humanoid())
    assert r["complete"] and r["map"]["mixamorig:upperarmLeft"] == "upperarm_L"
    partial = FX.humanoid()
    partial["joints"] = [j for j in partial["joints"] if not j["name"].startswith("hand")]
    r2 = C.retarget_map(FX.humanoid(), partial)
    assert not r2["complete"] and set(r2["missing_required"]) == {"L:hand", "R:hand"}


def test_state_machine_validation_and_deterministic_simulation():
    v = C.validate_fsm(FX.LOCOMOTION)
    assert v["valid"] and not v["unreachable"]
    tl = [{"speed": 0.0}, {"speed": 1.0}, {"speed": 4.0}, {"jump": True}, {"grounded": False, "jump": False}, {"grounded": False}, {"grounded": True}]
    a = C.simulate_fsm(FX.LOCOMOTION, tl, 0.1)
    assert [t["state"] for t in a["trace"]] == ["idle", "walk", "run", "jump", "fall", "fall", "idle"]  # min_time_s 0.1 = one tick in jump
    assert all(abs(sum(t["weights"].values()) - 1) < 1e-9 for t in a["trace"])
    assert a == C.simulate_fsm(FX.LOCOMOTION, tl, 0.1)
    bad = dict(FX.LOCOMOTION, transitions=FX.LOCOMOTION["transitions"] + [{"from": "idle", "to": "swim", "when": [["depth", ">", 1]]}])
    assert {e["code"] for e in C.validate_fsm(bad)["errors"]} == {"E_STATE", "E_PARAMETER"}


def test_blend_space_weights():
    pts = [[0.0, "idle"], [1.5, "walk"], [5.0, "run"]]
    assert C.blend_space(pts, -1) == {"idle": 1.0} and C.blend_space(pts, 9) == {"run": 1.0}
    w = C.blend_space(pts, 2.0)
    assert sum(w.values()) == pytest.approx(1.0) and w["walk"] == pytest.approx(1 - 0.5 / 3.5)


# --------------------------------------------------------------------------------------------- world
def test_heightfield_is_deterministic_and_bounded():
    a = W.heightfield(1024.0, 65, seed=3, height_m=80.0)
    assert a == W.heightfield(1024.0, 65, seed=3, height_m=80.0)
    assert a["checksum"] != W.heightfield(1024.0, 65, seed=4, height_m=80.0)["checksum"]
    assert 0 <= a["min_m"] <= a["max_m"] <= 80.0


def test_biome_coverage_and_ambiguity():
    assert W.biome_validate(FX.BIOMES, FX.BIOME_DOMAIN, 8)["valid"]
    gap = [b for b in FX.BIOMES if b["name"] != "grassland"]
    r = W.biome_validate(gap, FX.BIOME_DOMAIN, 8)
    assert not r["valid"] and r["uncovered_fraction"] > 0
    tie = FX.BIOMES + [dict(FX.BIOMES[2], name="jungle")]
    assert any(e["code"] == "E_AMBIGUOUS" for e in W.biome_validate(tie, FX.BIOME_DOMAIN, 8)["errors"])


def test_road_network_rules():
    assert W.road_network_validate(FX.ROADS)["valid"]
    steep = json.loads(json.dumps(FX.ROADS))
    steep["nodes"]["d"][2] = 60.0
    assert any(e["code"] == "E_GRADE" for e in W.road_network_validate(steep)["errors"])
    tight = json.loads(json.dumps(FX.ROADS))
    tight["edges"][1]["points"] = [[205, 10, 2.2], [210, 0, 2.4]]  # hairpin at 60 km/h
    assert any(e["code"] == "E_RADIUS" for e in W.road_network_validate(tight)["errors"])
    split = json.loads(json.dumps(FX.ROADS))
    split["nodes"]["e"], split["nodes"]["f"] = [900, 0, 0], [1000, 0, 0]
    split["edges"].append({"id": "ef", "a": "e", "b": "f", "speed_kph": 50})
    assert any(e["code"] == "E_DISCONNECTED" for e in W.road_network_validate(split)["errors"])


def test_chunk_streaming_sets():
    r = W.chunk_stream_set([130, 40, 0], 128.0, [128.0, 384.0])
    assert r["chunks"]["1_0"] == 0 and max(r["chunks"].values()) == 1
    for k in r["chunks"]:  # every listed chunk is within the outer radius
        i, j = map(int, k.split("_"))
        dx = max(i * 128 - 130, 0, 130 - (i + 1) * 128)
        dy = max(j * 128 - 40, 0, 40 - (j + 1) * 128)
        assert math.hypot(dx, dy) <= 384.0
    moved = W.chunk_stream_set([700, 40, 0], 128.0, [128.0, 384.0], resident=list(r["chunks"]))
    assert moved["load"] and moved["unload"] and not set(moved["load"]) & set(r["chunks"])


# ------------------------------------------------------------------------------------- gameplay / UI
def test_ecs_matches_closed_form_and_is_deterministic():
    r = G.ecs_simulate([{"transform": {"x": 0.0}, "velocity": {"vx": 10.0}, "drag": {"k": 0.5}}], ["linear_drag", "integrate_velocity"], 600, 1 / 600)
    x = r["snapshot"]["transform"]["1"]["x"]
    assert x == pytest.approx(10 / 0.5 * (1 - math.exp(-0.5)), rel=2e-3)  # x(1 s) of v' = -k v
    assert r["checksum"] == G.ecs_simulate([{"transform": {"x": 0.0}, "velocity": {"vx": 10.0}, "drag": {"k": 0.5}}],
                                           ["linear_drag", "integrate_velocity"], 600, 1 / 600)["checksum"]
    with pytest.raises(OpError):
        G.ecs_simulate([], ["teleport"], 1)


def test_input_map_conflicts_and_coverage():
    assert G.input_map_validate(FX.INPUT_MAP)["valid"]
    clash = json.loads(json.dumps(FX.INPUT_MAP))
    clash["contexts"]["driving"].append({"action": "pause", "device": "keyboard", "key": "Space"})
    assert any(e["code"] == "E_CONFLICT" for e in G.input_map_validate(clash)["errors"])


def test_chase_camera_converges_on_a_stationary_target():
    path = [[0.0, 0.0, 0.0]] + [[10.0, 0.0, 0.0]] * 300
    r = G.chase_camera(path, 1 / 60, 6.0, 2.0, 8.0)
    end = r["positions"][-1]
    assert end == pytest.approx([4.0, 0.0, 2.0], abs=1e-3)


def test_mission_graph_and_save_migration():
    r = G.mission_graph_validate(FX.MISSIONS)
    assert r["valid"] and r["order"][0] == "intro" and r["order"][-1] == "championship"
    cyc = json.loads(json.dumps(FX.MISSIONS))
    cyc["missions"][1]["requires"] = ["championship"]
    assert any(e["code"] == "E_CYCLE" for e in G.mission_graph_validate(cyc)["errors"])
    s = G.save_roundtrip({"money": 5, "cars": []}, 2, ["money", "cars"], {"1": {"to": 2, "rename": {"credits": "money"}, "add": {"cars": []}}},
                         {"version": 1, "state": {"credits": 3}})
    assert s["ok"] and s["migrated_version"] == 2
    with pytest.raises(OpError):
        G.save_roundtrip({"bad": {1, 2}}, 1)


def test_hud_layout_safe_area_and_overlap():
    assert G.hud_layout_validate(FX.HUD)["valid"]
    bad = FX.HUD + [{"id": "banner", "anchor": "top", "size": [0.9, 0.1], "offset": [0, 0]}]
    codes = {e["code"] for e in G.hud_layout_validate(bad)["errors"]}
    assert {"E_SAFE_AREA", "E_OVERLAP"} <= codes


# ------------------------------------------------------------------------------ infrastructure (agents)
def test_capability_inventory_matches_repository():
    r = D.check_inventory()
    assert r["ok"], r["problems"]
    from foundry.production.departments import CAPABILITIES, DEPARTMENTS
    assert len(DEPARTMENTS) == 8 and not any(c["state"] == "accepted" for c in CAPABILITIES)


def test_existing_operations_are_preserved():
    names = set(json.loads((ROOT / "foundry/modeling/contracts.json").read_text(encoding="utf-8"))["operations"][i]["name"]
                for i in range(len(json.loads((ROOT / "foundry/modeling/contracts.json").read_text(encoding="utf-8"))["operations"])))
    geometry = {n for n, s in REGISTRY.items() if s.lane in "ABCDEV"}
    assert len(geometry) == 72 and geometry <= names


def test_progressive_discovery_is_compact():
    from foundry.production.graphics_examples import EXAMPLES as graphics_examples

    d = D.departments()
    assert [x["id"] for x in d["departments"]] == ["geometry", "material", "character", "animation", "world", "graphics", "gameplay", "interface"]
    o = D.ops(department="material")
    legacy = {f"material.{name}" for name in ("validate", "library_validate", "to_threejs", "to_unreal", "to_gltf")}
    # Department discovery follows registry lanes, so character PBR in lane M is included.
    expected = legacy | {name for name in graphics_examples if name.startswith("material.")} | {"stage7.materials"}
    assert o["count"] == len(expected) and {x["name"] for x in o["ops"]} == expected
    assert all(x.keys() == {"name", "lane", "summary"} and len(x["summary"]) <= 140 for x in o["ops"])
    assert D.op_contract("world.heightfield")["params"]["resolution"]["max"] == 2049
    assert D.op_contract("world.height")["error"]["code"] == "E_UNKNOWN_OP"


def test_recipe_static_validation_catches_errors_before_running():
    r = json.loads((ROOT / "foundry/production/recipes/world_blockout.json").read_text(encoding="utf-8"))
    assert D.recipe_validate(r)["valid"]
    bad = json.loads(json.dumps(r))
    bad["steps"][0]["args"]["resolution"] = 1
    bad["steps"][1]["op"] = "world.biomes"
    bad["steps"][2]["args"]["network"] = "$later"
    codes = {e["code"] for e in D.recipe_validate(bad)["errors"]}
    assert codes == {"E_PARAM", "E_UNKNOWN_OP", "E_REF"}


@pytest.mark.parametrize("name", ["material_library", "character_locomotion", "world_blockout", "gameplay_core"])
def test_representative_recipes_run(name, tmp_path):
    r = json.loads((ROOT / f"foundry/production/recipes/{name}.json").read_text(encoding="utf-8"))
    rep = D.recipe_run(r, tmp_path / "rep.json")
    assert rep["ok"], rep
    assert all(v is not False for v in rep["outputs"].values() if isinstance(v, bool))
    assert json.loads((tmp_path / "rep.json").read_text(encoding="utf-8"))["schema"] == "aaa-foundry/execution-report/1"


def test_workflow_resumes_after_failure(tmp_path):
    good = json.loads((ROOT / "foundry/production/recipes/material_library.json").read_text(encoding="utf-8"))
    bad = json.loads(json.dumps(good))
    bad["steps"][0]["op"] = "material.nope"
    wf = {"workflow": "t", "stages": [{"id": "a", "recipe": good}, {"id": "b", "recipe": bad, "depends_on": ["a"]}]}
    r1 = workflow.run(wf, runs_dir=tmp_path)
    assert not r1["ok"] and r1["done"] == ["a"]
    wf["stages"][1]["recipe"] = good
    r2 = workflow.run(wf, runs_dir=tmp_path)
    assert r2["ok"] and r2["ran"] == ["b"]  # stage a is not re-run


def test_planner_flags_missing_capabilities_without_placeholders():
    p = planner.plan("realistic open-world racing game with traffic and opponents", "prototype")
    assert not p["executable"] and p["order"][-2:] == ["packaging", "playtesting"]
    missing = {m["capability"] for m in p["missing"]}
    assert {"gameplay.opponent_ai", "engine.packaging_playtest"} <= missing
    # the blocked vehicle benchmark is never silently replaced: prototype stand-ins are listed, labelled and explicit
    subs = {s["node"]: s for s in p["prototype_substitutions"]}
    assert "geometry.vehicle_exterior_benchmark" in subs["vehicle_assets"]["replaces"] and "PROTOTYPE" in subs["vehicle_assets"]["label"]
    nodes = {n["node"] for n in p["nodes"]}
    assert {"vehicle_assets", "road_network", "navigation", "terrain", "world_streaming", "vehicle_dynamics", "traffic", "opponents", "cameras", "audio",
            "hud", "progression", "state_persistence", "rendering", "engine_threejs", "packaging", "playtesting"} <= nodes
    prod = planner.plan("racing game", "production")
    assert not any(n["ready"] for n in prod["nodes"])  # nothing is accepted, and Tier-3 items are reference / prototype only
    assert not prod["prototype_substitutions"] and "geometry.vehicle_exterior_benchmark" in {m["capability"] for m in prod["missing"]}


def test_mcp_adapter_exposes_the_same_contracts():
    init = mcp_server.handle({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
    assert init["result"]["serverInfo"]["name"] == "aaa-game-foundry"
    tools = {t["name"] for t in mcp_server.handle({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})["result"]["tools"]}
    assert {"foundry_ops", "foundry_op_contract", "foundry_plan", "foundry_recipe_run"} <= tools
    r = mcp_server.handle({"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "foundry_op_contract", "arguments": {"name": "rig.validate_skeleton"}}})
    assert json.loads(r["result"]["content"][0]["text"]) == D.op_contract("rig.validate_skeleton")
    out = io.StringIO()
    mcp_server.serve(io.StringIO('{"jsonrpc":"2.0","id":9,"method":"ping"}\n{"jsonrpc":"2.0","method":"notifications/initialized"}\n'), out)
    assert [json.loads(x)["id"] for x in out.getvalue().splitlines()] == [9]


def test_registry_call_rejects_bad_department_arguments():
    with pytest.raises(OpError) as e:
        call("world.heightfield", size_m=10.0, resolution=1)
    assert e.value.code == "E_PARAM"
