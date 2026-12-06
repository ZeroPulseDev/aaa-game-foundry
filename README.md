<p align="center">
  <a href="https://github.com/ZeroPulseDev"><img src="assets/logo.png" alt="ZeroPulse Foundry logo" width="160"></a>
</p>

![AAA Game Foundry by ZeroPulse](assets/banner.jpg)

# AAA Game Foundry

**Built by [ZeroPulse](https://github.com/ZeroPulseDev)**

[![MIT License](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
[![Blender 5.3](https://img.shields.io/badge/Blender-5.3-F5792A?logo=blender&logoColor=white)](#prerequisites)
[![Unreal Engine 5.8](https://img.shields.io/badge/Unreal%20Engine-5.8-0E1128?logo=unrealengine&logoColor=white)](#verified-engine-benchmarks-rainy-alley)
[![Three.js / WebGL](https://img.shields.io/badge/Three.js-WebGL-000000?logo=threedotjs&logoColor=white)](#verified-engine-benchmarks-rainy-alley)
[![Zero Pip Dependencies](https://img.shields.io/badge/pip%20dependencies-zero-blue)](#prerequisites)

**Hybrid Foundry: deterministic local 3D engineering + LLM manifest orchestration—built for 2K–4K hyper-realism without blocky AI slop.** Nine agent skills take a game brief through a scene manifest, headless Blender builds and a visual QA gate to a playable Unreal Engine 5.8 or WebGL slice.

`#gamedev` `#unrealengine5` `#threejs` `#webgl` `#blender` `#proceduralgeneration` `#aiagents` `#agentskills` `#claudecode` `#codex` `#cursor` `#pbr` `#ZeroPulse`

## Contents

- [Showcase](#target-2k4k-pipeline-aesthetics-urban-action--arcade-vehicle)
- [Verified benchmarks](#verified-engine-benchmarks-rainy-alley)
- [Visual QA gate](#automated-22-visual-qa-gate)
- [Install](#1-line-install)
- [Nine skills](#9-skill-architecture)
- [Pipeline](#pipeline)
- [Quickstart](#quickstart)
- [Toolbox](#toolbox)
- [Roadmap](#roadmap-v11)

## Target 2K–4K Pipeline Aesthetics (Urban Action & Arcade Vehicle)

### Urban Action

![Target aesthetic: third-person urban action in a rainy neon street](assets/showcase_urban_action.gif)

Third-person traversal through a rain-soaked block: wet reflective asphalt, weathered brick, neon signage, manhole steam and a compact HUD with compass and waypoint.

### Arcade Vehicle

![Target aesthetic: arcade street racing on a wet city circuit](assets/showcase_street_racer.gif)

Arcade drifting under elevated rail: spark showers off the barrier, tyre spray, holographic checkpoint gates and a lap, position and speed HUD.

*These two animations are AI-generated concept targets for the art direction. They are not captures from the pipeline. Real engine output is shown below.*

## Verified Engine Benchmarks (Rainy Alley)

| Unreal Engine 5.8 · Lumen + Volumetric Fog | WebGL · Three.js (58–60 FPS) |
| :---: | :---: |
| ![UE 5.8 Lumen capture of the rainy alley](benchmarks/rainy-alley-showcase/ue5_dusk_alley.png) | ![Playable WebGL capture of the rainy alley](benchmarks/rainy-alley-showcase/webgl_dusk_alley.png) |

| Measured on the v4 `rainy-alley-showcase` build | Result |
| --- | --- |
| Hardware and tools | Windows 11, AMD Ryzen 5 5600X, Blender 5.3, UE 5.8.1, Three.js 0.183.2, Vite 7.3.8 |
| Scene | 13 WebGL / 12 UE5 assets, 32 WebGL / 30 UE5 placements |
| WebGL runtime | 58–60 FPS, 434,696 live triangles, 78 draws, 0 console errors |
| Unique asset library, LOD0 / LOD1 / LOD2 | 108,292 / 55,178 / 27,059 triangles |
| Dual-engine compute time | 1,880 s (31 m 20 s) |
| Agent token cost | Unmeasured (interactive multi-phase run) |

This is a single run on one machine. It used six of the skills; the trim sheet, VFX and gameplay physics/audio skills were added afterwards and are not part of these numbers.

## Automated 2×2 Visual QA Gate

Every asset is rendered as a contact sheet (hero PBR view, side elevation against the ground datum, top footprint and wireframe) and has to be approved before it reaches an engine.

![2×2 QA sheet for the 4K tenement building](benchmarks/rainy-alley-showcase/alley_tenement_north_4k_qa.png)

More evidence: [warehouse QA](benchmarks/rainy-alley-showcase/alley_warehouse_south_4k_qa.png) · [road deck QA](benchmarks/rainy-alley-showcase/alley_road_deck_4k_qa.png) · [sidewalk and curb QA](benchmarks/rainy-alley-showcase/alley_sidewalk_curb_qa.png) · [skyline QA](benchmarks/rainy-alley-showcase/horizon_skyline_cluster_qa.png) · [overhead connectors QA](benchmarks/rainy-alley-showcase/alley_overhead_connectors_qa.png) · [barrier QA](benchmarks/rainy-alley-showcase/concrete_barrier_qa.png) · [utility box QA](benchmarks/rainy-alley-showcase/street_utility_box_qa.png) · [fence QA](benchmarks/rainy-alley-showcase/chainlink_fence_qa.png) · [street lamp QA](benchmarks/rainy-alley-showcase/alley_street_lamp_qa.png) · [360° turntable MP4](benchmarks/rainy-alley-showcase/alley_tenement_north_turntable.mp4)

### Per-asset results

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

This is one Windows run with eight Blender threads.

## 1-Line Install

```bash
npx skills add ZeroPulseDev/aaa-game-foundry
```

Works with Claude Code, OpenAI Codex, Cursor and other agents supported by the [skills installer](https://github.com/vercel-labs/skills/blob/main/docs/agents.md). Select all nine skills, since the director calls on the specialists.

To install one skill:

```bash
npx skills add ZeroPulseDev/aaa-game-foundry --skill parallax-interior-baker
```

For a manual install, copy the directories under `skills/` into your project.

| Agent | Project location |
| --- | --- |
| Claude Code | `.claude/skills/` |
| OpenAI Codex, Cursor, Gemini CLI | `.agents/skills/` |

## 9-Skill Architecture

| Skill | Role | Outputs |
| --- | --- | --- |
| [`aaa-game-director`](skills/aaa-game-director/SKILL.md) | End-to-end orchestrator and asset factory | Validated `scene_manifest.json`, GLB/FBX assets with LOD0–LOD2 and `UCX_` collision, 2×2 QA sheets, turntable MP4s, WebGL and UE5 builds, playtest captures |
| [`trim-sheet-and-orm-baker`](skills/trim-sheet-and-orm-baker/SKILL.md) | Shared architectural materials with locked texel density | Albedo, normal and ORM (`R=AO`, `G=Roughness`, `B=Metallic`) maps, `trim_manifest.json`, trim QA sheet, vertex-color grime blending |
| [`parallax-interior-baker`](skills/parallax-interior-baker/SKILL.md) | Room depth behind two-triangle windows | Cubemap and equirectangular atlases, UE5 HDR import source, GLB/FBX window carriers, bundle JSON, two-angle QA image |
| [`photoreal-kitbash-director`](skills/photoreal-kitbash-director/SKILL.md) | Routes each prop to the right production lane | CC0 Poly Haven models, optional Hunyuan3D-2 / TRELLIS 2 meshes from your own server, or weathered parametric architecture |
| [`world-ground-and-road-architect`](skills/world-ground-and-road-architect/SKILL.md) | Grounded streets and horizon | `.blend` sources for puddle-masked asphalt decks, beveled curbs and sidewalks, storm drains, skyline silhouettes |
| [`urban-connector-and-dress`](skills/urban-connector-and-dress/SKILL.md) | Ties buildings into a believable block | `.blend` sources for catenary cables, emissive neon signage, manhole covers and grime strips, placed from the manifest |
| [`cinematic-atmosphere-and-fx`](skills/cinematic-atmosphere-and-fx/SKILL.md) | Lighting, weather and post-processing | WebGL bloom, PMREM reflections, light cones, instanced rain and fog; UE5 Lumen, Volumetric Fog and color grading setup |
| [`aaa-vfx-foundry`](skills/aaa-vfx-foundry/SKILL.md) | Budgeted GPU environmental and reactive VFX | Flipbook and mask PNGs, Three.js instanced shader system (steam, sparks, ripples, mist), impact burst and camera shake, UE5.8 Niagara recipes and anchor actors |
| [`gameplay-physics-and-audio`](skills/gameplay-physics-and-audio/SKILL.md) | Turns a scene into a playable loop | First-person and arcade-vehicle controllers, knockable rigid-body props, procedural spatial Web Audio, checkpoint/timer/replay HUD, UE5 physics and MetaSounds recipes |

## Pipeline

```text
Prompt -> Scene Manifest -> Headless Blender Factory -> 2x2 Visual QA Gate -> UE5 / WebGL Assembly -> Playtest Capture
                                      ^                        |
                                      +---- fix and rebuild ---+
```

The [director skill](skills/aaa-game-director/SKILL.md) defines the state transitions and sign-off, the [scene schema](skills/aaa-game-director/references/manifest-schema.json) defines the inputs, and the [quality bar](skills/aaa-game-director/references/aaa-quality-bar.md) defines asset budgets and reject criteria.

| Phase | What happens | Moves on when |
| --- | --- | --- |
| 1. Pre-production | The brief becomes a scene manifest | The manifest validates |
| 2. Asset factory | Headless Blender builds assets with LODs and collision | Exports succeed |
| 3. Visual QA | 2×2 contact sheets and optional turntables | Each asset is visually approved |
| 3.5. World dressing | Ground, skyline, cables and signage | The scene is grounded and connected |
| 4. Assembly and playtest | Atmosphere, VFX, physics, audio, UE5 or WebGL build | The playtest is captured |

## Quickstart

### Prerequisites

- **Blender 4.2+ / 5.x** with Cycles and EEVEE. The parallax, trim sheet and ground skills call for 4.5 or newer; the benchmarks ran on 5.3.
- **Node.js** 20.19–20.x or 22.12+ and a WebGL 2 browser.
- **Python 3.10+** for the manifest and WebGL scripts. No `pip` installs are needed.
- **Unreal Engine 5.8** (optional) with the Python plugins enabled. See [UE5 setup and capture](skills/aaa-game-director/references/ue5-python-recipes.md).

### Copy-paste prompt (Claude Code / Codex / Cursor)

```text
Use the aaa-game-director skill and its specialist skills. Build an original WebGL game slice: a rain-soaked dockside market at dusk with weathered brick warehouses, wet puddled streets, neon signs, steam vents, knockable barrels and crates, first-person controls, and three checkpoints with a timer and replay. Validate the scene manifest, visually approve every exported asset on its 2x2 QA sheet, then build, playtest, and capture the route.
```

### Smoke test from a clone

Run from the repository root. If Blender is not on your `PATH`, use the full path to its executable.

```bash
blender --background --python-exit-code 1 --python skills/aaa-game-director/scripts/blender_factory.py -- --script examples/smoke-test/gen_cyber_crate.py --out workspace/smoke/cyber_crate.glb --lods 3 --collision convex --texture-size 512
```

```bash
blender --background --python-exit-code 1 --python skills/aaa-game-director/scripts/visual_qa_sheet.py -- --input workspace/smoke/cyber_crate.glb --out workspace/smoke/cyber_crate_qa.png --size 512 --expected-lods 3 --require-collision
```

Look for `[FACTORY_OK]` and `[VISUAL_QA_OK]`, then open `workspace/smoke/cyber_crate_qa.png`.

### More prompts to try

- "Use aaa-game-director to build a foggy UE5 alpine cable-car depot with a playable route from the maintenance bay to the boarding platform."
- "Use aaa-game-director to build a WebGL moon greenhouse with modular walkways, solar cabinets and three seed stations that activate in order."
- "Use aaa-game-director to build a browser museum heist prototype about light and timing, with an original art kit and a capture of the completed objective."

## Toolbox

Run these from the repository root.

### Fetch CC0 models, textures and HDRIs

```bash
python skills/aaa-game-director/scripts/kitbash_fetcher.py --search "concrete barrier" --limit 5
python skills/aaa-game-director/scripts/kitbash_fetcher.py --fetch concrete_road_barrier --res 2k
python skills/aaa-game-director/scripts/pbr_fetcher.py fetch concrete_floor_worn_001 --res 2k
python skills/aaa-game-director/scripts/pbr_fetcher.py fetch sunset_jhbcentral --kind hdris --res 2k
```

### Bake a trim sheet

```bash
blender --background --python-exit-code 1 --python skills/trim-sheet-and-orm-baker/scripts/bake_trim_sheet.py -- --preset urban_concrete --res 2048 --out workspace/trims/urban_concrete
```

Presets: `urban_concrete`, `industrial_scifi`, `brick_historic`.

### Bake a parallax interior

```bash
blender --background --python-exit-code 1 --python skills/parallax-interior-baker/scripts/bake_parallax_room.py -- --preset apartment --res 512 --out workspace/parallax/apartment
```

Presets: `office`, `apartment`, `cyber_loft`.

### Bake VFX textures

```bash
python skills/aaa-vfx-foundry/scripts/vfx_texture_baker.py --out workspace/vfx_textures --res 512
```

### Generate a building from parameters

Add the director's `lib/` and `scripts/` directories to the Blender script's Python path.

```python
from arch_kit import build_building

build_building(width=12, depth=9, floors=4, bays=4, storefront=True,
               materials={"concrete": {"asset_id": "concrete_floor_worn_001", "real_world_scale_m": 2.0}})
```

### Rig a vehicle

```bash
blender --background --python-exit-code 1 --python skills/aaa-game-director/scripts/auto_rig.py -- --rig-type vehicle --input workspace/vehicle.blend --out workspace/vehicle.fbx
```

The input needs a chassis with its nose along +X and wheel meshes named `Wheel_FL`, `Wheel_FR`, `Wheel_RL` and `Wheel_RR`.

### Configure gameplay in the manifest

```json
"gameplay_loop": {
  "mode": "first_person",
  "summary": "Patrol the alley from the entrance to the dead-end fence.",
  "player_start_m": [-9.2, 0.0, 0.0],
  "checkpoints": [
    { "label": "Alley Entrance", "position_m": [-4.0, 0.0, 0.0] },
    { "label": "Utility Junction", "position_m": [1.5, 0.0, 0.0] },
    { "label": "Dead-End Fence", "position_m": [7.2, 0.0, 0.0] }
  ]
}
```

Set `mode` to `arcade_vehicle` for driving prototypes.

## Roadmap (v1.1)

- Environment-agnostic scaffolding for rooftops and arenas.
- Refined puddle rain-ripple shaders.
- Expanded 4K trim sheet presets.

See the [Foundry production roadmap](docs/production-roadmap.md) for the current architecture and the next Unity and Unreal milestones.

## Credits

PBR textures, HDRIs and models fetched by the pipeline come from [Poly Haven](https://polyhaven.com) under [CC0](https://polyhaven.com/license). Live API requests follow the [Poly Haven API terms](https://github.com/Poly-Haven/Public-API/blob/master/ToS.md).

## Topics

`game-development` · `unreal-engine-5` · `threejs` · `webgl` · `blender-python` · `procedural-generation` · `agent-skills` · `ai-agents` · `pbr` · `zeropulse`

## License

Released under the [MIT License](LICENSE).

---

**AAA Game Foundry** · Built by [ZeroPulse](https://github.com/ZeroPulseDev) · `#ZeroPulse`
