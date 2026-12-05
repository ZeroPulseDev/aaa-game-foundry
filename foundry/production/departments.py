"""The eight production departments and the capability inventory.

Capability states (never inferred upward):
  planned      - required, no implementation in the repository.
  implemented  - executable code exists (registered op, importable module or executable skill) but no test of the
                 declared tier backs it.
  verified     - implemented AND a test file of the declared tier exists and is part of the suite (``tier``,
                 ``evidence``). Tier 1 = unit / op contract; 2 = component fixture; 3 = asset / engine runtime;
                 4 = production benchmark with visual evidence.
  blocked      - implemented work that cannot be verified now; ``blocker`` says why.
  accepted     - verified AND accepted by the owner (recorded with the owner's decision); nothing is accepted yet.
``kind`` separates production capabilities from infrastructure (schemas, CLI, adapters) and prototype aids, which are
reported as such and never as finished production systems. ``reference_only`` marks reference implementations
(e.g. the traffic and vehicle models): verified at their tier, but never production-ready without owner acceptance.

``tests/test_production_layer.py`` checks the inventory against the repository (refs resolve, evidence files exist,
no state above what its evidence supports), so the inventory cannot silently drift.
"""
from __future__ import annotations

STATES = ("planned", "implemented", "verified", "blocked", "accepted")
TIERS = {1: "unit and operation-contract tests", 2: "small component-integration fixtures",
         3: "representative asset and engine-runtime integration", 4: "full production benchmark with high-resolution visual evidence"}

