# AAA Game Foundry

[![MIT License](https://img.shields.io/badge/License-MIT-green.svg)](#license)
[![Blender 5.3](https://img.shields.io/badge/Blender-5.3-F5792A?logo=blender&logoColor=white)](#prerequisites)
[![Unreal Engine 5.8](https://img.shields.io/badge/Unreal%20Engine-5.8-0E1128?logo=unrealengine&logoColor=white)](#verified-engine-benchmarks-rainy-alley)
[![Three.js / WebGL](https://img.shields.io/badge/Three.js-WebGL-000000?logo=threedotjs&logoColor=white)](#verified-engine-benchmarks-rainy-alley)
[![Zero Pip Dependencies](https://img.shields.io/badge/pip%20dependencies-zero-blue)](#prerequisites)

**Hybrid Foundry: deterministic local 3D engineering + LLM manifest orchestration—built for 2K–4K hyper-realism without blocky AI slop.** Nine agent skills take a game brief through a scene manifest, headless Blender builds and a visual QA gate to a playable Unreal Engine 5.8 or WebGL slice.

## Target 2K–4K Pipeline Aesthetics (Urban Action & Arcade Vehicle)

| Urban Action | Arcade Vehicle |
| :---: | :---: |
| ![Target aesthetic: third-person urban action in a rainy neon street](assets/showcase_urban_action.png) | ![Target aesthetic: arcade street racing on a wet city circuit](assets/showcase_street_racer.png) |

*These two images are concept targets for the art direction. They are not captures from the pipeline. Real engine output is shown below.*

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

## 1-Line Install

```bash
npx skills add ZeroPulseDev/aaa-game-foundry
```

Works with Claude Code, OpenAI Codex, Cursor and other agents supported by the [skills installer](https://github.com/vercel-labs/skills/blob/main/docs/agents.md). Select all nine skills, since the director calls on the specialists.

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

## Roadmap (v1.1)

- Environment-agnostic scaffolding for rooftops and arenas.
- Refined puddle rain-ripple shaders.
- Expanded 4K trim sheet presets.

## Credits

PBR textures, HDRIs and models fetched by the pipeline come from [Poly Haven](https://polyhaven.com) under [CC0](https://polyhaven.com/license). Live API requests follow the [Poly Haven API terms](https://github.com/Poly-Haven/Public-API/blob/master/ToS.md).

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
