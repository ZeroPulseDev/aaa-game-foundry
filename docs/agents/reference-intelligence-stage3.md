# Stage 3 · Reference-to-game intelligence

The accepted baseline is the Stage 2 implementation `46e776baa4f16bfc30e84b073396c8c31e5d5e1c` and handoff `f69f9d19e22e0f0993105f8608cea9580bc5b7d1`. Stage 3 adds seven executable operations and ten schemas. The inventory has 198 operations, 117 entries and 58 department schemas. [Capability inventory](capability_inventory.md) · [Operation contracts](../modeling_ops.md) · [Schema index](../../foundry/schemas/departments/index.json)

| Operation | Evidence at this checkpoint |
| --- | --- |
| `intel.reconcile` | Attributed observations across thirteen reference categories, explicit source priority and conflicts, pixel-mask extent and symmetry, registered silhouette overlap and temporal landmark displacement. A metric claim requires documented technical evidence or a same-view orthographic scale anchor. |
| `intel.direct` | Versioned creative direction across fourteen fields. A later decision must explicitly supersede the existing approval. |
| `intel.compile` | Cold defaults and warm overrides, six genre profiles, inherited engine and capability qualification, per-component method candidates and rejected routes. An optional playable slice validates its route, controls, mission graph, HUD and initial state offline. |
| `intel.quality_contract` | Six pillars with attributed requirements, authored tolerances, known gaps, and separate required evidence for technical, functional and artistic acceptance. |
| `intel.inspect` | Existing package, animation, navigation and HUD validators detect missing geometry, bad proportions, stand-ins, material and texture gaps, placement, overlaps, unsupported gameplay and UI defects. Receipts must match the current artifact hash. |
| `intel.repair` | Selects a scoped repair and revalidation operation, preserves independent accepted work, removes dependent cache entries from the returned state and records before/after hashes under a fixed attempt budget. |
| `intel.memory` | Stores reference hashes, approved decisions, component descriptions and specification hashes, method and rejection records, evidence hashes, repair history and remaining blockers in a revision-checked project-local file. |

## Reference input and continuity

A vision-capable agent attributes observations to a known reference. A text-only agent can use that structured bundle and continue the production workflow. Purpose, factual observations, inferences, preferences, unknowns and owner-approved assumptions stay distinct. Priority orders candidate claims while conflicts stay visible until a recorded decision. The supplied reference boards guided the categories. The committed fixtures use original synthetic observations and masks.

The deterministic layer measures only supplied binary masks, registered image-space landmarks and axis-aligned calibrated spans. Semantic labels, camera calibration and image registration are supplied by the caller. Time-series distances refer to screen pixels. A perspective view provides no metric scale in this workflow. Hidden parts remain unresolved.

Persist approved direction, references and ledger links with `intel.memory`. Use the current revision as `expected_revision` and keep attachments in `references/private_visual_targets/`. The memory file lives in the ignored `workspace/reference-intelligence/` directory. It stores identifiers and digests for media and evidence. Hash checks establish content integrity and scope. Review authority is supplied by the production participants.

## Offline fixture commands

Run from the repository root with Foundry's Python environment.

```powershell
python -m foundry recipe run foundry/production/recipes/reference_intelligence.json --params examples/reference-intelligence/vehicle.json --report workspace/reference-intelligence/vehicle.report.json
python -m foundry recipe run foundry/production/recipes/reference_intelligence.json --params examples/reference-intelligence/architecture.json --report workspace/reference-intelligence/architecture.report.json
python -m foundry recipe run foundry/production/recipes/reference_intelligence.json --params examples/reference-intelligence/character.json --report workspace/reference-intelligence/character.report.json
python -m foundry recipe run foundry/production/recipes/reference_intelligence.json --params examples/reference-intelligence/game.json --report workspace/reference-intelligence/game.report.json
python -m foundry recipe run foundry/production/recipes/reference_intelligence_repair.json
python -m foundry plan "Explore a pump hall in a browser." --quality frontier --compact
```

| Fixture | Qualified planning evidence |
| --- | --- |
| [Harbour Sprint](../../examples/reference-intelligence/vehicle.json) | Warm Frontier brief for Unreal. Precision surfaces, procedural rolling assembly and subdivision mirrors. A synthetic 2.5 m wheelbase calibrates a 4.0 m side span. The undertray remains unknown. |
| [Copper Gallery](../../examples/reference-intelligence/architecture.json) | Cold production brief for Unity. Repeated structural geometry plus Blender authoring for irregular services. Native import and in-engine traversal remain open. |
| [Dune Surveyor](../../examples/reference-intelligence/character.json) | Warm production brief. Subdivision body, procedural wearable kit, walk-clip and contact review gates. No authored rig or animation fixture is promoted to production quality. |
| [Checkpoint Hall](../../examples/reference-intelligence/game.json) | Warm browser prototype specification with named controls, level grid, objective, progression, HUD, reset and feedback. Five checks validate its specification offline. Browser input and artistic capture remain pending. |

The execution recipe calls `nav.grid_path` and `ui.hud_bind`. A blocked cell initially prevents the entrance-to-beacon route. The replacement opens that cell and produces `[[0,0],[1,0],[2,0]]` at cost 2. The HUD displays `1` before and after repair. Only the route and dependent beacon caches are invalidated. The one-attempt ledger records both inspections. The missing browser interaction receipt remains pending.

## Native fixture commands

Stage 2 native execution remains L1. Inspect the [Stage 2 handoff](native-stage2-handoff.md) for versions, required plugins, permissions, playtest setup and the recorded memory deferral.

```powershell
$ue = python skills/unreal-native-production/scripts/run.py --prepare | ConvertFrom-Json
python skills/unreal-native-production/scripts/run.py --run-job $ue.job --authorize --experimental
$unity = python skills/unity-native-preparation/scripts/run.py --profile urp --prepare | ConvertFrom-Json
```

Run the Unreal command only when the guard can admit the isolated job. When Unity is available, open the generated project under `workspace/native-stage2/$($unity.job)`, assign the matching render pipeline, then run **Foundry → Run Isolated Fixture Checks**. The scoped command-line entry is `-batchmode -quit -projectPath <generated Unity project> -executeMethod FoundryNative.Stage2Editor.RunChecks`.

## Verification and remaining gates

The guarded Tier 1 run passed 451 tests in 48.64 seconds. The final focused run passed 36 tests across Stage 3 and the applicable Stage 1 and Stage 2 native integration files. It includes 13 targeted Tier 2 tests. The measured resource evidence covers offline fixtures only. [Checkpoint evidence](../../benchmarks/v2/reference-intelligence-stage3.json)

Full image registration, 3D reconstruction, hidden geometry, motion capture, native rendering, artistic parity and a finished playable game require further implementation and evidence. The offline clearances use conservative axis-aligned boxes. Texture checks validate region and channel declarations. Actual surface appearance needs capture and review. The frontier profile records a requested target and follows production gates. Native Unreal and Unity compilation, browser acceptance, C++ conformance, external MCP acceptance and Kestrel GT V3 retain their existing status.

The next milestone is to implement the missing browser camera and input interaction for the smallest checkpoint-hall slice, then capture activation, HUD update and reset. Carry one independently sourced reference through the same workflow before assessing visual fidelity. [Cross-agent handoff](handoff.json)
