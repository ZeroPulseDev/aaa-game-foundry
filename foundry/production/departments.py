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
``kind`` separates production capabilities from infrastructure (schemas, CLI, adapters), which is reported as
infrastructure and never as a finished production system.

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
        "responsibilities": ["PBR material definitions and parameter schemas", "physical plausibility checks", "engine material export",
                             "texture-set conventions (ORM packing)", "texture baking (planned)"],
        "lanes": ["M"], "engines": ["Three.js (MeshPhysicalMaterial)", "Unreal (material instances)", "glTF (planned)"],
        "dependencies": {"required": ["python>=3.11"], "optional": ["blender (baking)"]},
        "boundaries": "consumes material names from geometry; emits engine parameter sets; does not author textures yet",
        "validation_tiers": [1, 2, 3],
        "recipes": ["foundry/production/recipes/material_library.json"],
    },
    "character": {
        "title": "Character Foundry",
        "responsibilities": ["skeleton hierarchy contracts", "retargeting maps", "skinning and character meshes (planned)", "facial rigs (planned)"],
        "lanes": ["R"], "engines": ["engine-neutral skeleton JSON", "Unreal / Three.js / glTF skeletons (planned exporters)"],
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
                             "NPC behaviour (state machines)", "navigation, vehicle physics, traffic (planned)"],
        "lanes": ["G"], "engines": ["Python reference simulator (oracle)", "Three.js / Unreal C++ / native C++ (planned bindings)"],
        "dependencies": {"required": ["python>=3.11", "numpy"]},
        "boundaries": "engine-neutral contracts + deterministic reference implementations; engine code must reproduce the oracle checksums",
        "validation_tiers": [1, 2, 3],
        "recipes": ["foundry/production/recipes/gameplay_core.json"],
    },
    "interface": {
        "title": "Interface Foundry",
        "responsibilities": ["HUD layout and safe areas", "menus and UI flows (planned)", "localisation (planned)"],
        "lanes": ["U"], "engines": ["engine-neutral layout JSON", "Three.js DOM overlay / Unreal UMG (planned)"],
        "dependencies": {"required": ["python>=3.11"]},
        "boundaries": "layout contracts only; widget rendering is engine-side",
        "validation_tiers": [1, 2, 3],
        "recipes": ["foundry/production/recipes/gameplay_core.json"],
    },
}

_T1 = "tests/test_production_layer.py"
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
    _cap("material.gltf_export", "material", "planned", "operation", {}),
    # character / animation
    _cap("character.skeleton_contract", "character", "verified", "operation", {"ops": ["rig.validate_skeleton"]}, 1, _T1),
    _cap("character.retarget_map", "character", "verified", "operation", {"ops": ["rig.retarget_map"]}, 1, _T1,
         note="name mapping only; pose retargeting (rest-pose alignment, bone-length scaling) is planned"),
    _cap("character.skinning_and_export", "character", "planned", "operation", {}),
    _cap("animation.state_machines", "animation", "verified", "operation", {"ops": ["anim.state_machine_validate", "anim.state_machine_simulate"]}, 1, _T1),
    _cap("animation.blend_space", "animation", "verified", "operation", {"ops": ["anim.blend_space"]}, 1, _T1),
    _cap("animation.pose_retargeting_ik", "animation", "planned", "operation", {}),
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
    _cap("gameplay.ecs_core", "gameplay", "verified", "operation", {"ops": ["gameplay.ecs_simulate"], "modules": ["foundry.production.gameplay"]}, 1, _T1),
    _cap("gameplay.input_mapping", "gameplay", "verified", "operation", {"ops": ["gameplay.input_map_validate"]}, 1, _T1),
    _cap("gameplay.chase_camera", "gameplay", "verified", "operation", {"ops": ["gameplay.chase_camera"]}, 1, _T1),
    _cap("gameplay.missions_progression", "gameplay", "verified", "operation", {"ops": ["gameplay.mission_graph_validate"]}, 1, _T1),
    _cap("gameplay.save_load", "gameplay", "verified", "operation", {"ops": ["gameplay.save_roundtrip"]}, 1, _T1),
    _cap("gameplay.npc_behaviour", "gameplay", "verified", "operation", {"ops": ["anim.state_machine_validate", "anim.state_machine_simulate"]}, 1, _T1,
         note="NPC behaviour reuses the state-machine contract; perception / navigation are planned"),
    _cap("gameplay.navigation", "gameplay", "planned", "operation", {}),
    _cap("gameplay.vehicle_physics", "gameplay", "implemented", "skill", {"skills": ["gameplay-physics-and-audio"]}, None, None,
         note="arcade vehicle controller templates in the skill; no registry contract or Tier-3 run this cycle"),
    _cap("gameplay.traffic_opponents", "gameplay", "planned", "operation", {}),
    _cap("gameplay.audio", "gameplay", "implemented", "skill", {"skills": ["gameplay-physics-and-audio"]}, None, None, note="procedural audio templates in the skill"),
    # interface
    _cap("interface.hud_layout", "interface", "verified", "operation", {"ops": ["ui.hud_layout_validate"]}, 1, _T1),
    _cap("interface.menus_flows", "interface", "planned", "operation", {}),
    # engine integration (cross-department)
    _cap("engine.threejs_runtime", "graphics", "implemented", "skill", {"skills": ["aaa-game-director"]}, None, None,
         note="WebGL assembly templates in the director skill; runtime integration of the new contracts is planned (Tier 3)"),
    _cap("engine.unreal_cpp_contracts", "gameplay", "planned", "infrastructure", {}, note="C++ headers mirroring the gameplay contracts; not written"),
    _cap("engine.native_cpp_scaffold", "gameplay", "planned", "infrastructure", {}),
    _cap("engine.packaging_playtest", "gameplay", "planned", "operation", {}),
    # infrastructure (reported as infrastructure)
    _cap("infra.capability_discovery_cli", "geometry", "verified", "infrastructure", {"modules": ["foundry.agent.discovery", "foundry.agent.cli"]}, 1, _T1),
    _cap("infra.mcp_adapter", "geometry", "verified", "infrastructure", {"modules": ["foundry.agent.mcp_server"]}, 1, _T1,
         note="stdio JSON-RPC handler tested in-process; not yet exercised by an external MCP client"),
    _cap("infra.production_planner", "geometry", "verified", "infrastructure", {"modules": ["foundry.agent.planner"]}, 1, _T1),
    _cap("infra.workflow_resume", "geometry", "verified", "infrastructure", {"modules": ["foundry.agent.workflow"]}, 1, _T1),
    _cap("infra.hardware_probe", "geometry", "implemented", "infrastructure", {"modules": ["foundry.core.hardware_probe"]}),
]


def capability(cid):
    for c in CAPABILITIES:
        if c["id"] == cid:
            return c
    return None
