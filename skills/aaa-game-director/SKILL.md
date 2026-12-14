---
name: aaa-game-director
description: Build an original playable 3D game slice for Unreal Engine 5 or WebGL using the v4 AAA World & Atmosphere Architect pipeline — CC0 photoscanned kitbash props, open-source 3D diffusion, weathered parametric architecture, parallax window interiors, wet puddle-masked streets & horizon skylines, catenary cables & neon signage, volumetric atmosphere/FX, visual QA, turntable showcases, and captured playtests.
metadata:
  version: "4.1.0"
---

# AAA Game Director (v4 · AAA World & Atmosphere Architect)

For an existing vehicle or articulated product, use the [vehicle revision workflow](../photoreal-kitbash-director/references/vehicle-revision.md). Distinguish the editable master, runtime export and shape reference. Record mismatches by view, compare clay before surfacing and validate controls after export. For asset-only requests, limit the production stages below to the requested deliverables.

Resolve the directory containing this file as the skill root. Run project commands from the user's project root. Write generated project work under `workspace/`, and resolve each manifest `generator_script` relative to that directory.

Follow states 1 → 2 → 3 → 3.5 → 4 in order. Resume a state only when its input files and previous evidence agree. A changed manifest, generator, or export invalidates the affected approvals. Advance only on the exit conditions below. Keep unrelated project content and user-authored Unreal actors.

## 1. Pre-production

- Keep the user's requested engine. Default to WebGL when no engine is specified. Define a playable start, a short interaction loop, a measurable completion condition, and an initial camera position that shows the intended scale and focal point.
- Route every declared asset through the **Photoreal Hybrid Foundry** decision table before writing any geometry:
  - **CC0 Kitbash (`scripts/kitbash_fetcher.py`)** for everyday/street/interior props (barriers, dumpsters, lights, barrels, plants, furniture) — never hand-code blocky props in `bmesh`.
  - **Open-Source 3D Diffusion (`scripts/ai_3d_bridge.py`)** for unique organic or sculpted hero meshes via local/self-hosted Hunyuan3D-2 or TRELLIS 2.
  - **Trim Sheet + ORM Modular Architecture (`../trim-sheet-and-orm-baker/SKILL.md` + `lib/arch_kit.py --trim-sheet`)** for repeatable modular buildings, walls, cornices, concrete ledges, window mullions, metal beams, louver vents, and curbs — bake **one** shared `2 m × 2 m` trim sheet + packed ORM (`R=AO`, `G=Roughness`, `B=Metallic`) per architectural style and reuse it across every modular building in the level (1 material, 1 draw call, zero redundant per-building texture bakes, low token burn). Never apply trim sheets to unique hero props, vehicles, or organic meshes.
  - **Parametric + AAA Weathering (`lib/arch_kit.py` + `lib/weathering_shader.py` + `parallax-interior-baker`)** for unique bespoke facades or parallax room shells.
  - **World Ground, Curbs & Skyline (`../world-ground-and-road-architect/SKILL.md`)** and **Urban Connectors (`../urban-connector-and-dress/SKILL.md`)** — **never ship a floating diorama on a flat untextured floor plane or an empty horizon void**.
  - See [Photoreal Kitbash Director](../photoreal-kitbash-director/SKILL.md) for the complete routing rules.
- Read the technical art limits and the schema. Author the full `workspace/scene_manifest.json` and the referenced generator scripts. Use lowercase snake_case IDs. Record positions in right-handed Z-up meters, rotation as XYZ Euler degrees applied X then Y then Z to column vectors, and positive local-axis scales. Use `color_palette[0]` for the reference ground and the final color for browser checkpoints. [Quality bar](references/aaa-quality-bar.md) · [Schema](references/manifest-schema.json)
- Run `python "$SKILL_ROOT/scripts/validate_manifest.py" workspace/scene_manifest.json --check-generators`. Exit on `[MANIFEST_OK]` with process status 0. Fix validation errors before launching Blender.

## 2. Headless Blender Asset Factory

**Photoreal Hybrid & Low-Token mode is the default.** Never construct real-world props out of raw `bmesh` cubes or cylinders. Prefer:

