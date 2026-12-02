# Unreal Engine 5.8 Niagara & Camera Shake Recipes

This reference documents the exact **Unreal Engine 5.8** Niagara GPU Emitter module stacks, sprite materials, and `CameraShakeBase` presets corresponding to the four budgeted emitter types declared in `scene_manifest.json` (`vfx_emitters[]`).

All four systems share a strict GPU-only simulation budget (zero CPU per-particle tick blueprints) and consume the textures baked by `scripts/vfx_texture_baker.py`.

---

## 1. Imported VFX Textures (`/Game/VFX/Textures/`)

| File | Asset Name | sRGB | Compression | Sampler |
| --- | --- | --- | --- | --- |
| `soft_smoke_4x4.png` | `T_VFX_SoftSmoke_4x4` | **Off** (Linear mask) | `TC_Default` (RGBA8) | Linear Color |
| `spark_streak.png` | `T_VFX_SparkStreak` | **On** | `TC_Default` | Color |
| `ripple_ring.png` | `T_VFX_RippleRing` | **Off** | `TC_Default` (RGB=Normal, A=Mask) | Linear Color |
| `lens_flare_soft.png` | `T_VFX_LensFlareSoft` | **On** | `TC_Default` | Color |

---

## 2. Steam / Smoke Plumes (`NS_Foundry_SteamVent`)

- **Asset Path**: `/Game/VFX/NS_Foundry_SteamVent`
- **Sim Target**: `GPUComputeSim` (Fixed Bounds: `(-220, -220, -40)` to `(220, 220, 520)` cm)
- **User Parameters** (auto-bound by `ue5_headless_import.py`):
  - `User.TintColor` (`LinearColor`, default `(0.86, 0.91, 0.96, 1.0)`)
  - `User.Intensity` (`Float`, default `1.0`)
  - `User.EmitterRadius` (`Float`, cm, default `45.0`)
- **Emitter Update Stack**:
  1. `Spawn Rate`: `14.0 * User.Intensity` (particles/sec; max steady-state count ~48 particles/vent)
  2. `Emitter State`: Loop Behavior = `Infinite`
- **Particle Spawn Stack**:
  1. `Initialize Particle`:
     - Lifetime: Random Uniform `2.8 – 4.4 s`
     - Color: `User.TintColor`
     - Sprite Size: Random Uniform `65 – 110 cm`
     - Sprite Rotation: Random Uniform `0 – 360 deg`
  2. `Shape Location` (`Cylinder`):
     - Cylinder Radius: `User.EmitterRadius`
     - Cylinder Height: `8.0 cm`
  3. `Add Velocity` (`In Cone` / Upward):
     - Cone Axis: `(0, 0, 1)`, Cone Angle: `18 deg`
     - Velocity Speed: Random Uniform `65 – 115 cm/s`
- **Particle Update Stack**:
  1. `Curl Noise Force`: Noise Strength = `42.0`, Noise Frequency = `0.008`, Pan Noise Field = `(18, 8, 12)`
  2. `Wind Force`: Wind Velocity = `(32, 14, 18) cm/s` (gentle alley cross-draft)
  3. `Drag`: Drag = `0.45`
  4. `Scale Sprite Size`: Curve `t=0 -> 0.55`, `t=0.4 -> 1.35`, `t=1.0 -> 2.45`
  5. `Scale Color`: Alpha Curve `t=0 -> 0.0`, `t=0.14 -> 0.42 * User.Intensity`, `t=0.72 -> 0.24`, `t=1.0 -> 0.0`
  6. `SubUV Animation`: Mode = `Linear`, Start Frame = `0`, End Frame = `15`
  7. `Solve Forces and Velocity`
- **Renderer (`Sprite Renderer`)**:
  - Material: `M_VFX_SteamFlipbook` (Translucent, Default Lit / Volumetric Directional, `SubImageSize = (4, 4)`, `DepthFade` distance `45 cm`, reads `T_VFX_SoftSmoke_4x4` with `ParticleColor.A`)
  - Alignment: `Unaligned` (camera-facing billboard), SubUV Blending Enabled = `True`

