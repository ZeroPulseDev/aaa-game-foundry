<p align="center"><img src="assets/logo.png" alt="ZeroPulse Foundry logo" width="144"></p>

![AAA Game Foundry by ZeroPulse](assets/banner.jpg)

# AAA Game Foundry

**A local, model-agnostic production framework for building original games and 3D assets from visual references.**

[![License MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)
[![Development branch](https://img.shields.io/badge/branch-v2--dev-blue)](https://github.com/ZeroPulseDev/aaa-game-foundry/tree/v2-dev)
[![Native and browser evidence](https://img.shields.io/badge/evidence-scoped-orange)](#benchmarks)

Foundry gives coding agents specialist workflows, executable tools, and review gates. Start with a short prompt and an image or video. The agent turns visible evidence into a component brief, chooses an authoring method, builds and reviews a representative sample, then integrates and verifies the requested output. Use Blender, authored code, native editors, licensed inputs, or Foundry tools where each is suitable.

| Executable operations | Repository skills | Capability records | Versioned schemas |
| ---: | ---: | ---: | ---: |
| 245 | 27 | 140 | 80 |

Capability records include planned and blocked work. The registry counts operations independently of provider skill discovery.

## Quickstart

Use Git and Python 3.11 or newer. Install optional Blender, Node.js and a browser, Unreal, or Unity only for the route you need. Keep private reference media outside version control.

```bash
git clone --branch v2-dev --single-branch https://github.com/ZeroPulseDev/aaa-game-foundry.git
cd aaa-game-foundry
python -m venv .venv
# On macOS or Linux
source .venv/bin/activate
# On Windows PowerShell, use .\.venv\Scripts\Activate.ps1 instead
python -m pip install -r requirements-v2.txt
python tools/install_skills.py --agent codex
python -m foundry op intel.inspect
```

Start a fresh agent session in the checkout. Attach a reference and ask the agent to use `aaa-game-director`. The installer copies the director and its bundled tool routes to `~/.agents/skills` for Codex, or to `~/.claude/skills` with `--agent claude`. Use `--dest` for another client's configured skill directory. All 27 repository skills can also be discovered through `python -m foundry skills` from the checkout. To update, run `git pull --ff-only origin v2-dev`, refresh dependencies, and rerun the installer with `--update`. It preserves a timestamped backup of any replaced folders.

**Cold prompt**

> Build an original, playable night market from this reference. Target Unreal. Start with one storefront and prove the walkable route.

**Warm prompt**

> Use the supplied photos and video to build a reference-led UE5 market slice. Preserve the roof profile, layered eaves, recessed entrances and wet stone. Review a representative bay under neutral and intended lighting before repetition. Deliver editable source, four fixed inspection views and a recorded approach through the authored route. Keep unknown details and blocked evidence explicit.

## Production Director

```mermaid
flowchart LR
    A[Prompt and authorized references] --> B[Component brief and plan receipt]
    B --> C[Representative asset and material checks]
    C --> D[Review and replication clearance]
    D --> E[Assembly and targeted repair]
    E --> F[Target renderer and live interaction evidence]
    F --> G[Owner review]
```

For video, use timestamped keyframes and motion observations to distinguish persistent geometry, camera changes and actions. For each component, identify silhouette, primary and secondary structure, surfaces, viewing distance and hidden or uncertain details. Production and frontier workflows require evidence at the applicable checkpoints.

[Director V2.1 evidence contract](skills/aaa-game-director/references/production-evidence.md) · [Specialist production craft](skills/aaa-game-director/references/production-craft.md) · [V2 architecture and audit](docs/agents/production-director-v2.md)

V2.1 checks planning, representative and replication receipts, source and render lineage, material graph evidence, matched diagnostic views, and route or interaction evidence. Technical validity, artistic judgment and runtime behavior remain separate. Automated checks can validate evidence integrity and declared observations. A reviewer determines visual quality.

## Capabilities and specialist skills

| Area | Available work | Entry points |
| --- | --- | --- |
| Geometry | Mesh construction and validation, precision surfaces, bevels, assemblies, clearance and GLB export | [Geometry inventory](docs/agents/capability_inventory.md), [reference-to-3D](skills/reference-to-3d-engineer/SKILL.md) |
| Materials and graphics | PBR channels, trim sheets, UV and density tools, texture processing, layering and lighting | [Graphics engineering](skills/graphics-engineering/SKILL.md), [trim and ORM](skills/trim-sheet-and-orm-baker/SKILL.md) |
| Character and animation | Organic cages, rig checks, weights, deformation, clip retargeting, contacts and glTF delivery | [Organic character production](skills/organic-character-production/SKILL.md), [character engineering](skills/character-engineering/SKILL.md) |
| World | Heightfields, roads, navigation, biomes, chunk streaming and urban assembly | [Street and ground](skills/world-ground-and-road-architect/SKILL.md), [urban connectors](skills/urban-connector-and-dress/SKILL.md) |
| Gameplay, physics and interface | Controller, vehicle, collision and interaction references, ECS, inventory, missions, save/reset and HUD checks | [Gameplay physics and audio](skills/gameplay-physics-and-audio/SKILL.md), [Stage 6 evidence](docs/agents/stage6-gameplay-handoff.md) |
| Art direction and QA | Licensed kitbash routing, parallax interiors, atmosphere, inspection and scoped repair | [Kitbash](skills/photoreal-kitbash-director/SKILL.md), [atmosphere](skills/cinematic-atmosphere-and-fx/SKILL.md), [QA](skills/reference-fidelity-qa-gate/SKILL.md) |

| Platform | Evidence scope |
| --- | --- |
| Blender | Authored source and actual diagnostic renders exist for selected fixtures. Production quality is reviewed per asset. |
| Unreal | Historical Rainy Alley capture. Current native adapters provide preflight, project preparation and scoped integration tools. See the [native handoff](docs/agents/native-stage2-handoff.md) for outstanding native acceptance. |
| Unity | Version-aware preflight, import and binding contracts. Native execution remains gated. |
| Three.js | Historical Rainy Alley browser gameplay, plus current JavaScript conformance fixtures and browser projects with independently tracked acceptance. |

### Agents, CLI and MCP

Codex reads the canonical [AGENTS.md](AGENTS.md). [Claude Code](CLAUDE.md), [Gemini CLI](GEMINI.md) and [Cursor](.cursor/rules/foundry.mdc) have provider pointers. Other agents can use the documented contracts and CLI directly. Local stdio MCP discovery has been tested. Registration and independent production effectiveness across clients remain open. [Compatibility guide](docs/agents/architecture.md#5-compatibility-guide)

```bash
python -m foundry skills
python -m foundry capabilities --check
python -m foundry schemas --check
python -m foundry plan "Build a playable market approach from the supplied reference" --quality production --compact
python -m foundry mcp
```

For MCP, set the server working directory to the checkout and use the absolute path to its virtual-environment Python with arguments `-m foundry mcp`. From an external project, keep that project as the working directory and set `PYTHONPATH` to the absolute Foundry checkout. Run the same Python with `-m foundry run-op intel.inspect --args @inspection-args.json --require-production-gate`. Exit 2 means the required gate is missing or blocked.

## Benchmarks

| Rainy Alley · Unreal Engine 5.8.1 capture | Rainy Alley · Three.js browser capture |
| --- | --- |
| ![Unreal Rainy Alley](benchmarks/rainy-alley-showcase/ue5_dusk_alley.png) | ![Three.js Rainy Alley](benchmarks/rainy-alley-showcase/webgl_dusk_alley.png) |

The historical Three.js run recorded **58–60 FPS**, **434,696 live triangles**, **78 draws** and **zero console errors** on one machine. It is scoped to that build.

| Offline asset engineering | Before and after · offline edge diagnostics |
| --- | --- |
| ![Sluice 07 source-art review](benchmarks/v2/stage4-sluice-service.png) | ![Stage 5 edge comparison](benchmarks/v2/stage5-edge-comparison.png) |

| Benchmark | Verified scope and open gates |
| --- | --- |
| Kestrel GT | Blender geometry and engineering diagnostics exist. V3 remains paused and native driving acceptance is open. [Remediation checkpoint](docs/phase2b3_remediation_checkpoint.md) |
| Hybrid precision modeling | Surface and transition benchmarks with independent numerical and visual diagnostics. [Phase 2B.2.3](docs/phase2b23_report.md) · [Phase 2B.2.4](docs/phase2b24_report.md) |
| Sluice 07 | Offline GLB, embedded materials, measured clearance and targeted repair. Artistic acceptance remains open. [Stage 4 receipt](benchmarks/v2/stage4-production-checkpoint.json) |
| Tideway Union and Vane Service Insert | Offline assembly and layer experiments. Native shader, general baking and artistic acceptance remain open. [Comparison](benchmarks/v2/stage5-assemblies.png) · [Stage 5 receipt](benchmarks/v2/stage5-fidelity-checkpoint.json) |
| Checkpoint Hall | Python and JS offline behavior conformance. Browser input and capture remain blocked. [Stage 4 handoff](docs/agents/stage4-production-handoff.md) |
| Service Bay | Deterministic gameplay integration and Python/Node parity. Native playtesting remains open. [Trace](benchmarks/v2/stage6-gameplay-trace.png) · [Stage 6 receipt](benchmarks/v2/stage6-gameplay-checkpoint.json) |

### Experimental productions

| Rainline Exchange · Blender | Neon Shrine Market · Blender |
| --- | --- |
| ![Rainline Exchange source render](benchmarks/experimental-production/rainline.png) | ![Neon Shrine Market source render](benchmarks/experimental-production/shrine-after.png) |

[Experimental production evidence and paving comparison](benchmarks/experimental-production/README.md) · [Production effectiveness audit](docs/agents/production-effectiveness-audit.md) · [Frozen paired benchmark](benchmarks/effectiveness/README.md)

Rainline is an offline authored environment, with Unreal assembly blocked by the resource guard. Neon Shrine Market passed planning and representative review, with offline proxy checks along a **59.69 m** route. Unreal exited before assembly, leaving runtime and delivery open. These are separate briefs. The comparison motivates better component review but cannot measure Foundry’s causal effect. Conceptual targets and assets of unconfirmed publication provenance are excluded from the evidence gallery.

### Skills on/off visual comparisons

These owner-supplied sheets compare outputs attributed to GPT‑6.2 Sol. In both sheets, the **left** pass was made **without** the installed Foundry skills and the **right** pass **with** them. The sheets document two visual comparisons. The original reference inputs and a reproducible run record are pending.

| Comparison | What to inspect |
| --- | --- |
| [Vehicle body comparison](benchmarks/experimental-production/vehicle-skills-comparison.png) | Front and rear three-quarter views and an orthographic side view. The sheet reports matching cameras, lighting, exposure and framing within each pair. |
| [PulseStrike fictional prop comparison](benchmarks/experimental-production/pulsestrike-skills-comparison.png) | Six first- and second-pass prop renders. Camera and framing are approximate, so compare silhouette, panel depth, materials and lighting response. |

![Vehicle body renders without Foundry skills on the left and with them on the right](benchmarks/experimental-production/vehicle-skills-comparison.png)

![Six fictional PulseStrike props without Foundry skills on the left and with them on the right](benchmarks/experimental-production/pulsestrike-skills-comparison.png)

The PulseStrike sheet covers these prop renders only. Both sheets provide qualitative examples alongside the separate [controlled effectiveness pilot](benchmarks/effectiveness/README.md).

### Vehicle reference-to-GLB benchmark

These two views are rendered from the revised GLB. Use the front three-quarter view to inspect the grille, lighting details and body surfaces, and the side profile to inspect the silhouette, roofline and wheel placement.

| Front three-quarter | Side profile |
| --- | --- |
| ![Revised GLB rendered from the front three-quarter angle](benchmarks/experimental-production/revised-glb-front.png) | ![Revised GLB rendered from the side](benchmarks/experimental-production/revised-glb-side.png) |

### Vehicle interior benchmarks

These owner-supplied sheets show two inspection views of each exported model. Use them to review cockpit layout, seat geometry, trim, and cabin proportions. The sheets document visual inspection of the exports. Interactive controls and in-engine behavior remain unverified here.

![Crew-cab pickup interior showing the dashboard, front bucket seats, and rear bench](benchmarks/experimental-production/crew-cab-interior.png)

**Crew-cab pickup.** Driver’s view of the dashboard and center console, alongside the front buckets and rear bench.

![Sport sedan interior showing the dual dashboard displays, stitched seats, and center console](benchmarks/experimental-production/sport-sedan-interior.png)

**Sport sedan.** Driver’s view of the dual displays, alongside the stitched front seats and center console.

### Reproduce lightweight checks

```bash
python -m foundry test --tier 1
python -m foundry conformance --js
node runtime/threejs/service-bay/sim_selftest.mjs
python benchmarks/effectiveness/verify_inputs.py
```

Benchmark reports describe qualified inputs and the evidence generated for individual projects. Schedule Blender renders and native builds with the repository resource guard.

## Limitations and roadmap

- General high-to-low baking, native layered materials and LOD integration, production character deformation, and broad native playtest qualification remain open.
- Priorities are native evidence for the existing slices, repeatable material and geometry diagnostics, and a controlled cross-agent effectiveness evaluation. Capability expansion remains paused pending that review. [Roadmap](docs/production-roadmap.md) · [Regression backlog](docs/regression_backlog.md)
- Screenshots and authored source show the scope of the recorded run. Quality gates still require a judgment about the delivered result.

## License

Built by **ZeroPulse**. Source is distributed under the [MIT License](LICENSE). Preserve applicable third-party asset terms and provenance when publishing generated work.
