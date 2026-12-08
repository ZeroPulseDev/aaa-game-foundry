# AGENTS.md — AAA Game Foundry operating contract (all coding agents)

This is the canonical instruction file for every agent (Claude Code, OpenAI Codex, Gemini CLI, Cursor, others).
Provider files (`CLAUDE.md`, `GEMINI.md`, `.cursor/rules/foundry.mdc`) only point here. Keep rules in this file.

## What Foundry is

A local, model-agnostic game production framework: executable operations with machine-readable contracts, grouped
into eight production departments (geometry, material, character, animation, world, graphics, gameplay, interface),
plus recipes, a production planner, resumable workflows, tiered validation and an optional MCP adapter. Benchmark
assets (e.g. the Kestrel GT vehicle) test the framework; they are not the product.

## Current owner hold

Stage 7 follow-up and horizontal capability expansion are paused. Preserve existing operations, evidence, and
handoffs. Follow the [effectiveness audit](docs/agents/production-effectiveness-audit.md) and
[paired benchmark](benchmarks/effectiveness/README.md) before making a case for resuming expansion.

## Production work

Choose the execution profile from the user's objective before selecting tools or running the planner.

| Profile | Output and required evidence |
|---|---|
| Engineering | Explicit engineering or prototype work. Use small, deterministic, isolated fixtures and cheap diagnostics. The legacy planner option is `--quality prototype`. |
| Production | Build the requested asset or playable slice against its references. Choose suitable professional tools and inspect the actual authored output in the target renderer and runtime where applicable. |
| Frontier | Production plus close-up geometry and material review, coherent presentation, measured runtime and bounded improvement. Frontier describes the target. Artistic approval requires evidence. |

Use `--quality production` or `--quality frontier` explicitly for those requests. The registry planner describes
Foundry coverage. A missing entry may still be fulfilled by a suitable native tool, licensed source, authored
Blender workflow, or agent-written project implementation. Check availability and rights and record the route.
Preserve the requested engine and quality when a route is blocked. Keep prototype evidence labelled.

1. **Production intelligence.** Extract visible reference requirements, dimensional controls, uncertain details,
   deliverables and acceptance views. Use the [Production Director V2.1 evidence stops](skills/aaa-game-director/references/production-evidence.md)
   for new reference-led production. Obtain the planning receipt before representative construction and obtain representative clearance
   before repeating the component. Revisit the reference during the first visual review and after each repair.
2. **Specialist knowledge.** Open the workflow and skill sections relevant to the next production decision.
   Match tool choice to the asset, function and quality target. See [professional workflows](docs/agents/production-workflows.md).
3. **Execution.** Use the most suitable available method for each component. Foundry operations, native tools,
   approved reusable content, and direct implementation can be combined. Write source assets into the project.
   Record actual tool use, provenance and outputs. Reading a skill, invoking a tool, and proving a contribution
   are distinct events.
4. **Output inspection.** Record technical, functional and artistic verdicts separately. For applicable production
   requirements, capture neutral and intended lighting, close-ups, and a live runtime interaction. Keep missing
   or failed visual requirements open. Check the final Director gate before presenting a covered delivery for owner review.
   A passing test, export or offline simulation supports its own limited claim.

## Discover progressively (do not load the whole registry)

Run from the repository root with `PYTHONPATH=.` (Python 3.11+, numpy). Every command prints compact JSON.

