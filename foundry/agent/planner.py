"""Production planner: game brief -> dependency graph of production nodes, resolved against the capability inventory.

The planner never substitutes placeholders silently. Execution profiles:
  prototype  - every capability at least implemented (any tier). A node whose production asset capability is missing
               may use an explicit, labelled prototype substitute (``prototype_substitutions`` in the plan); every
               deliverable must carry the prototype label.
  production - every capability accepted by the owner, or verified at Tier >= 3 and not ``reference_only``.
               No substitutions.
The engine adapter node is chosen from the brief (Unreal if named, otherwise the Three.js runtime). Character genres
(third-person action, fighting, RPG, first-person, survival) resolve character construction, skinning, animation, IK /
retargeting, controller, cameras, targeting, combat and the engine character runtime; the prototype mannequin, the
procedural engineering clips and the prototype character page are explicit, labelled prototype substitutes and never
satisfy production plans (reference implementations and prototype aids need owner acceptance or Tier >= 3 non-reference
verification).
"""
from __future__ import annotations

import re

NODES = {
    "materials": {"caps": ["material.pbr_definition_validation", "material.engine_export", "material.texture_baking", "material.physical_surface_contract"], "deps": []},
    "vehicle_assets": {"caps": ["geometry.procedural_parts", "geometry.precision_surfaces", "geometry.assembly_interfaces",
                                "geometry.vehicle_exterior_benchmark"], "deps": ["materials"],
                       "prototype_substitute": "engine.prototype_geometry"},
    "character_construction": {"caps": ["character.skeleton_contract", "character.construction_contracts", "character.joint_constraints"], "deps": []},
    "character_assets": {"caps": ["geometry.subdivision_cages", "character.automatic_skin_weighting", "character.linear_blend_skinning",
                                  "character.gltf_character_export", "character.gltf_skin_export"], "deps": ["materials", "character_construction"],
                         "prototype_substitute": "character.prototype_mannequin_mesh"},
    "character_animation": {"caps": ["animation.state_machines", "animation.blend_space", "animation.clip_engine", "animation.runtime_animator",
                                     "character.retarget_map", "animation.pose_retargeting_ik", "animation.gltf_channel_export", "animation.clip_import"],
                            "deps": ["character_assets"], "prototype_substitute": "animation.procedural_engineering_clips"},
    "character_controller": {"caps": ["gameplay.character_controller"], "deps": ["gameplay_core", "input", "character_construction"]},
    "third_person_camera": {"caps": ["gameplay.third_person_camera"], "deps": ["cameras", "character_controller"]},
    "first_person_camera": {"caps": ["gameplay.first_person_camera"], "deps": ["cameras", "character_controller"]},
    "first_person_reference": {"caps": ["gameplay.first_person_reference"], "deps": ["gameplay_core","input"]},
    "targeting": {"caps": ["gameplay.targeting_interaction"], "deps": ["character_controller"]},
    "combat": {"caps": ["gameplay.combat_interface", "gameplay.combat_system"], "deps": ["character_animation", "targeting"]},
    "engine_threejs_character": {"caps": ["engine.threejs_character_runtime"], "deps": ["engine_threejs", "character_animation", "character_controller"],
                                 "prototype_substitute": "engine.prototype_character"},
    "engine_unreal_character": {"caps": ["engine.unreal_runtime"], "deps": ["engine_unreal", "character_animation", "character_controller"]},
    "engine_unity_character": {"caps": ["engine.unity_native_runtime"], "deps": ["engine_unity", "character_animation", "character_controller"]},
    "engine_native_cpp_character": {"caps": ["engine.native_cpp_character_runtime"], "deps": ["engine_native_cpp", "character_animation", "character_controller"]},
    "terrain": {"caps": ["world.terrain_heightfield", "world.biome_rules", "world.terrain_meshing_scatter"], "deps": ["materials"],
                "prototype_substitute": "engine.prototype_geometry"},
    "road_network": {"caps": ["world.road_network", "world.road_engineering"], "deps": ["terrain"]},
    "navigation": {"caps": ["gameplay.navigation"], "deps": ["road_network"]},
    "world_spatial": {"caps": ["world.spatial_manifest"], "deps": ["terrain"]},
    "world_streaming": {"caps": ["world.chunk_streaming", "world.streaming_lifecycle"], "deps": ["world_spatial", "state_persistence"]},
    "world_backend": {"caps": ["world.production_streaming_backend"], "deps": ["world_streaming"],
                      "prototype_substitute": "world.reference_runtime"},
    "modular_architecture": {"caps": ["world.modular_architecture"], "deps": ["world_spatial"]},
    "urban_layout": {"caps": ["world.urban_layout"], "deps": ["road_network", "modular_architecture", "navigation"]},
    "gameplay_core": {"caps": ["gameplay.ecs_core", "gameplay.fixed_step_scheduling"], "deps": []},
    "input": {"caps": ["gameplay.input_mapping"], "deps": ["gameplay_core"]},
    "cameras": {"caps": ["gameplay.chase_camera"], "deps": ["gameplay_core"]},
    "vehicle_dynamics": {"caps": ["gameplay.vehicle_dynamics"], "deps": ["gameplay_core", "input"]},
    "traffic": {"caps": ["gameplay.traffic_simulation", "gameplay.navigation"], "deps": ["road_network", "navigation"]},
    "opponents": {"caps": ["gameplay.opponent_ai", "gameplay.navigation"], "deps": ["road_network", "vehicle_dynamics"]},
    "npc_behaviour": {"caps": ["gameplay.npc_behaviour", "gameplay.navigation", "gameplay.npc_path_following", "gameplay.navmesh_generation"], "deps": ["gameplay_core"]},
    "audio": {"caps": ["gameplay.audio"], "deps": ["gameplay_core"]},
    "hud": {"caps": ["interface.hud_layout", "interface.hud_binding"], "deps": ["gameplay_core"]},
    "menus": {"caps": ["interface.menus_flows"], "deps": ["hud"]},
    "progression": {"caps": ["gameplay.missions_progression"], "deps": ["gameplay_core", "state_persistence"]},
    "state_persistence": {"caps": ["gameplay.save_load", "infra.department_schemas"], "deps": ["gameplay_core"]},
    "rendering": {"caps": ["graphics.atmosphere_fx_skills", "graphics.lod_performance_budgets", "graphics.render_budgets"], "deps": ["materials"]},
    "texture_authoring": {"caps": ["material.procedural_texture_maps", "material.uv_atlas_and_provenance"], "deps": ["materials"]},
    "graphics_effects": {"caps": ["graphics.lighting_weather", "graphics.three_material_objects"], "deps": ["rendering", "texture_authoring"]},
    "graphics_assets": {"caps": ["graphics.async_chunk_resources"], "deps": ["world_streaming", "graphics_effects"]},
    "visual_acceptance": {"caps": ["graphics.production_visual_acceptance"], "deps": ["graphics_effects"], "prototype_substitute": "graphics.webgl_lab"},
    "production_optimization": {"caps": ["graphics.lod_performance_budgets", "graphics.render_budgets"], "deps": ["rendering"]},
    "webgpu_graphics": {"caps": ["graphics.webgpu_rendering"], "deps": ["graphics_effects"]},
    "engine_threejs": {"caps": ["engine.threejs_runtime_adapter"], "deps": ["gameplay_core"]},
    "engine_unreal": {"caps": ["engine.cpp_contracts", "engine.unreal_adapter", "engine.unreal_runtime"], "deps": ["gameplay_core"]},
    "engine_unity": {"caps": ["engine.unity_native_runtime"], "deps": ["gameplay_core"]},
    "engine_native_cpp": {"caps": ["engine.cpp_contracts", "engine.native_cpp_runtime"], "deps": ["gameplay_core"]},
    "reference_asset_preflight": {"caps": ["infra.reference_asset_compilation", "infra.native_package_conversion"], "deps": [], "planning_only": True},
    "production_asset_execution": {"caps": ["infra.reference_asset_execution"], "deps": ["reference_asset_preflight"], "offline_tool": True},
    "asset_fidelity": {"caps": ["infra.asset_fidelity_execution"], "deps": ["production_asset_execution"], "offline_tool": True},
    "functional_assets": {"caps": ["gameplay.functional_asset_contract"], "deps": ["gameplay_core", "state_persistence"]},
    "integrated_gameplay": {"caps": ["gameplay.stage6_reference_runtime"], "deps": ["functional_assets","input","hud"]},
    "animation_actions": {"caps": ["gameplay.stage6_actions"], "deps": ["character_animation","targeting"]},
    "organic_character": {"caps": ["character.stage7_organic","character.stage7_skinning"],
                          "deps": ["character_construction","materials"]},
    "character_reference": {"caps": ["character.stage7_reference"], "deps": [], "planning_only": True},
    "character_lookdev": {"caps": ["character.stage7_assembly","character.stage7_delivery"],
                         "deps": ["organic_character","character_reference"]},
    "contact_motion": {"caps": ["animation.stage7_contact_motion"], "deps": ["character_animation","organic_character"]},
    "vehicle_physics_reference": {"caps": ["gameplay.stage6_driving"], "deps": ["vehicle_dynamics"]},
    "opponent_route_reference": {"caps": ["gameplay.stage6_driving"], "deps": ["vehicle_physics_reference","road_network","navigation"]},
    "engine_unreal_editor_preflight": {"caps": ["infra.native_fixture_preparation", "material.native_material_binding"], "deps": ["reference_asset_preflight"], "planning_only": True},
    "engine_unity_editor_preflight": {"caps": ["infra.native_fixture_preparation", "material.native_material_binding"], "deps": ["reference_asset_preflight"], "planning_only": True},
    "packaging": {"caps": ["engine.packaging_playtest"], "deps": []},
    "playtesting": {"caps": ["engine.packaging_playtest"], "deps": ["packaging"]},
}
CORE = ["materials", "gameplay_core", "input", "cameras", "audio", "hud", "menus", "state_persistence", "rendering", "packaging", "playtesting"]
FEATURES = [  # (pattern, nodes)
    (r"first[- ]person|third[- ]person|fighting|brawler|\brpg\b|role[- ]playing|survival|\bcharacters?\b|pit crew|driver avatar", ["character_lookdev"]),
    (r"first[- ]person|third[- ]person|fighting|brawler|\brpg\b|role[- ]playing|survival|foot lock|retarget|driver animation", ["contact_motion"]),
    (r"\brac(e|er|ing)\b|\bdriv(e|ing)\b", ["vehicle_physics_reference","opponent_route_reference"]),
    (r"first[- ]person|third[- ]person|\brpg\b|survival|interactive (door|machinery)|inventory", ["integrated_gameplay"]),
    (r"third[- ]person action|fighting|brawler|melee|\brpg\b", ["animation_actions"]),
    (r"racing|action|\brpg\b|survival|first[- ]person|weather|rain|lighting|\bpbr\b|high[- ]fidelity", ["graphics_effects"]),
    (r"realistic|photoreal|high[- ]fidelity|visual benchmark|\baaa\b", ["visual_acceptance"]),
    (r"open[- ]world|streaming", ["graphics_assets"]),
    (r"\bwebgpu\b|\btsl\b", ["webgpu_graphics"]),
    (r"\bracing\b|\bracer\b|\bdriving\b|\bcar(s)?\b|\bvehicle", ["vehicle_assets", "vehicle_dynamics", "road_network", "navigation", "terrain", "progression"]),
    (r"open[- ]world|sandbox|free[- ]roam", ["terrain", "world_streaming", "road_network", "navigation"]),
    (r"open[- ]world|sandbox|free[- ]roam|survival|\brpg\b|role[- ]playing|explor", ["world_backend", "world_spatial"]),
    (r"traffic|commut|city driving", ["traffic"]),
    (r"opponent|rival|race against|\bai\b", ["opponents"]),
    (r"enem(y|ies)|npc|pedestrian", ["npc_behaviour"]),
    (r"third[- ]person|action|adventure|platformer|shooter", ["character_assets", "character_animation", "character_controller", "third_person_camera", "targeting",
                                                            "npc_behaviour", "progression"]),
    (r"fighting|fighter|brawler|beat[- ]?'?em|melee|martial", ["character_assets", "character_animation", "character_controller", "targeting", "combat"]),
    (r"\brpg\b|role[- ]playing", ["character_assets", "character_animation", "character_controller", "third_person_camera", "targeting", "combat",
                                 "npc_behaviour", "progression"]),
    (r"first[- ]person|\bfps\b", ["character_assets", "character_animation", "character_controller", "first_person_camera", "targeting"]),
    (r"survival|crafting|scaveng", ["character_assets", "character_animation", "character_controller", "third_person_camera", "targeting", "npc_behaviour",
                                   "terrain", "modular_architecture", "navigation", "progression"]),
    (r"combat|sword|weapon|fight|hitbox", ["combat"]),
    (r"mission|campaign|career|progression|unlock", ["progression"]),
    (r"city|urban|town", ["urban_layout", "traffic", "world_backend"]),
    (r"\brpg\b|role[- ]playing|first[- ]person.*explor|explor.*first[- ]person", ["modular_architecture", "navigation", "world_backend"]),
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

    def visit(n):
        if n in done:
            return
        for d in NODES[n]["deps"]:
            if d in nodes:
                visit(d)
        done.add(n)
        order.append(n)
    for n in sorted(nodes):
        visit(n)
    tail = [n for n in ("packaging", "playtesting") if n in order]  # packaging and playtesting close the plan
    return [n for n in order if n not in tail] + tail


def _cap_ok(c, quality):
    if c is None:
        return False, "not in inventory"
    if quality == "prototype":
        return c["state"] in ("implemented", "verified", "accepted"), c["state"]
    if c["state"] == "accepted":
        return True, "accepted"
    if c["state"] == "verified" and (c.get("tier") or 0) >= 3 and not c.get("reference_only") and c.get("kind") != "prototype":
        return True, f"verified (tier {c['tier']})"
    why = f"{c['state']} (tier {c.get('tier')})" + (", reference implementation" if c.get("reference_only") else "") + (", prototype aid" if c.get("kind") == "prototype" else "")
    return False, why


def engine_for(brief: str) -> str:
    for pattern,name in ((r"\bunreal\b|\bue5\b|\bue\b","engine_unreal"),(r"\bunity\b","engine_unity"),
                         (r"(?:native|standalone)\s+c\+\+","engine_native_cpp")):
        if re.search(pattern,brief.lower()):
            return name
    return "engine_threejs"


def plan(brief: str, quality: str = "prototype", native_context: dict | None = None, *,
         engine_override: str | None = None, roots: list[str] | None = None, extra_nodes: tuple[str, ...] = (),
         infer_features: bool = True) -> dict:
    from foundry.production.departments import capability
    if quality not in ("prototype", "production", "frontier"):
        return {"error": {"code": "E_PARAM", "message": f"quality {quality!r}", "hint": "use prototype, production or frontier"}}
    b = brief.lower()
    selected=engine_override or engine_for(brief)
    native_route=None
    if native_context is not None:
        from foundry.modeling.registry import OpError
        from foundry.production.native_engines import object_value, route
        try:
            context=object_value(native_context,'native context')
            request={**object_value(context.get('request',{}),'native request'),'quality':'production' if quality=='frontier' else quality}
            if 'engine' not in request and selected!='engine_threejs':
                request['engine']=selected.removeprefix('engine_').replace('_','-')
            if 'genre' not in request:
                request['genre']=next((name for pattern,name in ((r'rac(e|ing)|driving','racing'),(r'survival','survival'),
                    (r'\brpg\b|role.playing','rpg'),(r'action|shooter','action')) if re.search(pattern,b)),'exploration')
            if 'platform' not in request:
                request['platform']=next((name for pattern,name in ((r'\b(webgl|webgpu|browser)\b','web'),
                    (r'\b(mobile|android|ios)\b','mobile'),(r'\b(vr|xr)\b','xr'),(r'\bconsole\b','console')) if re.search(pattern,b)),'desktop')
            native_route=route(request,context.get('environment',{}))
            selected='engine_'+native_route['selected_engine'].replace('-','_')
        except OpError as exc:
            return {'error':exc.as_dict()}
    want = (list(CORE) if roots is None else list(roots)) + [selected, *extra_nodes]
    if quality=='frontier':
        want += ['visual_acceptance'] if roots is None else ['reference_asset_preflight']
    if selected in ('engine_unreal','engine_unity'):
        want.append(selected+'_editor_preflight')
    elif re.search(r'\b(reference|image[- ]led)\b',b):
        want.append('reference_asset_preflight')
    matched = []
    for pat, ns in FEATURES:
        if roots is None and infer_features and re.search(pat, b):
            matched.append(pat)
            want += ns
    nodes = _expand(want)
    if any(n in nodes for n in ("character_animation", "character_controller")):  # character runtime on the chosen engine
        nodes = _expand(nodes + [selected+"_character"])
    order = _topo(nodes)
    out, missing, subs = [], [], []
    for n in order:
        caps = []
        for cid in NODES[n]["caps"]:
            c = capability(cid)
            ok, why = _cap_ok(c, 'prototype' if NODES[n].get('planning_only') or NODES[n].get('offline_tool') else quality)
            caps.append({"id": cid, "available": ok, "state": why, **({"blocker": c["blocker"]} if c and c.get("blocker") else {}),
                         **({"evidence_maturity":c["evidence_maturity"]} if c and c.get("evidence_maturity") else {})})
        ready = all(c["available"] for c in caps)
        sub = None
        if not ready and quality == "prototype" and NODES[n].get("prototype_substitute"):
            sc = capability(NODES[n]["prototype_substitute"])
            if _cap_ok(sc, "prototype")[0]:
                sub = {"node": n, "substitute": sc["id"], "replaces": [c["id"] for c in caps if not c["available"]],
                       "label": "PROTOTYPE - labelled engineering stand-in, not a production asset"}
                subs.append(sub)
        if not ready and sub is None:
            missing += [{"node": n, "capability": c["id"], "state": c["state"]} for c in caps if not c["available"]]
        out.append({"node": n, "depends_on": [d for d in NODES[n]["deps"] if d in nodes], "ready": ready or sub is not None,
                    **({"prototype_substitute": sub["substitute"]} if sub else {}), "capabilities": caps,
                    **({"scope":"preflight-only"} if NODES[n].get("planning_only") else {}),
                    **({"scope":"offline-construction"} if NODES[n].get("offline_tool") else {})})
    profile = {"prototype": {"accepts": "implemented, verified or accepted capabilities (any tier)", "substitutions": "explicit and labelled only",
                             "label_required": True},
               "production": {"accepts": "accepted, or verified at tier >= 3 and not reference_only / prototype", "substitutions": "none",
                              "label_required": False},
               "frontier": {"accepts": "production evidence gates, with reference and native rendering qualification where applicable",
                            "substitutions": "none", "label_required": False, "target_only": True}}[quality]
    return {"schema": "aaa-foundry/production-plan/2", "brief": brief, "quality": quality, "profile": profile, "engine": selected,
            "matched_features": matched, "nodes": out, "order": order, "missing": missing, "prototype_substitutions": subs,
            "executable": not missing and (native_route is None or native_route['ready']),
            **({'native_route':native_route} if native_route is not None else {}),
            "placeholder_policy": "no silent placeholders: missing capabilities block execution; prototype substitutions are explicit, listed and labelled",
            "note": "prototype plans must label every deliverable 'prototype'; production plans never substitute"}