1. **CC0 3D Kitbash (`scripts/kitbash_fetcher.py`)**:
   - Search and download real photoscanned CC0 models from Poly Haven into `.cache/models/<asset_id>/`:
     ```sh
     python "$SKILL_ROOT/scripts/kitbash_fetcher.py" --search "concrete barrier" --limit 5
     python "$SKILL_ROOT/scripts/kitbash_fetcher.py" --fetch concrete_road_barrier --res 2k
     ```
   - Place models inside Blender generator scripts with `import_kitbash_asset(asset_id, location, rotation, scale, res="2k", apply_weathering=True)`.

2. **AAA Weathering Shader (`lib/weathering_shader.py`) & Parametric Architecture (`lib/arch_kit.py`, `lib/hard_surface.py`, `scripts/pbr_fetcher.py`)**:
   - Use `build_building(**config)`, `add_weighted_bevel(obj, width=0.012, segments=2)`, `boolean_cut(target, cutter)`, `apply_pbr_material(obj, "concrete_floor_worn_001", real_world_scale_m=2.0)`, and `apply_weathering(material, preset="concrete")`.
   - `ZP_AAA_Weathering` wraps any Principled BSDF PBR material with triplanar/box-mapped 2K–4K breakup & rain streaks, 0.45 m crevice AO grime (roughness 0.85–0.95), a Z = 0.0–1.2 m noise-modulated ground dampness gradient, and localized convex edge wear.

3. **Open-Source 3D Diffusion Bridge (`scripts/ai_3d_bridge.py`)**:
   - For bespoke sculpted or organic hero props, generate via a local/self-hosted Hunyuan3D-2 (`--provider hunyuan3d --endpoint http://localhost:8080`) or TRELLIS 2 (`--provider trellis2`) server. The bridge automatically pipes the returned `.glb` through `blender_factory.py` for metric scaling, Z=0 grounding, LOD0–LOD2, and `UCX_` convex collision.

4. **Parallax Window Interiors (`parallax-interior-baker`)**:
   - For facades with visible interiors, bake a preset room or calibrated 360° photo, inspect the two-angle window QA, then pass the bundle JSON to `arch_kit.py --parallax-interiors`. [Parallax workflow](../parallax-interior-baker/SKILL.md)

5. **Shared Architectural Trim Sheets & ORM Packing (`trim-sheet-and-orm-baker`)**:
   - **Low-token rule for multi-building levels**: Instead of baking redundant unique 4K atlases for every modular building, bake **one** shared `2 m × 2 m` trim sheet per architectural style (`urban_concrete`, `industrial_scifi`, or `brick_historic`) with `../trim-sheet-and-orm-baker/scripts/bake_trim_sheet.py`, inspect its single `1024×1024` 2×2 `<preset>_trim_qa.png` sheet (1 vision call for the entire district), and pass `--trim-sheet <dir>` to `lib/arch_kit.py`:
     ```sh
     blender --background --python-exit-code 1 --python skills/trim-sheet-and-orm-baker/scripts/bake_trim_sheet.py -- --preset urban_concrete --res 2048 --out workspace/trims/urban_concrete
     blender --background --python-exit-code 1 --python skills/aaa-game-director/lib/arch_kit.py -- --config workspace/building_a.json --trim-sheet workspace/trims/urban_concrete --out workspace/exports/building_a/building_a.glb
     ```
   - Exterior walls, cornices, window frames, parapet trim, and louver vents map directly onto the shared ORM material (`R=AO`, `G=Roughness`, `B=Metallic`) at locked texel density (`10.24 px/cm` at 4K / `5.12 px/cm` at 2K) with 8×4 wall subdivisions and `Col` vertex-color ground dampness/wear blending. Keep unique hero props, vehicles, and organic meshes on Kitbash / Diffusion / unique bakes. [Trim sheet workflow](../trim-sheet-and-orm-baker/SKILL.md)

Build assets in manifest order through `blender_factory.py` at `--tex-res 1k` for visual iteration:

```sh
blender --background --python-exit-code 1 --python "$SKILL_ROOT/scripts/blender_factory.py" -- --script "$GENERATOR" --out "workspace/staging/$ASSET/$TRY/$ASSET.$EXT" --asset-name "$ASSET" --lods 3 --collision convex --tri-budget "$BUDGET" --dimensions "$X" "$Y" "$Z" --tex-res 1k
```

