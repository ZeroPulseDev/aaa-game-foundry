# AAA Game Foundry

**Go from a one-line game brief to a playable, physics-driven 3D game slice for Unreal Engine 5.8 and WebGL with a complete visual QA trail and zero external Python `pip` dependencies.**

## Modular 8-Skill Architecture (+ Core Director)

`aaa-game-director` orchestrates **8 standalone specialist skills** across asset creation, modular world grounding, lighting/atmosphere, GPU VFX, and interactive gameplay:

| # | Skill | Pipeline Role | Key Capabilities |
| --- | --- | --- | --- |
| **Core** | [`aaa-game-director`](skills/aaa-game-director/SKILL.md) | **End-to-End Orchestrator & Asset Factory** | Manifest contract (`scene_manifest.json`), headless Blender LOD0–LOD2 + `UCX_` convex collision baker, `ZP_AAA_Weathering` shader injector, 2×2 & `--batch` visual QA sheets, 360° MP4 turntables, and UE5 / WebGL builders |
| **1** | [`photoreal-kitbash-director`](skills/photoreal-kitbash-director/SKILL.md) | **Hybrid Asset Router** | Routes props to CC0 Poly Haven scans (`kitbash_fetcher.py`), unique organic/sculpted heroes to local Hunyuan3D-2 / TRELLIS 2 (`ai_3d_bridge.py`), and repeatable shells to parametric `arch_kit.py` — banning blocky `bmesh` props |
| **2** | [`parallax-interior-baker`](skills/parallax-interior-baker/SKILL.md) | **2-Triangle Interior Depth** | Bakes 3D rooms or calibrated 360° panoramas into cubemaps + 2-triangle parallax windows with per-window seed variation for Blender, UE5 (`InteriorCubemap`), and Three.js |
| **3** | [`trim-sheet-and-orm-baker`](skills/trim-sheet-and-orm-baker/SKILL.md) | **Modular Trim Sheets & ORM Packing** | Headless Cycles `2 m × 2 m` 6-strip 45°-beveled trim baker + zero-dep ORM packer (`R=AO`, `G=Roughness`, `B=Metallic`), locked texel density (`10.24 px/cm` @ 4K / `5.12 px/cm` @ 2K), `8×4` wall subdivisions, and `Col` vertex-color grime blending (`arch_kit.py --trim-sheet`, 1 material draw call) |
| **4** | [`world-ground-and-road-architect`](skills/world-ground-and-road-architect/SKILL.md) | **Grounded World & Skyline** | Puddle-masked wet asphalt road decks (`Roughness 0.03–0.08` in puddles), `0.15 m` raised beveled sidewalks with curbs & storm drains, and distant horizon skyline + flank silhouettes so scenes never float on a gray void |
| **5** | [`urban-connector-and-dress`](skills/urban-connector-and-dress/SKILL.md) | **Aerial & Street Dressing** | Reads building bounds & streetlamps from the manifest to generate hyperbolic-cosine sagging catenary cables, perpendicular emissive neon wall signage, flush manholes, and curb seam grime |
| **6** | [`cinematic-atmosphere-and-fx`](skills/cinematic-atmosphere-and-fx/SKILL.md) | **Atmosphere & Post-Processing** | UE5.8 Lumen + Volumetric Fog + movable streetlamp spotlights + dusk color grading; Three.js `EffectComposer` + `UnrealBloomPass` + ACESFilmic + PMREM reflections + volumetric light cones + GPU instanced rain |
| **7** | [`aaa-vfx-foundry`](skills/aaa-vfx-foundry/SKILL.md) | **Budgeted GPU VFX** | Pure-Python procedural flipbook/mask baker (`soft_smoke_4x4`, `spark_streak`, `ripple_ring`, `lens_flare_soft`), manifest-driven `vfx_emitters[]` (max 4 types/block, 1 draw call/type: manhole steam, bouncing neon sparks, rain-synced puddle ripples, ambient mist/halos), reactive `triggerImpactBurst` + `triggerCameraShake`, and UE5.8 Niagara stacks |
| **8** | [`gameplay-physics-and-audio`](skills/gameplay-physics-and-audio/SKILL.md) | **Playable Physics, Spatial Audio & Loop** | Physics-first static `UCX_` collisions + knockable dynamic rigid-body props (`barrel`, `crate`, `trash`), dual `first_person` (WASD + PointerLock/Orbit + Sprint FOV kick `75°→82°` + Jump + Head-Bob + `E`/Click Push) & `arcade_vehicle` controllers, zero-asset procedural 3D HRTF Web Audio & UE5 MetaSounds (`Audio: On/Off`), and checkpoint/timer/Replay HUD |

