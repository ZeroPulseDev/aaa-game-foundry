# Model-agnostic capability expansion — architecture audit and checkpoint

Scope of this checkpoint: universal agent compatibility, shared capability discovery, tiered validation, the
eight-department production architecture, and a first set of executable non-geometry capabilities. Kestrel GT V3 is
paused at `5d7231d` (latest complete evaluation 3/9 contracts; later repairs unverified because the rebuild was
blocked on memory; see `docs/phase2b3_remediation_checkpoint.md`). Nothing here re-runs it.

## 1. Audit (before this checkpoint)

| area | found | gap |
|---|---|---|
| operations | 72 geometry ops with machine-readable contracts, examples and a recipe runner (`foundry/modeling`) | all geometry; no other department had executable contracts |
| CLI | `python -m foundry <cmd>` for probes, skill audit, phase benchmarks, contract export | no discovery, no recipe CLI, no planning, no resume |
| skills | 16 skill folders; `audit-skills` classifies 7 production-complete, 7 contract-incomplete, 2 documentation-only | no dependency discovery for agents |
| agent instructions | `README.md`, gitignored `HANDOFF.md`, skill `SKILL.md` files | no canonical cross-agent contract, no persistent machine-readable handoff |
| environment | `foundry probe` (full hardware probe), `foundry.resources.guard` | no quick dependency check for agents |
| validation | ~20 test files, no tier separation | expensive and cheap tests mixed |

## 2. What was added

```
AGENTS.md                      canonical operating contract (all agents)
CLAUDE.md, GEMINI.md           thin provider entry points (import / point to AGENTS.md)
.cursor/rules/foundry.mdc      Cursor pointer
foundry/agent/
  discovery.py                 shared functions: departments, ops, contracts, capabilities, skills, recipes,
                               static recipe validation, execution reports, summaries, doctor, handoff, inventory check
  planner.py                   game brief -> production dependency graph, missing capabilities, no placeholders
  workflow.py                  resumable multi-recipe workflows with persistent state
  cli.py                       CLI commands (registered in foundry/__main__.py)
  mcp_server.py                optional stdio MCP adapter over the same functions
foundry/production/
  departments.py               8 departments + 45-entry capability inventory with states and evidence
  materials.py character.py world.py gameplay.py   19 new registry ops (lanes M R N W G U)
  fixtures.py                  deterministic fixtures (skeleton, locomotion graph, materials, roads, biomes, input, missions, HUD)
  recipes/*.json, recipes/workflows/*.json        representative recipes and a workflow
docs/agents/                   this file, capability_inventory.md (generated), handoff.json
tests/test_production_layer.py Tier-1 tests (27)
```

CLI and MCP share one implementation (`foundry/agent/discovery.py`, `planner.py`, `workflow.py`); the MCP adapter
is a JSON-RPC wrapper with no logic of its own. No new third-party dependency; no network or paid service.

## 3. Production departments

Full per-department detail (responsibilities, engines, dependencies, boundaries, tiers, recipes, capability
states) is generated in [capability_inventory.md](capability_inventory.md). Summary:

| department | registry ops | verified (Tier 1) | implemented only | planned | blocked |
|---|---|---|---|---|---|
| Geometry | 72 | 6 lane groups | - | - | vehicle exterior benchmark (Kestrel GT V3) |
| Material | 4 | PBR validation, engine export | texture baking (skill) | glTF export | - |
| Character | 2 | skeleton contract, retarget map | - | skinning / export | - |
| Animation | 3 | state machines, blend space | - | pose retargeting / IK | - |
| World | 4 | heightfield, biomes, road graph, chunk streaming | - | terrain meshing / scatter | - |
| Graphics | 0 | - | VFX skill scripts | LOD / performance budgets | - |
| Gameplay | 5 | ECS, input, chase camera, missions, save / load, NPC behaviour (FSM) | vehicle physics, audio (skill templates) | navigation, traffic, Unreal C++ contracts, native C++ scaffold, packaging / playtest | - |
| Interface | 1 | HUD layout | - | menus / flows | - |

"Verified" here means Tier 1 only (unit / contract tests and small deterministic fixtures). No new capability has
Tier 3 (engine runtime) evidence; the planner therefore reports every production-quality node as not ready.

## 4. Capability states and tiers

`planned → implemented → verified (declared tier, existing test file) → accepted (owner)`, plus `blocked` with a
reason. `python -m foundry capabilities --check` (and the Tier-1 suite) fails if an entry claims more than its evidence.
Tier commands: `python -m foundry test --tier 1|2`; `--all` runs the full suite behind the resource guard.

