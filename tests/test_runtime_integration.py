"""Tier 2: small component-integration fixtures for the Batch-2 runtime foundations. Each test crosses at least two
components (road network + navigation, navigation + traffic, vehicle + input, vehicle + camera, ECS + save/load,
material/rig export + validation, Python + JS / C++ runtimes, recipes + workflows, MCP over a real process boundary).
Unavailable external runtimes (Node.js, a C++ compiler, or a resource-guard deferral) are reported as skips, never as passes."""
from __future__ import annotations

import json
import math
import os
import subprocess
import sys
from pathlib import Path

import pytest

from foundry.agent import discovery as D
from foundry.agent import workflow
from foundry.production import conformance as C
from foundry.production import fixtures as FX
from foundry.production import gameplay, gltf, navigation as N, traffic as T, vehicle as V
from foundry.production.world import road_network_validate

ROOT = Path(__file__).resolve().parents[1]


def test_road_network_and_navigation_routes_follow_lane_connectors():
    assert road_network_validate(FX.CITY)["valid"]
    g = N.lane_graph(FX.CITY)
    gates = sorted(k for k, n in g["nodes"].items() if n["gate"])
    n_routes = 0
    for a in gates:
        for b in gates:
            if a == b:
                continue
            r = N.road_route(FX.CITY, a, b)
            n_routes += 1
            assert r["nodes"][0] == a and r["nodes"][-1] == b
            lanes = [f"{e['id']}:{e['dir']}:0" for e in r["edges"]]
            assert all(l in g["lanes"] for l in lanes)
            for la, lb in zip(lanes, lanes[1:]):  # every routed turn exists as a lane-graph connector
                assert any(c["from"] == la and c["to"].rsplit(":", 1)[0] == lb.rsplit(":", 1)[0] for c in g["connectors"].values()), (a, b, la, lb)
    assert n_routes == len(gates) * (len(gates) - 1)


def test_navigation_and_traffic_vehicles_follow_planned_lane_sequences_to_gates():
    out = T.simulate(FX.CITY, 2400, FX.CITY_SIGNALS, FX.CITY_SPAWNS, FX.CITY_INITIAL, seed=7, trace_every=1)
    g = N.lane_graph(FX.CITY)
    seg = dict(g["lanes"], **g["connectors"])
    last, transitions, exits = {}, 0, 0
    for frame in out["trace"]:
        now = {vid: sid for vid, sid, _, _ in frame["vehicles"]}
        for vid, sid in now.items():
            p = last.get(vid)
            if p is not None and p != sid:
                transitions += 1
                if p in g["lanes"]:
                    assert sid in g["connectors"] and g["connectors"][sid]["from"] == p, (vid, p, sid)
                else:
                    assert g["connectors"][p]["to"] == sid, (vid, p, sid)
        for vid, sid in last.items():
            if vid not in now:  # despawned: only at the end of a lane into a gate
                exits += 1
                assert sid in g["lanes"] and g["nodes"][seg[sid]["to_node"]]["gate"], (vid, sid)
        last = now
    m = out["metrics"]
    assert exits == m["despawned"] >= 10 and transitions > 50 and m["unroutable"] == 0 and m["collisions"] == 0


def test_vehicle_driven_through_the_input_map():
    p, _ = V.params_with_defaults(FX.VEHICLE)
    held = [({"keyboard:W": 1}, 240), ({"keyboard:W": 1, "keyboard:D": 1}, 120), ({"keyboard:S": 1}, 240)]
    s = V.new_state()
    yaw_after_turn = None
    for pressed, n in held:
        a = gameplay.resolve_input(FX.INPUT_MAP, "driving", pressed)
        for _ in range(n):
            V.step(p, s, a["throttle"], a["brake"], a["steer"], p["mu"], 1 / 120)  # advances s in place
        if "keyboard:D" in pressed:
            yaw_after_turn = s["yaw"]
    assert s["odometer"] > 10 and yaw_after_turn < -0.05  # D = steer right = clockwise (negative yaw)
    assert s["vx"] < 1.0  # S brakes the car to (near) rest


