# Phase 1 Report: Audit, V1 Baseline Reproduction and Reference Specifications

Branch: `v2-dev`. `main` is unchanged. Status: **stopped at the Phase 1 acceptance checkpoint for owner review.** Nothing from Phases 2–8 has been started.

## 1. Summary

- **V1 reproduces.** All 13 rainy-alley assets were rebuilt from their generators with exactly the published V1 triangle counts at every LOD. The smoke test, the WebGL scaffold and the Vite build all ran fresh, and the game was played with real keyboard and mouse input on the GPU.
- **V1 is far from the showcase GIFs.** Measured against both reference specs, the V1 baseline is rejected: reference fidelity 78.7 (floor 80). Three categories cannot be scored yet: realism needs an independent reviewer, and gameplay and geometry have no validator. There are 8 evidence-backed failures, 3 of them critical (no character, no vehicle, UE5 colour cast).
- **The harness enforces the quality rules.** It never fills unmeasured categories with estimates, requires a distinct reviewer for acceptance, lets a reviewer lower but not raise measured fidelity, rejects video or teleport "gameplay", and checks prompt, model, budget, GPU and engine versions before accepting an A/B comparison.
- **Pixel-statistics QA cannot judge realism.** It catches structural gaps (no hero subject, no reflections pass, wrong HUD) but scores the V1 alley about 79/100 on image statistics, and the score moved by 3 points just from changing which frame was compared. Realism needs the independent reviewer, and Phase 4 should add camera-matched comparisons.

## 2. Provenance of this work

An uncommitted Phase 1 draft already existed on `v2-dev` when this session started. Its report identifies its author as another agent ("Antigravity"). The owner chose to audit and finish it rather than start over. The audit found problems that would have produced misleading evidence; all were fixed before any result in this report was recorded.

| Draft problem | Why it mattered | Fix |
| --- | --- | --- |
| Claimed UE5 samples the wrong UV channel | False: the factory deletes every UV layer except the atlas (`blender_factory.py:302-306`) | Claim removed; colour cast recorded as undiagnosed (Phase 2 WP9) |
| Four of six category scores were hard-coded agent estimates (56, 48, 68, 92) | Invented measurements | Unmeasured categories are `null` and block acceptance |
| FPS fell back to an invented 60 when no frames were sampled | Fabricated telemetry | Returns `null` |
| FPS measured while screenshots were taken every frame | Reported 32 FPS; true figure 59–60 | Separate 8 s performance window with live input and no capture |
| GPU used by the browser was not recorded | Software rendering would make FPS meaningless | WebGL renderer string recorded; software renderers produce no performance score |
| "Unedited gameplay" video assembled from screenshots at 3–4 FPS | Not real time | CDP screencast at about 59 FPS with browser timestamps, encoded at true speed |
| Character, vehicle and reflection flags hard-coded `false` | Not measured | Detected from the live Three.js scene graph |
| Missing telemetry counted as a pass (HUD area defaulted to a passing value) | Silent passes | Missing telemetry is reported as unverified and fails |
| Manual frame annotations filed under "measured" | Blurred measured and inferred | Every property group labelled `computed` or `manual_observation` |
| Smoke test skipped when old outputs existed | Not a reproduction | Always rebuilt |
| A/B check compared only CPU model and wall-clock budget | Weak equivalence | Prompt hash, model, token budget, GPU and engine versions also checked |
| Reports contained absolute paths with the local username | Personal data in a public repo | Paths redacted to `.` and `~` before writing |
| Tests needed pytest but no dependency list existed; one test pinned `main` to a hash | Unreproducible setup | `requirements-v2.txt`; test now checks `main` carries no V2 files |

## 3. Environment

Recorded by `python -m foundry probe` in `benchmarks/v2/v1_baseline_repro/hardware_manifest.json`.

| Item | Value |
| --- | --- |
| OS | Windows 11 (10.0.26300) |
| CPU / RAM | AMD Ryzen 5 5600X, 12 threads / 15.9 GB |
| GPU | NVIDIA GeForce RTX 3070 Ti, 8 GB |
| Engines | Blender 5.3.0, Unreal Engine 5.8.1 (CL 56057345) |
| Toolchain | Python 3.14.5, Node 26.8.2, npm 11.19.1, MSVC 14.44 + CMake + Ninja, FFmpeg 9.0 |
| Browser for capture | Chrome via Playwright 1.62, ANGLE Direct3D 11 on the RTX 3070 Ti |
| Agent | `claude-code-phase1-audit`, Claude Opus 5.5 via Claude Code desktop |

