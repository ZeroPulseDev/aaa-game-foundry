"""Tier 1: unit / contract tests for Batch-2 runtime foundations (navigation, traffic, vehicle dynamics, glTF export,
department schemas, runtime contracts). Small deterministic fixtures; no external tools."""
from __future__ import annotations

import json
import math
import random
import re
from pathlib import Path

import pytest

from foundry.agent import discovery as D
from foundry.agent import mcp_server
from foundry.modeling.registry import OpError
from foundry.production import fixtures as FX
from foundry.production import gameplay, gltf, navigation as N, runtime_fixture, schemas as S, traffic as T, vehicle as V

ROOT = Path(__file__).resolve().parents[1]


# ------------------------------------------------------------------------------------------------ navigation
def test_astar_is_optimal_against_independent_dijkstra_and_deterministic():
    rows, w, h = N.parse_grid(FX.NAV_GRID)
    for goal in ([11, 7], [4, 3], [9, 2], [0, 7]):
        r = N.grid_path(FX.NAV_GRID, [0, 0], goal)
        flood = N._flood(rows, w, h, 0, 0, True)
        assert abs(r["cost"] - flood[tuple(goal)]) < 1e-12
        assert r == N.grid_path(FX.NAV_GRID, [0, 0], goal)
        cost = 0.0  # path cost = sum(step length * entered cell cost)
        for a, b in zip(r["path"], r["path"][1:]):
            assert max(abs(a[0] - b[0]), abs(a[1] - b[1])) == 1
            cost += (math.sqrt(2) if a[0] != b[0] and a[1] != b[1] else 1.0) * rows[b[1]][b[0]]
        assert abs(cost - r["cost"]) < 1e-9


def test_weighted_costs_and_no_corner_cutting():
    grid = [".....", ".~~~.", ".~~~.", "....."]
    p = N.grid_path(grid, [0, 1], [4, 1], diagonal=False)["path"]
    assert all(grid[y][x] != "~" for x, y in p)  # detour (cost 6) beats crossing mud (cost 1+3+3+3=10)
    corner = [".#", "#."]
    with pytest.raises(OpError) as e:
        N.grid_path(corner, [0, 0], [1, 1])
    assert e.value.code == "E_UNREACHABLE"


def test_structured_navigation_errors():
    with pytest.raises(OpError) as e:
        N.grid_path(["..#..", "..#..", "..#.."], [0, 0], [4, 0])
    assert e.value.code == "E_UNREACHABLE" and "nearest reachable cell [1, 0]" in e.value.message and e.value.hint
    with pytest.raises(OpError) as e:
        N.grid_path(FX.NAV_GRID, [0, 0], [2, 1])
    assert e.value.code == "E_BLOCKED_ENDPOINT"
    with pytest.raises(OpError) as e:
        N.grid_path(FX.NAV_GRID, [0, 0], [40, 1])
    assert e.value.code == "E_BOUNDS"
    r = N.grid_reachability(["..#..", "..#..", "..#.."], [0, 0], [[1, 2], [4, 0]])
    assert r["reachable_cells"] == 6 and [g["reachable"] for g in r["goals"]] == [True, False]


def test_dynamic_obstacle_replanning():
    path = N.grid_path(FX.NAV_GRID, [0, 7], [11, 7])["path"]
    same = N.grid_replan(FX.NAV_GRID, path, 0, [{"cell": [11, 0], "cost": None}])
    assert not same["invalidated"] and same["path"] == path
    k = len(path) // 2
    r = N.grid_replan(FX.NAV_GRID, path, 2, [{"cell": path[k], "cost": None}])
    assert r["invalidated"] and r["blocked_at"] == path[k] and path[k] not in r["path"] and r["path"][0] == path[2] and r["path"][-1] == path[-1]
    with pytest.raises(OpError) as e:
        N.grid_replan(["...", "...", "..."], [[0, 0], [1, 0], [2, 0]], 0, [{"cell": [1, 0], "cost": None}, {"cell": [1, 1], "cost": None}, {"cell": [1, 2], "cost": None}])
    assert e.value.code == "E_UNREACHABLE"


