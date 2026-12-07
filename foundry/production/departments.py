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
                             "periodic texture synthesis, processing, UV atlases and embedded texture manifests"],
        "lanes": ["M"], "engines": ["Three.js (MeshPhysicalMaterial)", "Unreal (material instances)", "glTF 2.0 (+ KHR clearcoat / emissive_strength / specular)"],
        "dependencies": {"required": ["python>=3.11"], "optional": ["blender (baking)"]},
        "boundaries": "authors reference PBR surfaces and texture maps; high-poly projection and advanced ray-based baking remain separate",
        "validation_tiers": [1, 2, 3],
        "recipes": ["foundry/production/recipes/material_library.json", "foundry/production/recipes/graphics_surface_library.json"],
    },
    "character": {
        "title": "Character Foundry",
        "responsibilities": ["parametric humanoid construction (proportions, landmarks, skeleton, joint orientation, constraints, sockets, collision, dimensions, rest pose)",
                             "modular components and equipment attachment", "forward kinematics, rest / inverse bind matrices, joint constraints",
                             "skin-weight validation / normalisation and linear blend skinning", "glTF character export (skin, weights, IBMs, animations, textures)",
                             "retargeting maps", "automatic skin weighting for arbitrary meshes (planned)", "production character meshes and facial rigs (planned)"],
        "lanes": ["R"], "engines": ["engine-neutral skeleton / character JSON", "glTF 2.0 skins + animations (three.js GLTFLoader / SkinnedMesh)", "Unreal skeletal import (planned)"],
        "dependencies": {"required": ["python>=3.11"], "optional": ["blender (skinning, export)"]},
        "boundaries": "provides validated skeletons to Animation; character meshes come from Geometry",
        "validation_tiers": [1, 2, 3],
        "recipes": ["foundry/production/recipes/character_locomotion.json", "foundry/production/recipes/character_animation.json"],
    },
    "animation": {
        "title": "Animation Foundry",
        "responsibilities": ["animation / behaviour state machines", "blend spaces", "clip sampling, pose blending, additive layers, masks, root motion, events",
                             "runtime animator (transitions, exit times, interruption)", "pose / clip retargeting", "IK (two-bone, limb, FABRIK, foot placement)",
                             "procedural engineering clips (labelled)", "motion-capture clip import (planned)"],
        "lanes": ["N", "K"], "engines": ["engine-neutral clip / graph JSON (Python reference + JS runtime, conformance-tested)", "glTF animation channels (three.js AnimationMixer)",
                                         "Unreal AnimBP (planned exporter)"],
        "dependencies": {"required": ["python>=3.11"]},
        "boundaries": "consumes skeletons (Character); drives NPC behaviour (Gameplay) through the same state-machine contract",
        "validation_tiers": [1, 2, 3],
        "recipes": ["foundry/production/recipes/character_locomotion.json", "foundry/production/recipes/character_animation.json"],
    },
    "world": {
        "title": "World Foundry",
        "responsibilities": ["terrain grids and seam-safe meshes", "biomes and placement", "roads and urban parcels", "modular architecture", "spatial manifests and streaming"],
        "lanes": ["W"], "engines": ["engine-neutral data", "Three.js prototype lifecycle", "Unreal World Partition (planned)"],
        "dependencies": {"required": ["python>=3.11", "numpy"]},
        "boundaries": "emits terrain and engineering geometry, shared world data and lifecycle events; upstream source assets and GPU evidence have separate contracts",
        "validation_tiers": [1, 2, 3, 4],
        "recipes": ["foundry/production/recipes/world_blockout.json", "foundry/production/recipes/world_crossroads.json", "foundry/production/recipes/world_ridge.json"],
    },
    "graphics": {
        "title": "Graphics Foundry",
        "responsibilities": ["lighting, atmosphere, post-processing", "render validation", "estimated LOD and performance budgets"],
        "lanes": ["Q"], "engines": ["Three.js WebGL", "Unreal and native C++ (mapping)", "WebGPU (unverified)"],
        "dependencies": {"required": ["python>=3.11"], "optional": ["blender", "node (Three.js)", "Unreal Engine 5"]},
        "boundaries": "consumes assembled scenes and authored maps; render fidelity and GPU behavior require separate evidence",
        "validation_tiers": [1, 2, 3, 4],
        "recipes": ["foundry/production/recipes/graphics_wet_lighting.json"],
    },
    "gameplay": {
        "title": "Gameplay Foundry",
        "responsibilities": ["entity-component architecture", "input mapping", "cameras", "missions and progression", "save / load",
                             "NPC behaviour (state machines)", "navigation (grid A*, road routing, lane graphs)", "vehicle dynamics (reference model)",
                             "traffic simulation (reference model)", "fixed-step scheduling", "navmesh generation, opponent AI (planned)"],
        "lanes": ["G", "P", "T", "Y", "L"], "engines": ["Python reference simulator (oracle)", "Three.js runtime adapter (runtime/threejs, verified Tier 2; browser Tier 3 deferred)",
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
        "recipes": ["foundry/production/recipes/gameplay_core.json", "foundry/production/recipes/character_animation.json"],
    },
}

