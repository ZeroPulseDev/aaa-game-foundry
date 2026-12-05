"""Production planner: game brief -> dependency graph of production nodes, resolved against the capability inventory.

The planner never substitutes placeholders. A node whose capabilities are not available at the requested quality
level is reported as missing and blocks execution. Quality levels:
  prototype  - every capability at least implemented (any tier); prototype assets must be labelled as such.
  production - every capability verified at Tier >= 3 or accepted by the owner.
"""
from __future__ import annotations

import re

NODES = {
    "materials": {"caps": ["material.pbr_definition_validation", "material.engine_export", "material.texture_baking"], "deps": []},
    "vehicle_assets": {"caps": ["geometry.procedural_parts", "geometry.precision_surfaces", "geometry.assembly_interfaces",
                                "geometry.vehicle_exterior_benchmark"], "deps": ["materials"]},
    "character_assets": {"caps": ["geometry.subdivision_cages", "character.skeleton_contract", "character.skinning_and_export"], "deps": ["materials"]},
    "character_animation": {"caps": ["animation.state_machines", "animation.blend_space", "character.retarget_map", "animation.pose_retargeting_ik"],
                            "deps": ["character_assets"]},
    "terrain": {"caps": ["world.terrain_heightfield", "world.biome_rules", "world.terrain_meshing_scatter"], "deps": ["materials"]},
    "roads": {"caps": ["world.road_network"], "deps": ["terrain"]},
    "world_streaming": {"caps": ["world.chunk_streaming"], "deps": ["terrain"]},
    "gameplay_core": {"caps": ["gameplay.ecs_core"], "deps": []},
    "input": {"caps": ["gameplay.input_mapping"], "deps": ["gameplay_core"]},
    "cameras": {"caps": ["gameplay.chase_camera"], "deps": ["gameplay_core"]},
    "vehicle_physics": {"caps": ["gameplay.vehicle_physics"], "deps": ["vehicle_assets", "gameplay_core"]},
    "traffic_opponents": {"caps": ["gameplay.traffic_opponents", "gameplay.navigation", "gameplay.npc_behaviour"], "deps": ["roads", "vehicle_physics"]},
    "npc_behaviour": {"caps": ["gameplay.npc_behaviour", "gameplay.navigation"], "deps": ["gameplay_core"]},
    "audio": {"caps": ["gameplay.audio"], "deps": ["gameplay_core"]},
    "ui": {"caps": ["interface.hud_layout", "interface.menus_flows"], "deps": ["gameplay_core"]},
    "progression": {"caps": ["gameplay.missions_progression", "gameplay.save_load"], "deps": ["gameplay_core"]},
    "rendering": {"caps": ["graphics.atmosphere_fx_skills", "graphics.lod_performance_budgets", "engine.threejs_runtime"], "deps": ["materials"]},
    "packaging": {"caps": ["engine.packaging_playtest"], "deps": []},
    "playtesting": {"caps": ["engine.packaging_playtest"], "deps": ["packaging"]},
}
CORE = ["materials", "gameplay_core", "input", "cameras", "audio", "ui", "rendering", "packaging", "playtesting"]
FEATURES = [  # (pattern, nodes)
    (r"\bracing\b|\bracer\b|\bdriving\b|\bcar(s)?\b|\bvehicle", ["vehicle_assets", "vehicle_physics", "roads", "terrain", "progression"]),
    (r"open[- ]world|sandbox|free[- ]roam", ["terrain", "world_streaming", "roads"]),
    (r"traffic|opponent|rival|\bai\b|enem(y|ies)|npc", ["traffic_opponents"]),
    (r"shooter|action|adventure|rpg|platformer|melee|third[- ]person|first[- ]person", ["character_assets", "character_animation", "npc_behaviour", "progression"]),
    (r"mission|campaign|career|progression|unlock", ["progression"]),
    (r"city|urban|town", ["roads", "terrain"]),
]


def _expand(nodes):
    out, stack = [], list(nodes)
    while stack:
        n = stack.pop()
        if n in out:
            continue
        out.append(n)
        stack += NODES[n]["deps"]
    return out


def _topo(nodes):
    order, done = [], set()

    def visit(n, path=()):
        if n in done:
            return
        for d in NODES[n]["deps"]:
            if d in nodes:
                visit(d, path + (n,))
        done.add(n)
        order.append(n)
    for n in sorted(nodes):
        visit(n)
    if "packaging" in order:  # packaging and playtesting close the plan
        order = [n for n in order if n not in ("packaging", "playtesting")] + [n for n in ("packaging", "playtesting") if n in order]
    return order


def _cap_ok(c, quality):
    if c is None:
        return False, "not in inventory"
    if quality == "prototype":
        return c["state"] in ("implemented", "verified", "accepted"), c["state"]
    ok = c["state"] == "accepted" or (c["state"] == "verified" and (c.get("tier") or 0) >= 3)
    return ok, f"{c['state']} (tier {c.get('tier')})"


def plan(brief: str, quality: str = "prototype") -> dict:
    from foundry.production.departments import capability
    if quality not in ("prototype", "production"):
        return {"error": {"code": "E_PARAM", "message": f"quality {quality!r}", "hint": "use prototype or production"}}
    b = brief.lower()
    want = list(CORE)
    matched = []
    for pat, ns in FEATURES:
        if re.search(pat, b):
            matched.append(pat)
            want += ns
    nodes = _expand(want)
    order = _topo(nodes)
    out, missing = [], []
    for n in order:
        caps = []
        for cid in NODES[n]["caps"]:
            c = capability(cid)
            ok, why = _cap_ok(c, quality)
            caps.append({"id": cid, "available": ok, "state": why, **({"blocker": c["blocker"]} if c and c.get("blocker") else {})})
            if not ok:
                missing.append({"node": n, "capability": cid, "state": why})
        out.append({"node": n, "depends_on": [d for d in NODES[n]["deps"] if d in nodes], "ready": all(c["available"] for c in caps), "capabilities": caps})
    return {"schema": "aaa-foundry/production-plan/1", "brief": brief, "quality": quality, "matched_features": matched, "nodes": out,
            "order": order, "missing": missing, "executable": not missing,
            "placeholder_policy": "none: missing capabilities block execution; no primitive stand-ins are substituted",
            "note": "prototype quality accepts implemented-but-unverified capabilities and must be labelled prototype in every deliverable"}