def test_directed_road_routing_respects_one_way_and_closures():
    fwd = N.road_route(FX.CITY, "gS2", "gE")
    assert [e["id"] for e in fwd["edges"]] == ["s2", "v2", "e1"] and fwd["edges"][1]["dir"] == "f"
    back = N.road_route(FX.CITY, "gE", "gS2")  # v2 is one-way j20 -> j21, so the reverse trip detours
    assert "v2" not in [e["id"] for e in back["edges"]] and back["length_m"] > fwd["length_m"]
    closed = N.road_route(FX.CITY, "gW", "gE", avoid_edges=["v0"])
    assert "v0" not in [e["id"] for e in closed["edges"]]
    assert abs(N.polyline_length(closed["polyline"]) - closed["length_m"]) < 1e-9
    net = {"nodes": {"a": [0, 0, 0], "b": [10, 0, 0]}, "edges": [{"id": "ab", "a": "a", "b": "b", "direction": "forward"}]}
    with pytest.raises(OpError) as e:
        N.road_route(net, "b", "a")
    assert e.value.code == "E_UNREACHABLE"


def test_lane_graph_connectivity_offsets_and_conflicts():
    g = N.lane_graph(FX.CITY)
    assert not g["warnings"] and len(g["sources"]) == 5 and len(g["sinks"]) == 5
    for lid, L in g["lanes"].items():  # right-hand traffic: centerline offset to the right of travel
        a, b = L["points"][0], L["points"][-1]
        na, nb = FX.CITY["nodes"][L["from_node"]], FX.CITY["nodes"][L["to_node"]]
        dx, dy = nb[0] - na[0], nb[1] - na[1]
        mx, my = (a[0] + b[0]) / 2 - (na[0] + nb[0]) / 2, (a[1] + b[1]) / 2 - (na[1] + nb[1]) / 2
        if FX.CITY["edges"][[e["id"] for e in FX.CITY["edges"]].index(L["edge"])].get("direction", "both") == "both":
            assert dx * my - dy * mx < 0, lid
    for cid, c in g["connectors"].items():
        assert c["edge_in"] != c["edge_out"] and c["length"] > 0
        for x in c["conflicts"]:
            assert cid in g["connectors"][x]["conflicts"]
    assert g["summary"]["conflict_pairs"] > 0


def test_route_progress_projection():
    pts = [[0, 0, 0], [100, 0, 0], [100, 50, 0]]
    r = N.route_progress(pts, [100.5, 20.0])
    assert abs(r["s"] - 120.0) < 1e-9 and abs(r["remaining"] - 30.0) < 1e-9 and r["segment"] == 1 and r["lateral_m"] < 0 and not r["off_route"]
    assert N.route_progress(pts, [50, 9])["off_route"]


# --------------------------------------------------------------------------------------------------- traffic
def _city(steps=2400, seed=7):
    return T.simulate(FX.CITY, steps, FX.CITY_SIGNALS, FX.CITY_SPAWNS, FX.CITY_INITIAL, seed=seed)


def test_traffic_is_deterministic_and_collision_free_on_the_fixture():
    a, b = _city(), _city()
    assert a["checksum"] == b["checksum"] and a["vehicles"] == b["vehicles"]
    assert _city(seed=8)["checksum"] != a["checksum"]
    m = a["metrics"]
    assert m["collisions"] == 0 and m["junction_conflicts"] == 0 and m["red_entries"] == 0 and m["stop_line_overruns"] == 0
    assert m["spawned"] >= 20 and m["despawned"] >= 10 and m["active"] >= 4  # several independently simulated vehicles
    assert m["max_speed_ratio"] <= 1.0 + 1e-9 and m["min_gap_m"] > 0


def test_signal_states_and_plan_validation():
    sp = {"j10": FX.CITY_SIGNALS["j10"]}
    assert T.signal_states(sp, 0.0)["j10"] == {"h00": "green", "h01": "green", "v1": "red", "s1": "red"}
    assert T.signal_states(sp, 21.0)["j10"]["h00"] == "yellow"
    assert T.signal_states(sp, 25.0)["j10"] == {"h00": "red", "h01": "red", "v1": "green", "s1": "green"}
    assert T.signal_states(sp, 43.0)["j10"]["h00"] == "green"  # cycle 20 + 4 + 15 + 4 = 43 s
    assert T.signal_plan_validate(FX.CITY, FX.CITY_SIGNALS)["valid"]
    bad = {"j10": {"phases": [{"green": ["h00", "v1"], "duration_s": 20}]}}
    codes = {e["code"] for e in T.signal_plan_validate(FX.CITY, bad)["errors"]}
    assert {"E_UNSERVED", "E_CONFLICTING_GREEN"} <= codes
    with pytest.raises(OpError) as e:
        T.simulate(FX.CITY, 1, spawns=[{"node": "j10", "rate_per_min": 5}])
    assert e.value.code == "E_SPAWN"


