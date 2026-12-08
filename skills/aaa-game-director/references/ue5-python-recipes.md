# Unreal Engine 5 Python recipes

Use a writable UE5 desktop project with **Python Editor Script Plugin** and **Editor Scripting Utilities** enabled. The importer uses the legacy FBX static mesh path so that the authored LOD group and UCX hull are imported together. Use deferred rendering with Lumen-capable project settings. Enable Mesh Distance Fields if the project uses Lumen software ray tracing. [Epic's Python editor setup](https://dev.epicgames.com/documentation/unreal-engine/scripting-the-unreal-editor-using-python) · [Lumen setup](https://dev.epicgames.com/documentation/unreal-engine/lumen-global-illumination-and-reflections-in-unreal-engine)

## Batch import, place, and save

Run from the project workspace in PowerShell. The example locates the newest installed UE5 editor under Epic's default Windows directory and expects exactly one Unreal project file in the current directory.

```powershell
$EditorDir = (Get-ChildItem 'C:/Program Files/Epic Games' -Directory -Filter 'UE_5*' |
  Sort-Object { [version]($_.Name -replace '^UE_', '') } -Descending |
  Select-Object -First 1).FullName
$Project = @(Get-ChildItem -File -Filter '*.uproject')
if ($Project.Count -ne 1) { throw 'Run from the directory containing one .uproject.' }
$Skill = (Resolve-Path '.agents/skills/aaa-game-director').Path
$ImportScript = Join-Path $Skill 'scripts/ue5_headless_import.py'
$env:FOUNDRY_MANIFEST = (Resolve-Path 'workspace/scene_manifest.json').Path
$env:FOUNDRY_UE_ACTION = 'assemble'
& "$EditorDir/Engine/Binaries/Win64/UnrealEditor-Cmd.exe" $Project[0].FullName `
  -run=pythonscript "-script=$ImportScript" -unattended -NullRHI -stdout -FullStdOutLogOutput
```

Use the full path to the project-specific editor if the engine lives elsewhere. On Linux or macOS use the corresponding editor binary and export the same environment variables. For Claude Code, set `$Skill` to its installed `.claude/skills/aaa-game-director` directory if applicable.

`[UE5_ASSEMBLY_OK]` reports the imported assets with their measured extents, LODs, hulls, placements, and traversed checkpoints. Open `/Game/Generated/<project_name>/FoundryMap` after the command exits. Each run refreshes the generated actors by tag. Edit persistent gameplay actors separately and keep their tags distinct.

### Legacy FBX tasks

Set `Interchange.FeatureFlags.Import.FBX 0` before creating the import task. Set `FbxImportUI.mesh_type_to_import` to `FBXIT_STATIC_MESH`. On its `static_mesh_import_data`, enable `import_mesh_lods`, `convert_scene`, `convert_scene_unit`, and `one_convex_hull_per_ucx`. Disable automatic collision and stock FBX material and texture imports. Put the FBX and its `<asset_id>_pbr` directory together in `workspace/exports/<asset_id>/`.

Run an automated `AssetImportTask` with replacement enabled and check `task.get_objects()` for a single `StaticMesh`. Confirm `mesh.get_num_lods()` returns 3 and that the mesh's `body_setup.agg_geom.convex_elems` contains a hull. Compare `mesh.get_bounding_box()` to the declared dimensions after scaling centimeters to meters. [FBX import options](https://dev.epicgames.com/documentation/unreal-engine/fbx-import-options-reference-in-unreal-engine) · [StaticMesh API](https://dev.epicgames.com/documentation/en-us/unreal-engine/python-api/class/StaticMesh)

### Bake maps into reusable Material Instances

Import the texture index from `materials.json`. Mark base color and emission sRGB. Use linear mask compression and sample the red channel for roughness and metallic. Set normal maps to normal compression and flip green to convert the tangent-space convention. Build a master `Material` with a `MaterialExpressionTextureSampleParameter2D` for each default texture and use `MaterialEditingLibrary.connect_material_property` to bind the channel outputs. Recompile and save the master. Create a `MaterialInstanceConstant`, set its parent to the master, call `update_material_instance`, and save it. Assign that instance to mesh slot 0 and edit its overrides in the full editor when producing variants. [Material Editing Library](https://dev.epicgames.com/documentation/en-us/unreal-engine/python-api/class/MaterialEditingLibrary)

### Place mesh actors and light the world

Read `placements` in order. For a validated entry and the corresponding imported mesh and Material Instance, use this transform recipe.

```python
import unreal

def place(placement, mesh, material):
    x, y, z = placement["position"]
    rx, ry, rz = placement["rotation"]
    actors = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
    actor = actors.spawn_actor_from_class(
        unreal.StaticMeshActor, unreal.Vector(100 * x, -100 * y, 100 * z),
        unreal.Rotator(roll=rx, pitch=-ry, yaw=-rz),
    )
    actor.set_actor_scale3d(unreal.Vector(*placement["scale"]))
    component = actor.static_mesh_component
    component.set_static_mesh(mesh)
    component.set_material(0, material)
    component.set_collision_profile_name("BlockAll")
    return actor
```

Create a `SkyAtmosphere`, a movable atmospheric `DirectionalLight`, and a movable `SkyLight` with real-time capture. Set `fog_density` and `fog_inscattering_luminance` on the `ExponentialHeightFogComponent` and enable **Volumetric Fog** (`volumetric_fog = True`, `volumetric_fog_scattering_distribution = 0.55`, `volumetric_fog_extinction_scale = 1.15`). For streetlamp assets (`*lamp*` / `*streetlight*`), spawn movable downward `SpotLight` actors with `volumetric_scattering_intensity = 3.5` and warm sodium-vapor color so physical light cones scatter cleanly through the dusk fog. On street/road `MaterialInstanceConstant` assets, expose and tune `WetnessRoughnessScale` (`0.68`) and `WetSpecular` (`0.80`) so baked asphalt puddle masks produce crisp Lumen reflections. For the unbound `PostProcessVolume`, enable both Lumen overrides, bloom (`bloom_intensity = 0.45`, `bloom_threshold = 0.85`), balanced histogram exposure for dusk/night scenes, subtle film color grading (`color_saturation`, `color_contrast`, `vignette_intensity`), and assign the updated settings struct back to the volume. Save with `LevelEditorSubsystem.save_current_level()`. [PostProcessSettings API](https://dev.epicgames.com/documentation/en-us/unreal-engine/python-api/class/PostProcessSettings)

### Playtest and viewport capture

The assembly pass sweeps a standing capsule through each checkpoint segment using imported simple collision. The map includes a Player Start, ordered checkpoint locations, and a framed camera. Use Play In Editor to check actual gameplay input and the completion condition from the brief.

For high-resolution capture, launch the full editor with rendering enabled and the manifest available in its environment. From PowerShell in the same session used for assembly:

```powershell
$env:FOUNDRY_UE_ACTION = 'capture'
& "$EditorDir/Engine/Binaries/Win64/UnrealEditor.exe" $Project[0].FullName
```

After the editor opens, run this in its Output Log command field if the skill was installed in `.agents/skills/`. Use an absolute script path if the editor has a different working directory.

```text
py .agents/skills/aaa-game-director/scripts/ue5_headless_import.py
```

The script loads the saved map on a Slate tick, pilots the generated camera, requests `AutomationLibrary.take_high_res_screenshot(1920, 1080, ...)`, waits for the task, and copies the PNG out of `Saved/Screenshots`. Require `[UE5_CAPTURE_OK]` and open the resulting `workspace/<project_name>_ue5_playtest.png` for visual inspection. For a persistent full-editor launcher that runs the script from an editor command, set `FOUNDRY_UE_ACTION=assemble_and_capture` to assemble and enqueue capture in one session. [Epic's screenshot automation guide](https://dev.epicgames.com/documentation/unreal-engine/write-editor-tests-with-python-in-unreal-engine) · [Automation Library API](https://dev.epicgames.com/documentation/en-us/unreal-engine/python-api/class/AutomationLibrary)

## Diagnose native failures before retrying

Run the existing resource guard before an editor, renderer, cook or replay. A denied admission is a resource outcome. Once admitted, retain the actual command, context, engine/build, exit, available official log, crash metadata and last confirmed phase. Distinguish OS permission, early engine startup, project initialization, plugin, rendering backend, asset import and runtime failures. Correlate exception, OS status and stack when present. An early exit alone does not establish memory exhaustion. Use the earliest supported failure as the triage point and retain later symptoms separately.

Retry only after a concrete correction or change of conditions, in a supported authorized execution context, under the existing admission and retry budget. Never automatically rewrite registry permissions, elevate the editor, disable security protections or change system policy. Retain original logs, failed captures and crash metadata before another attempt. Leave the native acceptance gate open when Unreal cannot reach the required stage.

In a running editor inspect material slots and assignments on the imported mesh. Use `MaterialEditingLibrary.get_material_property_input_node` and upstream inputs in supported editor versions. Resolve material instance parameters and overrides and inspect texture settings, UV scale and normal import convention. Attach a hash-bound V2.1 material graph receipt for assigned regions. Preserve source and native evidence separately if each is required. [Epic Material Editing Library](https://dev.epicgames.com/documentation/en-us/unreal-engine/python-api/class/MaterialEditingLibrary)

The capsule sweep is assembly evidence. A live movement smoke test is distinct from native completion. For playable route delivery, record ordered actual authored checkpoints, the native input and observed completion, build identity and timing. Bind the runtime observation and screenshots to the current native revision.