## 5. Compatibility guide

| agent | entry | MCP (optional) |
|---|---|---|
| any (Codex, Aider, others) | `AGENTS.md` | any MCP client: stdio command `python -m foundry mcp`, cwd = repo root |
| Claude Code | `CLAUDE.md` (`@AGENTS.md`) | `claude mcp add foundry -- python -m foundry mcp` |
| Gemini CLI | `GEMINI.md` | `.gemini/settings.json` stdio server `python -m foundry mcp` |
| Cursor | `.cursor/rules/foundry.mdc` | Cursor MCP settings, same stdio command |

MCP tools: `foundry_departments`, `foundry_department`, `foundry_ops`, `foundry_op_contract`, `foundry_capabilities`,
`foundry_recipes`, `foundry_recipe_validate`, `foundry_recipe_run`, `foundry_plan`, `foundry_doctor`, `foundry_handoff`.
Tested in-process (initialize, tools/list, tools/call, ping, notifications); not yet exercised by an external client.

Execution reports use schema `aaa-foundry/execution-report/1` (`ok`, `log`, compact `outputs` or `failed_step` +
`error {code, message, hint}`); workflow state `aaa-foundry/workflow-state/1`; plans `aaa-foundry/production-plan/1`;
handoff `aaa-foundry/handoff/1`.

## 6. Batch 2 — runtime and simulation foundations

New registry ops (18, total 109): `nav.grid_path`, `nav.grid_reachability`, `nav.grid_replan`, `nav.road_route`,
`nav.lane_graph`, `nav.route_progress`, `traffic.simulate`, `traffic.signal_plan_validate`, `vehicle.validate_params`,
`vehicle.simulate`, `material.to_gltf`, `rig.to_gltf_skin`, `gltf.validate`, `schema.validate`, `schema.catalog`,
`gameplay.input_resolve`, `gameplay.fixed_step_schedule`, `ui.hud_bind`. New lanes: P (navigation), T (traffic),
Y (vehicle dynamics), X (interchange).

| system | Python reference | Three.js runtime (`runtime/threejs`) | C++ (`runtime/cpp`) | Unreal (`runtime/unreal`) |
|---|---|---|---|---|
| grid A*, road routing, route progress | `foundry/production/navigation.py` | port, exact agreement | header types only | — |
| lane graph | Python (JS consumes Python output) | consumes | — | — |
| traffic (IDM, signals, junction reservations) | `traffic.py` | port, bit-identical checksum | — | — |
| vehicle single-track dynamics | `vehicle.py` | port, ≤1e-6 | standalone port (compile + compare deferred by resource guard this batch) | adapter source, not compiled |
| input, HUD binding, fixed step, chase camera, ECS, save | `gameplay.py` | port, ≤1e-9 | fixed-step + types in header | — |
| department schemas (16) | `schemas.py` → `foundry/schemas/departments/` | validator port | field-checked structs | USTRUCT mirrors |

Determinism rules shared by all ports: pure scalar loops in identical operation order, explicit multiplication instead
of `**`, A* tie-break (f, h, y, x), Dijkstra tie-break (cost, node id), mulberry32 PRNG, round-half-even step counts.
Conformance: `python -m foundry conformance --js [--cpp]` (C++ behind the resource guard). Tolerances: exact for paths,
routes, inputs, step counts, schema verdicts and traffic counters; 1e-9 route / progress / traffic / camera / HUD / ECS;
1e-6 vehicle state. Steering convention everywhere: input steer −1 = full left, +1 = full right (road-wheel angle is
counter-clockwise positive, so +1 input gives a negative angle).

Model status: navigation, traffic and vehicle dynamics are reference implementations (`reference_only` in the inventory),
verified at Tier 2; they are not production-grade or simulation-grade (see `runtime/threejs/README.md` for assumptions
and limitations). The browser fixture (`runtime/threejs/fixture`) is a labelled runtime prototype, not a visual benchmark.
The Unreal adapter is source only: header contracts, compiled standalone code, implemented Unreal adapter and verified
Unreal runtime are four distinct states; only the header contracts are verified in this batch (the standalone compile + compare is deferred by the resource guard).

Planner: plan schema `aaa-foundry/production-plan/2` with `profile`, `engine` (Three.js unless Unreal is named) and
explicit `prototype_substitutions` (prototype profile only, via `engine.prototype_geometry`, always labelled). The
production profile accepts only owner-accepted capabilities or Tier >= 3 verified ones that are neither reference
implementations nor prototype aids, so a racing brief currently reports every production gap explicitly.

## 7. Batch 3 — character and animation engineering