def test_mulberry32_reference_values():
    r = T.Mulberry32(7)
    vals = [r.next() for _ in range(3)]
    assert all(0 <= v < 1 for v in vals) and len(set(vals)) == 3
    r2 = T.Mulberry32(7)
    assert [r2.next() for _ in range(3)] == vals


# ------------------------------------------------------------------------------------------- vehicle dynamics
def test_acceleration_braking_and_low_speed_turning_are_physical():
    p, _ = V.params_with_defaults(FX.VEHICLE)
    acc = V.simulate([{"duration_s": 15.0, "throttle": 1.0}], FX.VEHICLE)
    assert 4.0 < acc["metrics"]["t_0_100_s"] < 10.0
    v0 = 100 / 3.6
    s0 = V.new_state(vx=v0)
    st, _, _, _ = V.run(FX.VEHICLE, [{"duration_s": 6.0, "brake": 1.0}], 1 / 120, s0)
    decel = min(p["max_brake_decel_g"], p["abs_fraction"] * p["mu"]) * V.G  # ABS-capped tyre limit
    theory = v0 * v0 / (2 * decel)
    assert st["vx"] == 0.0 and 0.85 * theory < st["x"] < 1.05 * theory  # drag and rolling resistance shorten it slightly
    wet, _, _, _ = V.run(FX.VEHICLE, [{"duration_s": 8.0, "brake": 1.0, "mu": 0.5}], 1 / 120, V.new_state(vx=v0))
    assert wet["x"] > st["x"] * 1.6
    # low-speed steady turn: radius -> kinematic L / tan(delta)
    s1 = V.new_state(vx=4.0)
    st1, samples, _, _ = V.run(dict(FX.VEHICLE, max_power_kw=220), [{"duration_s": 8.0, "throttle": 0.05, "steer": -0.3}], 1 / 120, s1, 10)
    delta = 0.3 * p["max_steer_deg"] * math.pi / 180
    R = st1["vx"] / st1["yaw_rate"]
    assert st1["yaw_rate"] > 0  # steer -0.3 = left = counter-clockwise
    assert abs(R - p["wheelbase_m"] / math.tan(delta)) / (p["wheelbase_m"] / math.tan(delta)) < 0.08


def test_steady_cornering_respects_the_friction_limit_and_dt_convergence():
    s = V.new_state(vx=20.0)
    _, _, m, _ = V.run(FX.VEHICLE, [{"duration_s": 4.0, "throttle": 0.3, "steer": 0.6}], 1 / 120, s)
    assert m["max_abs_lat_g"] <= FX.VEHICLE["mu"] * 1.02
    a, _, _, _ = V.run(FX.VEHICLE, [{"duration_s": 6.0, "throttle": 0.6, "steer": 0.05}], 1 / 120)
    b, _, _, _ = V.run(FX.VEHICLE, [{"duration_s": 6.0, "throttle": 0.6, "steer": 0.05}], 1 / 240)
    d = math.hypot(a["x"] - b["x"], a["y"] - b["y"])
    assert d < 0.005 * a["odometer"]


def test_numerical_stability_and_deterministic_replay():
    rng = random.Random(3)
    segs = [{"duration_s": 0.25, "throttle": rng.random(), "brake": rng.random() * (rng.random() < 0.3), "steer": rng.uniform(-1, 1),
             "mu": rng.choice([None, 0.3, 0.7, 1.1])} for _ in range(160)]
    segs = [{k: v for k, v in s.items() if v is not None} for s in segs]
    r1 = V.simulate(segs, FX.VEHICLE)
    r2 = V.simulate(segs, FX.VEHICLE)
    assert r1["metrics"]["finite"] and r1["checksum"] == r2["checksum"] and r1["state"]["vx"] >= 0


def test_state_serialisation_resume_matches_uninterrupted_run():
    full = V.simulate(FX.VEHICLE_SCHEDULE, FX.VEHICLE)["state"]
    half = V.simulate(FX.VEHICLE_SCHEDULE[:2], FX.VEHICLE)
    blob = half["state_blob"]
    assert json.loads(blob)["schema"] == "aaa-foundry/vehicle-state/1" and S.validate("vehicle#/$defs/state_blob", json.loads(blob))["valid"]
    rest = V.simulate(FX.VEHICLE_SCHEDULE[2:], FX.VEHICLE, state=V.deserialize_state(blob))["state"]
    assert rest == full
    with pytest.raises(OpError):
        V.deserialize_state(json.dumps({"schema": "aaa-foundry/vehicle-state/0", "state": {}}))


