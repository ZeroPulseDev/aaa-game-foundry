# Stage 5 · Asset fidelity engineering

The checkpoint builds two original assemblies through one parameterized recipe. Tideway Union uses flanged stock, a compressible gasket profile, a visible helical fitting, socket screws, hex bolts and a translating release pin. Vane Service Insert uses a true offset throat, different roll radii at the four corners, four tilted vanes, recessed fastener drives and a translating latch. Both bundles contain embedded PBR maps, face material regions, metric transforms, a socket, collision policies and an offline clearance result. The descriptions are original authored fixture observations. Physical reflectance and unseen construction are recorded as assumptions where applicable.

The Stage 4 Sluice 07 baseline retains its original receipt, fixture and render. Its accepted scope is offline construction and localized repair. Stage 5 has separate evidence. The CPU previews expose repetitive chart wear and simplified material lighting. These remain open artistic limitations. [Stage 4 handoff](stage4-production-handoff.md) · [Stage 5 assemblies](../../benchmarks/v2/stage5-assemblies.png) · [Controlled edge comparison](../../benchmarks/v2/stage5-edge-comparison.png)

## Run the fixture

From the repository root with the existing Python 3.11+ Foundry environment and optional Pillow for PNG previews:

```powershell
$env:PYTHONPATH = '.'
python -m foundry recipe run foundry/production/recipes/asset_fidelity.json --params examples/stage5-fidelity/louver.json
python -m foundry.benchmarks.stage5_fidelity union
python -m foundry.benchmarks.stage5_fidelity louver
python -m pytest -q tests/test_stage5_fidelity.py tests/test_stage5_integration.py
```

The recipe validates delivery without writing by default. The guarded benchmark writes each content-addressed bundle under `workspace/stage5-assets/` and prints its exact path and hashes. Open `review.png` for the CPU preview. Use `asset.gltf` for asset interchange and `package.json` for source geometry, physical texture periods, assembly hierarchy, pivots, material definitions, collision contracts and interaction travel. A sibling diagnostics folder holds actual projected PNGs. With the louver fixture it also holds a matched rendering of the Stage 4 single chamfer and Stage 5 rolled stock.

## Operation map

| Operation | Executed scope |
| --- | --- |
| `fidelity.profile` | Viewing, detail, texture, geometry and review constraints for engineering, background, standard, hero and frontier targets |
| `fidelity.plan`, `fidelity.build`, `fidelity.inspect` | Separate primary/secondary/tertiary, microdetail and runtime requirements, resolve attributed routes, reuse component receipts and verify the executed output |
| `fidelity.part` | Variable-radius corner rolls, through openings and recesses, flange, hand-authored subdivision cage, recessed socket screw, hex bolt, washer, gasket, threaded fitting and hinge barrel |
| `fidelity.material_region`, `fidelity.layer_surface`, `fidelity.surfaces` | Independent reference material regions and physical texel repeat, ordered substrate exposure, manufacturing marks, wear, cavity, dirt, oxidation, decals, scratches and wetness mapped offline to base-color, normal and ORM |
| `fidelity.project`, `fidelity.lods` | Local +Z depth/coverage, planar normal and categorical material-ID raster, texel-density estimate and coarser analytic stock reconstruction checked against aligned silhouettes and dimensions |
| `fidelity.native_preflight` | Existing Unreal and Unity interchange dependencies, transformed dimensions and material mappings, with explicit backend work remaining |

Use `python -m foundry ops --query fidelity.` for compact discovery and `python -m foundry op fidelity.part` for a standalone example and structured errors. The same names are callable through recipes and MCP. A warm brief can request planner feature `asset_fidelity` to expose this offline capability. Its presence leaves the production rendering and artistic gates independent. The new request and receipt schemas have versioned identifiers under `foundry/schemas/departments/`.

| Profile | Near / far | Detail floor at a 720px reference view | Intended review |
| --- | ---: | ---: | --- |
| Engineering | 3 / 6 m | 24 px | Explicit prototype and engineering check |
| Background | 8 / 28 m | 18 px | Silhouette and distance check |
| Standard | 2.2 / 14 m | 12 px | Gameplay view and close review |
| Hero | 0.75 / 10 m | 8 px | Reference-led turntable and runtime |
| Frontier | 0.35 / 8 m | 5 px | Independent reference and target runtime |

Profiles carry LOD, per-asset triangle and texture targets. The offline bridge caps this checkpoint at 20,000 triangles per asset and the CPU layer composer at 128 px per region. The fixtures use 48 px maps. Declared required geometry runs at the selected detail, while optional subpixel surface details can be routed into texture work with explicit follow-through. Supplied subdivision cages retain named landmarks, control creases and face regions. Skin-weight and animation support retain their earlier scope. Clearance evidence is swept AABB over the declared obstacles.

## Verification and limits

The machine-readable checkpoint records test counts, tool timings and process memory measurements, projected coverage and LOD silhouette overlap, artifact hashes and scratch paths. Texture memory is an estimate. The assembler reuses unchanged geometry after an individual vane edit and retains all three texture-region receipts. The UI, environment and motion pillars still need applicable runtime and artistic evidence.

- CPU diagnostic profiles render geometry, base color, roughness and metallic variation. Actual normal maps are baked and embedded. Reference-quality lighting, normal-map rendering, physical texture seam alignment, true multilayer engine shaders, geometry-derived ambient occlusion, close-up weathering and independent visual agreement remain open. The matched edge comparison isolates geometry and smooth corner shading.
- The planar bake only sees the highest +Z surfaces in a specified chart. General cage-assisted baking, advanced ray AO, texture projection across arbitrary UV seams, arbitrary mesh retopology, and target-engine LOD registration remain open. The measured LOD reduction applies to each fixture's main part and one aligned silhouette.
- Mechanical outputs cover representative profiles. They need further mounting, articulation, fit, production manufacturing tolerances and physically accurate material work before use as certified parts. Architectural vanes validate as static assembly parts. Only the named latch and pin have clearance-tested translation.
- Unreal and Unity remain L1. Native preflight checks supplied version and plugin/package data and reports conversion and shader gaps. It does not execute an editor. No native renderer or hardware GPU was used. The prior Checkpoint Hall Chromium attempt timed out before keyboard input and capture. No retry was made on the same transport. Preserve the earlier C++, Tier 3 browser, compiled Unreal, external MCP and Kestrel GT V3 gates.

```powershell
python -m foundry.benchmarks.checkpoint_hall
$ue = python skills/unreal-native-production/scripts/run.py --prepare | ConvertFrom-Json
python skills/unreal-native-production/scripts/run.py --run-job $ue.job --authorize --experimental
$unity = python skills/unity-native-preparation/scripts/run.py --profile urp --prepare | ConvertFrom-Json
```

Use the native commands for the existing isolated console fixtures after the configured guards pass. Unity editor execution requires a compatible installation. [Native reproduction and evidence gates](native-stage2-handoff.md) · [Checkpoint Hall input and capture sequence](stage4-production-handoff.md) · [Machine-readable Stage 5 evidence](../../benchmarks/v2/stage5-fidelity-checkpoint.json)