---

## 3. Electric Sparks (`NS_Foundry_ElectricSparks`)

- **Asset Path**: `/Game/VFX/NS_Foundry_ElectricSparks`
- **Sim Target**: `GPUComputeSim` (Fixed Bounds: `(-400, -400, -520)` to `(400, 400, 120)` cm)
- **User Parameters**:
  - `User.TintColor` (`LinearColor`, e.g., Cyan `#7AF0FF` or Sodium Amber `#FFBB55`)
  - `User.Intensity` (`Float`, default `1.2`)
  - `User.EmitterRadius` (`Float`, cm, default `35.0`)
- **Emitter Update Stack**:
  1. `Spawn Burst Instantaneous`:
     - Spawn Count: Random Int `18 – 34` (scaled by `User.Intensity`)
     - Spawn Time: `0.05 s`
  2. `Emitter State`:
     - Loop Behavior = `Infinite`
     - Loop Duration = Random Range `2.4 – 5.2 s` (intermittent faulty-transformer bursts)
- **Particle Spawn Stack**:
  1. `Initialize Particle`:
     - Lifetime: Random Uniform `0.65 – 1.35 s`
     - Color: `User.TintColor * 18.0` (HDR emissive boost to trigger Lumen Bloom)
     - Sprite Size Mode: `Non-Uniform` `(3.2, 16.0) cm`
  2. `Shape Location` (`Sphere`): Radius = `User.EmitterRadius * 0.35`
  3. `Add Velocity` (`In Cone`):
     - Cone Axis: `(0, -0.65, -0.35)` (sprays outward and slightly downward from sign bracket)
     - Cone Angle: `55 deg`
     - Velocity Speed: Random Uniform `180 – 440 cm/s`
- **Particle Update Stack**:
  1. `Gravity Force`: `(0, 0, -980) cm/s²`
  2. `Drag`: `0.22`
  3. `Collision` (**GPU Scene Depth / Distance Fields**):
     - Collision Mode: `Distance Field` (fallback: `Depth Buffer` for non-Lumen hardware)
     - Restitution (Bounce): `0.42`
     - Friction: `0.28`
     - Trace Offset / Radius: `2.0 cm` (prevents clipping beneath wet asphalt at `Z = 0`)
  4. `Scale Sprite Size by Speed`:
     - Min Scale Factor: `(0.7, 0.8)`
     - Max Scale Factor: `(0.85, 3.6)`
     - Velocity Threshold: `420 cm/s`
  5. `Scale Color`: Alpha & Emissive decay curve `t=0 -> 1.0`, `t=0.75 -> 0.6`, `t=1.0 -> 0.0`
  6. `Solve Forces and Velocity`
- **Renderer (`Sprite Renderer`)**:
  - Material: `M_VFX_SparkAdditive` (Additive, Unlit, reads `T_VFX_SparkStreak`, multiplies `ParticleColor * EmissiveHDR`)
  - Alignment: **`Velocity Aligned`** (elongates streaks along ballistic arc and post-bounce vector)
- **Neon Bracket Emissive Flicker Hook**:
  - Attach a `PointLight` (or Dynamic Material Instance scalar `EmissiveBoost`) driven by a `Timeline` / `Sin(Time*37) * Step(0.86, Frac(Time*0.32))` pulse synchronized with the spark burst cadence so the sign dims and snaps back as sparks fly.

---

## 4. Animated Puddle Rain Ripples (`NS_Foundry_PuddleRipples`)

- **Asset Path**: `/Game/VFX/NS_Foundry_PuddleRipples`
- **Sim Target**: `GPUComputeSim` (Fixed Bounds: `(-1200, -350, -10)` to `(1200, 350, 25)` cm)
- **User Parameters**:
  - `User.TintColor` (`LinearColor`, default `(0.62, 0.77, 0.91, 1.0)`)
  - `User.Intensity` (`Float`, default `1.0`; set to `0.0` when rain is toggled off)
  - `User.EmitterRadius` (`Float`, cm, default `950.0` along road corridor)