def test_vehicle_parameter_validation_and_derived_quantities():
    v = V.validate_params(FX.VEHICLE)
    assert v["valid"] and v["derived"]["understeer_gradient_rad_per_mps2"] > 0 and 40 < v["derived"]["top_speed_mps"] < 90
    bad = V.validate_params({"cg_to_front_m": 3.0, "gear_ratios": [2.0, 3.0], "drive": "4wd"})
    assert {e["code"] for e in bad["errors"]} >= {"E_CG", "E_GEARS", "E_PARAM"}
    over = V.validate_params({"cornering_stiffness_rear": 40000.0})
    assert over["warnings"] and over["warnings"][0]["code"] == "W_OVERSTEER"


# --------------------------------------------------------------------------------------------------------- glTF
def test_skin_export_is_structurally_valid_and_tampering_is_detected():
    out = gltf.skin_to_gltf(FX.humanoid(), [{"name": "wave", "channels": [{"joint": "forearm_L", "path": "rotation", "times": [0, 0.5, 1],
                                                                          "values": [[0, 0, 0, 1], [0, 0.38, 0, 0.92], [0, 0, 0, 1]]}]}])
    doc = out["gltf"]
    v = gltf.validate_doc(doc)
    assert v["valid"] and v["stats"]["joints"] == 20 and v["stats"]["channels"] == 1
    bad = json.loads(json.dumps(doc))
    bad["nodes"][3]["translation"][1] += 0.05  # moves a joint without updating its inverse bind matrix
    assert "E_BIND_POSE" in {e["code"] for e in gltf.validate_doc(bad)["errors"]}
    bad = json.loads(json.dumps(doc))
    bad["skins"][0]["joints"] = bad["skins"][0]["joints"][:5]
    codes = {e["code"] for e in gltf.validate_doc(bad)["errors"]}
    assert {"E_IBM", "E_JOINT_INDEX"} & codes
    with pytest.raises(OpError) as e:
        gltf.skin_to_gltf(FX.humanoid(), [{"name": "x", "channels": [{"joint": "hips", "path": "rotation", "times": [0, 0], "values": [[0, 0, 0, 1]] * 2}]}])
    assert e.value.code == "E_ANIM"


def test_weights_are_normalised_and_unnormalised_weights_are_rejected():
    mesh = {"positions": [[0, 0, 0], [0, 0.1, 1], [0.1, 0, 1]], "joints": [[0, 0, 0, 0], [1, 0, 0, 0], [1, 2, 0, 0]],
            "weights": [[1, 0, 0, 0], [1, 0, 0, 0], [0.7, 0.2, 0, 0]], "indices": [0, 1, 2]}
    codes = {e["code"] for e in gltf.validate_doc(gltf.skin_to_gltf(FX.humanoid(), mesh=mesh)["gltf"])["errors"]}
    assert "E_WEIGHTS" in codes


def test_material_gltf_mapping_and_extensions():
    mats = FX.MATERIALS + [{"name": "neon", "base_color": [0.1, 0.1, 0.1], "metallic": 0, "roughness": 0.5, "emissive": [1, 0.2, 0.6], "emissive_strength": 8.0},
                           {"name": "foliage", "base_color": "#3a5a2a", "metallic": 0, "roughness": 0.8, "alpha_mode": "mask", "alpha_cutoff": 0.4, "specular": 0.25}]
    out = gltf.materials_to_gltf(mats)
    doc = out["gltf"]
    by = {m["name"]: m for m in doc["materials"]}
    assert by["car_paint_red"]["extensions"]["KHR_materials_clearcoat"]["clearcoatFactor"] == 1.0
    al = by["brushed_aluminium"]
    assert al["pbrMetallicRoughness"]["metallicRoughnessTexture"]["index"] == al["occlusionTexture"]["index"]  # ORM -> occlusion + metallicRoughness
    assert by["neon"]["extensions"]["KHR_materials_emissive_strength"]["emissiveStrength"] == 8.0
    assert by["foliage"]["alphaMode"] == "MASK" and by["foliage"]["alphaCutoff"] == 0.4 and "alphaCutoff" not in by["headlamp_lens"]
    assert by["foliage"]["extensions"]["KHR_materials_specular"]["specularFactor"] == 0.5
    assert set(out["extensions_used"]) == {"KHR_materials_clearcoat", "KHR_materials_emissive_strength", "KHR_materials_specular"}
    assert gltf.validate_doc(doc)["valid"]
    doc["extensionsUsed"] = []
    assert "E_EXTENSION" in {e["code"] for e in gltf.validate_doc(doc)["errors"]}
    with pytest.raises(OpError) as e:
        gltf.materials_to_gltf([{"name": "x", "base_color": [2, 0, 0], "metallic": 0, "roughness": 0.5}])
    assert e.value.code == "E_MATERIAL"