Exit for the asset when the process returns 0, `[FACTORY_OK]` reports three LODs and a hull, and the staged package exists.

## 3. Mandatory Visual QA Gate & Turntable Showcase

For **hero assets** (buildings, vehicles, creatures, key landmarks), render the full 4-view diagnostic contact sheet:

```sh
blender --background --python-exit-code 1 --python "$SKILL_ROOT/scripts/visual_qa_sheet.py" -- --input "workspace/staging/$ASSET/$TRY/$ASSET.$EXT" --out "workspace/qa/${ASSET}_${TRY}_qa.png" --expected-lods 3 --require-collision
```

For **supporting/kitbash props**, use low-token **`--batch` mode** to stitch up to 4 prop thumbnails into a single `1024x1024` QA sheet (1 vision call per batch of 4 props instead of 4):

```sh
blender --background --python-exit-code 1 --python "$SKILL_ROOT/scripts/visual_qa_sheet.py" -- --batch prop1.glb prop2.glb prop3.glb prop4.glb --out "workspace/qa/props_batch_qa.png" --expected-lods 3 --require-collision
```

- Require process status 0 and `[VISUAL_QA_OK]` (or `[VISUAL_QA_BATCH_OK]`). Open the actual PNG using vision. Inspect hero PBR for silhouette, weathering grime, crevice AO, ground contact dampness, and shading; side elevation for contact with Z=0; top view for footprint; and wireframe for topology. Reject flat/clean "Robloxy" primitives or scrambled UVs.
- After the 1K candidate passes, rebuild final hero assets at `--tex-res 4k` (and supporting props at `2k`–`4k`), verify the final QA sheet, record SHA-256 hashes, and copy approved exports to `workspace/exports/<asset_id>/`.
- Render a 72-frame 360° dark-studio AgX `.mp4` turntable for hero assets via `scripts/render_turntable.py`.

## 3.5. Mandatory World Ground, Skyline & Urban Connectors

**Hard rule: NEVER leave a scene floating on a flat untextured plane or open void.** Before Phase 4 engine assembly, build, QA, and export the world grounding and urban dressing layers using the two standalone world skills:

1. **World Ground & Road Architect** ([SKILL.md](../world-ground-and-road-architect/SKILL.md)):
   - Run `../world-ground-and-road-architect/scripts/build_street_ground.py` to generate:
     - **Wet Asphalt Road Deck** with cached Poly Haven asphalt PBR textures + noise-driven puddle mask (`Roughness: 0.03–0.08` in puddles, `0.35–0.65` damp asphalt) and flush cast-iron manhole covers.
     - **Raised 0.15 m Sidewalks & 2-Segment Beveled Curbs** with expansion joints, damp curb-to-wall grime strips, and recessed metal curb storm drains flanking the road right up to building footprints.
     - **Horizon Skyline Framing** (`40–90 m` outside playable bounds) of dark low-poly silhouette towers with sparse faint emissive window strips so cameras never see an empty void.
2. **Urban Connector & Dress** ([SKILL.md](../urban-connector-and-dress/SKILL.md)):
   - Run `../urban-connector-and-dress/scripts/build_urban_connectors.py --manifest workspace/scene_manifest.json` to read building bounds and streetlamp coordinates and generate:
     - **Catenary Overhead Cables** spanning across opposing rooftops and utility poles using hyperbolic cosine sag curves.
     - **Perpendicular Emissive Neon Wall Signage** mounted on weathered steel brackets so colored glow reflects into the wet puddles below.
     - **Flush Street Manholes & Curb Seam Grime**.

Validate the updated manifest (`validate_manifest.py --check-generators`), bake all world/connector modules through `blender_factory.py` (keeping road decks at `Z = 0.0 m`, flanking sidewalks clear of the walkable central lane, aerial connectors above `Z >= 3.2 m`, and skyline clusters `45–75 m` outside playable bounds), and copy approved `.glb` / `.fbx` packages into `workspace/exports/`.

## 4. Cinematic Atmosphere, GPU VFX, Gameplay Physics/Audio, Engine Assembly & Automated Playtest

