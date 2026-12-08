---
name: cinematic-atmosphere-and-fx
description: Establish neutral and intended scene lighting, readable materials, controlled exposure and atmospheric depth, then choose and verify applicable WebGL or Unreal Engine effects.
metadata:
  version: "4.2.0"
---

# Cinematic Atmosphere & FX

Establish readable geometry and materials before adding atmosphere. Review a neutral key and fill with fixed exposure, a grazing light that exposes roughness and normals, and a fixed intended camera. Check silhouette, contact shadows, structural joints and reflection readability at play distance and close to prominent materials.

Motivate scene lighting with ambient conditions and actual fixtures. Establish foreground, midground and background separation with contrast and exposure, then use practical color and fog to emphasize depth selectively. Compare the same framing and exposure when changing a light or effect. If the neutral pass exposes unfinished geometry, repair the asset before tuning fog or bloom. Record actual renderer, graphics settings and blockers.

The presets below are available through `skills/aaa-game-director/scripts/webgl_scaffold.py` and `skills/aaa-game-director/scripts/ue5_headless_import.py`. Native lighting can fulfill the same review.

## Isolate the effect at scene scale

Capture neutral, practical-only and intended atmosphere using the same renderer, camera pose, focal length and exposure. Use representative player and establishing views where applicable. Inspect visible geometry, contact, surface response, reflection behavior, depth separation and readable scene use in each frame. Tune darkness, bloom, fog and emissive accents after neutral structure and materials are legible.

Tie each change to a visible deficiency, preserve original and superseded frames, and repeat the comparison within the existing repair budget. Judge the assembled scene independently of hero asset passes. A source render can explain a decision. Verify intended runtime effects in the target renderer when native delivery applies.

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

- Review actual renders under neutral and intended lighting. Record whether shadowed features, glazing, pavement wetness and distant silhouettes remain readable. Match camera and exposure for comparisons.
- Test applicable runtime controls and measure performance against the declared budget. Use captured frames to verify renderer settings and reflections. Keep an offline reference render and native evidence in their respective scopes.