def test_vehicle_and_chase_camera_stay_behind_the_car():
    _, samples, _, _ = V.run(FX.VEHICLE, [{"duration_s": 3.0, "throttle": 0.8}, {"duration_s": 3.0, "throttle": 0.4, "steer": 0.15}], 1 / 60, None, 1)  # ~0.4 g corner, within grip
    path = [[sm[1], sm[2], 0.0] for sm in samples]  # sample = [t, x, y, yaw, vx, vy, yaw_rate, steer, gear]
    cam = gameplay.chase_camera(path, dt=1 / 60, distance_m=7.0, height_m=2.6, stiffness=10.0)
    assert cam["max_lag_m"] < 7.0
    for sm, c in list(zip(samples, cam["positions"]))[60:]:
        hx, hy = math.cos(sm[3]), math.sin(sm[3])
        assert (sm[1] - c[0]) * hx + (sm[2] - c[1]) * hy > 2.0  # camera stays behind the vehicle
        assert abs(c[2] - 2.6) < 0.5


def test_ecs_state_saved_and_resumed_matches_an_uninterrupted_run():
    ents = [{"transform": {"x": 0.0, "y": 0.0, "z": 0.0}, "velocity": {"vx": 3.0, "vy": 1.0, "vz": 0.0}, "drag": {"k": 0.4}},
            {"transform": {"x": 5.0}, "velocity": {"vx": -1.0}, "lifetime": {"t": 0.0}}, {"lifetime": {"t": 2.0}}]
    systems = ["linear_drag", "integrate_velocity", "lifetime"]
    full = gameplay.ecs_simulate(ents, systems, 240)
    half = gameplay.ecs_simulate(ents, systems, 120)
    save = gameplay.save_roundtrip({"ecs": half["snapshot"]}, 1, required=["ecs"])
    assert save["ok"] and save["roundtrip_equal"]
    snap = half["snapshot"]
    ids = sorted({int(e) for comp in snap.values() for e in comp})
    resumed_ents = [{t: snap[t][str(e)] for t in snap if str(e) in snap[t]} for e in ids]
    rest = gameplay.ecs_simulate(resumed_ents, systems, 120)
    for t, comps in full["snapshot"].items():
        for e, c in comps.items():
            for k, v in c.items():
                assert abs(rest["snapshot"][t][e][k] - v) < 1e-8, (t, e, k)  # 9-decimal canonical snapshots


def test_material_and_rig_export_written_to_disk_validate(tmp_path):
    m = gltf.materials_to_gltf(FX.MATERIALS, path=str(tmp_path / "materials.gltf"))
    rv = D.op_run("gltf.validate", {"path": m["path"]}, full=True)
    assert rv["ok"] and rv["result"]["valid"] and rv["result"]["stats"]["materials"] == len(FX.MATERIALS)
    anim = [{"name": "idle", "channels": [{"joint": "spine", "path": "rotation", "times": [0, 1], "values": [[0, 0, 0, 1], [0.05, 0, 0, 0.99875]]}]}]
    s = gltf.skin_to_gltf(FX.humanoid(), anim, material=FX.MATERIALS[0], path=str(tmp_path / "rig.gltf"))
    v = gltf.validate_doc(json.loads(Path(s["path"]).read_text(encoding="utf-8")))
    assert v["valid"] and v["stats"]["skins"] == 1 and v["stats"]["joints"] == 20 and v["stats"]["materials"] == 1


def test_python_and_javascript_runtimes_agree():
    r = C.python_vs_js()
    if r["status"] == "blocked":
        pytest.skip(f"deferred (not passed): {r.get('blocked')}")
    assert r["status"] == "pass", json.dumps(r, default=str)[:3000]
    assert set(r["sections"]) >= {"nav", "route", "progress", "vehicle", "vehicle_resume", "traffic", "camera", "input", "ecs", "save", "hud", "fixed", "schema"}


def test_python_and_standalone_cpp_vehicle_agree(tmp_path):
    from foundry.resources import KNOWN_PEAKS_GB, guard
    g = guard("C++ compile", KNOWN_PEAKS_GB["cpp_compile"])
    if not g["ok"]:
        pytest.skip(f"deferred (not passed): {g['reason']}")
    r = C.python_vs_cpp(str(tmp_path))
    if r["status"] == "blocked":
        pytest.skip(f"deferred (not passed): {r.get('blocked') or r.get('reason')}")
    assert r["status"] == "pass", r
    assert all(c["max_abs_diff"] <= 1e-6 and c["serialization_roundtrip"] for c in r["cases"].values())


