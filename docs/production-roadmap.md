# Foundry production roadmap

## Next major expansion · Native Engine Intelligence and Specialist Skills

Batch 5 is a separate graphics engineering baseline. This expansion qualifies Unity and Unreal alongside Blender asset production, engine-independent Foundry operations, the Three.js reference runtime, standalone C++, and opt-in tools. All earlier deferred validation remains open, including Kestrel GT V3. [Official tooling audit](agents/native-engine-audit.md) · [Future capability backlog](regression_backlog.md#native-engine-expansion)

### Stage A · Read-only foundation

The compatibility manifest describes seven provider roles and six future specialist tracks per native engine. Shared registry operations cover passive discovery, project inspection, route qualification, basis conversion and evidence validation. `foundry plan --native-context <file>` uses the same context as `native.route`. The existing MCP adapter and recipe runner expose both routes. The two executable preflight skills inspect project metadata. [Compatibility manifest](../foundry/production/native_compatibility.json) · [Preflight recipe](../foundry/production/recipes/native_engine_preflight.json)

```text
Prompt + classified references
  -> six-pillar brief + provenance and uncertainty
  -> shared asset, scene and gameplay specifications
  -> engine, platform, versions, rights and resource qualification
  -> scoped native adapter and sandbox project
  -> import, build, test and playtest receipts
  -> separate technical and artistic verdicts + owner decision
```

The router preserves explicitly selected engines and supplies actionable blockers for missing project or hardware evidence. Native mutation, test, capture and build operations return a structured deferred result until an integration exists. Real dispatch must check the Foundry resource guard and project-scoped authority immediately before execution.

The foundation passed 388 Tier 1 tests and six native Tier 2 integration tests, including CLI, MCP, recipes and both skill entrypoints. The previously registered 173 operations and 32 department schemas retained their existing contracts. The target editor gates remain open.

### Stage B · Isolated editor fixtures and reference compilation

The Stage 2 checkpoint adds an attributed reference compiler, portable package validation, shared native material mappings, objective geometry inspections and an L0–L7 evidence ladder. The original inspection console provides asymmetric component positions, metric dimension checks, two UV sets, paired material slots, mesh-origin pivots, a socket, a collision proxy, reduced LOD and a lever interaction. Both project bundles prepare locally. The Unreal commandlet and Unity editor bridge still need their first native execution receipts. [Stage 2 checkpoint](agents/native-stage2-handoff.md)

Qualify native import, editor checks, playtest and packaged build independently. Run the Unreal 5.8 commandlet before experimenting with official MCP. Later, capture the lever moving and restoring in Unreal and Unity and review the materials and geometry against the authored reference. Add a skinned clip after static imports qualify.

Foundry authors in right-handed metres with +Z up and +Y forward. Direct Unity placement maps `(x,y,z)` to `(x,z,y)` in metres. Direct Unreal placement maps `(x,y,z)` to `(100y,100x,100z)` in centimetres. Reflections reverse triangle winding and tangent handedness. Rotations use basis conjugation. The GLB writer retains its right-handed Y-up metre coordinates. FBX carries explicit axis and unit metadata. Importers own the file-to-engine conversion exactly once. Target tests cover texture color spaces, UV roles, skins, motion rate and root motion, collision, LODs, sockets and pivots. Editable sources and channels without reliable interchange support travel separately. [Unity coordinates](https://docs.unity3d.com/6000.0/Documentation/Manual/QuaternionAndEulerRotationsInUnity.html) · [Unreal coordinates](https://dev.epicgames.com/documentation/unreal-engine/coordinate-system-and-spaces-in-unreal-engine)

### Stage C · Native specialist tracks

| Track | Unity | Unreal |
| --- | --- | --- |
| Geometry and assets | Mesh API, ProBuilder, importers and postprocessors, Prefabs, colliders and LODGroups | Geometry Scripting, DynamicMesh/StaticMesh, Modeling Mode, UVs, Interchange, collision, LODs and Nanite preparation |
| Graphics | URP/HDRP, Shader Graph, PBR, lighting, probes, volumetrics, post and quality profiles | Material graphs and parameter collections, Nanite, Lumen, Virtual Shadow Maps, reflections, streaming and profiles |
| World | Terrain, vegetation, Splines, roads, modular architecture, Addressables and streaming | PCG, Landscape, Foliage, World Partition, HLOD, streaming and navigation |
| Character and motion | Humanoid/generic avatars, Animator, blend trees, Animation Rigging, root motion and Cinemachine | Skeletal meshes, Control Rig, IK Retargeter, Animation Blueprints, montages, motion matching and physical animation |
| Gameplay | Rigidbody, controllers, vehicles, input, navigation, NPC state, ECS/Jobs/Burst and progression | Chaos, Chaos Vehicles, character movement, GAS, Enhanced Input, Behavior Trees, StateTree, interactions and saves |
| Presentation and production | UI Toolkit/uGUI, VFX Graph, particles, audio, Timeline, Editor scripting, tests, profiler and builds | Niagara, Sequencer, MetaSounds, UMG/Slate, Blueprint/C++, Automation Framework, profiling and packaging |

Register a specialist as executable only for integrations backed by declared-tier evidence. Reuse the qualified engine implementation and keep Foundry's shared specifications and validation independent.

### Stage D · Reference-driven playable slice

Short image-led prompts and detailed briefs use the same contract. Classify sources as technical construction, appearance, gameplay, interface or quality standard. Record observed details, permitted use, unknowns and independently supported dimensions. The supplied reference boards define directions and quality goals. Their captures establish neither physical dimensions nor hidden construction.

Evaluate geometric, material, motion, environmental, gameplay and interface fidelity from actual assets, engine renders and playtests. Reject unapproved primitives, missing detail, generic materials, bad topology or proportions, stiff movement, float or intersection, broken interactions, nonfunctional UI and unsupported graphics claims. Record technical and artistic verdicts separately. Repair the affected components with at most three attempts and inspect the evidence files before owner acceptance.

### Stage 3 · Reference-to-game intelligence

Stage 3 implements attributed multi-view reconciliation, persistent creative direction, brief compilation, per-component authoring routes, six-pillar inspection, bounded repairs and local continuity. Four independent synthetic briefs exercise the same workflow. The game fixture executes a route and HUD check with a targeted repair. Native and artistic validation retain their evidence gates. [Stage 3 checkpoint](agents/reference-intelligence-stage3.md)

The next gameplay milestone is a small independently referenced slice with real input, state changes and a captured playtest. Schedule the existing Unreal and Unity isolation gates when the required editors and guard capacity are available.

### Stage 4 · Reference-driven construction and gameplay

The Stage 4 execution bridge builds reference-derived manufactured parts and assembles a metric, material-bound glTF package. The Sluice 07 fixture exercises a true recess, surface variation, a mounted slider and localized repair. Its offline construction receipt and CPU render are available for review. The Python and JavaScript Checkpoint Hall references agree on movement, interaction and reset. Browser and native acceptance remain open. [Stage 4 handoff](agents/stage4-production-handoff.md)

The next milestone is a captured Checkpoint Hall run through trusted keyboard input, followed by a guarded native import of an authored asset. Use capture evidence to judge material appearance, interaction readability and geometric detail independently.

### Stage 5 · Asset fidelity engineering

Stage 5 adds production-detail targets, attributed mechanical and architectural geometry, baked PBR surface layers, independent material regions and aligned planar projection. A pipe union and wall louver use the same recipe and produce inspectable glTF packages. The evidence includes a controlled chamfer/roll comparison, parametric LOD checks and a localized rebuild. The hero target still requires artistic and intended-engine evidence. [Stage 5 checkpoint](agents/stage5-fidelity-handoff.md)

The next implementation stage should qualify chart-aware wear and surface-normal transfer on one assembly in a renderer with neutral reference lighting. Continue the isolated Unreal import and Checkpoint Hall input gates when their blockers clear. Keep general retopology, native live layers, full clip and deformation acceptance, and broader gameplay work tracked independently. [Open backlog](regression_backlog.md)

### Stage 6 · Functional gameplay and physical simulation

Service Bay joins authored machinery, moving collision, first- and third-person reference controls, NPC state, mission dependencies, equipment, save/reset, audio cues and the live HUD contract. Python and Node replay the same input and checkpoints. Fictional actions consume skeletal hit queries and clip events. An opt-in vehicle variant adds axle loads and bounded suspension while preserving baseline vehicle parity. Native targeting remains at preflight maturity. [Stage 6 checkpoint](agents/stage6-gameplay-handoff.md)

The next milestone should qualify one trusted-input WebGL run and one isolated native mechanism with collision and save evidence. Then validate reference lighting and chart-aware surface normal transfer on an existing asset. Full movement, animation, NPC, empirical vehicle and artistic gates remain independent.

### Current owner hold · Production effectiveness

Stage 7 follow-up and further capability expansion are paused. The next checkpoint is comparative evidence from the paired production pilot, using the same model, reference inputs and native tools with and without Foundry. Preserve the existing implementation and all open acceptance gates. [Audit](agents/production-effectiveness-audit.md) · [Paired pilot](../benchmarks/effectiveness/README.md)

### Stage 7 · Character geometry, deformation and motion

Stage 7 adds attributed character reference intake, production-method routing, connected organic cages, topology-aware binding and weight transfer, pose diagnostics, fitted clothing, character material specifications and contact-aware retargeting. An authored clip passes through glTF import and retargeting, then activates a Stage 6 interaction. Two distinct proportions exercise the same construction recipe. The glTFs, CPU comparison and guarded Blender import establish engineering evidence. Artistic likeness, full-pose clearance, stable contact transitions and native character execution require additional evidence. [Stage 7 checkpoint](agents/stage7-character-handoff.md)

The next milestone should use one rights-cleared authored character and locomotion clip to qualify knee and shoulder deformation, smooth contact transitions and layered garment clearance. Capture the result in an isolated game renderer with matching light and camera settings. Qualify trusted player input and native import through their existing gates.
