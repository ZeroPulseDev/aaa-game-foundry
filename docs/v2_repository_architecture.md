# AAA Game Foundry V2 — Proposed Repository & Engine Architecture

## 1. Design Principles & Preservation Invariants

1. **Strict V1 Preservation**:
   - `main` remains untouched at commit `82468c3`. All V2 engineering executes on `v2-dev`.
   - All nine original V1 skills under `skills/`, showcase concept targets (`assets/showcase_urban_action.gif`, `assets/showcase_street_racer.gif`), and V1 baseline evidence (`benchmarks/rainy-alley-showcase/`) are preserved verbatim.
2. **Local-First, Zero Mandatory Paid Cloud APIs**:
   - Every generator, baker, physics solver, audio synthesizer, C++ build, and visual QA evaluator runs locally on workstation hardware (Blender 5.x, Unreal Engine 5.8, Node/Vite + Three.js WebGL2/WebGPU, MSVC/Clang + CMake, FFmpeg, Playwright). Optional open-source 3D diffusion (`Hunyuan3D-2`, `TRELLIS 2`) connects exclusively to local/self-hosted endpoints.
3. **Executable Engineering Over Prompt Prose**:
   - Documentation-only skills (`implementation_mode: "documentation_only"`) are automatically excluded from production capability counts by `foundry/skills/contracts.py`. Every V2 skill must ship a validated `contract.json`, input/output JSON schemas, executable scripts/libraries/C++ modules, rejection criteria, and `pytest` coverage.
4. **Anti-Fake-Gameplay & Independent Review Governance**:
   - Prerecorded `<video>` canvas spoofing, frozen frames, and instantaneous teleport loops are rejected automatically by `foundry/qa/reference_visual_qa.py`.
   - Subjective visual scores (`visual_realism`, `reference_fidelity`) require a verified distinct reviewer (`independent_review.reviewer_id != implementing_agent_id`) before `foundry/qa/scoring.py` can emit `ACCEPTED`. A subagent spawned by the implementing agent does not count as independent.
   - A reviewer can lower the measured reference-fidelity score but never raise it. Categories without a measurement stay `null` and block acceptance; they are never filled with estimates.

5. **Seven-Item Skill Contract**:
   - A skill counts as a production capability only when `foundry/skills/contracts.py` finds all seven: execution contract, dependency requirements, an executable entrypoint that exists, input and output schemas that exist, examples, rejection criteria, and automated tests that exist in `tests/`.
   - Phase 1 audit result: 3 skills complete (the three new V2 skills), 7 V1 skills executable but missing contracts and tests, 2 V1 skills documentation-only. Bringing the 7 V1 skills up to contract is part of Phase 2.

6. **Tooling Dependencies (all free and local)**:
   - The V1 skills keep zero pip dependencies. The V2 validation tooling (`foundry/`) needs Pillow, NumPy, Playwright for Python and pytest, listed in `requirements-v2.txt`, plus a locally installed Chrome or Edge and FFmpeg. `python -m foundry probe` reports what is missing.

---

## 2. Repository Directory Layout