## v5–v7 · Trim Sheets, GPU VFX & Playable Physics/Audio

- **Trim Sheet & ORM Baker (`skills/trim-sheet-and-orm-baker/`)**: Bake one shared `2 m × 2 m` trim sheet (`urban_concrete`, `industrial_scifi`, or `brick_historic`) via `scripts/bake_trim_sheet.py` and pass `--trim-sheet <dir>` to `arch_kit.py` so entire city blocks share **1 material draw call** with locked texel density, crisp 45° normal bevels, and `Col` vertex-color ground dampness/wear.
- **AAA VFX Foundry (`skills/aaa-vfx-foundry/`)**: Declare `vfx_emitters[]` once in `scene_manifest.json` to spawn identical GPU steam plumes, bouncing velocity-stretched neon sparks, rain-synced puddle ripples, and atmospheric mist/halos across WebGL (`AAAVfxSystem`, `VFX: On / Off`) and UE5.8 Niagara (`ue5_headless_import.py`).
- **Gameplay Physics & Spatial Audio (`skills/gameplay-physics-and-audio/`)**: Turns every build into an immediately playable game slice with knockable physics props wired to impact sparks + camera micro-shake + 3D metallic/concrete clang SFX, procedural pink-noise rain/wind, 3D HRTF 60/120 Hz neon transformer hum, wet footsteps, `Audio: On / Off`, and a live `0/3` checkpoint timer + `Replay` loop.

## v4 · AAA World & Atmosphere Architect

Eliminate the "floating diorama on a flat gray void" look across both WebGL and Unreal Engine 5 with three new standalone skills wired as mandatory **Phase 3.5** and **Phase 4** stages in `aaa-game-director`:

1. **World Ground & Road Architect (`skills/world-ground-and-road-architect/`)** — never ships a flat untextured floor plane. `scripts/build_street_ground.py` generates a wet puddle-masked 2K/4K Poly Haven asphalt road deck (`Roughness: 0.03–0.08` in puddles, `0.35–0.65` damp asphalt), `0.15 m` raised concrete sidewalks with 2-segment beveled granite curbs, expansion joints, and recessed metal curb storm drains, plus distant dark low-poly skyline silhouette towers (`40–90 m` out) with sparse emissive window strips.
2. **Urban Connector & Dress (`skills/urban-connector-and-dress/`)** — `scripts/build_urban_connectors.py` reads `scene_manifest.json` building bounding boxes and streetlamp coordinates to generate hyperbolic-cosine sagging catenary overhead cable bundles, perpendicular weathered-iron emissive neon wall signage casting colored reflections onto the wet street, flush cast-iron manholes, and curb-to-wall damp grime strips.
3. **Cinematic Atmosphere & FX (`skills/cinematic-atmosphere-and-fx/`)** — upgrades both runtime engines:
   - **WebGL (`webgl_scaffold.py`)**: Three.js `EffectComposer` + `RenderPass` + restrained `UnrealBloomPass` + `OutputPass` (`ACESFilmicToneMapping`), procedural dusk/night PMREM environment map for reflective wet puddles, soft additive volumetric light cones beneath every streetlamp, a 60 FPS GPU instanced rain streak particle system with a HUD toggle, and horizon-blending `FogExp2` + gradient sky dome.
   - **UE5 (`ue5_headless_import.py`)**: Volumetric Fog enabled on `ExponentialHeightFog`, movable streetlamp `SpotLight`s with `VolumetricScatteringIntensity`, wet puddle `WetnessRoughnessScale` / `WetSpecular` parameters on street Material Instances, and `PostProcessVolume` Lumen + Bloom + Exposure + filmic dusk color grading.