Other applications were open during the runs, so wall times are indicative, not controlled.

## 4. V1 baseline reproduction

Command: `python -m foundry benchmark reproduce-v1 --agent-id claude-code-phase1-audit --model-family "Claude Opus 5.5 via Claude Code desktop"`, after `python -m foundry.benchmarks.v1_asset_rebuild --out benchmarks/v2/v1_baseline_repro/asset_rebuild.json`.

Evidence: [`benchmarks/v2/v1_baseline_repro/`](../benchmarks/v2/v1_baseline_repro/) — `benchmark_report.json` (schema-valid), `asset_rebuild.json`, runtime screenshots, `webgl_unedited_gameplay.mp4`, comparison sheets.

### 4.1 Asset rebuild (13 assets, GLB)

| Asset | Atlas | LOD0 / LOD1 / LOD2 | Matches V1 | Factory s (now / V1) |
| --- | --- | --- | :---: | ---: |
| alley_tenement_north | 4K | 22,590 / 11,294 / 4,518 | yes | 308.4 / 167.6 |
| alley_warehouse_south | 4K | 20,934 / 10,466 / 4,186 | yes | 252.7 / 159.4 |
| alley_road_deck | 4K | 1,680 / 840 / 336 | yes | 81.0 / 40.4 |
| alley_sidewalk_curb | 2K | 4,688 / 2,344 / 936 | yes | 62.7 / 46.2 |
| horizon_skyline_cluster | 1K | 540 / 245 / 72 | yes | 2.7 / 2.0 |
| alley_flank_shells | 1K | 72 / 34 / 9 | yes | 2.4 / 1.7 |
| alley_overhead_connectors | 2K | 7,320 / 3,660 / 1,464 | yes | 23.5 / 20.0 |
| concrete_barrier | 2K | 8,529 / 4,264 / 1,705 | yes | 39.1 / 36.2 |
| alley_trash_cans | 2K | 9,486 / 4,742 / 1,897 | yes | 38.2 / 35.3 |
| industrial_barrel | 2K | 1,473 / 736 / 293 | yes | 29.0 / 26.6 |
| street_utility_box | 2K | 6,268 / 3,134 / 1,253 | yes | 39.8 / 35.8 |
| chainlink_fence_section | 2K | 14,612 / 8,370 / 8,370 | yes | 33.1 / 28.9 |
| alley_street_lamp | 2K | 10,100 / 5,049 / 2,020 | yes | 46.5 / 78.5 |
| **Total** | | | **13 / 13** | **959.3 / 678.6** |

Geometry is deterministic. Wall time was 41 % higher than published, mostly on the 4K bakes, which run on the CPU at 4 samples (`blender_factory.py:260-262`); machine load was not controlled. PBR textures came from the local Poly Haven cache, so a clean machine would also download them.

### 4.2 Runtime (WebGL, fresh scaffold and Vite build)

| Measurement | Value |
| --- | --- |
| Renderer | ANGLE (NVIDIA GeForce RTX 3070 Ti, Direct3D 11) |
| FPS mean / 1 % low / min (8 s live input, no capture) | 59.8 / 59.5 / 20.0 (one hitch) |
| Frame time p95 | 16.8 ms |
| Triangles / draws | 436,406 / 86 at the route start; 314,292 / 57 at the fence (view dependent; V1 published 434,696 / 78) |
| Gameplay capture | 6.0 s real time, CDP screencast about 59 FPS, 8 inputs (W, sprint, push, jump, orbit drag) |
| Player displacement / props knocked | about 18.5 m / 2 |
| Console errors | 3, all `favicon.ico` 404 |
| Smoke test (crate factory + QA) | passed, 11.8 s |

UE5 was **not** rebuilt in Phase 1. The UE5 comparison uses the preserved V1 capture. Rebuilding and diagnosing UE5 is Phase 2 WP9.

### 4.3 Score

