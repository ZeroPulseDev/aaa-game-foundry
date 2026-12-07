# Stage 6 · Advanced Gameplay and Physical Simulation

Service Bay is an engineering prototype. A service badge equips to the belt and authorizes the gate switch. The gate collider travels to its open stop. The circulation pump then accepts input, drives a separate mechanism, issues a service record and checkpoints the mission. Reaching the exit sensor completes the third objective. An NPC follows a compiled patrol and responds to sight and authored audio cues. The browser fixture uses the same scene and event contracts as Python and Node. [Actual simulation trace](../../benchmarks/v2/stage6-gameplay-trace.png) · [Evidence receipt](../../benchmarks/v2/stage6-gameplay-checkpoint.json)

## Reproduce

```powershell
$env:PYTHONPATH = '.'
python -m foundry.benchmarks.stage6_gameplay
node runtime/threejs/service-bay/sim_selftest.mjs
python skills/gameplay-simulation-engineering/scripts/run.py
python -m pytest -q tests/test_stage6_gameplay.py tests/test_stage6_integration.py
```

The benchmark compiles the scene and writes the Python oracle, PBR stock when already cached, and plotted movement under `workspace/stage6-runtime/`. The skill runs the shared recipe and returns a technical inspection. `python -m foundry ops --query stage6.` lists the new operations. `python -m foundry op stage6.functional_asset` gives a runnable example. The same registered operations are available over MCP, without an external service.

To run the browser fixture when the existing browser guard admits it:

```powershell
python -m foundry.benchmarks.stage6_gameplay --serve 8091
```

Open `http://127.0.0.1:8091/runtime/threejs/service-bay/index.html`. Use **WASD**, **arrow keys** to turn, **E** to interact, **V** to switch camera, **R** to reset and the **Save/Load** controls. The launch server exposes only the fixture, the local renderer and the generated scene/stock. The available CPU-side evidence checks causal input, end stops, objectives, static and moving overlaps, animation cues, HUD bindings, save and reset. Browser input and renderer acceptance remain deferred.

## Bounded material follow-up

The audit read the existing Tideway Union glTF and its embedded images without modifying Stage 5. There were **2,583 UV discontinuities among 13,188 same-material shared edges**, **4,364 mirrored triangles** and **zero degenerate UV triangles**. Mirroring is a basis case to qualify and by itself is compatible with a sign-aware normal workflow. The exported mesh carried zero explicit tangents. The 48 px normal textures decoded with a maximum unit-length error below 0.0004, which only establishes their numerical integrity. Chart alignment and tangent transfer remain open. The ORM V-wrap channel difference reached 0.149; decoded coating roughness spanned 0.451–0.631. Those are authored inputs and wrap differences, with physical reflectance still unmeasured.

| Source | Technical finding |
| --- | --- |
| Geometry | Rolled and machined forms exist in the mesh. Coarse radial sampling remains visible in the archived CPU close-up. |
| UV and texture generation | Dominant-axis projection changes chart across face orientations, while the wear mask repeats a rectangular chart boundary. The shared series of machining marks can repeat predictably across unlike finishes. |
| Material implementation | Normals and ORM are embedded; a renderer must derive or receive a consistent tangent basis. Normal transfer and physically calibrated surface response still require their own tests. |
| Preview | The archived CPU render samples base color, roughness and metallic variation with controlled analytic lights. It lacks normal-map lighting and renderer environment reflections. |

```powershell
python -m foundry.benchmarks.stage6_surface_audit workspace/stage5-assets/tideway_union-716b26e11677/asset.gltf
```

The audit supports a later single-asset comparison using a shared chart for corresponding faces, a geometry-derived wear mask, consistent tangents and a matched neutral light rig. The Stage 5 controlled edge image remains the geometry comparison. Native and browser render evidence for the material follow-up remains open.

## Reusable operations and maturity

| Operations | Executed scope |
| --- | --- |
| `stage6.functional_asset`, `stage6.compile` | Bind visual components, materials, pivots, sockets and collision to independent behavior. Re-check authored clearance and compile world collision, interaction prerequisites, inventory, mission graph, patrol and input bindings. |
| `stage6.simulate`, `stage6.inspect` | Run first/third-person kinematics, sliding/vertical actuators, ceiling-aware crouch, interaction, jumps and landing, sight and scheduled patrol, progression, typed effects, an ECS-compatible snapshot and portable checkpoints. |
| `stage6.motion`, `stage6.actions` | Import sampled glTF clips, sample root displacement and timed events, layer poses, qualify pose-space foot IK and equipment sockets, reuse skeletal capsule queries for fictional damage, defense, recovery, cooldown and combos. |
| `stage6.vehicle`, `stage6.driving_plan` | Opt-in dynamic fore/aft load transfer, axle suspension and estimated slip, steering response, grip and impact interface. Route curvature/braking envelope, recovery intent, forward and rear gap checks. The original default solver is preserved. |
| `stage6.native_gameplay` | Version-aware dependency routes and native interop data. C++/C# mechanism proposals use the shared progress and target fields and leave collision queries to the host. Unreal and Unity remain L1. |

The planner selects these reference dependencies for cold or warm briefs without counting them as production playtest, vehicle realism or game feel. Native targets route movement, input, animation/ability systems, constraints and navigation to official engine APIs. [Unreal Character Movement](https://dev.epicgames.com/documentation/unreal-engine/understanding-networked-movement-in-the-character-movement-component-for-unreal-engine) · [Unreal Chaos Vehicle API](https://dev.epicgames.com/documentation/unreal-engine/API/Plugins/ChaosVehicles/UChaosVehicleMovementComponent?application_version=5.8) · [Unity CharacterController](https://docs.unity3d.com/6000.0/Documentation/ScriptReference/CharacterController.html) · [Unity Rigidbody](https://docs.unity3d.com/6000.0/Documentation/ScriptReference/Rigidbody.html)

## Remaining acceptance

- Controller contact uses circle-versus-box wall projection and bounded vertical/ground queries. Traversal features such as climbing, vaulting, production capsule sweeps, moving-platform rotation and character interaction contact locking remain open.
- NPC sight, hearing, scheduled patrol and local investigation are deterministic reference states. General behavior trees, tactical decisions, and dynamic obstacle replanning remain open. Opponent output is a centerline-based speed envelope and lane intention. Live lane-change actuation and optimized racing lines remain open.
- The vehicle uses approximated planar tire forces, filtered longitudinal load transfer, an axle spring/damper and an AABB impact stop. Wheel inertia, empirical tire curves, differentials, load-sensitive lateral transfer, deformation and handling validation remain open. Combat and motion checks establish authored event timing, with experiential game feel and native character deformation pending.
- Service Bay browser verification was blocked at **1.66 GiB** free against **3.0 GiB** required. The registered Tier 1 run was deferred at **2.38 GiB** free against **2.5 GiB** required. Targeted verification ran separately. Checkpoint Hall’s earlier DevTools timeout remains recorded and the reproduction command remains `python -m foundry.benchmarks.checkpoint_hall`.
- Earlier artistic asset acceptance, general high-to-low baking, native LOD and layered materials, Unreal and Unity compilation and playtest, C++ conformance, external MCP and Kestrel GT V3 gates remain open. Kestrel stays paused.

The next milestone is a real input and capture pass on Service Bay or Checkpoint Hall, followed by one isolated native mechanism import with actual collision and checkpoint checks. Use the same checkpoint to compare chart-aware surface work under neutral engine lighting. [Native playtest prerequisites](native-stage2-handoff.md) · [Cross-agent handoff](handoff.json)