@pytest.mark.parametrize("name", ["navigation_traffic", "vehicle_runtime"])
def test_shared_recipes_execute(name, tmp_path):
    rec = json.loads((ROOT / f"foundry/production/recipes/{name}.json").read_text(encoding="utf-8"))
    assert D.recipe_validate(rec)["valid"]
    rep = D.recipe_run(rec, tmp_path / "rep.json")
    assert rep["ok"], rep
    assert all(v is not False for v in rep["outputs"].values() if isinstance(v, bool))


def test_runtime_workflow_runs_and_resumes(tmp_path):
    wf = json.loads((ROOT / "foundry/production/recipes/workflows/runtime_foundations.json").read_text(encoding="utf-8"))
    r1 = workflow.run(wf, runs_dir=tmp_path)
    assert r1["ok"] and r1["ran"] == ["navigation_traffic", "vehicle_runtime", "gameplay"]
    r2 = workflow.run(wf, runs_dir=tmp_path)
    assert r2["ok"] and r2["ran"] == []


def test_mcp_adapter_over_a_real_stdio_process():
    msgs = [{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2024-11-05", "capabilities": {}, "clientInfo": {"name": "t", "version": "0"}}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
            {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "foundry_capabilities", "arguments": {"state": "verified"}}},
            {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "foundry_op_contract", "arguments": {"name": "nav.road_route"}}},
            {"jsonrpc": "2.0", "id": 5, "method": "tools/call", "params": {"name": "foundry_recipe_validate", "arguments": {
                "recipe": json.loads((ROOT / "foundry/production/recipes/navigation_traffic.json").read_text(encoding="utf-8"))}}},
            {"jsonrpc": "2.0", "id": 6, "method": "tools/call", "params": {"name": "foundry_op_run", "arguments": {"name": "nav.grid_path",
                                                                                                        "args": {"grid": FX.NAV_GRID, "start": [0, 0], "goal": [4, 3]}}}},
            {"jsonrpc": "2.0", "id": 7, "method": "tools/call", "params": {"name": "foundry_op_run", "arguments": {"name": "nav.grid_path",
                                                                                                        "args": {"grid": ["..#..", "..#.."], "start": [0, 0], "goal": [4, 0]}}}},
            {"jsonrpc": "2.0", "id": 8, "method": "tools/call", "params": {"name": "no_such_tool", "arguments": {}}},
            {"jsonrpc": "2.0", "id": 9, "method": "no/such_method"}]
    env = dict(os.environ, PYTHONPATH=str(ROOT))
    p = subprocess.run([sys.executable, "-m", "foundry", "mcp"], input="\n".join(json.dumps(m) for m in msgs) + "\nnot json\n", capture_output=True,
                       text=True, cwd=ROOT, env=env, timeout=120)
    assert p.returncode == 0, p.stderr[-2000:]  # clean shutdown on EOF
    rs = {r["id"]: r for r in map(json.loads, p.stdout.strip().splitlines())}
    assert rs[1]["result"]["serverInfo"]["name"] and "tools" in rs[1]["result"]["capabilities"]
    tools = {t["name"] for t in rs[2]["result"]["tools"]}
    assert {"foundry_capabilities", "foundry_op_contract", "foundry_recipe_validate", "foundry_op_run"} <= tools

    def body(i):
        return json.loads(rs[i]["result"]["content"][0]["text"])
    assert not rs[3]["result"].get("isError") and "gameplay.navigation" in json.dumps(body(3))
    assert body(4)["name"] == "nav.road_route" and body(4)["failure_modes"]
    assert body(5)["valid"]
    assert body(6)["ok"] and body(6)["result"]["cost"] == 13.0
    assert rs[7]["result"]["isError"] and body(7)["error"]["code"] == "E_UNREACHABLE"
    assert rs[8]["error"]["code"] == -32602  # unknown tool -> invalid params
    assert rs[9]["error"]["code"] == -32601
    assert rs[None]["error"]["code"] == -32700  # malformed line -> parse error, server keeps running