Apply [Cinematic Atmosphere & FX](../cinematic-atmosphere-and-fx/SKILL.md), [AAA VFX Foundry](../aaa-vfx-foundry/SKILL.md), and [Gameplay Physics & Audio](../gameplay-physics-and-audio/SKILL.md) automatically through the engine builders. Declare up to 4 budgeted GPU environmental emitter types (`steam_vent`, `electric_sparks`, `puddle_ripples`, `ambient_dust_mist`) in `workspace/scene_manifest.json` under `vfx_emitters[]` and set `gameplay_loop.mode` (`first_person` or `arcade_vehicle`) so WebGL and UE5 spawn identical VFX, physics, and spatial audio from one manifest:

- For animated characters or vehicles, use `scripts/auto_rig.py` on the unrigged source scene as a separate skeletal asset path.
- **WebGL (`scripts/webgl_scaffold.py`)**: Run `python "$SKILL_ROOT/scripts/webgl_scaffold.py" --manifest workspace/scene_manifest.json`. The scaffold automatically bakes procedural VFX flipbooks/masks via `../aaa-vfx-foundry/scripts/vfx_texture_baker.py`, injects `AAAVfxSystem` (1 draw call per emitter type, manhole/HVAC steam plumes, bouncing neon electric sparks, rain-synced puddle ripples, `VFX: On / Off` HUD toggle, plus `triggerImpactBurst` / `triggerCameraShake`), injects `GameplayPhysicsController` (static `UCX_` world collisions, knockable dynamic props with gravity/bounce/tumble, dual `first_person` + `arcade_vehicle` modes, Sprint FOV kick `75° → 82°`, jump, head-bob, and `E`/Left-Click kinetic push), injects `SpatialAudioEngine` (zero-asset Web Audio API pink-noise rain/wind, 3D HRTF 60/120 Hz neon transformer hum, wet footsteps, metallic/concrete knockover SFX, `Audio: On / Off` toggle), and injects `FoundryGameLoop` (animated checkpoint beacon, `0/3` counter, live timer, completion summary with `Replay`), alongside Three.js `EffectComposer` + `UnrealBloomPass` + `OutputPass` (`ACESFilmicToneMapping`), dusk PMREM environment, volumetric streetlamp cones, and GPU rain. Run `npm install`, `npm run build`, and `npm run preview`, open `?playtest=1`, verify `Route complete`, dynamic prop knockover, smooth 60 FPS, zero browser console errors, WASD/Sprint/Jump/Push/Rain/VFX/Audio controls, and capture the viewport PNG.
- **UE5 (`scripts/ue5_headless_import.py`)**: Run `FOUNDRY_UE_ACTION=assemble` in `UnrealEditor-Cmd.exe` and require `[UE5_ASSEMBLY_OK]` and a passing `workspace/ue5_playtest.json`. The importer automatically enables Chaos `SimulatePhysics` with realistic mass/damping on dynamic props (`barrel`, `crate`, `trash`, `cone`) while keeping buildings/road/curbs static with `UCX_` convex collision, spawns `PlayerStart`, places tagged `AmbientSound` / spatial MetaSound anchors at neon signs and alley center, enables Volumetric Fog on `ExponentialHeightFog`, spawns downward streetlamp `SpotLight`s with `VolumetricScatteringIntensity`, spawns configured Niagara / tagged VFX emitter actors + neon spark flicker drivers + `CameraShakeBase` preset references from `vfx_emitters[]`, exposes wet puddle roughness parameters (`WetnessRoughnessScale`, `WetSpecular`) on street Material Instances, and configures `PostProcessVolume` Lumen + Bloom + Exposure + dusk color grading. Capture the 1920×1080 full-editor viewport PNG (`[UE5_CAPTURE_OK]`) and inspect with vision. [UE5 Python recipes](references/ue5-python-recipes.md) · [UE5.8 Niagara recipes](../aaa-vfx-foundry/references/ue5-niagara-recipes.md) · [UE5.8 Gameplay & MetaSounds recipes](../gameplay-physics-and-audio/references/ue5-gameplay-recipes.md)
- Write `workspace/visual_signoff.md` with approved asset sheets, hashes, playtest telemetry, captures, and findings.