```text
aaa-game-foundry/
├── assets/                                 # Preserved V1 logos, banner, and target showcase GIFs
├── benchmarks/
│   ├── rainy-alley-showcase/               # Preserved V1 frozen baseline evidence (untouched)
│   └── v2/
│       ├── benchmark_registry.json         # V1 baseline + 6 V2 benchmark specs & A/B protocol
│       ├── v1_baseline_repro/              # Reproducible Phase 1 baseline telemetry, MP4, QA heatmaps
│       └── runs/<bm_id>/<condition>/       # Paired `with_foundry` vs `without_foundry` runs
├── docs/
│   ├── phase1_audit_and_baseline_report.md # Empirical V1 audit, root-cause failures & gap analysis
│   ├── v2_repository_architecture.md       # Complete V2 multi-engine & 36-skill architecture
│   └── phase2_implementation_plan.md       # Detailed Phase 2 engineering specification
├── examples/
│   └── smoke-test/                         # Preserved V1 smoke test + V2 per-benchmark minimal slices
├── foundry/                                # Reusable V2 Python production & validation library
│   ├── __main__.py                         # Unified CLI (`python -m foundry <cmd>`)
│   ├── core/
│   │   ├── hardware_probe.py               # Local CPU/GPU/VRAM/Blender/UE5/MSVC/CMake/FFmpeg detector
│   │   └── schema_validator.py             # Zero-pip Draft 2020-12 JSON Schema validator
│   ├── reference/
│   │   └── gif_extractor.py                # Frame + 3x2 contact sheet + measured-vs-inferred spec builder
│   ├── qa/
│   │   ├── reference_visual_qa.py          # Engine vs Reference comparator, heatmap & remediation engine
│   │   └── scoring.py                      # 25/20/20/15/10/10 scorer + auto-fail & independent review gate
│   ├── skills/
│   │   ├── contracts.py                    # Skill contract & doc-only capability auditor
│   │   └── roadmap_36.json                 # Canonical 36-skill catalog mapped to Phases 1-8
│   ├── benchmarks/
│   │   ├── webgl_runtime_verifier.py       # Headless browser real-time input player & MP4 recorder
│   │   └── harness.py                      # Benchmark orchestrator & paired A/B comparator
│   ├── geometry/                           # [Phase 2] Class-A NURBS/SubD, retopo, UDIM/UV, sign typography
│   ├── character/                          # [Phase 3] Humanoid builder, 56-bone rig, procedural clips & IK
│   ├── rendering/                          # [Phase 4] WebGL2/WebGPU SSR, parallax cubemap, UE5 Lumen materials
│   ├── gameplay/                           # [Phase 5] 4-wheel raycast vehicle, NPC/racer AI, compact HUDs
│   ├── native_cpp/                         # [Phase 6] Standalone CMake C++20 engine & UE5 C++ modules
│   ├── world/                              # [Phase 7] Spline roads, viaducts, terrain erosion & cell streamer
│   └── schemas/                            # Strict JSON Schemas for manifests, specs, skills & reports
├── references/
│   ├── urban_action/                       # Extracted frames, contact sheet & reference_spec.json
│   └── street_racer/                       # Extracted frames, contact sheet & reference_spec.json
├── skills/                                 # 9 preserved V1 skills + 27 V2 contract-validated skills -> 36 total
└── tests/                                  # Automated pytest verification suite across all phases
```

---

## 3. End-to-End V2 Production & Closed-Loop QA Architecture

```mermaid
flowchart TD
    A["Hardware & Toolchain Probe<br/>(foundry.core.hardware_probe)"] --> B["Reference Decomposition<br/>(reference_spec.json: Measured vs Inferred)"]
    B --> C["Scene & Gameplay Manifest<br/>(36-Skill Contract Router)"]
    C --> D1["Asset & Character Factory<br/>(Blender 5.x GPU Cycles, Class-A Auto, 56-Bone Rig, 4K Trim/ORM)"]
    C --> D2["Engine Runtime Assembly<br/>(WebGL2/WebGPU SSR | UE5.8 C++/Lumen | Native C++20)"]
    D1 --> D2
    D2 --> E["Real-Time Interactive Playtest & Capture<br/>(Frame-Stepped Inputs + Unedited MP4 + Telemetry)"]
    E --> F["Reference-Driven Visual QA Gate<br/>(foundry.qa.reference_visual_qa)"]
    F -- "Discrepancy / Fidelity < 80" --> G["Targeted Remediation Directives<br/>(Shader / UV / Light / Physics Delta)"]
    G --> C
    F -- "Objective Gates >= 80" --> H["Independent Visual Reviewer<br/>(owner or a reviewer with no access to the implementing run)"]
    H --> I["Weighted V2 Acceptance Gate<br/>(>=85 Total, Zero Auto-Fails)"]
```

---

## 4. 36-Skill Capability Matrix (Phases 1–8)