## v3 · Photoreal Hybrid Foundry

Upgrade lightweight coding agents from clean primitives to gritty, photorealistic AAA game assets by combining four production modules:

1. **Photoscanned CC0 3D Kitbash Fetcher (`skills/aaa-game-director/scripts/kitbash_fetcher.py`)** — search and cache real Poly Haven CC0 3D models (`.gltf`/`.glb` + 2K/4K textures) into `.cache/models/<asset_id>/` and drop them into Blender generators via `import_kitbash_asset(asset_id, location, rotation, scale)`.
   ```sh
   python skills/aaa-game-director/scripts/kitbash_fetcher.py --search "concrete barrier" --limit 5
   python skills/aaa-game-director/scripts/kitbash_fetcher.py --fetch concrete_road_barrier --res 2k
   ```
2. **AAA Weathering, Grime & Crevice AO Shader Injector (`skills/aaa-game-director/lib/weathering_shader.py`)** — reusable `ZP_AAA_Weathering` Blender Shader Node Group wrapping any PBR material with triplanar 2K–4K breakup & rain streaks, 0.45 m `ShaderNodeAmbientOcclusion` crevice grime (roughness 0.85–0.95), a noise-modulated `Z = 0.0–1.2 m` ground dampness gradient, and Pointiness edge wear. Automatically applied across exterior `arch_kit.py` concrete, brick, trim, metal, and roof surfaces alongside beveled rooftop HVAC, vents, and wall detail.
3. **Open-Source 3D Diffusion Bridge (`skills/aaa-game-director/scripts/ai_3d_bridge.py`)** — provider-agnostic adapter for local/self-hosted **Hunyuan3D-2** (`--provider hunyuan3d --endpoint http://localhost:8080`) and **TRELLIS 2** (`--provider trellis2`) servers that automatically pipes the returned `.glb` through `blender_factory.py` for metric scaling, `Z = 0` grounding, LOD0–LOD2, and `UCX_` collision. Pair with the [Photoreal Kitbash Director](skills/photoreal-kitbash-director/SKILL.md) skill (`npx skills add . --skill photoreal-kitbash-director`).
4. **Viral Turntable Showcase Renderer (`skills/aaa-game-director/scripts/render_turntable.py`)** — headless Blender script that renders a 72-frame 360° dark-studio AgX turntable with raking key lighting, subtle floor reflections, and Cycles/EEVEE denoising directly to `.mp4` via Blender's built-in FFmpeg encoder (zero external pip dependencies).
   ```sh
   blender --background --python-exit-code 1 --python skills/aaa-game-director/scripts/render_turntable.py -- --input workspace/exports/pbr_building/pbr_building.glb --out workspace/qa/pbr_building_turntable.mp4
   ```

## v2 · Photoreal & Low-Token Architecture

Generate facades, recessed windows, storefronts, and furnished roofs from a short parameter object. Use real PBR maps and studio or outdoor HDRIs from Poly Haven. The skill iterates at 1K and rebuilds an approved asset at 4K for the final visual check and release.

```sh
python skills/aaa-game-director/scripts/pbr_fetcher.py list --query concrete --limit 5
python skills/aaa-game-director/scripts/pbr_fetcher.py fetch concrete_floor_worn_001 --res 2k
python skills/aaa-game-director/scripts/pbr_fetcher.py fetch sunset_jhbcentral --kind hdris --res 2k
```

Fetches cache under `.cache/pbr/`. Set `FOUNDRY_PBR_CACHE` to share the cache between standalone Python and Blender. Cached texture files include diffuse, roughness, available GL/DX normals, and displacement when supplied. Blender's `apply_pbr_material` exposes Box or UV projection, a repeat size in meters, normal strength, and optional displacement relief. Supply an explicit `uv_repeat=(u, v)` for an existing UV layout with known repeats. UV projection gives predictable tangent-space normal orientation. Pass the downloaded HDR/EXR to `visual_qa_sheet.py --hdri` for matching review lighting. [Poly Haven API](https://polyhaven.com/our-api)