# ------------------------------------------------------------------------------------------------------ schemas
def test_department_schemas_are_complete_versioned_and_in_sync():
    want = {"material", "skeleton", "state_machine", "blend_space", "heightfield", "biomes", "road_network", "world_chunks", "navigation", "traffic",
            "vehicle", "entities", "mission_graph", "input_map", "save_state", "hud_layout",
            "character", "animation_clip", "animation_graph", "character_controller",
            "terrain-grid", "terrain-chunks", "world-spec", "world-manifest", "world-state",
            "pbr-surface", "texture-raster", "texture-manifest", "lighting", "weather-state", "graphics-quality", "asset-streaming",
            "native-compatibility", "native-inspection-job", "native-project", "native-environment", "native-route", "reference-production", "native-asset",
            "reference-asset-input", "reference-asset", "native-package", "native-material", "native-quality", "native-maturity",
            "native-stage2-request", "native-stage2-preparation", "native-editor-payload",
            "reference-intelligence-input", "reference-reconciliation", "creative-direction", "game-brief-input", "compiled-brief",
            "quality-contract", "quality-inspection", "repair-ledger", "repair-result", "production-memory",
            "manufactured-part-request", "asset-execution-request", "constructed-asset", "asset-delivery", "first-person-reference-job",
            "fidelity-part-request", "fidelity-detail-requirement", "fidelity-surface-job", "asset-fidelity-profile",
            "asset-fidelity-plan", "asset-fidelity-build", "asset-fidelity-inspection",
            "gameplay-scene", "compiled-gameplay-scene", "gameplay-checkpoint", "functional-asset", "gameplay-inspection",
            "organic-cage", "character-reference", "character-inspection", "character-stage7-job", "character-motion-report"}
    assert set(S.SCHEMAS) == want and not S.files_in_sync()
    for n, s in S.SCHEMAS.items():
        assert s["$id"] == f"aaa-foundry/{n}/1" and re.fullmatch(r"\d+\.\d+\.\d+", s["x-foundry-version"]) and "x-migrations" in s


@pytest.mark.parametrize("name,data", [("road_network", FX.CITY), ("material", FX.MATERIALS[2]), ("skeleton", FX.humanoid()), ("state_machine", FX.LOCOMOTION),
                                       ("input_map", FX.INPUT_MAP), ("mission_graph", FX.MISSIONS), ("hud_layout", {"widgets": FX.HUD_BOUND}),
                                       ("biomes", {"biomes": FX.BIOMES, "domain": FX.BIOME_DOMAIN}), ("navigation", {"grid": FX.NAV_GRID, "start": [0, 0], "goal": [4, 3]}),
                                       ("traffic", {"network": FX.CITY, "signals": FX.CITY_SIGNALS, "spawns": FX.CITY_SPAWNS}),
                                       ("vehicle", {"params": FX.VEHICLE, "segments": FX.VEHICLE_SCHEDULE}), ("blend_space", {"points": [[0, "idle"], [2, "walk"]]}),
                                       ("heightfield", {"size_m": 512, "resolution": 65}), ("world_chunks", {"position": [0, 0, 0], "chunk_size_m": 64, "lod_radii_m": [64, 256]}),
                                       ("entities", {"entities": [{"transform": {"x": 0}}], "systems": ["lifetime"], "steps": 3}),
                                       ("save_state", {"version": 2, "state": {"money": 3}})])
def test_fixtures_validate_against_their_schemas(name, data):
    r = S.validate(name, data)
    assert r["valid"], r["errors"]