New registry ops (26, total 135) in lanes N (animation), K (IK, new) and L (character locomotion / third person, new):
`character.build_skeleton`, `character.build_mesh`, `character.assemble`, `character.to_gltf`, `rig.forward_kinematics`,
`rig.rest_matrices`, `rig.skin_mesh`, `rig.skin_weights_validate`, `rig.normalize_weights`, `rig.apply_constraints`,
`ik.two_bone`, `ik.limb`, `ik.fabrik`, `ik.foot_placement`, `anim.validate_clip`, `anim.sample_clip`, `anim.blend_poses`,
`anim.procedural_clips`, `anim.animator_simulate`, `anim.retarget`, `character.controller_simulate`, `camera.orbit_follow`,
`gameplay.target_select`, `gameplay.interaction_query`, `gameplay.npc_follow_path`, `combat.hit_query`.

| system | Python reference | Three.js (`runtime/threejs/foundry-character.mjs`) |
|---|---|---|
| skeleton / character specification, sockets, collision proxies | `characters.py` | consumes Python output |
| FK, rest matrices, linear-blend skinning, weight validation, joint constraints | `rig.py` | port, ≤1e-9 |
| two-bone / limb IK, FABRIK, foot placement | `ik.py`, `ground.py` | port, ≤1e-9 |
| clips, sampling, blending, additive layers, root motion, animator | `animation.py` | port; states / events exact |
| retargeting between proportions | `retarget.py` | port, ≤1e-9 |
| controller, orbit camera, targeting, interaction, NPC path following, hit queries | `locomotion.py` | port, ≤1e-9 (hit queries Python only) |
| glTF character export + deformation check | `gltf_character.py` | three.js loads it (Tier 3, deferred) |

Schemas: `character`, `animation_clip`, `animation_graph`, `character_controller` (new), `skeleton` 1.1.0 (joint
constraints, rest rotations); 20 department schemas in total. Executable skills: `character-engineering`,
`animation-retargeting-ik`, `third-person-locomotion` (`python skills/<name>/scripts/run.py [--job job.json] [--report FILE]`, exit 0 / 1 / 2, report schema
`foundry/schemas/character_skill_report.schema.json`). Recipes `character_animation.json`, `third_person_gameplay.json`
and workflow `character_production.json` (Tier 2).

Quality labels: the capsule mannequin (`character.prototype_mannequin_mesh`), the procedural clips
(`animation.procedural_engineering_clips`) and the character page (`engine.prototype_character`) are prototype aids
and `reference_only`; the controller is a reference implementation. The planner uses them only as labelled prototype
substitutions; production plans for third-person action, fighting, RPG, first-person and survival briefs report the
missing capabilities (automatic weighting, clip import, first-person camera, combat system, Tier-3 verification).
glTF export validation and deformation are reported separately (deformation re-skins from the exported data only).

## 8. Remaining gaps (not implemented; do not count)

- Character: automatic skin weighting, clip import (FBX / glTF / BVH), first-person camera, combat system (only
  hit / hurt-box queries and attack windows), capsule-capsule and moving-platform collision, production character
  meshes. Tier-3 browser verification of both fixtures is deferred by the resource guard (not passed).

- Navmesh generation, opponent AI, NPC behaviour beyond state machines; lane changes / overtaking in traffic.
- Tyre model beyond linear-saturating single-track (no load transfer, combined-slip curves, suspension, gearbox inertia).
- Unreal: adapter never compiled inside UE; no Unreal runtime verification. Native C++ ports exist only for the vehicle.
- glTF: no image embedding / texture baking into the asset, no morph targets, no automatic skin weighting (box-binding
  fixture only), no Khronos glTF-Validator run (structural validator only).
- External MCP client acceptance (process-level protocol test only); packaging and playtest; menus / UI flows; LOD budgets.
- Skill contracts: 7 skills remain contract-incomplete and 2 documentation-only (`python -m foundry skills`).
- Kestrel GT V3 evaluation (paused by owner at 5d7231d).

## 9. Proposed next batch (lightweight, Tier 1–2 first)

1. Opponent AI on the lane graph (racing line + overtaking) reusing `nav.lane_graph` and `vehicle.step`.
2. Unreal adapter compile check in a UE project when the owner authorises it (Tier 3, guarded).
3. glTF texture embedding and a vehicle-asset export path (`material.to_gltf` + mesh) validated by the external
   Khronos validator when available.
4. Traffic lane changes and a navmesh prototype (`nav.navmesh_build`) on terrain heightfields.
5. Menus / UI flow contracts and a packaging smoke path for the Three.js fixture.