| Category | Weight | Score | Source |
| --- | ---: | ---: | --- |
| Visual realism | 25 % | — | needs independent reviewer |
| Reference fidelity | 20 % | 78.68 | measured: 0.65 × urban action QA + 0.35 × street racer QA |
| Gameplay functionality | 20 % | — | no gameplay test suite against V2 targets yet (Phase 5) |
| Geometry and topology | 15 % | — | no topology validator yet (Phase 2 WP3) |
| Runtime performance | 10 % | 84.72 | measured; 5 points off per console error |
| Build reproducibility | 10 % | 100 | measured: every rebuild step passed and 13/13 assets matched |

Verdict: **REJECTED_BELOW_QUALITY_BAR** (reference fidelity below 80). No automatic failures. Not accepted.

## 5. Reference specifications

`python -m foundry extract-refs` writes [`references/urban_action/`](../references/urban_action/) and [`references/street_racer/`](../references/street_racer/): 7 representative frames each, a contact sheet and `reference_spec.json`.

- **Computed** (reproducible from the GIF pixels; a test reruns the extraction and checks equality): frame timing and motion, luminance distribution and contrast, colour and neon pixel fractions, edge density and road reflection statistics.
- **Manual observation** (written from the frames by the auditing agent, not independently verified): composition, geometry, materials, lighting, reflections, atmosphere, camera, animation, HUD, environment density, observable gameplay.
- **Inferred requirements**: production targets derived from the above, for example a rigged character with jog and sprint, screen-space or planar reflections, a compact HUD, a drivable coupe with tyre spray and barrier sparks.

Both GIFs are 640×360, 30 frames, 3.0 s at 10 FPS. They are AI-generated concept targets, not game captures, so the specs describe a look and observable behaviour, not a known implementation.

## 6. Gap analysis

### 6.1 Reference QA results

Comparison sheets: [`comparison_webgl_vs_urban_action.png`](../benchmarks/v2/v1_baseline_repro/comparison_webgl_vs_urban_action.png), [`comparison_webgl_vs_street_racer.png`](../benchmarks/v2/v1_baseline_repro/comparison_webgl_vs_street_racer.png), [`comparison_ue5_vs_urban_action.png`](../benchmarks/v2/v1_baseline_repro/comparison_ue5_vs_urban_action.png).

| Check | WebGL vs urban action | WebGL vs street racer | UE5 (V1 capture) vs urban action |
| --- | --- | --- | --- |
| Interactive authenticity | pass | pass | **fail**: scripted still, no play |
| Exposure envelope | pass (0.266) | pass | pass |
| Dynamic range | pass | pass | pass |
| Colour balance | pass (B/RG 0.82) | pass | **fail** (B/RG 2.37, limit 1.45) |
| Surface detail (edge density) | pass | pass | pass (barely) |
| Wet road reflections | **fail**: no SSR or planar pass | **fail** | pass (Lumen) |
| Hero subject | **fail**: no character | **fail**: no vehicle | **fail** |
| HUD | **fail**: 15.4 % of screen vs ≤ 6 %, reference widgets absent | **fail** | **fail** |
| **Fidelity score** | **78.4** | **79.2** | **54.8** |

### 6.2 Functional and visual gaps

| Gap | Reference | V1 today | Evidence | Phase |
| --- | --- | --- | --- | --- |
| Third-person character with locomotion and IK | jogging tactical character, over-shoulder camera | none; first-person only | scene probe: 0 skinned meshes | 3 |
| Drivable vehicle | widebody coupe, drift, sparks, spray, exhaust | none; vehicle mode moves an invisible camera that ignores heading | scene probe: 0 vehicle or wheel nodes; `webgl_physics_controller.js:57,483,487` | 2, 5 |
| Wet reflections of signage | sharp local reflections in puddles | static environment map only | QA check; scene probe: no reflector | 4 |
| Window interiors with depth | lit interiors | parallax baked flat; no runtime shader | `blender_factory.py:231`; no parallax code in runtime builders | 4 |
| Readable neon and billboards | glyph neon, billboards | blank colour panels | captures | 2 |
| Facade density | fire escapes, AC units, shutters, awnings | flat walls with windows | captures; manual observation | 2 |
| Compact HUD | compass and status bars, or race header and tachometer | large debug card and button bar | HUD area 15.4 % | 5 |
| Walkable ground beyond one corridor | arbitrary streets | ground height hard-coded for one corridor | `webgl_physics_controller.js:124-126` | 5, 7 |
| UE5 gameplay | n/a (reference is a look target) | collision sweep and a scripted still | `ue5_headless_import.py:548-568` | 6 |
| UE5 colour | neutral grey twilight | saturated blue, surfaces read untextured | QA colour check | 2 (WP9) |
| Asset bakes | n/a | CPU, 4 samples, no denoiser; parts joined into one mesh | `blender_factory.py:137, 260-262` | 2 |