DEPARTMENTS = {
    "geometry": {
        "title": "Geometry Foundry",
        "responsibilities": ["hard-surface, organic and precision-surface modeling", "procedural parts", "assembly with interfaces",
                             "geometry validation (topology, continuity, intersections, clearances)"],
        "lanes": ["A", "B", "C", "D", "E", "V"],
        "engines": ["engine-neutral meshes", "Blender (optional, export / render)", "GLB / FBX"],
        "dependencies": {"required": ["python>=3.11", "numpy"], "optional": ["blender>=4.5", "pillow"]},
        "boundaries": "produces meshes / surfaces / assemblies with provenance; materials are referenced by name (Material Foundry)",
        "validation_tiers": [1, 2, 3, 4],
        "recipes": ["examples in foundry/modeling/examples.py (one per op)"],
    },
    "material": {
        "title": "Material Foundry",
        "responsibilities": ["PBR material definitions and parameter schemas", "physical plausibility checks", "engine material export (Three.js, Unreal, glTF)",
                             "texture-set conventions (ORM packing)", "texture baking (skill scripts; not a registry op)"],
        "lanes": ["M"], "engines": ["Three.js (MeshPhysicalMaterial)", "Unreal (material instances)", "glTF 2.0 (+ KHR clearcoat / emissive_strength / specular)"],
        "dependencies": {"required": ["python>=3.11"], "optional": ["blender (baking)"]},
        "boundaries": "consumes material names from geometry; emits engine parameter sets; does not author textures yet",
        "validation_tiers": [1, 2, 3],
        "recipes": ["foundry/production/recipes/material_library.json"],
    },
    "character": {
        "title": "Character Foundry",
        "responsibilities": ["skeleton hierarchy contracts", "retargeting maps", "glTF skin export (joints, inverse bind matrices, JOINTS_0 / WEIGHTS_0)",
                             "automatic skin weighting and character meshes (planned)", "facial rigs (planned)"],
        "lanes": ["R"], "engines": ["engine-neutral skeleton JSON", "glTF 2.0 skins (loaded by three.js GLTFLoader at Tier 3)", "Unreal skeletal import (planned)"],
        "dependencies": {"required": ["python>=3.11"], "optional": ["blender (skinning, export)"]},
        "boundaries": "provides validated skeletons to Animation; character meshes come from Geometry",
        "validation_tiers": [1, 2, 3],
        "recipes": ["foundry/production/recipes/character_locomotion.json"],
    },
    "animation": {
        "title": "Animation Foundry",
        "responsibilities": ["animation / behaviour state machines", "blend spaces", "retargeting interface", "clip import and IK (planned)"],
        "lanes": ["N"], "engines": ["engine-neutral graph JSON (reference simulator)", "Unreal AnimBP / Three.js AnimationMixer (planned exporters)"],
        "dependencies": {"required": ["python>=3.11"]},
        "boundaries": "consumes skeletons (Character); drives NPC behaviour (Gameplay) through the same state-machine contract",
        "validation_tiers": [1, 2, 3],
        "recipes": ["foundry/production/recipes/character_locomotion.json"],
    },
    "world": {
        "title": "World Foundry",
        "responsibilities": ["terrain heightfields", "biome rules", "road networks", "chunked streaming", "scatter and terrain meshing (planned)"],
        "lanes": ["W"], "engines": ["engine-neutral data", "Unreal World Partition / Three.js chunk loader (planned)"],
        "dependencies": {"required": ["python>=3.11", "numpy"]},
        "boundaries": "emits world data and streaming sets; meshes / materials for the terrain come from Geometry / Material",
        "validation_tiers": [1, 2, 3, 4],
        "recipes": ["foundry/production/recipes/world_blockout.json"],
    },
    "graphics": {
        "title": "Graphics Foundry",
        "responsibilities": ["lighting, atmosphere, post-processing", "render validation", "LOD and performance budgets (planned)"],
        "lanes": [], "engines": ["Three.js", "Unreal", "Blender (evidence renders)"],
        "dependencies": {"required": ["python>=3.11"], "optional": ["blender", "node (Three.js)", "Unreal Engine 5"]},
        "boundaries": "consumes assembled scenes; existing work is in skill scripts (see inventory) rather than registry ops",
        "validation_tiers": [3, 4],
        "recipes": [],
    },
    "gameplay": {
        "title": "Gameplay Foundry",
        "responsibilities": ["entity-component architecture", "input mapping", "cameras", "missions and progression", "save / load",
                             "NPC behaviour (state machines)", "navigation (grid A*, road routing, lane graphs)", "vehicle dynamics (reference model)",
                             "traffic simulation (reference model)", "fixed-step scheduling", "navmesh generation, opponent AI (planned)"],
        "lanes": ["G", "P", "T", "Y"], "engines": ["Python reference simulator (oracle)", "Three.js runtime adapter (runtime/threejs, verified Tier 2; browser Tier 3 deferred)",
                                               "standalone C++ (runtime/cpp, vehicle model implemented; compile check deferred by resource guard)", "Unreal adapter (runtime/unreal, not compiled)"],
        "dependencies": {"required": ["python>=3.11", "numpy"], "optional": ["node>=18 (JS conformance, browser fixture)", "C++17 compiler (MSVC / GCC / Clang)", "Unreal Engine 5 (adapter, unverified)"]},
        "boundaries": "engine-neutral contracts + deterministic reference implementations; engine code must reproduce the oracle checksums",
        "validation_tiers": [1, 2, 3],
        "recipes": ["foundry/production/recipes/gameplay_core.json"],
    },
    "interface": {
        "title": "Interface Foundry",
        "responsibilities": ["HUD layout and safe areas", "HUD data binding", "menus and UI flows (planned)", "localisation (planned)"],
        "lanes": ["U", "X"], "engines": ["engine-neutral layout JSON", "Three.js DOM overlay (runtime fixture)", "Unreal UMG (planned)"],
        "dependencies": {"required": ["python>=3.11"]},
        "boundaries": "layout contracts only; widget rendering is engine-side",
        "validation_tiers": [1, 2, 3],
        "recipes": ["foundry/production/recipes/gameplay_core.json"],
    },
}

_T1 = "tests/test_production_layer.py"
_RT1 = "tests/test_runtime_foundations.py"
_T2 = "tests/test_runtime_integration.py"
_T3 = "tests/test_runtime_browser.py"
_OPS_TEST = "tests/test_modeling_core.py"


def _cap(cid, dept, state, kind, refs, tier=None, evidence=None, **kw):
    d = {"id": cid, "department": dept, "state": state, "kind": kind, "refs": refs, "tier": tier, "evidence": evidence}
    d.update(kw)
    return d


