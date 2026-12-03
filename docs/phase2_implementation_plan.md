# Phase 2 Implementation Plan: Advanced 3D Asset and Automotive Production

Status: Phase 2A delivered and stopped for owner review (see [`phase2a_report.md`](phase2a_report.md)). Phases 2B–2E not started.

## Owner decisions (2026-12-03)

1. The owner gives final visual realism acceptance. Automated metrics and multimodal reviewers are supplementary diagnostics only.
2. Local AI-assisted 3D generation is an allowed optional lane, with hardware detection and a deterministic local alternative. No paid APIs, cloud services or subscriptions.
3. Each agent benchmark run gets 120 minutes, with dependency preparation, asset production, compilation, inference, QA and total time recorded separately; incomplete runs are reported as incomplete.
4. `v2-dev` is published after a security, privacy, licensing and size preflight (done for Phase 1).

## Skill set (replaces the list in section 5)

The owner specified six Phase 2 skills. The work packages below map onto them:

| Skill | Work packages | Status |
| --- | --- | --- |
| `reference-to-3d-engineer` | WP4 profile extraction, Phase 2A calibration and lofting | production-complete (2A) |
| `hard-surface-modeling-master` | WP1 booleans and bevels, WP7 kit | production-complete for the brake tool (2A) |
| `retopology-and-uv-engineer` | WP2, WP3 | validators production-complete (2A); retopology and LODs not started |
| `automotive-surface-engineer` | WP4, WP5 | not started (2B) |
| `organic-mesh-engineer` | former roadmap #18 | not started (2C) |
| `pbr-material-master` | WP6, WP8 | not started (2B/2D) |

## 1. Goal and exit gate

Phase 2 replaces V1's single-mesh, CPU-baked, Smart-UV asset path with a validated production path for hard-surface and automotive assets. It ends with **Benchmark 1, `bm01_automotive_hero`**: an original sports coupe generated locally, shown in an interactive WebGL showroom and a UE5 level, and scored by the harness.

Phase 2 is accepted only when all of these hold:

| Gate | Requirement | Who decides |
| --- | --- | --- |
| Weighted score | ≥ 85/100 overall, ≥ 80 in visual realism, reference fidelity and gameplay (showroom interaction) | `foundry/qa/scoring.py` |
| Measured categories | No category left `null` | harness |
| Independent review | Visual realism scored by the owner or a reviewer with no access to the implementing run | owner |
| Automatic failures | None: build passes, assets valid, interaction real, result reproduced on a second run | harness |
| A/B comparison | `with_foundry` and `without_foundry` runs under the same prompt hash, model, budget and hardware | `compare-ab` |
| Contracts | Every new Phase 2 skill passes the seven-item audit; the 7 V1 executable skills also pass | `audit-skills` |

## 2. Findings carried in from Phase 1

Only findings verified in Phase 1 drive this plan. Each cites its evidence.

| Finding | Evidence | Phase 2 work package |
| --- | --- | --- |
| Factory bakes on CPU at 4 samples with no denoiser | `blender_factory.py:260-262` | WP1 |
| Factory joins every part into one mesh, losing submeshes needed for wheels, glass and lights | `blender_factory.py:137` `bpy.ops.object.join()` | WP1 |
| Every asset is Smart-UV projected, so trim-sheet and hero UVs are overwritten | `blender_factory.py:167` | WP2 |
| Single convex hull per asset seals doorways and wheel arches | `blender_factory.py` collision step, one `UCX_` per asset in every QA sheet | WP1 |
| No vehicle or wheel geometry anywhere in the pipeline | runtime scene probe: 0 vehicle-named or wheel-named nodes | WP4, WP5 |
| Neon signs are blank colour panels | V1 WebGL and UE5 captures | WP8 |
| UE5 capture is flooded blue with untextured-looking surfaces; cause unknown | reference QA blue dominance check on `ue5_dusk_alley.png` | WP9 |
| 7 V1 skills have code but no contract, schemas or tests | `python -m foundry audit-skills` | WP0 |

The draft claim that UE5 samples the wrong UV channel was checked and is false: the factory deletes every UV layer except `FoundryAtlas` before export (`blender_factory.py:302-306`), so the atlas is the only UV set. WP9 diagnoses the colour cast instead of assuming a cause.

## 3. Originality rule