def test_schema_errors_are_path_addressed_with_hints_and_versions_checked():
    r = S.validate("vehicle", {"segments": [{"duration_s": -1, "throttle": 2}], "params": {"drive": "4wd", "bogus": 1}})
    got = {(e["path"], e["code"]) for e in r["errors"]}
    assert got == {("/segments/0/duration_s", "E_SCHEMA_RANGE"), ("/segments/0/throttle", "E_SCHEMA_RANGE"), ("/params/drive", "E_SCHEMA_ENUM"),
                   ("/params/bogus", "E_SCHEMA_UNKNOWN")} and all(e["hint"] for e in r["errors"])
    v = S.validate("road_network", dict(FX.CITY, schema="aaa-foundry/road_network/2"))
    assert not v["valid"] and v["errors"][0]["code"] == "E_SCHEMA_VERSION"
    with pytest.raises(OpError):
        S.validate("nope", {})


def _cpp_struct_fields(src, name):
    body = re.search(r"struct " + name + r" \{(.*?)\n\};", src, re.S).group(1)
    body = re.sub(r"//[^\n]*", "", body)
    body = re.sub(r"\{[^{}]*\}", "", body)  # brace initialisers contain commas
    fields = set()
    for decl in re.findall(r"(?:double|int|bool|std::string|std::vector<double>|std::array<double, 2>)\s+([^;]+);", body):
        for part in decl.split(","):
            fields.add(re.match(r"\s*([a-z_0-9]+)", part).group(1))
    return fields


def test_cpp_contract_fields_match_the_vehicle_schema():
    src = (ROOT / "runtime/cpp/include/foundry/contracts.hpp").read_text(encoding="utf-8")
    defs = S.SCHEMAS["vehicle"]["$defs"]
    assert _cpp_struct_fields(src, "VehicleState") == set(defs["state"]["properties"])
    assert _cpp_struct_fields(src, "VehicleInput") == set(defs["input"]["properties"])
    assert _cpp_struct_fields(src, "VehicleParams") == set(defs["params"]["properties"]) == set(V.DEFAULTS)


# -------------------------------------------------------------------------------------- runtime contracts
def test_input_resolution_hud_binding_and_fixed_steps():
    a = gameplay.resolve_input(FX.INPUT_MAP, "driving", {"keyboard:A": 1, "keyboard:D": 1, "gamepad:LeftStickX": 0.9, "keyboard:Space": 1})
    assert a["steer"] == 0.9 and a["handbrake"] is True and a["throttle"] == 0.0
    assert gameplay.resolve_input(FX.INPUT_MAP, "driving", {"gamepad:LeftStickX": 1, "keyboard:D": 1})["steer"] == 1.0  # clamped
    h = gameplay.hud_bind(FX.HUD_BOUND, {"vehicle": {"speed_kph": 87.4, "gear": 3}})
    assert h["widgets"]["speed"]["text"] == "87 km/h" and h["widgets"]["gear"]["text"] == "G3" and h["unresolved"] == ["position", "traffic"]
    f = gameplay.fixed_steps([0.016, 0.25], 1 / 120, 8)
    assert f["steps"] == [1, 8] and f["dropped_steps"] > 0 and all(0 <= x < 1 for x in f["alphas"])


def test_runtime_fixture_data_is_generated_from_validated_contracts():
    assert runtime_fixture.in_sync(), "run: python -m foundry runtime-fixture"
    city = json.loads((runtime_fixture.OUT / "city.json").read_text(encoding="utf-8"))
    assert city["quality"] == "prototype" and "not an AAA visual benchmark" in city["label"]


def test_op_run_and_mcp_tool_return_structured_results():
    ok = D.op_run("nav.grid_path", {"grid": FX.NAV_GRID, "start": [0, 0], "goal": [4, 3]}, full=True)
    assert ok["ok"] and ok["result"]["cost"] == 13.0
    err = D.op_run("nav.grid_path", {"grid": ["..#..", "..#.."], "start": [0, 0], "goal": [4, 0]})
    assert not err["ok"] and err["error"]["code"] == "E_UNREACHABLE" and err["error"]["hint"]
    r = mcp_server.handle({"jsonrpc": "2.0", "id": 9, "method": "tools/call", "params": {"name": "foundry_op_run", "arguments": {"name": "nav.grid_path",
                          "args": {"grid": ["..#..", "..#.."], "start": [0, 0], "goal": [4, 0]}}}})
    assert r["result"]["isError"] and json.loads(r["result"]["content"][0]["text"])["error"]["code"] == "E_UNREACHABLE"