_T1 = "tests/test_production_layer.py"
_RT1 = "tests/test_runtime_foundations.py"
_T2 = "tests/test_runtime_integration.py"
_T3 = "tests/test_runtime_browser.py"
_OPS_TEST = "tests/test_modeling_core.py"
_CT1 = "tests/test_character_animation.py"
_CT2 = "tests/test_character_integration.py"
_CT3 = "tests/test_character_browser.py"
_DEFER = "deferred by the resource guard (free memory below need + reserve on the shared machine); not counted as passed"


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
         note="joint-name mapping; pose / clip retargeting is animation.pose_retargeting"),
    _cap("character.construction_contracts", "character", "verified", "operation", {"ops": ["character.build_skeleton", "character.assemble"]}, 1, _CT1,
         note="parametric humanoid skeleton (22 joints, z-up, faces -Y, world-aligned rest frames) with constraints, landmarks, sockets, capsule + hurtboxes, "
              "dimensions, T / A rest pose, naming prefixes; modular component / equipment validation. Engineering skeletons, not photoreal human generation"),
    _cap("character.prototype_mannequin_mesh", "character", "verified", "prototype", {"ops": ["character.build_mesh"]}, 1, _CT1, reference_only=True,
         note="primitive tube mannequin with procedural two-joint weights, labelled PROTOTYPE; satisfies prototype plans only, never a production character asset"),
    _cap("character.linear_blend_skinning", "character", "verified", "operation", {"ops": ["rig.rest_matrices", "rig.forward_kinematics", "rig.skin_mesh",
                                                                                   "rig.skin_weights_validate", "rig.normalize_weights"]}, 1, _CT1,
         note="FK, rest / inverse bind matrices, weight validation (invalid / duplicate / excess influences) and normalisation, LBS with demonstrated vertex "
              "deformation; Python = JS (Tier 2). Weights for arbitrary meshes are character.automatic_skin_weighting (planned)"),
    _cap("character.joint_constraints", "character", "verified", "operation", {"ops": ["rig.apply_constraints"]}, 1, _CT1,
         note="hinge (swing-twist, angle range) and ball (swing cone, twist limit) constraints with violation report"),
    _cap("character.gltf_character_export", "character", "verified", "operation", {"ops": ["character.to_gltf", "gltf.validate"]}, 2, _CT2,
         note="joints, skin, JOINTS_0 / WEIGHTS_0, IBMs, samplers / channels, material with embedded or referenced PNG; structure validated and deformation "
              "re-evaluated from the exported data alone (matches rig.lbs within float32). Visual playback in three.js (Tier 3) " + _DEFER),
    _cap("character.gltf_skin_export", "character", "verified", "operation", {"ops": ["rig.to_gltf_skin", "gltf.validate"]}, 2, _T2,
         note="joint hierarchy, inverse bind matrices, JOINTS_0 / WEIGHTS_0 on a diagnostic bone-box mesh; the Tier-3 three.js GLTFLoader check (tests/test_runtime_browser.py) is deferred by the resource guard (free memory below need + reserve on the shared machine); not counted as passed"),
    _cap("character.automatic_skin_weighting", "character", "planned", "operation", {}, note="weights for arbitrary production meshes are not computed"),
    _cap("animation.state_machines", "animation", "verified", "operation", {"ops": ["anim.state_machine_validate", "anim.state_machine_simulate"]}, 1, _T1),
    _cap("animation.blend_space", "animation", "verified", "operation", {"ops": ["anim.blend_space"]}, 1, _T1),
    _cap("animation.clip_engine", "animation", "verified", "operation", {"ops": ["anim.validate_clip", "anim.sample_clip", "anim.blend_poses"]}, 1, _CT1,
         note="clip validation, slerp sampling (loop / clamp), weighted pose blending, override / additive layers with upper / lower-body masks, root motion, events"),
    _cap("animation.runtime_animator", "animation", "verified", "operation", {"ops": ["anim.animator_simulate"], "files": ["runtime/threejs/foundry-character.mjs"]}, 2, _CT2,
         note="blend-space states with phase sync, prioritised transitions, exit times, triggers, interruption rules with pose snapshot, layers; Python = JS"),
    _cap("animation.pose_retargeting_ik", "animation", "verified", "operation", {"ops": ["anim.retarget", "ik.two_bone", "ik.limb", "ik.fabrik", "ik.foot_placement"]},
         1, _CT1,
         note="retargeting: global-rotation transfer with rest-pose bone alignment (T / A), different proportions and names, y-up / z-up, missing joints, "
              "scaled root translation, root motion; validated on two humanoids of different proportions, structured errors for unsupported cases. IK: "
              "analytic two-bone with pole vector and hinge limits, reachability report, FABRIK with angle limits, terrain foot placement with pelvis drop "
              "and foot tilt. Python = JS"),
    _cap("animation.procedural_engineering_clips", "animation", "verified", "prototype", {"ops": ["anim.procedural_clips"]}, 1, _CT1, reference_only=True,
         note="idle / walk / run / jump / fall / turn clips generated from joint angles, labelled engineering demonstrations (not motion capture, not production animation)"),
    _cap("animation.clip_import", "animation", "planned", "operation", {}, note="FBX / BVH / glTF motion-capture clip import and cleanup"),
    _cap("animation.gltf_channel_export", "animation", "verified", "operation", {"ops": ["rig.to_gltf_skin"]}, 2, _T2,
         note="translation / rotation / scale channels are exported and structurally validated; playback correctness in an engine is not verified"),
    # world
    _cap("world.terrain_heightfield", "world", "verified", "operation", {"ops": ["world.heightfield"]}, 1, _T1, note="blockout generator, not final terrain"),
    _cap("world.biome_rules", "world", "verified", "operation", {"ops": ["world.biome_validate"]}, 1, _T1),
    _cap("world.road_network", "world", "verified", "operation", {"ops": ["world.road_network_validate"]}, 1, _T1,
         note="legacy graph validator; the metric road engineering capability extends this graph"),
    _cap("world.chunk_streaming", "world", "verified", "operation", {"ops": ["world.chunk_stream_set"]}, 1, _T1),
    _cap("world.terrain_meshing_scatter", "world", "verified", "operation", {"ops": ["world.terrain_generate", "world.terrain_analyze", "world.terrain_edit", "world.terrain_chunks", "world.terrain_seams", "world.biome_map", "world.scatter_instances"]}, 1,
         "tests/test_world_engineering.py", reference_only=True, note="bounded heightfields, approximate erosion and validated placement inputs"),
    _cap("world.road_engineering", "world", "verified", "operation", {"ops": ["world.street_grid", "world.road_build", "world.road_earthwork"]}, 1,
         "tests/test_world_engineering.py", reference_only=True, note="common spline and lane contracts; bridges and tunnels have interfaces"),
    _cap("world.urban_layout", "world", "verified", "operation", {"ops": ["world.urban_layout"]}, 2,
         "tests/test_world_integration.py", reference_only=True, note="planar bounded faces, rectangular parcels and frontage routes"),
    _cap("world.modular_architecture", "world", "verified", "operation", {"ops": ["world.building_layout"]}, 2,
         "tests/test_world_integration.py", reference_only=True, note="traversable engineering shells and same-floor circulation"),
    _cap("world.spatial_manifest", "world", "verified", "operation", {"ops": ["world.world_manifest", "world.world_query", "world.world_snapshot"]}, 1,
         "tests/test_world_engineering.py", reference_only=True),
    _cap("world.streaming_lifecycle", "world", "verified", "operation", {"ops": ["world.stream_tick"]}, 2,
         "tests/test_world_integration.py", reference_only=True, note="headless lifecycle conformance; browser resource behavior deferred"),
    _cap("world.reference_runtime", "world", "verified", "prototype", {"ops": ["world.world_assemble", "world.world_reference_sim"],
         "paths": ["runtime/threejs/world/index.html"]}, 2, "tests/test_world_integration.py", reference_only=True),
    _cap("world.production_streaming_backend", "world", "planned", "operation", {},
         note="asynchronous asset loading, engine-level residency, GPU verification and production world partition"),
    # graphics
    _cap("material.physical_surface_contract", "material", "verified", "operation", {"ops":["material.pbr_contract","material.normal_detail","material.pbr_gltf"]},
         1, "tests/test_graphics_engineering.py", reference_only=True, note="linear PBR plus KHR extensions; shader subsurface is unsupported"),
    _cap("material.procedural_texture_maps", "material", "verified", "operation", {"ops":["material.texture_pattern","material.surface_maps","material.surface_preset","material.texture_process","material.texture_combine"]},
         1, "tests/test_graphics_engineering.py", reference_only=True, note="bounded periodic engineering-reference materials"),
    _cap("material.uv_atlas_and_provenance", "material", "verified", "operation", {"ops":["material.texture_atlas","material.texel_density","material.texture_manifest"]},
         1, "tests/test_graphics_engineering.py", reference_only=True, note="pixel atlas baking; physical high-poly and ray AO bakes remain open"),
    _cap("material.optional_ktx2", "material", "implemented", "operation", {"ops":["material.texture_compress"]},
         None,None,reference_only=True,note="optional local toktx entrypoint; real encoding requires an installed compressor"),
    _cap("graphics.lighting_weather", "graphics", "verified", "operation", {"ops":["graphics.lighting_spec","graphics.weather_step","graphics.wet_surface","graphics.reflection_select"]},
         2,"tests/test_graphics_integration.py",reference_only=True,note="approximate daylight and wetness; Python/Node numeric agreement"),
    _cap("graphics.render_budgets", "graphics", "verified", "operation", {"ops":["graphics.quality_budget","graphics.backend_mapping"]},
         1,"tests/test_graphics_engineering.py",reference_only=True,note="estimates and observed frame samples are separate"),
    _cap("graphics.async_chunk_resources", "graphics", "verified", "operation", {"ops":["graphics.streaming_policy"],"files":["runtime/threejs/foundry-streaming.mjs"]},
         2,"tests/test_graphics_integration.py",reference_only=True,note="cancellable coalesced lifecycle and ownership exercised in Node"),
    _cap("graphics.three_material_objects", "graphics", "verified", "operation", {"files":["runtime/threejs/foundry-graphics.mjs"]},
         2,"tests/test_graphics_integration.py",reference_only=True,note="actual Three.js material objects constructed with data texture bindings in Node"),
    _cap("graphics.webgl_lab", "graphics", "verified", "prototype", {"files":["runtime/threejs/graphics/index.html","runtime/threejs/foundry-post.mjs"]},
         3,"tests/test_graphics_browser.py",reference_only=True,note="Chromium WebGL2 with SwiftShader; stable renderer object counts, hardware/VRAM acceptance separate"),
    _cap("graphics.graphics_engineering_skill", "graphics", "verified", "skill", {"skills":["graphics-engineering"]},
         2,"tests/test_graphics_integration.py",reference_only=True,note="executable pixel and glTF outputs with provenance"),
    _cap("graphics.unreal_native_mapping", "graphics", "implemented", "infrastructure", {"ops":["graphics.backend_mapping"],"files":["runtime/cpp/include/foundry_graphics.hpp"]},
         None,None,reference_only=True,note="mapping declarations; compiler and renderer integration outstanding"),
    _cap("graphics.webgpu_rendering", "graphics", "planned", "operation", {},note="WebGPU/TSL execution needs a supported backend and separate evidence"),
    _cap("graphics.production_visual_acceptance", "graphics", "planned", "benchmark", {},note="high-fidelity authored assets, browser acceptance and engine-specific visual evidence"),
    _cap("material.geometry_dependent_baking", "material", "planned", "operation", {},note="high-poly projection and geometry ray-based AO remain open"),
    _cap("graphics.atmosphere_fx_skills", "graphics", "implemented", "skill", {"skills": ["aaa-vfx-foundry"]}, None, None,
         note="VFX skill scripts present (contract incomplete per audit-skills); cinematic-atmosphere-and-fx is documentation-only and not counted"),
    _cap("graphics.lod_performance_budgets", "graphics", "verified", "operation", {"ops": ["world.performance_report"]}, 1,
         "tests/test_world_engineering.py", reference_only=True, note="estimates, distance hysteresis and bounds culling; measured GPU performance pending"),
    # gameplay
    _cap("gameplay.ecs_core", "gameplay", "verified", "operation", {"ops": ["gameplay.ecs_simulate"], "modules": ["foundry.production.gameplay"]}, 2, _T2,
         note="Python and JS ECS agree; ECS + save/load integration fixture"),
    _cap("gameplay.input_mapping", "gameplay", "verified", "operation", {"ops": ["gameplay.input_map_validate", "gameplay.input_resolve"]}, 2, _T2),
    _cap("gameplay.chase_camera", "gameplay", "verified", "operation", {"ops": ["gameplay.chase_camera"]}, 2, _T2),
    _cap("gameplay.fixed_step_scheduling", "gameplay", "verified", "operation", {"ops": ["gameplay.fixed_step_schedule"]}, 2, _T2),
    _cap("gameplay.missions_progression", "gameplay", "verified", "operation", {"ops": ["gameplay.mission_graph_validate"]}, 1, _T1),
    _cap("gameplay.save_load", "gameplay", "verified", "operation", {"ops": ["gameplay.save_roundtrip"]}, 2, _T2),
    _cap("gameplay.npc_behaviour", "gameplay", "verified", "operation", {"ops": ["anim.state_machine_validate", "anim.state_machine_simulate"]}, 1, _T1,
         note="NPC behaviour reuses the state-machine contract; movement along nav paths is gameplay.npc_path_following; perception is planned"),
    _cap("gameplay.character_controller", "gameplay", "verified", "operation", {"ops": ["character.controller_simulate"], "files": ["runtime/threejs/foundry-character.mjs"]},
         2, _CT2, reference_only=True,
         note="deterministic kinematic capsule: walk / run / sprint, acceleration, gravity + exact ballistic jump, coyote time, ground snap, step-up, slope "
              "limit, wall slide, ceilings, camera-relative input, fixed step; collides with plane / heightfield + axis-aligned boxes only (no general mesh "
              "collision); Python = JS"),
    _cap("gameplay.third_person_camera", "gameplay", "verified", "operation", {"ops": ["camera.orbit_follow"]}, 2, _CT2,
         note="orbit camera with shoulder offset, pitch limits, box and terrain obstruction pull-in and smooth recovery; Python = JS"),
    _cap("gameplay.targeting_interaction", "gameplay", "verified", "operation", {"ops": ["gameplay.target_select", "gameplay.interaction_query"]}, 1, _CT1,
         note="field-of-view / distance / line-of-sight target scoring and cycling; interaction prompts by radius, facing and line of sight; Python = JS"),
    _cap("gameplay.npc_path_following", "gameplay", "verified", "operation", {"ops": ["gameplay.npc_follow_path", "nav.grid_path"]}, 2, _CT2,
         note="NPCs drive the character controller along nav.grid_path routes (lookahead, arrival); no crowd avoidance"),
    _cap("gameplay.combat_interface", "gameplay", "verified", "operation", {"ops": ["combat.hit_query"]}, 1, _CT1,
         note="interface only: hitbox (attack capsule on a joint) vs hurtbox capsules with active frames, single-hit rules and damage payload pass-through"),
    _cap("gameplay.first_person_camera", "gameplay", "planned", "operation", {}, note="head-anchored first-person camera with view-model arms; not implemented"),
    _cap("gameplay.combat_system", "gameplay", "planned", "operation", {}, note="damage model, hit reactions, combos, stamina, AI combat behaviour; not implemented"),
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
    _cap("engine.threejs_character_runtime", "animation", "verified", "infrastructure",
         {"files": ["runtime/threejs/foundry-character.mjs", "runtime/threejs/character/sim.mjs", "runtime/threejs/character/main.mjs"]}, 2, _CT2, reference_only=True,
         note="JS skeleton / FK / LBS / constraints / IK / clips / animator / retarget / controller / orbit camera / targeting; Python = JS within 1e-9 "
              "(14 sections) and the renderer-free fixture self-test passes in Node (Tier 2). The Tier-3 browser self-test (WebGL, glTF load, glTF playback "
              "vs sampler, renderer skinning vs rig.lbs) is " + _DEFER),
    _cap("engine.prototype_character", "graphics", "implemented", "prototype", {"files": ["runtime/threejs/character/main.mjs", "runtime/threejs/character/data/mannequin.gltf"]},
         None, _CT3, blocker="Tier-3 browser character self-test " + _DEFER,
         note="interactive PROTOTYPE character demonstration (walk, run, sprint, jump, turn, orbit camera, NPC, targeting, interaction, socket prop); not a production asset"),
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
    _cap("engine.unity_native_runtime", "gameplay", "planned", "operation", {}, note="Unity import, build, runtime and profiler evidence pending"),
    _cap("engine.native_cpp_runtime", "gameplay", "planned", "operation", {}, note="standalone game runtime beyond the existing reference vehicle model"),
    _cap("engine.native_cpp_character_runtime", "character", "planned", "operation", {}, note="standalone character animation and runtime integration"),
    _cap("engine.unity_native_specialists", "gameplay", "planned", "operation", {}, note="six Unity production tracks, each requires a native fixture"),
    _cap("engine.unreal_native_specialists", "gameplay", "planned", "operation", {}, note="six Unreal production tracks, each requires a native fixture"),
    _cap("infra.native_engine_preflight", "geometry", "verified", "infrastructure", {"ops":["native.catalog","native.detect","native.inspect","native.route","native.adapter"]},
         1,"tests/test_native_engines.py",reference_only=True,note="project metadata and route qualification; no native editor driver"),
    _cap("infra.native_asset_contract", "geometry", "verified", "infrastructure", {"ops":["native.asset_plan","native.asset_transform"]},
         1,"tests/test_native_engines.py",reference_only=True,note="coordinate math and interchange plans; target imports remain pending"),
    _cap("infra.native_reference_acceptance", "geometry", "verified", "infrastructure", {"ops":["native.reference_spec","native.acceptance"]},
         1,"tests/test_native_engines.py",reference_only=True,note="reference observations and independent technical and artistic acceptance records"),
    _cap("infra.unity_project_preflight_skill", "geometry", "verified", "infrastructure", {"skills":["unity-project-preflight"]},
         2,"tests/test_native_integration.py",reference_only=True),
    _cap("infra.unreal_project_preflight_skill", "geometry", "verified", "infrastructure", {"skills":["unreal-project-preflight"]},
         2,"tests/test_native_integration.py",reference_only=True),
    _cap("infra.reference_asset_compilation", "geometry", "verified", "infrastructure", {"ops":["native.compile_asset","native.inspect_quality","native.maturity"],"skills":["reference-asset-compilation"]},
         2,"tests/test_native_stage2_integration.py",reference_only=True,evidence_maturity="L2",note="attributed observations and measurable offline package checks"),
    _cap("infra.native_package_conversion", "geometry", "verified", "infrastructure", {"ops":["native.package_validate","native.package_convert","native.fixture_package"]},
         2,"tests/test_native_stage2_integration.py",reference_only=True,evidence_maturity="L2",note="tested basis, winding, hierarchy, collision intent and portable exchange"),
    _cap("material.native_material_binding", "material", "verified", "infrastructure", {"ops":["native.material_bindings"]},
         1,"tests/test_native_stage2.py",reference_only=True,evidence_maturity="L2",note="common linear PBR mapping; engine shader and appearance gates pending"),
    _cap("engine.unreal_isolated_editor_fixture", "geometry", "implemented", "operation", {"ops":["native.prepare_project","native.unreal_execute"],
         "skills":["unreal-native-production"],"files":["runtime/unreal/native_stage2/editor_step.py"]},reference_only=True,evidence_maturity="L1",
         blocker="Unreal 5.8 editor-commandlet receipt and runtime playtest pending"),
    _cap("engine.unity_isolated_editor_fixture", "geometry", "implemented", "operation", {"skills":["unity-native-preparation"],
         "files":["runtime/unity/native_stage2/Assets/FoundryFixture/Editor/Stage2Editor.cs"]},reference_only=True,evidence_maturity="L1",
         blocker="Unity 6 Editor and required render pipeline unavailable for native compilation"),
    _cap("infra.native_fixture_preparation", "geometry", "verified", "infrastructure", {"ops":["native.prepare_project","native.unreal_execute"],
         "skills":["unreal-native-production","unity-native-preparation"]},2,"tests/test_native_stage2_integration.py",reference_only=True,
         evidence_maturity="L2",note="isolated project preparation, opt-in and guard behavior tested offline"),
    _cap("infra.reference_intelligence", "geometry", "verified", "infrastructure", {"ops":["intel.reconcile","intel.direct","intel.compile"],
         "skills":["reference-to-game-decomposer"],"files":["foundry/production/recipes/reference_intelligence.json"]},2,
         "tests/test_reference_intelligence_integration.py",reference_only=True,evidence_maturity="L2",
         note="attributed multi-view reconciliation, creative revisions and four distinct planning fixtures"),
    _cap("infra.intelligence_quality_gates", "geometry", "verified", "infrastructure", {"ops":["intel.quality_contract","intel.inspect"],
         "skills":["reference-fidelity-qa-gate"]},2,"tests/test_reference_intelligence_integration.py",reference_only=True,evidence_maturity="L2",
         note="six-pillar reference contract and independent artifact/evidence checks"),
    _cap("infra.intelligence_component_repair", "geometry", "verified", "infrastructure", {"ops":["intel.repair"],
         "files":["foundry/production/recipes/reference_intelligence_repair.json"]},2,"tests/test_reference_intelligence_integration.py",
         reference_only=True,evidence_maturity="L2",note="bounded dependency-cone repair verified in the offline route fixture"),
    _cap("infra.intelligence_production_memory", "geometry", "verified", "infrastructure", {"ops":["intel.memory"]},1,
         "tests/test_reference_intelligence.py",reference_only=True,evidence_maturity="L2",
         note="project-scoped revision checks, approved direction, continuity pointers and repair digests"),
    _cap("infra.reference_asset_execution", "geometry", "verified", "infrastructure",
         {"ops":["production.build_asset","production.export_asset","production.repair_asset"],
          "files":["foundry/production/recipes/reference_asset_execution.json"]},2,"tests/test_stage4_integration.py",
         reference_only=True,evidence_maturity="L2",note="constructed mesh, texture and glTF evidence; target import and artistry pending"),
    _cap("geometry.manufactured_parts", "geometry", "verified", "operation", {"ops":["production.part","production.aperture_check"]},
         1,"tests/test_stage4_production.py",reference_only=True,evidence_maturity="L2",
         note="closed chamfers, recesses, aperture clearance, routed tubes, fasteners and continuous stair geometry"),
    _cap("character.stage4_skin_reference", "character", "verified", "operation", {"ops":["production.bind_weights"]},
         1,"tests/test_stage4_production.py",reference_only=True,evidence_maturity="L2",note="bounded Euclidean reference weighting for supplied body or clothing meshes"),
    _cap("animation.stage4_sampled_import", "animation", "verified", "operation", {"ops":["production.import_clip","production.retarget_contacts"]},
         1,"tests/test_stage4_production.py",reference_only=True,evidence_maturity="L2",note="glTF sampled translations and rotations; offline contact drift and joint limits"),
    _cap("gameplay.first_person_reference", "gameplay", "verified", "operation", {"ops":["production.first_person"],
         "files":["runtime/threejs/checkpoint-hall/index.html"]},2,"tests/test_stage4_integration.py",reference_only=True,evidence_maturity="L2",
         note="cross-language first-person and beacon reference simulation; browser acceptance tracked separately"),
    _cap("gameplay.stage4_events", "gameplay", "verified", "operation", {"ops":["production.gameplay_events","production.npc_perception"]},
         1,"tests/test_stage4_production.py",reference_only=True,evidence_maturity="L2",note="inventory, equipment, contact events, hit reactions, mission progress and grid sight states"),
    _cap("engine.checkpoint_hall_browser", "gameplay", "implemented", "operation",
         {"files":["foundry/benchmarks/checkpoint_hall.py","runtime/threejs/checkpoint-hall/accept.mjs"]},reference_only=True,
         evidence_maturity="L1",blocker="Chromium launched; local input driver timed out before native browser evidence was collected"),
    _cap("engine.packaging_playtest", "gameplay", "planned", "operation", {}),
    # infrastructure (reported as infrastructure)
    _cap("infra.capability_discovery_cli", "geometry", "verified", "infrastructure", {"modules": ["foundry.agent.discovery", "foundry.agent.cli"]}, 1, _T1),
    _cap("infra.mcp_adapter", "geometry", "verified", "infrastructure", {"modules": ["foundry.agent.mcp_server"]}, 2, _T2,
         note="protocol-level test launches the server process; external MCP client acceptance unverified"),
    _cap("infra.department_schemas", "interface", "verified", "infrastructure", {"ops": ["schema.validate", "schema.catalog"]}, 1, _RT1,
         note="20 versioned schemas; same verdicts in Python and JS (Tier 2)"),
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
