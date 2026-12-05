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

## 6. Remaining gaps (not implemented; do not count)

- Engine bindings: Three.js runtime modules and Unreal C++ headers implementing the gameplay / animation / material
  contracts (with the Python oracle checksums as conformance tests); native C++ build scaffold; packaging and playtest.
- Navigation (navmesh / graph search), traffic and opponent AI, vehicle physics as registry ops (skill templates exist).
- Terrain meshing and scatter, pose retargeting and IK, skinning / character export, glTF material export, menus / UI flows,
  LOD and performance budgets.
- External MCP client verification; JSON schemas for the new op payloads under `foundry/schemas/`.
- Skill contracts: 7 skills remain contract-incomplete and 2 documentation-only (`python -m foundry skills`).
- Kestrel GT V3 evaluation (blocked on memory; paused by owner).

## 7. Proposed next batch (lightweight, Tier 1–2 first)

1. `nav.grid_path` / `nav.graph_path` (A* on grids and road graphs) + traffic lane-following contract on `world.road_network`.
2. `vehicle.arcade_step` (deterministic bicycle-model vehicle dynamics oracle) promoted from the skill templates.
3. Three.js conformance harness: a Node script that runs the ECS / state-machine / chase-camera contracts in JS and
   compares checksums with the Python oracle (Tier 3, runs only when `node` is present).
4. Unreal C++ contract headers (structs mirroring input map, save data, state machine) with a compile check when a
   toolchain is detected (Tier 3, guarded).
5. `material.to_gltf` and `rig.to_gltf_skin` exporters with schema validation.
6. JSON schemas for every department payload, referenced from op contracts.
