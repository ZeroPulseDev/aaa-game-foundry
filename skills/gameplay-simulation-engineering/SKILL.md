---
name: gameplay-simulation-engineering
description: Specify and test functional game assets, constrained machinery, character movement, inventory, NPCs, animation actions, fictional combat, and driving references through AAA Game Foundry.
---

# Gameplay simulation engineering

Use this skill when a prompt or reference shows how an asset should behave. Record the visible construction, then author interaction conditions, travel or animation, collision, state, feedback and persistence independently. Record unknown attachment points and design assumptions.

1. Inspect `stage6.functional_asset` for bindings to an existing mesh component or socket. Use an authored collision shape and verify the endpoints and swept clearance before wiring the actuator.
2. Compile and test a scene with `stage6.compile`, `stage6.simulate` and `stage6.inspect`. Drive the sequence through the shared input mapping so closed gates, missed interactions, inventory limits and out-of-order objectives are observable.
3. Use `stage6.motion` for sampled clip contacts, root deltas, pose layers and equipment sockets. Use `stage6.actions` for animation-timed fictional hit and defense states. Use `stage6.vehicle` or `stage6.driving_plan` for bounded axle and path decisions.
4. For Unreal or Unity, call `stage6.native_gameplay` with the actual editor version and project dependencies. Record build and playtest evidence separately.

```powershell
python skills/gameplay-simulation-engineering/scripts/run.py
python -m foundry ops --query stage6.
python -m foundry.benchmarks.stage6_gameplay
```

The first command runs a deterministic scene and prints its gameplay inspection. Pass `--scene` and `--timeline` to supply an independent test. Query each operation for a runnable example and structured errors. The integrated prototype uses the existing Three.js renderer, input binding, kinematic controller and collision boxes. Native physics, live playtest and artistic acceptance require their own verification. [Input schema](../../foundry/schemas/departments/gameplay-scene.schema.json) · [Inspection schema](../../foundry/schemas/departments/gameplay-inspection.schema.json)