The street-racer GIF shows a car resembling a real production model and badge. Phase 2 uses the GIF only for qualities (compact two-door coupe class, widebody stance, dark clearcoat, LED tail graphics, wet-night lighting) and never for identity. Generated vehicles must not reproduce a manufacturer's badge, grille signature, name or exact dimensions. The QA gate gets a check for this: no logo-like decal on the body, and proportions randomised within the coupe class from a seed.

## 4. Work packages

Each work package lands as its own commit series on `v2-dev` with tests. Order matters: WP0–WP3 build the validators before WP4–WP8 build content, so content is measured from its first commit.

### WP0. Bring V1 skills under contract

- Add `contract.json`, input/output schemas and at least one automated test for each of the 7 executable V1 skills, using their existing smoke commands.
- Upgrade `photoreal-kitbash-director` from documentation-only by giving its routing table an executable entrypoint (`route_asset.py`) that returns a lane and a reason for a manifest asset.
- Done when `audit-skills` reports 11 production-complete skills (the 9 V1 skills minus `cinematic-atmosphere-and-fx`, which becomes executable in Phase 4, plus the 3 Phase 1 skills).

### WP1. Factory v2 (`foundry/geometry/factory_v2.py`)

- GPU bakes: pick OptiX, then CUDA, then CPU from `hardware_probe`; adaptive sampling 32–64 with OpenImageDenoise. Record the device used in the factory summary.
- Keep named submeshes and material slots (`Body`, `Glass`, `Lights_Emissive`, `Interior`, `Wheel_FL` …) instead of joining. Joining becomes an opt-in for static props.
- Multi-hull collision: approximate convex decomposition (local, pure Blender: split by connected parts and voxel clusters), 4–8 hulls for vehicles.
- Tests: bake device recorded; submesh names survive GLB and FBX export; hull count within bounds; V1 assets still rebuild with identical triangle counts when run in legacy mode.

### WP2. UV and texel density (`udim-and-texel-density-packer`)

- Respect existing UVs (trim-sheet, hand-authored) and only project unwrapped faces.
- Validator: texel density per material against targets (10.24 px/cm trim at 4K, ≥ 20 px/cm hero vehicle exterior), overlap detection on baked channels, UV0 present on every exported mesh.
- Tests: synthetic meshes with known density and overlaps; round-trip through GLB and FBX.

### WP3. Geometry and topology validator (`quad-retopology-and-lod-weaver`)

This fills the `geometry_and_topology` score, which is `null` today.

- Metrics: non-manifold edges, degenerate and zero-area faces, flipped normals, loose geometry, LOD ratios (LOD1 ≈ 50 %, LOD2 ≈ 22 %, LOD3 ≈ 10 %), silhouette error between LODs from 8 views, shading-crease count on surfaces tagged Class-A.
- Score formula published in the skill contract, so the number is reproducible.
- Tests: known-bad meshes fail on the right metric; V1 assets produce a baseline score recorded in the report.

### WP4. Automotive body (`automotive-class-a-body-engineer`)

- Parametric coupe from station profiles and guide curves, lofted and subdivided with weighted creases. Inputs: seed, class envelope (length 4.2–4.7 m, width 1.80–1.95 m, height 1.30–1.45 m), wheelbase, overhangs, greenhouse ratio, widebody flare amount.
- Panel shut lines, door and hood seams, splitter, diffuser, spoiler, mirrors, a simple interior tub visible through glass.
- Tests: proportions within envelope; zero non-manifold edges; Class-A surfaces pass the WP3 crease check; silhouette against the requested profile ≥ 0.85 IoU.

### WP5. Wheels, brakes, lights and vehicle rig (`automotive-wheel-brake-and-lighting`)

- Radial rim generator (spoke count and style from seed), tyre with sidewall and tread, rotor and caliper, LED tail and head light geometry with emissive slots.
- Vehicle hierarchy: `Root`, `Chassis`, `Suspension_*`, `Wheel_*`, `Steer_F*`, with +X forward, +Y left, +Z up, matching `auto_rig.py`.
- Tests: wheels centred on hubs within 0.5 mm; steering pivots on the kingpin axis; rig imports into Three.js and UE5 with correct axes.

### WP6. Automotive materials (`automotive-clearcoat-and-glass-shader`)

- Clearcoat paint with metallic flake, tinted glass, rubber, brushed and anodised metal, carbon weave, emissive optics.
- Export with `KHR_materials_clearcoat`, `KHR_materials_transmission` and `KHR_materials_emissive_strength`; UE5 material instances on a clear-coat parent material.
- Tests: extensions present in the GLB; UE5 import assigns the clear-coat shading model; a lit turntable frame shows a highlight on the roof (measured luminance peak in a known screen region).