### 6.3 Limits of the automated QA

- The fidelity score is built from global image statistics. It cannot tell a photoreal frame from a stylised one: the V1 alley scores about 79 on it.
- It is sensitive to framing. Comparing the end-of-capture frame (camera at the fence) instead of the start frame changed exposure and colour from fail to pass, and the score from 75.9 to 78.7. The harness now compares the start-of-route frame, which matches the reference composition. Phase 4 should place the engine camera from the reference's vanishing point and FOV before comparing.
- Critical checks (hero subject, authenticity, colour) are what block acceptance today. Realism acceptance depends on the independent reviewer.

## 7. Harness and tools delivered

| Command | Purpose |
| --- | --- |
| `python -m foundry probe` | hardware, engines, toolchains, packages |
| `python -m foundry audit-skills` | seven-item contract audit per skill |
| `python -m foundry extract-refs` | frames, contact sheets and specs from both GIFs |
| `python -m foundry visual-qa` | engine frame vs reference spec, comparison sheet, remediation plan |
| `python -m foundry benchmark list / reproduce-v1 / retest / compare-ab` | benchmark registry, V1 reproduction, correction-and-retest gate, A/B comparison |
| `python -m foundry.benchmarks.v1_asset_rebuild` | rebuild all V1 assets and compare with published numbers |
| `python -m foundry.benchmarks.webgl_runtime_verifier` | build, play with real input, measure, record |

Tests: `python -m pytest -q tests` (15 tests), covering V1 preservation, probe schema, spec provenance and reproducibility, QA failure detection, missing telemetry, scoring gates, reviewer limits, retest tracking, A/B equivalence, and the contract audit.

Skill audit: 3 skills production-complete (the three new Phase 1 skills), 7 V1 skills executable but missing contracts and tests, 2 V1 skills documentation-only. Total installed: 12 of the proposed 36.

## 8. What Phase 1 did not do

- **No A/B run.** None of the six V2 benchmarks exists yet, so there is nothing to compare; the protocol and comparator are in place and tested.
- **No independent review.** Visual realism is unscored. A template is at `benchmarks/v2/independent_review_template.json`.
- **No UE5 rebuild.** The UE5 comparison uses the preserved V1 capture.
- **No second-machine reproduction.** Build reproducibility is from one machine.
- **The six benchmarks are registered, not implemented.** `benchmarks/v2/benchmark_registry.json` lists each with its deliverables, budget and target phase.

## 9. Acceptance checkpoint

| Phase 1 requirement | Status |
| --- | --- |
| Dedicated V2 branch, `main` untouched | done: `v2-dev`; test checks `main` has no V2 files |
| Nine V1 skills, GIFs and V1 evidence preserved | done: audit and tests confirm |
| Hardware and dependency detection before execution | done: `probe`, run first by the harness |
| Reproduce the existing benchmark | done for assets (13/13 exact), smoke test and WebGL; UE5 not rebuilt |
| Extract both GIF reference specs, measured vs inferred | done, with per-group provenance |
| Identify visual and functional gaps | done: sections 6.1 and 6.2 |
| Implement the benchmark harness | done, with tests |
| Reproducible evidence and visual comparisons | done: `benchmarks/v2/v1_baseline_repro/` |
| Failure reports | done: 8 failures with evidence in the report |
| Proposed repository architecture | [`docs/v2_repository_architecture.md`](v2_repository_architecture.md) |
| Detailed Phase 2 plan | [`docs/phase2_implementation_plan.md`](phase2_implementation_plan.md) |

Decisions for the owner are listed in section 7 of the Phase 2 plan.