| step | command |
|---|---|
| 1. where to work | `python -m foundry departments` |
| 2. one department | `python -m foundry department world` |
| 3. op names | `python -m foundry ops --department world` (or `--lane W`, `--query road`) |
| 4. one contract | `python -m foundry op world.road_network_validate` |
| capability states | `python -m foundry capabilities --state planned` · `--check` (inventory vs repository) |
| native preflight | `python -m foundry op native.route` · `python -m foundry run-op native.detect` · `python -m foundry plan <brief> --native-context <file>` |
| skills + deps | `python -m foundry skills` |
| recipes | `python -m foundry recipes` · `python -m foundry recipe validate|run <file.json>` |
| plan a game | `python -m foundry plan "<brief>" --quality frontier --compact` · also supports `prototype` and `production` |
| reference-led brief | `python -m foundry op intel.compile` · `python -m foundry recipe run foundry/production/recipes/reference_intelligence.json --params examples/reference-intelligence/game.json` |
| quality and repair | `python -m foundry op intel.quality_contract` · `python -m foundry op intel.inspect` · `python -m foundry op intel.repair` |
| asset fidelity | `python -m foundry ops --query fidelity.` · `python -m foundry recipe run foundry/production/recipes/asset_fidelity.json --params examples/stage5-fidelity/louver.json` |
| functional gameplay | `python -m foundry ops --query stage6.` · `python -m foundry.benchmarks.stage6_gameplay` |
| organic character production | `python -m foundry ops --query stage7.` · `python -m foundry.benchmarks.stage7_character` |
| construct and export a reference asset | `python -m foundry op production.build_asset` · `python -m foundry recipe run foundry/production/recipes/reference_asset_execution.json --params examples/stage4-service/sluice07.json` |
| workflows | `python -m foundry workflow run|resume|status <workflow.json>` |
| results | `python -m foundry summary <report.json>` |
| environment | `python -m foundry doctor` (fast) · `python -m foundry probe` (full) |
| handoff | `python -m foundry handoff` · `python -m foundry handoff update --agent <name> --summary "..." --next "..."` |
| run one op | `python -m foundry run-op nav.grid_path --args '{"grid": [...], "start": [0,0], "goal": [3,2]}'` (or `--args @file.json`) |
| schemas | `python -m foundry schemas` · `--check` · `--write` (versioned department schemas, `foundry/schemas/departments/`) |
| runtimes | `python -m foundry conformance --js [--cpp]` (Python vs JS / C++) · `python -m foundry runtime-fixture [--check]` (see `runtime/threejs/README.md`) |
| MCP | `python -m foundry mcp` (stdio JSON-RPC; same functions as the CLI) |
| character | `python skills/character-engineering/scripts/run.py` (also `animation-retargeting-ik`, `third-person-locomotion`) · `node runtime/threejs/character/sim_selftest.mjs` |
| tests | `python -m foundry test --tier 1` (ordinary development) |

Existing commands (`probe`, `audit-skills`, `modeling-contracts`, `phase2b*`, ...) are unchanged.

## Rules

1. **Never count unverified work.** Capability states: planned → implemented → verified (test of a declared tier
   exists and passes) → accepted (owner decision only). Blocked work keeps its blocker. Documentation-only or
   contract-incomplete skills are not production capabilities. Deferred validation is never a pass.
2. **No placeholders.** Do not substitute primitive stand-ins for production assets. Prototype quality must be
   requested explicitly and labelled in every deliverable. The planner reports missing capabilities instead.
3. **Do not weaken validation.** No lowered thresholds, removed tests, raised timeouts or exemptions derived from a
   failing build. If a measurement is wrong, reproduce the defect on independent fixtures, then correct it and keep
   both values.
4. **Contracts first for Foundry library changes.** New reusable Foundry capabilities are registry ops
   (`@op` in `foundry/modeling/registry.py`; department code in
   `foundry/production/`) with params, returns, failure modes with repair hints, one executable example
   (`foundry/modeling/examples.py`) and Tier-1 tests; then add them to `foundry/production/departments.py` and run
   `python -m foundry modeling-contracts` and `python -m foundry capabilities --check`. Project-specific native
   authoring and scripts can be used directly with appropriate scoped tests and evidence.
5. **Resources.** Expensive jobs go through `foundry.resources.guard`; never bypass it, never terminate, suspend or
   reprioritise processes Foundry did not start. Run Tier 1 (+ relevant Tier 2) during development; Tier 3/4 and the
   full suite (`python -m foundry test --all`) only at controlled milestones. Use low-resolution diagnostics
   for early checks, then capture production evidence at the agreed quality and resolution when the guard admits it.
6. **No paid services.** Everything runs locally; optional tools (Blender, Node, Unreal, C++ toolchains) are detected,
   never required for Tier 1.
7. **Repository.** Work on the development branch; never modify `main`, push or merge without owner authorisation.
   Inspect staged files for credentials, private paths, personal data and unlicensed assets before committing. Private
   reference imagery stays in `references/private_visual_targets/` (gitignored). No manufacturer names in published docs.
8. **Handoff.** Before stopping, update `docs/agents/handoff.json` (`python -m foundry handoff update ...`) with what
   changed, blockers and next steps, and record the commit.

## Validation tiers

| tier | scope | when |
|---|---|---|
| 1 | unit and op-contract tests (`foundry test --tier 1`) | every change |
| 2 | small component-integration fixtures (recipes, workflows) | every change touching that component |
| 3 | representative asset / engine-runtime integration (Blender, Three.js, Unreal) | integration milestones |
| 4 | full production benchmarks with high-resolution visual evidence | owner checkpoints |

## Where things are

- `foundry/modeling/` geometry ops, registry, recipes · `foundry/production/` department ops, inventory, fixtures, recipes
- `foundry/agent/` discovery, planner, workflows, CLI, MCP adapter · `foundry/schemas/` JSON schemas
- `skills/` agent skills (classified by `python -m foundry audit-skills`) · `benchmarks/` evidence
- `docs/agents/` compatibility guide, architecture audit, handoff · `docs/regression_backlog.md` open defects
- `docs/production-roadmap.md` current expansion and native evidence gates