| # | Skill ID | Origin | Phase | Domain | Executable Deliverable |
|---:|---|---|:---:|---|---|
| 1 | `aaa-game-director` | V1 | 1 | Orchestration | Scene manifest orchestrator & factory driver |
| 2 | `trim-sheet-and-orm-baker` | V1 | 1 | UV & PBR | `2m×2m` 45°-bevel trim baker & locked-texel UV mapper |
| 3 | `parallax-interior-baker` | V1 | 1 | Rendering | Cubemap / calibrated-360 two-triangle interior baker |
| 4 | `photoreal-kitbash-director` | V1→V2 | 1→2 | Reconstruction | Upgraded in Phase 2 from doc-only to executable provenance router |
| 5 | `world-ground-and-road-architect` | V1 | 1 | World | Puddle-masked road decks, beveled curbs & horizon skylines |
| 6 | `urban-connector-and-dress` | V1 | 1 | Geometry | Catenary overhead cables, neon brackets & manholes |
| 7 | `cinematic-atmosphere-and-fx` | V1→V2 | 1→4 | Rendering | Upgraded in Phase 4 from doc-only to executable SSR/atmosphere calibrator |
| 8 | `aaa-vfx-foundry` | V1 | 1 | Rendering | Procedural flipbook baker & 1-draw-call GPU emitters |
| 9 | `gameplay-physics-and-audio` | V1 | 1 | Gameplay | Rigid-body props, FPS controller & procedural HRTF Web Audio |
| 10 | `reference-to-game-decomposer` | V2 | 1 | Validation | GIF/video frame extractor & measured-vs-inferred spec builder |
| 11 | `reference-fidelity-qa-gate` | V2 | 1 | Validation | Engine-vs-reference discrepancy heatmap & remediation generator |
| 12 | `multi-engine-benchmark-harness` | V2 | 1 | Validation | Reproducible benchmark runner, MP4 capture & A/B comparator |
| 13 | `automotive-class-a-body-engineer` | V2 | 2 | Automotive | Guide-curve/SubD widebody sports coupe, shutlines & aero kit |
| 14 | `automotive-wheel-brake-and-lighting` | V2 | 2 | Automotive | Forged multi-spoke rims, tire treads, calipers/rotors & LED optics |
| 15 | `automotive-clearcoat-and-glass-shader` | V2 | 2 | Automotive | Dual-lobe metallic flake + clearcoat + refractive tinted glazing |
| 16 | `reference-silhouette-reconstructor` | V2 | 2 | Reconstruction | Proportion & silhouette solver from reference frames/blueprints |
| 17 | `subd-hard-surface-kit-builder` | V2 | 2 | Geometry | Crease-weighted SubD fire escapes, HVACs, shutters & viaducts |
| 18 | `organic-foliage-and-debris-sculptor` | V2 | 2 | Geometry | Street trees, wind vertex weights, trash bags & urban clutter |
| 19 | `quad-retopology-and-lod-weaver` | V2 | 2 | UV & PBR | Silhouette-preserving LOD0–LOD3 & multi-convex V-HACD hulls |
| 20 | `udim-and-texel-density-packer` | V2 | 2 | UV & PBR | UV0/UV1 non-destructive packer, texel-density and overlap validator |
| 21 | `procedural-pbr-and-signage-foundry` | V2 | 2 | UV & PBR | GPU Cycles 4K PBR baker & real typographic neon/billboard builder |
| 22 | `humanoid-character-and-garment-builder` | V2 | 3 | Character | Articulated tactical humanoid, hooded wet-sheen jacket & backpack |
| 23 | `skeletal-rigging-and-weight-solver` | V2 | 3 | Character | 56-bone UE5/glTF skeleton, twist bones & skin-weight validator |
| 24 | `procedural-locomotion-and-ik-animator` | V2 | 3 | Character | Idle/Walk/Jog/Sprint/Vault clip synthesizer & 2-bone Foot IK |
| 25 | `third-person-camera-and-traversal` | V2 | 3 | Character | Over-shoulder spring-arm camera, BlendSpace & obstacle vaulting |
| 26 | `threejs-webgpu-and-ssr-pipeline` | V2 | 4 | Rendering | Three.js WebGL2/WebGPU SSR, planar puddle pass & runtime parallax |
| 27 | `ue5-lumen-and-material-pipeline` | V2 | 4 | UE5 | Calibrated UE5.8 Lumen GI/Reflections, overcast sky & ORM/ClearCoat |
| 28 | `photoreal-interior-lighting-architect` | V2 | 4 | Rendering | Walkable multi-room interior kit, portals & interactive fixtures |
| 29 | `raycast-vehicle-dynamics-and-drift` | V2 | 5 | Gameplay | 4-wheel raycast suspension, brush tire slip, 6-speed gearbox & scrape |
| 30 | `reactive-vehicle-vfx-and-audio` | V2 | 5 | Gameplay | Barrier spark showers, twin exhaust flames, tire spray & engine audio |
| 31 | `npc-crowd-and-racer-ai` | V2 | 5 | Gameplay | Spline racing AI opponents, overtake/rubber-band & sidewalk NPCs |
| 32 | `diegetic-and-telemetry-hud-studio` | V2 | 5 | Gameplay | Reference-matched circular RPM/kmh HUD & tactical compass/bars HUD |
| 33 | `ue5-cpp-gameplay-module-generator` | V2 | 6 | UE5 C++ | UnrealBuildTool C++ Character, ChaosVehicle, GameMode & PIE gauntlet |
| 34 | `native-cpp-cmake-game-engine` | V2 | 6 | Native C++ | Standalone CMake + MSVC/Clang C++20 PBR + glTF + physics game build |
| 35 | `spline-road-and-viaduct-network` | V2 | 7 | Open World | Closed-circuit multi-lane roads, lane paint, Jersey barriers & viaducts |
| 36 | `open-world-terrain-and-cell-streamer` | V2 | 7 | Open World | Eroded terrain, biome splatting, HLODs & `<16.6 ms` async cell streaming |
