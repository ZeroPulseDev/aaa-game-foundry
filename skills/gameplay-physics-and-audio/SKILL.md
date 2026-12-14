---
name: gameplay-physics-and-audio
description: Add real-time physics collisions, knockable dynamic rigid-body props, dual first-person and arcade-vehicle controllers with game-feel juice, zero-asset procedural 3D spatial Web Audio / UE5 MetaSounds, and a complete checkpoint/timer/replay gameplay loop to WebGL and Unreal Engine 5.8 builds.
metadata:
  version: "1.1.0"
---

# Gameplay Physics & Audio

When fitting revised visuals to an existing chassis, follow the [vehicle revision workflow](../photoreal-kitbash-director/references/vehicle-revision.md). Preserve controller and physics settings. Check both steering directions and suspension travel. Verify lighting, occupant motion, parking and exit in the running game separately from offline geometry checks. Apply new controller defaults only to new builds.

Activate this skill whenever a user asks for a **playable game**, **interactive exploration or driving loop**, **destructible or knockable props**, or **3D spatial sound**. Resolve `templates/webgl_physics_controller.js`, `templates/webgl_spatial_audio.js`, `templates/webgl_game_loop.js`, and `references/ue5-gameplay-recipes.md` relative to this skill's directory. Zero external Python `pip` dependencies and zero external audio asset files required.

## Hard AAA Gameplay Rules

1. **Physics-First Collisions (Zero Ghost Walking)**:
   - Never let players walk through buildings, fences, curbs, or street furniture.
   - Bind static rigid colliders to architecture, roads, sidewalks, curbs, and heavy barriers using exported `UCX_` convex hulls (falling back to manifest bounding boxes if absent).
   - Bind **dynamic rigid bodies** to movable kitbash props (`barrel`, `crate`, `trash`, `cone`) so they physically tip, roll, bounce, and scatter when bumped or shoved (`E` / Left-Click kinetic impulse) without ever trapping the player.
2. **Zero-Asset Procedural Audio**:
   - Never depend on missing external `.mp3` or `.wav` files.
   - **WebGL (`webgl_spatial_audio.js`)**: Synthesize all ambience and reactive SFX in pure Web Audio API (`AudioContext` + HRTF `PannerNode`), unlocked cleanly on first user interaction and controlled via the **`Audio: On / Off`** HUD toggle:
     - Bandpass-filtered procedural pink-noise rain & alley wind synced to `Rain: On / Off`.
     - 3D-positioned 60 Hz + 120 Hz neon transformer hum + intermittent crackle anchored to each neon sign.
     - Velocity-synced wet asphalt footsteps (filtered splash + damped low thud).
     - Procedural metallic clang / concrete thud impact SFX triggered on dynamic prop collisions.
     - Harmonic checkpoint capture chime & completion fanfare.
   - **UE5 (`ue5_headless_import.py` + `ue5-gameplay-recipes.md`)**: Spawn tagged `AmbientSound` / spatial audio anchor actors at neon signs and alley center wired to procedural UE5.8 MetaSounds graphs.
3. **Mandatory Game Feel ("Juice")**:
   - **First-Person Mode (`gameplay_loop.mode = "first_person"`, default)**: Smooth WASD + PointerLock Mouse Look (with Orbit drag fallback), Sprint (`Shift`) with smooth FOV kick (`75° → 82°`), Jump (`Space`), stride-synced procedural head-bob + wet footsteps, and Left-Click / `E` kinetic push raycast.
   - **Arcade Vehicle Mode (`gameplay_loop.mode = "arcade_vehicle"`)**: Forward/brake/steer with drift slip angle, speed-based FOV scaling (`72° → 88°`), and chassis pitch/roll suspension tilt.
   - **Unified Impact Feedback**: Every dynamic prop collision or kinetic push fires `AAAVfxSystem.triggerImpactBurst()`, `AAAVfxSystem.triggerCameraShake()`, and `SpatialAudioEngine.playImpact()` simultaneously.
   - **Complete Objective Loop**: Live HUD displaying current objective, checkpoint counter (`0/3`), elapsed timer, controls hint, `Rain` / `VFX` / `Audio` toggles, checkpoint burst + chime, and completion summary card with a **`Replay`** button.

## Manifest Configuration (`gameplay_loop`)

Declare the controller mode and checkpoints in `workspace/scene_manifest.json`:

```json
"gameplay_loop": {
  "mode": "first_person",
  "summary": "Patrol the rain-slicked urban alley at dusk from the concrete barricade entrance past the neon utility junction to the dead-end security fence.",
  "player_start_m": [-9.2, 0.0, 0.0],
  "checkpoints": [
    { "label": "Alley Entrance", "position_m": [-4.0, 0.0, 0.0] },
    { "label": "Utility Junction", "position_m": [1.5, 0.0, 0.0] },
    { "label": "Dead-End Fence", "position_m": [7.2, 0.0, 0.0] }
  ]
}
```

Set `"mode": "arcade_vehicle"` for driving/hovercraft prototypes; omitting `mode` defaults safely to `"first_person"`.

## WebGL Integration (`webgl_scaffold.py`)

`scripts/webgl_scaffold.py` automatically copies all three gameplay modules into every generated Vite build:
- `webgl_physics_controller.js` — Uses `@dimforge/rapier3d-compat` when present in `package.json`, with a built-in zero-dependency deterministic rigid-body + capsule solver fallback so offline builds run at 60 FPS out of the box.
- `webgl_spatial_audio.js` — Pure Web Audio API HRTF spatial synthesizer with `Audio: On / Off` HUD toggle.
- `webgl_game_loop.js` — Checkpoint beacon rings, live `0/3` counter, timer, completion modal, and `Replay` reset.

Runtime hooks exposed on `window.foundry`:
- `window.foundry.physics` (`pushForward()`, `knockNearestProp()`, `getDynamicProps()`, `reset()`)
- `window.foundry.audio` (`setEnabled(bool)`, `playImpact(pos, mat, intensity)`, `playCheckpointChime(...)`)
- `window.foundry.gameLoop` (`reset()`, `getState()`)

## Unreal Engine 5.8 Integration (`ue5_headless_import.py`)

During `FOUNDRY_UE_ACTION=assemble`, `ue5_headless_import.py` automatically:
1. Enables Chaos `SimulatePhysics` with realistic mass (`18–35 kg`), linear/angular damping, and `PhysicsActor` rigid-body collision notifications on dynamic kitbash props (`barrel`, `crate`, `trash`, `cone`) while keeping buildings, roads, sidewalks, and fences static (`BlockAll`, `UCX_` hulls).
2. Spawns `PlayerStart` at `player_start_m` and places tagged `AmbientSound` / spatial audio anchors (`Audio_RainWindAmbience`, `Audio_NeonHum_60Hz`) at the alley center and each neon sign.

See [UE5.8 Chaos Physics, Enhanced Input & MetaSounds Recipes](references/ue5-gameplay-recipes.md) for the complete Unreal Engine 5.8 setup.
