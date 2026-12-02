---
name: cinematic-atmosphere-and-fx
description: Add AAA post-processing bloom, procedural dusk PMREM reflections, volumetric streetlamp light cones/spotlights, GPU instanced rain streaks, horizon-blending volumetric fog, and wet puddle roughness controls to WebGL (Three.js) and Unreal Engine 5 builds.
metadata:
  version: "4.0.0"
---

# Cinematic Atmosphere & FX

Transform assembled assets into a cohesive, atmospheric AAA game level in both **WebGL (Three.js)** and **Unreal Engine 5**.

This skill powers the Phase 4 atmosphere pass in `skills/aaa-game-director/scripts/webgl_scaffold.py` and `skills/aaa-game-director/scripts/ue5_headless_import.py`.

## WebGL Atmosphere Pipeline (`webgl_scaffold.py`)

Every generated Three.js playtest build automatically activates:

1. **ACESFilmic + Restrained Unreal Bloom Post-Processing**:
   - `EffectComposer` → `RenderPass` → `UnrealBloomPass` (`strength = 0.38`, `radius = 0.52`, `threshold = 0.72`) → `OutputPass` with `ACESFilmicToneMapping`.
   - Streetlamp lanterns, parallax interior windows, distant skyline strips, and perpendicular neon wall signs glow naturally without washing out brick or concrete albedo.

2. **Procedural Night/Dusk PMREM Environment Map**:
   - Generates a dark-indigo dusk sky dome with subtle warm sodium and cool cyan city-glow reflection cards rendered via `PMREMGenerator.fromScene(...)`.
   - Ensures puddle-masked asphalt (`Roughness: 0.03–0.08`), wet metal, and glazing show authentic dark-dusk specular reflections instead of flat studio gray.

3. **Volumetric Streetlamp Light Cones & Neon Bounce Lights**:
   - Automatically attaches a warm sodium-vapor `PointLight` and a soft additive Fresnel-faded **volumetric light cone** beneath every placed streetlamp (`*lamp*` / `*light*`), plus colored specular bounce lights near emissive connector signage (`*connector*` / `*neon*` / `*sign*`).

4. **GPU Instanced Rain Streak Particle System (60 FPS Target)**:
   - Renders `1,400` wind-slanted rain streaks in a single `THREE.InstancedMesh` draw call animated entirely in the vertex shader (`uTime`), with a **Rain: On / Off** HUD toggle button (`#rain`).

5. **Horizon-Blending Dusk Sky & `FogExp2`**:
   - Pairs exponential dusk fog (`art_direction.fog`) with a smooth gradient sky dome so distant skyline silhouettes (`40–90 m` out) melt organically into atmospheric haze.

## Unreal Engine 5 Atmosphere Pipeline (`ue5_headless_import.py`)

Every assembled UE5 map automatically configures:

1. **Volumetric Exponential Height Fog**:
   - Enables `volumetric_fog = True` on `ExponentialHeightFogComponent` with tuned scattering distribution, cool dusk albedo, and extinction scale so light shafts read cleanly in the alley.

2. **Volumetric Streetlamp SpotLights**:
   - Spawns movable warm sodium-vapor `SpotLight` actors beneath every placed streetlamp (`inner_cone_angle = 22°`, `outer_cone_angle = 54°`) with `volumetric_scattering_intensity = 3.5` to carve physical volumetric cones through the fog.

3. **Wet Puddle Roughness Material Instance Parameters**:
   - Exposes `WetnessRoughnessScale` and `WetSpecular` scalar parameters on generated master materials and sets rain-slicked puddle overrides on street/road/asphalt `MaterialInstanceConstant` assets.

4. **PostProcessVolume (Lumen + Bloom + Exposure + Filmic Dusk Grade)**:
   - Enables Lumen GI & Lumen Reflections, restrained physical bloom (`bloom_intensity = 0.48`, `bloom_threshold = 0.85`), balanced histogram exposure (`auto_exposure_bias`), subtle dusk color saturation/contrast, and vignette.

## Verification Checklist

- Confirm WebGL holds smooth **~60 FPS** with **zero browser console errors**, visible bloom on streetlamps/neon/windows, reflective puddles, volumetric cones, and working **Rain: On/Off** HUD toggle.
- Confirm UE5 `[UE5_ASSEMBLY_OK]` and `[UE5_CAPTURE_OK]` show volumetric fog, warm streetlamp light pools, wet puddle reflections, distant skyline framing, and crisp 4K facade weathering.
