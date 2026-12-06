# Native Engine Intelligence Stage 2 checkpoint

Base checkpoint `1cd495ef98f9ee3a1bceacc2549e9168b27aa888` and its handoff `2a863027c3e8ac4041afd16ed68c216ea6c14658`. Stage 2 adds nine registry operations, nine versioned schemas, three executable skills and a parameterized Unity/Unreal recipe. The inventory has 113 entries and the registry has 191 operations. [Inventory](capability_inventory.md) · [Contracts](../modeling_ops.md) · [Schema index](../../foundry/schemas/departments/index.json)

| Operation | Evidence at this checkpoint |
| --- | --- |
| `native.compile_asset` | Attributed observations for seven asset categories, per-component route and blockers, explicit unknowns, source rights, separate native finalization. |
| `native.fixture_package` | Deterministic original console with three components, four closed meshes, two UV channels and three PBR materials. |
| `native.package_validate` | Metric dimensions, closed-mesh winding, topology/index checks, hierarchy, collision proxies, LOD order, UVs, material slots and provenance. |
| `native.package_convert` | Right-handed metre source to Unreal centimetres or Unity metres, with winding reversal, transforms and socket round trips. |
| `native.material_bindings` | Linear colors, PBR parameters, native texture assignments, Unreal ORM mapping and Unity roughness-to-smoothness conversion. |
| `native.inspect_quality` | Six-pillar record with offline metrics, conservative clearance/support checks, independent native receipts and reviewed or pending PNG evidence. |
| `native.maturity` | Content-addressed, ordered L0–L7 receipt gates. Evidence integrity and declared scope are checked. Owner and visual approval remain human decisions. |
| `native.prepare_project` | Generated project bundle with pinned prerequisites, exchange assets and reviewed adapter code. |
| `native.unreal_execute` | Isolated, opt-in launcher with an input-integrity gate and guard. Unreal editor execution is deferred. |

## Reproduce offline

```powershell
python -m foundry recipe run foundry/production/recipes/native_inspection_console.json
python skills/reference-asset-compilation/scripts/run.py --input examples/native-stage2/service-entrance-reference.json
$ue = python skills/unreal-native-production/scripts/run.py --prepare | ConvertFrom-Json
$unity = python skills/unity-native-preparation/scripts/run.py --profile urp --prepare | ConvertFrom-Json
```

The warm console example carries a measured housing design, optional method choices and an unresolved mechanism depth. The cold entrance example uses authored appearance notes and a gameplay requirement. The width, wall depth and hidden parts remain open. A vision-capable agent supplies observations when the source is an image. [Entrance brief](../../examples/native-stage2/service-entrance-reference.json)

The console fixture has a 1.20 × 0.46 × 0.80 m housing, a 0.13 m lever travel, an offset emissive signal, two box collision proxies and a service socket. LOD0 has 28 housing triangles and the reduced housing mesh has 16. The two UV projections are for diagnostic coordinate checks and have overlapping islands. GLB geometry and scalar interchange materials pass structural validation. Native texture bindings use the manifest and separate, hash-checked PNGs. [Fixture source](../../foundry/production/native_fixture.py)

## Unreal native gate

Use this scoped command once the resource guard can admit a cold launch. The prepared job stays outside existing Unreal projects.

```powershell
python skills/unreal-native-production/scripts/run.py --run-job $ue.job --authorize --experimental
```

The content-only commandlet exercises glTF import and DynamicMesh-to-StaticMesh construction separately, then checks bounds, material assignments, UV channels, collision, hierarchy, LOD and socket setup, moves the lever and restores it in the editor, and saves the level. Inspect `workspace/native-stage2/<job>/Editor.log` and `NativeEvidence.json` if execution starts. It runs with NullRHI. The checked-in C++ playtest plugin ships disabled in the isolated project. After commandlet qualification, enable the plugin in this project, compile with the matching Unreal toolchain, open `/Game/FoundryNativeFixture/InspectionConsoleMap`, set its GameMode override to `FoundryConsoleGameMode`, enter Play In Editor and press **E** twice. Capture both stops and the actor/collision check. [Epic editor commandlets](https://dev.epicgames.com/documentation/en-us/unreal-engine/scripting-the-unreal-editor-using-python) · [Epic Geometry Script](https://dev.epicgames.com/documentation/unreal-engine/geometry-scripting-reference-in-unreal-engine)

## Unity native gate

The generated project targets Unity 6000.0.25f1 and URP or HDRP 17.0.3. Open it using an authorized Editor installation and assign a pipeline asset that matches the selected profile. Run **Foundry → Run Isolated Fixture Checks**. Confirm the ModelImporter result, direct Mesh API geometry, texture and material assignments, prefab, colliders, LODGroup and native lever check. Open the resulting `InspectionConsole.unity` scene, enter Play Mode, and click the lever twice. For a later approved Windows x64 build, run Unity Editor with `-batchmode -quit -projectPath <generated-folder> -executeMethod FoundryNative.Stage2Editor.BuildFixture`. `FoundryNative.Stage2Editor.RunChecks` is the editor check entry for batch use after configuration. [Unity editor command-line arguments](https://docs.unity3d.com/6000.0/Documentation/Manual/EditorCommandLineArguments.html) · [Unity custom build scripts](https://docs.unity3d.com/6000.0/Documentation/Manual/build-script-build.html)

## Validation and remaining gates

- Tier 1 completed with **421 passes** in 48.53 seconds. Focused native testing completed with **48 passes**, including 10 isolated Tier 2 tests across the existing and new fixture modules. CLI, MCP dispatch, recipe parameters, planner, schema synchronization, inventory and skill audits passed. All 21 changed or added Python files passed syntax compilation.
- The two final bundles total 106,128 bytes before any engine imports. Preparation took 0.193 seconds and the Python process working set at completion was 35.56 MiB. This measures preparation only.
- Unreal 5.8.1 and the four required plugins were found. The guard measured 4.44 GiB free out of 15.93 GiB and deferred against a 4.0 GiB cold-launch estimate plus the 1.5 GiB reserve. The Unreal and Unity editor launch counts were both zero.
- The offline contracts and project preparation have L2 evidence. The native bridges and playtest code have L1 evidence. Native import acceptance, compiled shaders, live user input, editor/runtime captures, measured GPU behavior and artistic approval remain pending.
- Build bridges cover static mesh packages. Non-origin authoring pivots, rig/skin import, animation clips, native physics validation, material layering, clearcoat, transparency, Unity mask repacking, full renderer lighting and broader gameplay/world integration need dedicated adapters or fixtures. Unsupported bindings return explicit gaps. Existing native C++, Tier-3 browser, Unreal compilation, external MCP and Kestrel gates retain their previous state.

The next milestone is to run the guarded Unreal commandlet, qualify its first native receipt, then exercise the two-stop PIE fixture with capture. Repeat that acceptance sequence in Unity when its editor and pipeline are available. After static asset qualification, add a small skinned animation import fixture. [Machine-readable results](../../benchmarks/v2/native-stage2-checkpoint.json) · [Canonical handoff](handoff.json)