CAPABILITIES = [
    # geometry (existing registry ops: every op's example executes in tests/test_modeling_core.py)
    _cap("geometry.procedural_parts", "geometry", "verified", "operation", {"lanes": ["A"]}, 1, _OPS_TEST),
    _cap("geometry.subdivision_cages", "geometry", "verified", "operation", {"lanes": ["B"]}, 1, _OPS_TEST),
    _cap("geometry.precision_surfaces", "geometry", "verified", "operation", {"lanes": ["C"]}, 1, _OPS_TEST),
    _cap("geometry.sculpt_candidates", "geometry", "verified", "operation", {"lanes": ["D"]}, 1, _OPS_TEST),
    _cap("geometry.assembly_interfaces", "geometry", "verified", "operation", {"lanes": ["E"]}, 1, _OPS_TEST),
    _cap("geometry.validation", "geometry", "verified", "operation", {"lanes": ["V"]}, 1, _OPS_TEST),
    _cap("geometry.vehicle_exterior_benchmark", "geometry", "blocked", "benchmark", {"modules": ["foundry.automotive.phase2b3"]}, 4,
         "benchmarks/v2/phase2b3/eval1_baseline/vehicle_validation_v3.json",
         blocker="Kestrel GT V3: latest complete evaluation 3/9 contracts; repairs at 5d7231d unverified (rebuild blocked on memory). Paused by owner.",
         backlog=["P2B3_V3_EVAL_BLOCKED_MEMORY"]),
    # material
    _cap("material.pbr_definition_validation", "material", "verified", "operation", {"ops": ["material.validate", "material.library_validate"]}, 1, _T1),
    _cap("material.engine_export", "material", "verified", "operation", {"ops": ["material.to_threejs", "material.to_unreal"]}, 1, _T1,
         note="parameter sets only; runtime rendering of the exported materials is a Tier 3 check not yet run"),
    _cap("material.texture_baking", "material", "implemented", "skill", {"skills": ["trim-sheet-and-orm-baker"]}, None, None,
         note="Blender scripts exist in the skill; not a registry op and no Tier-3 run in this cycle"),
    _cap("material.gltf_export", "material", "verified", "operation", {"ops": ["material.to_gltf", "gltf.validate"]}, 2, _T2,
         note="material parameters and texture references; image baking / embedding not included"),
    # character / animation
    _cap("character.skeleton_contract", "character", "verified", "operation", {"ops": ["rig.validate_skeleton"]}, 1, _T1),
    _cap("character.retarget_map", "character", "verified", "operation", {"ops": ["rig.retarget_map"]}, 1, _T1,
         note="name mapping only; pose retargeting (rest-pose alignment, bone-length scaling) is planned"),
    _cap("character.gltf_skin_export", "character", "verified", "operation", {"ops": ["rig.to_gltf_skin", "gltf.validate"]}, 2, _T2,
         note="joint hierarchy, inverse bind matrices, JOINTS_0 / WEIGHTS_0 on a diagnostic bone-box mesh; the Tier-3 three.js GLTFLoader check (tests/test_runtime_browser.py) is deferred by the resource guard (free memory below need + reserve on the shared machine); not counted as passed"),
    _cap("character.automatic_skin_weighting", "character", "planned", "operation", {}, note="weights for arbitrary production meshes are not computed"),
    _cap("animation.state_machines", "animation", "verified", "operation", {"ops": ["anim.state_machine_validate", "anim.state_machine_simulate"]}, 1, _T1),
    _cap("animation.blend_space", "animation", "verified", "operation", {"ops": ["anim.blend_space"]}, 1, _T1),
    _cap("animation.pose_retargeting_ik", "animation", "planned", "operation", {}),
    _cap("animation.gltf_channel_export", "animation", "verified", "operation", {"ops": ["rig.to_gltf_skin"]}, 2, _T2,
         note="translation / rotation / scale channels are exported and structurally validated; playback correctness in an engine is not verified"),
    # world
    _cap("world.terrain_heightfield", "world", "verified", "operation", {"ops": ["world.heightfield"]}, 1, _T1, note="blockout generator, not final terrain"),
    _cap("world.biome_rules", "world", "verified", "operation", {"ops": ["world.biome_validate"]}, 1, _T1),
    _cap("world.road_network", "world", "verified", "operation", {"ops": ["world.road_network_validate"]}, 1, _T1,
         note="graph validation; road mesh generation exists only in the world-ground-and-road-architect skill scripts"),
    _cap("world.chunk_streaming", "world", "verified", "operation", {"ops": ["world.chunk_stream_set"]}, 1, _T1),
    _cap("world.terrain_meshing_scatter", "world", "planned", "operation", {}),
    # graphics
    _cap("graphics.atmosphere_fx_skills", "graphics", "implemented", "skill", {"skills": ["aaa-vfx-foundry"]}, None, None,
         note="VFX skill scripts present (contract incomplete per audit-skills); cinematic-atmosphere-and-fx is documentation-only and not counted"),
    _cap("graphics.lod_performance_budgets", "graphics", "planned", "operation", {}),
    # gameplay
    _cap("gameplay.ecs_core", "gameplay", "verified", "operation", {"ops": ["gameplay.ecs_simulate"], "modules": ["foundry.production.gameplay"]}, 2, _T2,
         note="Python and JS ECS agree; ECS + save/load integration fixture"),
    _cap("gameplay.input_mapping", "gameplay", "verified", "operation", {"ops": ["gameplay.input_map_validate", "gameplay.input_resolve"]}, 2, _T2),
    _cap("gameplay.chase_camera", "gameplay", "verified", "operation", {"ops": ["gameplay.chase_camera"]}, 2, _T2),
    _cap("gameplay.fixed_step_scheduling", "gameplay", "verified", "operation", {"ops": ["gameplay.fixed_step_schedule"]}, 2, _T2),
    _cap("gameplay.missions_progression", "gameplay", "verified", "operation", {"ops": ["gameplay.mission_graph_validate"]}, 1, _T1),
    _cap("gameplay.save_load", "gameplay", "verified", "operation", {"ops": ["gameplay.save_roundtrip"]}, 2, _T2),
    _cap("gameplay.npc_behaviour", "gameplay", "verified", "operation", {"ops": ["anim.state_machine_validate", "anim.state_machine_simulate"]}, 1, _T1,
         note="NPC behaviour reuses the state-machine contract; perception / navigation are planned"),
    _cap("gameplay.navigation", "gameplay", "verified", "operation", {"ops": ["nav.grid_path", "nav.grid_reachability", "nav.grid_replan", "nav.road_route",
                                                                          "nav.lane_graph", "nav.route_progress"]}, 2, _T2, reference_only=True,
         note="grid A*, re-planning, directed road routing, lane graphs; Python = JS exactly"),
    _cap("gameplay.navmesh_generation", "gameplay", "planned", "operation", {}, note="navmesh from geometry, hierarchical / large-world navigation"),
    _cap("gameplay.vehicle_dynamics", "gameplay", "verified", "operation", {"ops": ["vehicle.simulate", "vehicle.validate_params"],
                                                                           "files": ["runtime/cpp/include/foundry/vehicle_dynamics.hpp"]}, 2, _T2, reference_only=True,
         note="single-track reference model (no load transfer, suspension or combined-slip tyre curves); Python = JS = C++ within 1e-6"),
    _cap("gameplay.vehicle_physics_skill_templates", "gameplay", "implemented", "skill", {"skills": ["gameplay-physics-and-audio"]}, None, None,
         note="arcade controller templates in the skill (separate from the registry model)"),
    _cap("gameplay.traffic_simulation", "gameplay", "verified", "operation", {"ops": ["traffic.simulate", "traffic.signal_plan_validate"]}, 2, _T2, reference_only=True,
         note="IDM lane following, signals, junction reservations; reference model, not production traffic intelligence (no lane changes, no overtaking)"),
    _cap("gameplay.opponent_ai", "gameplay", "planned", "operation", {}, note="racing-line following and overtaking opponents"),
    _cap("gameplay.audio", "gameplay", "implemented", "skill", {"skills": ["gameplay-physics-and-audio"]}, None, None, note="procedural audio templates in the skill"),
    # interface
    _cap("interface.hud_layout", "interface", "verified", "operation", {"ops": ["ui.hud_layout_validate"]}, 1, _T1),
    _cap("interface.hud_binding", "interface", "verified", "operation", {"ops": ["ui.hud_bind"]}, 2, _T2),
    _cap("interface.menus_flows", "interface", "planned", "operation", {}),
    # engine integration (cross-department)
    _cap("engine.threejs_skill_templates", "graphics", "implemented", "skill", {"skills": ["aaa-game-director"]}, None, None,
         note="WebGL assembly templates in the director skill"),
    _cap("engine.threejs_runtime_adapter", "gameplay", "verified", "infrastructure", {"files": ["runtime/threejs/foundry-runtime.mjs", "runtime/threejs/fixture/main.mjs"]},
         2, _T2, reference_only=True,
         note="JS runtime for vehicle, routing, traffic, input, camera, ECS, save, HUD, fixed step; verified by Python/JS agreement (Tier 2). The Tier-3 headless-browser fixture self-test (runtime prototype, not an AAA visual benchmark) is deferred by the resource guard (free memory below need + reserve on the shared machine); not counted as passed"),
    _cap("engine.prototype_geometry", "graphics", "implemented", "prototype", {"files": ["runtime/threejs/fixture/main.mjs"]}, None, _T3,
         blocker="Tier-3 browser fixture test deferred by the resource guard (free memory below need + reserve on the shared machine); not counted as passed",
         note="labelled engineering stand-in geometry; usable only by explicitly requested prototype plans, never as a production asset"),
    _cap("engine.cpp_contracts", "gameplay", "verified", "infrastructure", {"files": ["runtime/cpp/include/foundry/contracts.hpp"]}, 1, _RT1,
         note="header contracts; field names checked against the JSON schemas (Tier 1). Compilation is exercised by the C++ conformance test, currently deferred by the resource guard (free memory below need + reserve on the shared machine); not counted as passed"),
    _cap("engine.native_cpp_vehicle", "gameplay", "implemented", "operation", {"files": ["runtime/cpp/src/vehicle_sim_main.cpp"]}, None, _T2, reference_only=True,
         blocker="C++ conformance test (MSVC compile + compare) deferred by the resource guard (free memory below need + reserve on the shared machine); not counted as passed; the last pass (max diff 0.0) predates the steering-sign fix",
         note="standalone compiled C++ vehicle model; compile-and-run fixture compares with Python"),
    _cap("engine.unreal_adapter", "gameplay", "implemented", "infrastructure", {"files": ["runtime/unreal/FoundryRuntime/FoundryRuntime.uplugin"]}, None, None,
         note="UE plugin source (types + fixed-step vehicle component); NOT compiled against Unreal Engine; standalone C++ compilation is not Unreal acceptance"),
    _cap("engine.unreal_runtime", "gameplay", "planned", "operation", {}, note="Unreal build + in-engine runtime verification (deferred; needs a project build)"),
    _cap("engine.packaging_playtest", "gameplay", "planned", "operation", {}),
    # infrastructure (reported as infrastructure)
    _cap("infra.capability_discovery_cli", "geometry", "verified", "infrastructure", {"modules": ["foundry.agent.discovery", "foundry.agent.cli"]}, 1, _T1),
    _cap("infra.mcp_adapter", "geometry", "verified", "infrastructure", {"modules": ["foundry.agent.mcp_server"]}, 2, _T2,
         note="protocol-level test launches the server process; external MCP client acceptance unverified"),
    _cap("infra.department_schemas", "interface", "verified", "infrastructure", {"ops": ["schema.validate", "schema.catalog"]}, 1, _RT1,
         note="16 versioned schemas; same verdicts in Python and JS (Tier 2)"),
    _cap("infra.cross_runtime_conformance", "gameplay", "verified", "infrastructure", {"modules": ["foundry.production.conformance"]}, 2, _T2),
    _cap("infra.production_planner", "geometry", "verified", "infrastructure", {"modules": ["foundry.agent.planner"]}, 1, _T1),
    _cap("infra.workflow_resume", "geometry", "verified", "infrastructure", {"modules": ["foundry.agent.workflow"]}, 1, _T1),
    _cap("infra.hardware_probe", "geometry", "implemented", "infrastructure", {"modules": ["foundry.core.hardware_probe"]}),
]


def capability(cid):
    for c in CAPABILITIES:
        if c["id"] == cid:
            return c
    return None