- **Emitter Update Stack**:
  1. `Spawn Rate`: `55.0 * User.Intensity` (particles/sec; ~35 concurrent rings across alley puddles)
- **Particle Spawn Stack**:
  1. `Initialize Particle`:
     - Lifetime: Random Uniform `0.55 – 0.85 s`
     - Sprite Size: `18.0 cm`
     - Sprite Rotation: Random `0 – 360 deg`
  2. `Box Location`: Box Size = `(User.EmitterRadius * 2.0, 380.0, 1.0) cm` at `Z = +2.0 cm` above road deck (`Z = 0`)
- **Particle Update Stack**:
  1. `Scale Sprite Size`: Ease-out expansion `t=0 -> 0.15`, `t=1.0 -> 2.1`
  2. `Scale Color`: Alpha curve `t=0 -> 0.0`, `t=0.12 -> 0.55 * User.Intensity`, `t=1.0 -> 0.0`
- **Renderer (`Sprite Renderer`)**:
  - Facing Mode: `Custom Facing Vector` (`(0, 0, 1)` flat horizontal on puddles)
  - Material: `M_VFX_PuddleRipple` (Translucent or Deferred Decal Normal-Only, reads `T_VFX_RippleRing` RGB as tangent-space normal perturbation + Alpha ring mask with specular glint `Roughness = 0.04`).

---

## 5. Ambient Dust / Mist & Streetlamp Halo (`NS_Foundry_AmbientMist`)

- **Asset Path**: `/Game/VFX/NS_Foundry_AmbientMist`
- **Sim Target**: `GPUComputeSim` (max 96 particles across alley)
- **Behavior**: Slow `Curl Noise Force` (`Strength = 12`, `Frequency = 0.004`), soft `DepthFade` (`80 cm`), using `T_VFX_LensFlareSoft` with very low alpha (`0.08–0.16`) to catch volumetric streetlamp beams without muddying contrast.

---

## 6. Reactive Impact Burst & Camera Shake (`BP_FoundryImpactShake`)

### One-Line Gameplay Trigger (UE5 Blueprint / C++)

1. **Impact Spark Burst**:
   - Call `UNiagaraFunctionLibrary::SpawnSystemAtLocation(World, NS_Foundry_ElectricSparks, HitLocation, HitNormal.Rotation())` with `User.Intensity = 1.6` and `User.TintColor = ImpactColor` (AutoDestroy = `True`).
2. **Camera Shake Preset (`BP_FoundryImpactShake`)**:
   - Parent Class: `UCameraShakeBase`
   - Root Shake Pattern: **`PerlinNoiseCameraShakePattern`**
     - `Duration`: `0.28 s`
     - `BlendInTime`: `0.03 s`
     - `BlendOutTime`: `0.18 s`
     - `LocationAmplitudeMultiplier`: `1.0`
       - `X`: Amplitude `1.8 cm`, Frequency `18.0 Hz`
       - `Y`: Amplitude `2.4 cm`, Frequency `22.0 Hz`
       - `Z`: Amplitude `2.0 cm`, Frequency `20.0 Hz`
     - `RotationAmplitudeMultiplier`: `1.0`
       - `Pitch`: Amplitude `0.45 deg`, Frequency `19.0 Hz`
       - `Yaw`: Amplitude `0.35 deg`, Frequency `16.0 Hz`
       - `Roll`: Amplitude `0.55 deg`, Frequency `24.0 Hz`
     - `FOV`: Amplitude `0.35 deg`, Frequency `14.0 Hz`
   - Trigger from PlayerController: `PlayerCameraManager->StartCameraShake(BP_FoundryImpactShake, IntensityScale)`.
