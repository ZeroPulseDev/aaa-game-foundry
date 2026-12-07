# Stage 4 · Reference-driven production

Stage 4 preserves the accepted Stage 3 implementation `7d47fe82d6337f1fd3bc628e86d4265f880dca28` and handoff `f3d42796cc729315cbe027af017238d7a7a6d098`. There are now 209 operations, 124 capability entries and 63 department schemas. [Inventory](capability_inventory.md) · [Registered contracts](../modeling_ops.md) · [Schema index](../../foundry/schemas/departments/index.json)

## Build the service module

Run from the repository root with the Foundry Python environment.

```powershell
python -m foundry recipe run foundry/production/recipes/reference_asset_execution.json --params examples/stage4-service/sluice07.json
```

The recipe prints the content-addressed directory under `workspace/stage4-assets/`. It contains the self-contained `asset.gltf`, the metric `package.json` with hierarchy, pivots, attachment sockets, collision policy and slider interaction, the source PNG maps and `review.png`. The image in the repository is a low-resolution CPU render of the produced asset using its actual base-color and roughness maps. Normal mapping, native materials and artistic fidelity have separate acceptance gates. [Reference and construction inputs](../../examples/stage4-service/sluice07.json) · [Rendered asset](../../benchmarks/v2/stage4-sluice-service.png)

Sluice 07 is an original, license-clear industrial control module. An attributed 1.12 m dimension drives the primary mounting plate. The secondary front panel has a beveled instrument recess that changes the actual mesh. The guard tube, four hex-head fasteners, guide rail and stop supply tertiary details. The authored enamel tint uses a neutralized base-color texture with physical repeat units and embedded normal and ORM maps. The specification omits one sub-pixel cosmetic mark under its stated screen-size rule. At runtime, the documented 0.29 m slider moves between rest and end bounds with zero intersections against its declared stop in the offline swept-AABB check.

The deliberately incomplete build failed the upper-right fastener requirement. The Stage 3 inspector selected the affected component before rebuilding. The final build constructed one mesh and reused 14 identical source meshes. The repair receipt verifies unchanged hierarchy, transforms and material data outside the repair. The export contains 15 closed meshes, 1,032 triangles, nine materials, nine validated embedded PNGs and three attachment sockets.

## Executable capabilities

| Operations | Implementation and scope |
| --- | --- |
| `production.part`, `production.aperture_check` | Metric closed mesh construction for bevel blocks, panels, apertures, recesses, hex fasteners, routed tubes and continuous stairs. An axial envelope test clips the actual panel triangles. It distinguishes a through-opening from a blind recess. |
| `production.build_asset`, `production.repair_asset`, `production.export_asset` | Execute attributed procedural nodes from the Stage 3 plan, resolve explicit metric references, order assembly dependencies, assign surface regions, preserve cache receipts, verify authored detail and export glTF. Unsupported methods are reported in the build receipt. Unity and Unreal material mapping diagnostics accompany the portable package. |
| `production.bind_weights`, `production.import_clip`, `production.retarget_contacts` | Reference skin weights for supplied rest meshes and permitted joints, landmark checks, sampled glTF translation and rotation import, retargeted contact drift and joint-limit measurements. Facial channel values are an offline contract. |
| `production.first_person`, `production.gameplay_events`, `production.npc_perception` | First-person movement, view and collision in Python and JavaScript. The event reference covers inventory, equipment, contact events, health reactions and mission progress. NPC sight uses a grid, a facing cone and bounded alert/investigate transitions. |

The operations use the existing registry, CLI, recipe runner, MCP adapter and planner. The planner exposes `production_asset_execution` and an explicit `first_person_reference` node. The production first-person camera capability remains open. Offline operations have L2 evidence. The Checkpoint Hall browser bridge has L1 evidence and the Unity and Unreal bridges retain L1.

## Checkpoint Hall and native reproduction

The Hall browser page uses the existing brief and real browser-delivered keyboard events. Python and JavaScript agree on reference movement, walls, facing, activation and reset. In the one admitted browser attempt Chromium started and advertised a local DevTools endpoint. The Node driver timed out connecting to it before sending input or capturing a frame. The retained driver failure is recorded in the checkpoint evidence. Schedule a fresh guarded run for the next acceptance milestone.

```powershell
python -m foundry.benchmarks.checkpoint_hall
python -m http.server 8090 --bind 127.0.0.1
```

The second command serves the repository for a manual playtest at `http://127.0.0.1:8090/runtime/threejs/checkpoint-hall/`. Use **WASD** or the arrow keys, **E** to activate the beacon, and **R** to reset. A successful guarded run writes three genuine PNG captures and an input and state receipt under `workspace/checkpoint-hall/`.

```powershell
$ue = python skills/unreal-native-production/scripts/run.py --prepare | ConvertFrom-Json
python skills/unreal-native-production/scripts/run.py --run-job $ue.job --authorize --experimental
$unity = python skills/unity-native-preparation/scripts/run.py --profile urp --prepare | ConvertFrom-Json
```

Unreal 5.8.1 was present. Its guard saw 5.10 GiB free against 5.50 GiB required and deferred before launch. Unity was unavailable and no native editor was launched. Use the [Stage 2 handoff](native-stage2-handoff.md) for the scoped editor build and playtest command sequence when resources permit.

## Verification and remaining work

- The final guarded Tier 1 run passed 479 tests in 50.40 seconds. The targeted set passed 64 tests. It included three new Tier 2 tests for glTF delivery and repair, JavaScript/Python agreement, and unavailable component handling. Syntax checks covered 17 Python files and the three browser modules.
- The final construction, repair, glTF write and CPU preview took 1.081 seconds. Python's working set at completion was 44.66 MiB. The output bundle occupied 342,773 bytes. Texture storage figures are estimates and no GPU memory was measured.
- [Batch 5 evidence](../../benchmarks/graphics/batch5-evidence.json) retains exact PNG decoding integrity and the prior software WebGL2 material, wetness and streaming checks. Hardware GPU measurement, WebGPU acceptance and advanced material graphs retain their earlier gates.
- The bridge currently executes the procedural route. Precision surface, subdivision, Blender and native construction through this bridge need new adapters. Additional authored LODs, decals, layered surface shaders, full collision and navigation integration, and native runtime interaction acceptance remain pending. The aperture check covers straight local traversal.
- Weighting and deformation are engineering reference methods. Character realism, clothing collision and simulation, facial deformation, contact locking and cinematic motion remain open. Gameplay combat combinations, native NPC trees and a live browser playtest remain open. Kestrel GT V3 and the previous C++, native and external MCP gates retain their status.

[Machine-readable evidence](../../benchmarks/v2/stage4-production-checkpoint.json) · [Cross-agent handoff](handoff.json)