PBR textures and HDRIs are provided by **Poly Haven** under CC0. This repository's code is MIT-licensed. Poly Haven's API usage terms apply to live requests. [Asset license](https://polyhaven.com/license) · [API terms](https://github.com/Poly-Haven/Public-API/blob/master/ToS.md)

### Architecture and hard-surface calls

Add the skill's `lib/` and `scripts/` directories to the Blender generator's Python path. A generator can be as short as the call below. Save the same parameters as JSON to run `blender --background --python-exit-code 1 --python skills/aaa-game-director/lib/arch_kit.py -- --config workspace/building.json --out workspace/building.blend` directly.

```python
from arch_kit import build_building

build_building(width=12, depth=9, floors=4, bays=4, storefront=True,
               materials={"concrete": {"asset_id": "concrete_floor_worn_001", "real_world_scale_m": 2.0}})
```

The building's ground is at Z=0 and its height is `floors * story_height + 0.92` meters, including the stepped parapet. Use `seed` to reproduce the window lighting and blind layout. Standalone Blender and GLB exports use transmissive glazing with its own material slot. The static FBX path leaves the glazed openings ready for engine-native glass. Pass `transparent_glass=False` to request opaque panes. For custom props, `boolean_cut(target, cutter)` applies an exact recess and marks the cutter as a helper. Follow it with `add_weighted_bevel(target)` for edge highlights.

### Skeletal assets

```sh
blender --background --python-exit-code 1 --python skills/aaa-game-director/scripts/auto_rig.py -- --rig-type vehicle --input workspace/vehicle.blend --out workspace/vehicle.fbx
```

Provide an unrigged chassis with the nose along +X, left side along +Y, and named wheel meshes `Wheel_FL`, `Wheel_FR`, `Wheel_RL`, and `Wheel_RR`. The script centers the bones on the tires and binds the chassis and tires rigidly. Use `--rig-type humanoid` with an upright symmetric mesh and the Blender Rigify extension installed. The fitted humanoid is a starting point for checking joint placement and skin deformation. Output `.blend` to retain editing controls, `.fbx` for a UE skeletal mesh, or `.glb` for browser skinning. Set up suspension, steering, animation, and other game behavior in the target engine. [Rigify manual](https://docs.blender.org/manual/en/latest/addons/rigify/basics.html)

### Parallax window interiors

Install the standalone skill with `npx skills add . --skill parallax-interior-baker`. Bake a room preset or a calibrated 360-degree photo into a cubemap and a two-triangle window. Pass the resulting JSON to `arch_kit.py --parallax-interiors` for Blender facades with per-window tint and brightness. Apply the supplied native shader to retain the effect in a game build. [Parallax interior skill](skills/parallax-interior-baker/SKILL.md)

AAA Game Foundry gives coding agents a scene contract, a headless Blender factory, and a visual approval gate. It builds original, procedural static assets with baked PBR maps, grounded pivots, three LODs, and convex collision. Send the approved assets to Unreal Engine 5 or open a playable Three.js build in the browser.

## Install

```sh
npx skills add <owner>/aaa-game-foundry --skill aaa-game-director
```

Replace `<owner>` with the GitHub owner of the published repository. From a local checkout, run `npx skills add . --skill aaa-game-director`. The installer supports Claude Code, OpenAI Codex, Cursor, and Gemini CLI. [Agent installer support](https://github.com/vercel-labs/skills/blob/main/docs/agents.md)

### Manual install

Copy the full `skills/aaa-game-director` directory, including `references/` and `scripts/`, into the project-local skill directory.

| Agent | Project location |
| --- | --- |
| Claude Code | `.claude/skills/aaa-game-director/` |
| OpenAI Codex, Cursor, Gemini CLI | `.agents/skills/aaa-game-director/` |

To invoke it through Cursor Project Rules, copy the skill into `.agents/skills/` and create `.cursor/rules/aaa-game-director.mdc` with the following contents. Select the rule with `@aaa-game-director` or ask for it in chat. [Cursor Agent Skills](https://cursor.com/docs/skills) · [Cursor rules](https://cursor.com/docs/context/rules)

```md
---
description: Build an original 3D scene with the Foundry asset pipeline.
alwaysApply: false
---

When this rule is selected, load [.agents/skills/aaa-game-director/SKILL.md](../../.agents/skills/aaa-game-director/SKILL.md) and follow its four-phase workflow.
```

## Pipeline

```text
Prompt
  |
  v
Scene Manifest
  |
  v
Headless Blender Factory <----- fix and rebuild
  |                                   ^
  v                                   |
2x2 Visual QA Gate ----------- rejected candidate
  | approved
  v
UE5 / WebGL Assembly
  |
  v
Playtest Capture
```

The [skill](skills/aaa-game-director/SKILL.md) defines the state transitions and sign-off. The [scene schema](skills/aaa-game-director/references/manifest-schema.json) defines the portable inputs, and the [quality bar](skills/aaa-game-director/references/aaa-quality-bar.md) defines asset budgets and reject criteria.

## Try a game prompt

From this checkout, launch a full Codex run with the skill.

```sh
codex "Use the aaa-game-director skill at skills/aaa-game-director/SKILL.md. Build a WebGL salvage-yard exploration game with teal industrial crates, three reachable beacon checkpoints, and a dusk lighting pass. Validate the manifest, visually approve each exported asset, then build, playtest, and capture the route."
```

These prompts also work in an agent chat after installation.

- “Use aaa-game-director to build a foggy UE5 alpine cable-car depot. Give me a playable route from the maintenance bay to the boarding platform and capture the approach.”
- “Use aaa-game-director to build a WebGL moon greenhouse. Create modular walkways, solar cabinets, and three seed stations that activate in order.”
- “Use aaa-game-director to build a browser museum heist prototype about light and timing. Build an original art kit, a patrol-free traversal route, and a capture of the completed objective.”

## Run the crate smoke test

Use Blender 4.5 LTS or newer with Cycles and EEVEE available. Blender scripts use only Blender's bundled Python environment. The manifest and WebGL scripts require Python 3.10 or newer. Browser builds require a WebGL 2 browser and Node.js 20.19–20.x or 22.12+. UE5 assembly requires an editor project with the Python plugins enabled. [Vite requirements](https://vite.dev/guide/) · [UE5 setup and capture](skills/aaa-game-director/references/ue5-python-recipes.md)

From this repository's root, run both commands. If Blender is installed outside PATH, invoke its full executable path in place of `blender`.

```sh
blender --background --python-exit-code 1 --python skills/aaa-game-director/scripts/blender_factory.py -- --script examples/smoke-test/gen_cyber_crate.py --out workspace/smoke/cyber_crate.glb --lods 3 --collision convex --texture-size 512
blender --background --python-exit-code 1 --python skills/aaa-game-director/scripts/visual_qa_sheet.py -- --input workspace/smoke/cyber_crate.glb --out workspace/smoke/cyber_crate_qa.png --size 512 --expected-lods 3 --require-collision
```

Look for `[FACTORY_OK]` and `[VISUAL_QA_OK]`, then open `workspace/smoke/cyber_crate_qa.png`. The image contains the hero PBR view, side elevation with ground datum, top footprint, and wireframe. The renderer chooses Cycles for transmissive assets and EEVEE for opaque assets. Use `--engine` to select a renderer explicitly.

## Benchmark renders

| Asset / Scene | Setup | Factory | QA / Turntable / Engine Capture | Triangles LOD0 / LOD1 / LOD2 | Agent token cost |
| --- | --- | ---: | ---: | ---: | --- |
| Cyber crate (smoke test) | Blender 5.3, GLB, 512 px atlas, 512 px panels, EEVEE | 6.54 s | 26.67 s | 9,244 / 4,622 / 1,848 | 0 for the two CLI stages |
| **`rainy-alley-showcase` (v4 Flagship · All 6 Skills · UE5 5.8 + WebGL)** | **Blender 5.3 + UE 5.8.1 (Lumen + Volumetric Fog) + Three.js 0.183.2 / Vite 7.3.8 (UnrealBloomPass `0.85/0.35` + GPU Rain), Windows 11, AMD Ryzen 5 5600X; 13 WebGL / 12 UE5 assets (2× 4K parallax buildings, 4K puddle road deck, 2K sidewalks/curbs/connectors, 6× 2K CC0 Poly Haven street props, distant skyline + perimeter flank shells), 32 WebGL / 30 UE5 placements, 0 blocky bmesh placeholder props** | **678.63 s (GLB) / 673.87 s (FBX)** | **71.97 s (QA) · 18.70 s (4-prop `--batch` QA) · 60.08 s (72f 1080p MP4 turntable) · 35.03 s (UE5 assemble) · ~30 s (UE5 1080p Lumen+VolFog capture) · 1.47 s (Vite build)** | **108,292 / 55,178 / 27,059 (unique 13-asset library) · 254,951 LOD0 placed (434,696 live WebGL tris incl. shadow/bloom/rain @ 58–60 FPS, 78 draws, 0 console errors)** | **Unmeasured (interactive multi-phase run)** |

### Flagship v4 Benchmark · `rainy-alley-showcase`

Built end-to-end with all six skills active (`aaa-game-director`, `photoreal-kitbash-director`, `parallax-interior-baker`, `world-ground-and-road-architect`, `urban-connector-and-dress`, and `cinematic-atmosphere-and-fx`) targeting both **Unreal Engine 5.8 (Lumen + Volumetric Fog)** and **WebGL (Three.js + UnrealBloomPass + GPU Rain)**. Total measured dual-engine compute wall-clock time across all phases (parallax bakes, 1K QA gate, 4K/2K dual GLB+FBX exports across all assets, 72-frame 360° turntable MP4, WebGL build, and UE5 5.8 assembly + 1080p Volumetric Lumen capture): **1,880 s (31 m 20 s)** (~20 m 05 s single-engine).

- **UE 5.8 Dusk/Night Lumen + Volumetric Fog Capture (1920×1080)**: ![UE 5.8 Rainy Alley Showcase v4](benchmarks/rainy-alley-showcase/ue5_dusk_alley.png)
- **Playable WebGL Showcase (`58–60 FPS · 434,696 tris · 78 draws · 13 assets · 0 console errors · Route complete · Rain: On`)**: ![WebGL Rainy Alley Showcase v4](benchmarks/rainy-alley-showcase/webgl_dusk_alley.png)
- **4K Weathered Parallax Hero Buildings (2×2 Cycles QA Sheets)**:
  - [alley_tenement_north_4k_qa.png](benchmarks/rainy-alley-showcase/alley_tenement_north_4k_qa.png) · [alley_warehouse_south_4k_qa.png](benchmarks/rainy-alley-showcase/alley_warehouse_south_4k_qa.png)
- **v4 World Ground, Curbs, Skyline & Urban Connector QA Sheets**:
  - [alley_road_deck_4k_qa.png](benchmarks/rainy-alley-showcase/alley_road_deck_4k_qa.png) · [alley_sidewalk_curb_qa.png](benchmarks/rainy-alley-showcase/alley_sidewalk_curb_qa.png) · [horizon_skyline_cluster_qa.png](benchmarks/rainy-alley-showcase/horizon_skyline_cluster_qa.png) · [alley_overhead_connectors_qa.png](benchmarks/rainy-alley-showcase/alley_overhead_connectors_qa.png)
- **360° Dark-Studio AgX Turntable (72 frames, 1080×1080, 24 fps H.264 MP4)**: [alley_tenement_north_turntable.mp4](benchmarks/rainy-alley-showcase/alley_tenement_north_turntable.mp4)
- **Photoscanned CC0 Street Prop QA Sheets**: [concrete_barrier_qa.png](benchmarks/rainy-alley-showcase/concrete_barrier_qa.png) · [street_utility_box_qa.png](benchmarks/rainy-alley-showcase/street_utility_box_qa.png) · [chainlink_fence_qa.png](benchmarks/rainy-alley-showcase/chainlink_fence_qa.png) · [alley_street_lamp_qa.png](benchmarks/rainy-alley-showcase/alley_street_lamp_qa.png)

| Asset ID | Category | Production Lane | Final Atlas | Dimensions (m) | LOD0 / LOD1 / LOD2 | Factory GLB / FBX | Placements |
| --- | --- | --- | --- | --- | ---: | ---: | ---: |
| `alley_tenement_north` | `modular_tile` | `arch_kit` (brick) + `ZP_AAA_Weathering` + `apartment` parallax | 4K (`4096`) | `8.40 × 6.00 × 10.82` | 22,590 / 11,294 / 4,518 | 167.58 s / 162.79 s | 2 |
| `alley_warehouse_south` | `modular_tile` | `arch_kit` (concrete) + `ZP_AAA_Weathering` + `cyber_loft` parallax | 4K (`4096`) | `8.00 × 6.00 × 7.52` | 20,934 / 10,466 / 4,186 | 159.43 s / 164.22 s | 2 |
| `alley_road_deck` | `modular_tile` | `world-ground-and-road-architect` (puddle-masked asphalt + manholes) | 4K (`4096`) | `24.00 × 4.60 × 0.08` | 1,680 / 840 / 336 | 40.41 s / 36.06 s | 1 |
| `alley_sidewalk_curb` | `modular_tile` | `world-ground-and-road-architect` (0.15 m curbs + drains + joints) | 2K (`2048`) | `23.99 × 4.80 × 0.15` | 4,688 / 2,344 / 936 | 46.24 s / 46.93 s | 2 |
| `horizon_skyline_cluster` | `modular_tile` | `world-ground-and-road-architect` (distant silhouette towers) | 1K (`1024`) | `85.59 × 21.97 × 52.45` | 540 / 245 / 72 | 2.03 s / 1.67 s | 4 |
| `alley_flank_shells` | `modular_tile` | `world-ground-and-road-architect` (perimeter flank silhouette shells · WebGL) | 1K (`1024`) | `20.84 × 6.27 × 18.18` | 72 / 34 / 9 | 1.70 s / — | 2 |
| `alley_overhead_connectors` | `modular_tile` | `urban-connector-and-dress` (catenary cables + neon wall signs) | 2K (`2048`) | `12.35 × 7.10 × 5.91` | 7,320 / 3,660 / 1,464 | 19.96 s / 17.49 s | 1 |
| `concrete_barrier` | `prop` | CC0 Kitbash (`concrete_road_barrier`) + `ZP_AAA_Weathering` | 2K (`2048`) | `1.55 × 0.64 × 0.83` | 8,529 / 4,264 / 1,705 | 36.19 s / 34.87 s | 3 |
| `alley_trash_cans` | `prop` | CC0 Kitbash (`metal_trash_can`) + `ZP_AAA_Weathering` | 2K (`2048`) | `1.78 × 0.56 × 0.91` | 9,486 / 4,742 / 1,897 | 35.33 s / 34.76 s | 2 |
| `industrial_barrel` | `prop` | CC0 Kitbash (`barrel_03`) + `ZP_AAA_Weathering` | 2K (`2048`) | `0.63 × 0.64 × 0.93` | 1,473 / 736 / 293 | 26.57 s / 26.14 s | 4 |
| `street_utility_box` | `prop` | CC0 Kitbash (`utility_box_02`) + `ZP_AAA_Weathering` | 2K (`2048`) | `0.92 × 0.43 × 1.12` | 6,268 / 3,134 / 1,253 | 35.77 s / 35.06 s | 2 |
| `chainlink_fence_section` | `modular_tile` | CC0 Kitbash (`modular_chainlink_fence`) + 3D steel lattice | 2K (`2048`) | `2.13 × 0.15 × 2.52` | 14,612 / 8,370 / 8,370 | 28.91 s / 36.82 s | 3 |
| `alley_street_lamp` | `prop` | CC0 Kitbash (`street_lamp_01`) + warm emissive lantern | 2K (`2048`) | `0.70 × 0.39 × 3.87` | 10,100 / 5,049 / 2,020 | 78.51 s / 77.07 s | 4 |

This is one Windows run with eight Blender threads. For further benchmark renders, add the preview PNG and record the engine, hardware, atlas and panel sizes, both wall times, and per-LOD triangle counts. For prompted runs, record measured input and output tokens with model and run date. Use the actual run's token usage or mark it unmeasured.

## License

MIT License

Copyright (c) 2026 AAA Game Foundry contributors

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
