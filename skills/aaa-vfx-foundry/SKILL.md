---
name: aaa-vfx-foundry
description: Generate budgeted, manifest-driven GPU environmental and reactive VFX—rising manhole/HVAC steam plumes, bouncing neon electric sparks, animated rain puddle ripples, drifting mist/lens halos, and impact burst + camera shake feedback—using pure-Python procedural flipbook textures, 1-draw-call Three.js instanced shaders, and UE5.8 Niagara module stacks.
metadata:
  version: "1.0.0"
---

# AAA VFX Foundry

Activate this skill whenever a 3D game slice needs **environmental life** (manhole/HVAC steam, sparking faulty neon signs, drifting streetlamp dust/mist), **weather interaction** (animated raindrop puddle ripples synced to rain state), or **combat / vehicle / collision feedback** (reactive spark impact bursts and damped camera micro-shake).

Resolve `scripts/vfx_texture_baker.py`, `templates/webgl_vfx_system.js`, and `references/ue5-niagara-recipes.md` relative to this skill's directory. Zero external Python `pip` dependencies.

## Hard Budgeted GPU VFX Rules

1. **Zero Heavy CPU Per-Particle Loops**:
   - All particle advection, flipbook UV stepping, ballistic gravity, floor bounce (`y = 0.02`), and velocity-aligned stretching run strictly in GPU vertex/fragment shaders (`InstancedBufferGeometry` / `InstancedMesh` in WebGL; GPU Compute Sim Stages in UE5.8 Niagara).
   - Maintain **1 draw call per emitter type** regardless of emitter instance count across a city block.
2. **Max 4 Simultaneous Environmental Emitter Types Per Block**:
   - Every playable city block / level zone may activate at most these 4 emitter types:
     1. `steam_vent` — Rising 4×4 flipbook wispy steam/smoke plumes on street manholes and rooftop HVAC exhausts.
     2. `electric_sparks` — Intermittent ballistic spark showers from faulty neon sign brackets and utility junctions with floor bounce at `y = 0.02`.
     3. `puddle_ripples` — Expanding concentric raindrop impact rings over wet asphalt road puddles, synchronized with the `Rain: On / Off` toggle.
     4. `ambient_dust_mist` — Sparse drifting atmospheric dust motes and soft anamorphic streetlamp/neon glow halos.
3. **Single Manifest Source of Truth (`vfx_emitters[]`)**:
   - Declare every environmental emitter in `workspace/scene_manifest.json` under `vfx_emitters[]` so both `webgl_scaffold.py` and `ue5_headless_import.py` spawn identical VFX layouts from one file:

```json
"vfx_emitters": [
  {
    "type": "steam_vent",
    "position": [-5.2, 0.25, 0.03],
    "color": "#DCE8F4",
    "intensity": 1.0,
    "radius": 0.45
  },
  {
    "type": "electric_sparks",
    "position": [-2.8, -2.55, 3.82],
    "color": "#7AF0FF",
    "intensity": 1.25,
    "radius": 0.35
  },
  {
    "type": "puddle_ripples",
    "position": [-1.2, 0.0, 0.02],
    "color": "#9EC4E8",
    "intensity": 0.95,
    "radius": 9.5
  },
  {
    "type": "ambient_dust_mist",
    "position": [-1.0, 0.0, 2.2],
    "color": "#BFD6EE",
    "intensity": 0.75,
    "radius": 10.0
  }
]
```

Positions use right-handed Z-up meters matching `placements[]`. If `vfx_emitters` is omitted from a manifest, the WebGL runtime safely auto-places default emitters on detected road manholes, HVAC roofs, neon signs, and puddles without failing.

## Step 1 · Bake Procedural VFX Textures (Zero External Assets)

Run the pure-Python stdlib baker to generate all 4 lightweight RGBA PNG flipbooks and masks:

```sh
python skills/aaa-vfx-foundry/scripts/vfx_texture_baker.py --out workspace/vfx_textures --res 512
```

Produces:
- `soft_smoke_4x4.png` — 4×4 procedural curl/fBm wispy steam flipbook with smooth radial alpha falloff.
- `spark_streak.png` — High-dynamic-range elongated spark sprite for velocity-stretched bursts.
- `ripple_ring.png` — Concentric water impact ring normal/alpha mask (`RGB` surface ripple normal, `A` radial wave envelope).
- `lens_flare_soft.png` — Subtle horizontal anamorphic streetlamp/neon glow halo.

`webgl_scaffold.py` automatically runs this baker into `<webgl_build>/public/vfx/` whenever scaffolding a WebGL build (caching by resolution so repeated scaffolds stay instant).

## Step 2 · WebGL GPU VFX & Reactive Gameplay API

`scripts/webgl_scaffold.py` copies `templates/webgl_vfx_system.js` into the Vite project, instantiates `AAAVfxSystem`, wires a **`VFX: On / Off`** HUD button beside `Rain: On / Off`, and syncs `puddle_ripples` with the rain toggle.

Gameplay scripts (collisions, hits, vehicle boosts, checkpoint triggers) can fire reactive feedback in one line via the exposed `window.foundry` / `vfx` handles:

```js
// Fire a GPU burst of 48 velocity-stretched bouncing sparks + damped camera micro-shake
vfx.triggerImpactBurst(hitWorldPos, '#ffaa44');
vfx.triggerCameraShake(0.14, 0.28);

// Or via global playtest/gameplay hook:
window.foundry.triggerImpactBurst([0, 1.2, 0], '#38d9f5');
window.foundry.triggerCameraShake(0.12, 0.25);
```

## Step 3 · Unreal Engine 5.8 Niagara & Camera Shake Integration

`scripts/ue5_headless_import.py` automatically reads `vfx_emitters[]` during `FOUNDRY_UE_ACTION=assemble`:
- Spawns configured `NiagaraActor` emitters (when Niagara assets are present in `/Game/VFX/NS_Foundry_*`) or tagged VFX anchor actors (`VFX_<type>`, `VFX_System`, `VFX_Color`, `VFX_Intensity`, `VFX_Radius`) matching WebGL coordinates.
- Attaches synchronized emissive flicker light drivers to `electric_sparks` neon brackets and records the `CameraShakeBase` preset reference (`BP_FoundryImpactShake`) in `ue5_playtest.json`.

See [UE5.8 Niagara & Camera Shake Recipes](references/ue5-niagara-recipes.md) for the exact UE5.8 GPU Niagara module stacks (Steam, Scene-Depth Colliding Sparks, Puddle Ripples, and `PerlinNoiseCameraShakePattern`).