### WP7. Hard-surface urban kit (`subd-hard-surface-kit-builder`)

- Fire escapes, window AC units, roll-up shutters, recessed doorways, Jersey barriers, guard rail, viaduct pier and girder, as named parts with trim-sheet UVs from WP2.
- Tests: each kit piece passes WP3 at its budget; dimensions match real-world ranges recorded in the contract.

### WP8. Signage and PBR (`procedural-pbr-and-signage-foundry`)

- Extruded neon tube glyphs and lightbox signs from a local font, billboard frames with emissive screens, lane-marking decals. Text comes from a word list in the manifest, not from the reference GIFs.
- Tests: glyph meshes manifold; emissive material separate; sign count and screen-space size measurable by the reference QA gate.

### WP9. UE5 colour cast diagnosis

- Reassemble the V1 alley in UE5 with a capture of a neutral grey card and a known albedo chart. Compare against the WebGL build with the same camera.
- Isolate cause by toggling: material binding (sample the baked atlas directly), SkyAtmosphere and SkyLight, exposure. Record each capture.
- Done when the cause is identified with a capture that shows the fix, and the reference QA blue dominance check passes on the new capture.

### WP10. Benchmark 1 runtime, capture and A/B

- WebGL showroom: orbit camera, headlight and tail light toggle, wheel steer and spin preview, wet floor with reflections, dusk environment. UE5 level with the same asset.
- Capture through `webgl_runtime_verifier` (GPU renderer recorded, real-time CDP screencast, performance window without capture). UE5 capture through a PIE session with input, not a scripted still.
- Run the same prompt under `with_foundry` and `without_foundry` with identical budget, record both reports, compare with `compare-ab`.
- Send captures and the turntable to the independent reviewer with the review template; record their scores in `independent_review.json`.

## 5. Skill delivery

| Roadmap # | Skill | Work package | Contract target |
| ---: | --- | --- | --- |
| 4 | `photoreal-kitbash-director` (upgrade) | WP0 | production complete |
| 13 | `automotive-class-a-body-engineer` | WP4 | production complete |
| 14 | `automotive-wheel-brake-and-lighting` | WP5 | production complete |
| 15 | `automotive-clearcoat-and-glass-shader` | WP6 | production complete |
| 16 | `reference-silhouette-reconstructor` | WP4 (profile extraction) | production complete |
| 17 | `subd-hard-surface-kit-builder` | WP7 | production complete |
| 18 | `organic-foliage-and-debris-sculptor` | deferred to late Phase 2 or Phase 7 if time runs short | planned |
| 19 | `quad-retopology-and-lod-weaver` | WP3 | production complete |
| 20 | `udim-and-texel-density-packer` | WP2 | production complete |
| 21 | `procedural-pbr-and-signage-foundry` | WP8 | production complete |

## 6. Verification matrix

| Check | Test | Pass criterion |
| --- | --- | --- |
| V1 still reproduces | `v1_asset_rebuild` in legacy mode | 13/13 assets, identical triangle counts |
| Submeshes and rig | `tests/test_phase2_automotive.py` | named submeshes and vehicle bones present after GLB and FBX round-trip |
| Topology | WP3 validator | 0 non-manifold edges on Class-A parts; LOD ratios within ±5 points |
| UVs | WP2 validator | density targets met; 0 overlaps on baked channels |
| Silhouette | WP4 test | ≥ 0.85 IoU to requested profile |
| Originality | QA check | no logo decal; proportions seeded within class envelope |
| Runtime | `webgl_runtime_verifier` | GPU renderer; ≥ 60 FPS mean and ≥ 50 FPS 1 % low at 1280×720 on the RTX 3070 Ti; 0 console errors |
| UE5 | WP9 capture | blue dominance within reference limit |
| Acceptance | `scoring.py` with independent review | gates in section 1 |

## 7. Decisions needed from the owner

1. Who reviews visual realism: the owner, or a named outside reviewer. A subagent of the implementing agent is not accepted.
2. Whether local 3D diffusion (Hunyuan3D-2 or TRELLIS 2) may be used for any Phase 2 asset, or whether Phase 2 stays fully procedural.
3. Time budget per benchmark run for the A/B comparison (proposed 3,600 s wall clock, same token budget for both conditions).
4. Whether to publish the `v2-dev` branch to GitHub for review, or keep it local until Phase 2 passes.
