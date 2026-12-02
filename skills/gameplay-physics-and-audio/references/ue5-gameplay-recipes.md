# Unreal Engine 5.8 Chaos Physics, Enhanced Input & Procedural MetaSounds

This reference documents the exact **Unreal Engine 5.8** Chaos Physics profiles, Enhanced Input mappings, and zero-asset **MetaSounds** procedural audio graphs matching `gameplay-physics-and-audio` and `ue5_headless_import.py`.

---

## 1. Chaos Physics Contract (Static Architecture vs. Dynamic Props)

`ue5_headless_import.py` automatically classifies every placed `StaticMeshActor` on assembly:

| Asset Pattern | Mobility | `SimulatePhysics` | Collision Preset | Mass (kg) | Linear / Angular Damping |
| --- | --- | --- | --- | ---: | ---: |
| Buildings, roads, sidewalks, curbs, fences, barriers, lamps | `Static` | `False` | `BlockAll` (`UCX_` convex hull) | — | — |
| `industrial_barrel` / `*barrel*` | `Movable` | **`True`** | `PhysicsActor` | `26.0` | `0.35 / 0.55` |
| `alley_trash_cans` / `*trash*` | `Movable` | **`True`** | `PhysicsActor` | `22.0` | `0.40 / 0.60` |
| `*crate*` / `*box*` (non-utility) | `Movable` | **`True`** | `PhysicsActor` | `32.0` | `0.45 / 0.65` |
| `*cone*` | `Movable` | **`True`** | `PhysicsActor` | `5.0` | `0.50 / 0.70` |

### Blueprint `OnComponentHit` → VFX + Camera Shake + Impact MetaSound

Attach a shared actor component `BP_FoundryDynamicPropFeedback` (or bind `OnComponentHit` on all actors tagged `AAA_DynamicProp`):
1. Gate minimum impact speed: `ImpulseLength = NormalImpulse.Length() / Mass`; ignore if `< 90 cm/s` and enforce a `0.14 s` per-actor cooldown so resting jitter never spams audio.
2. Spawn `NS_Foundry_ElectricSparks` (from `aaa-vfx-foundry`) at `Hit.ImpactPoint` oriented along `Hit.ImpactNormal`.
3. Call `PlayerCameraManager->StartCameraShake(BP_FoundryImpactShake, Clamp(ImpulseLength / 600, 0.15, 0.85))`.
4. Call `UGameplayStatics::PlaySoundAtLocation(World, MS_Foundry_PropImpact, Hit.ImpactPoint)` passing `ImpactIntensity = Clamp(ImpulseLength / 500, 0.2, 1.0)` and `IsMetallic = ActorHasTag("Material_Metal")`.

---

## 2. Enhanced Input Setup (`IMC_FoundryGameplay`)

Create an **Input Mapping Context** `/Game/Input/IMC_FoundryGameplay` with these **Input Actions**:

| Input Action | Value Type | Bindings | Gameplay Response |
| --- | --- | --- | --- |
| `IA_Move` | `Axis2D` | `W/S` (+Y/-Y), `D/A` (+X/-X) | Character Movement (`AddMovementInput`) or Chaos Vehicle throttle/steer |
| `IA_Look` | `Axis2D` | `Mouse XY 2D-Axis` | `AddControllerYawInput` / `AddControllerPitchInput` |
| `IA_Sprint` | `Digital (Bool)` | `Left Shift` | Increases `MaxWalkSpeed` (`380 → 640 cm/s`) and lerps `CameraComponent->FieldOfView` smoothly `75° → 82°` (`FInterpTo`, speed `8.0`) |
| `IA_Jump` | `Digital (Bool)` | `Space Bar` | `ACharacter::Jump()` (or Vehicle handbrake drift in `arcade_vehicle` mode) |
| `IA_InteractPush` | `Digital (Bool)` | `E`, `Left Mouse Button` | `LineTraceSingleByChannel` (`450 cm` ahead): if hit component has `IsSimulatingPhysics()`, call `AddImpulseAtLocation(CameraForward * 24000, Hit.ImpactPoint)` and trigger impact VFX + camera shake |

### First-Person Head-Bob & Wet Footsteps
- Drive a `CameraShakeBase` (`BP_FoundryWalkBob`) scaled by `Velocity.Size2D() / MaxWalkSpeed` while `IsMovingOnGround() == true`, and fire `MS_Foundry_WetFootstep` every `0.48 s` (walk) / `0.33 s` (sprint) via stride timer or animation notify.

### Arcade Vehicle Mode (`ChaosWheeledVehicleMovementComponent`)
- When `gameplay_loop.mode == "arcade_vehicle"`, bind `IA_Move.Y` to `SetThrottleInput` / `SetBrakeInput`, `IA_Move.X` to `SetSteeringInput`, and `IA_Sprint` to Nitro boost (`AddForce(Forward * 180000)` + FOV lerp `72° → 88°`). Enable lateral slip curve on rear wheels (`SideSlipModifier = 0.72` while drifting) for responsive arcade cornering with visible chassis suspension pitch/roll.

---

## 3. Zero-Asset Procedural MetaSounds (`/Game/Audio/`)

`ue5_headless_import.py` places tagged `AmbientSound` / spatial audio anchor actors matching the WebGL soundscape:
- `Foundry Audio RainWind` (tag `Audio_MetaSound:/Game/Audio/MS_Foundry_RainWind`) at alley center.
- `Foundry Audio NeonHum XX` (tag `Audio_MetaSound:/Game/Audio/MS_Foundry_NeonHum`) at each neon sign coordinate with `SoundAttenuation` (`Radius = 180 cm`, `FalloffDistance = 1600 cm`, `SpatializationAlgorithm = SPATIALIZATION_HRTF`).

### A. `MS_Foundry_RainWind` (Looping Ambience MetaSound Source)
1. **Rain Layer**: `Noise` (`Pink`) → `Biquad Filter` (`BandPass`, `Cutoff = 1450 Hz`, `Q = 0.75`) → `Gain (0.35 * RainMix)`
2. **Wind Layer**: `Noise` (`Pink`) → `Biquad Filter` (`BandPass`, `Cutoff = 240 Hz + LFO(Sine, 0.14 Hz, ±75 Hz)`, `Q = 1.8`) → `Gain (0.28)`
3. **Output**: `Stereo Mixer (2)` → `Out Left / Out Right` (expose Float input `RainMix` so toggling rain smoothly mutes the rain band).

### B. `MS_Foundry_NeonHum` (3D Spatialized Looping MetaSound Source)
1. **Fundamental & Harmonic**: `Saw` (`60 Hz`, gain `0.22`) + `Triangle` (`120 Hz`, gain `0.30`) + `Sine` (`180 Hz`, gain `0.10`) → `Mono Mixer (3)` → `Biquad Filter` (`BandPass`, `Cutoff = 260 Hz`, `Q = 1.4`).
2. **Intermittent Electrical Crackle**: `Trigger Repeat (0.18 s)` → `Random Bool (0.15)` → `AD Envelope (Attack 0.002 s, Decay 0.045 s)` × `Noise (White)` → `HighPass (3200 Hz)` → mix at `0.18`.
3. **Spatialization**: Assign `SA_FoundryNeon3D` (`HRTF`, `NaturalSound` falloff `1.8 m → 16 m`).

### C. `MS_Foundry_WetFootstep` (One-Shot MetaSound Source)
1. **Splash**: `Noise (White)` → `BandPass (Cutoff = Random(1800, 3200) Hz, Q = 1.1)` × `AD Envelope (Attack 0.004 s, Decay 0.095 s)`.
2. **Heel Thud**: `Sine (Pitch = Random(82, 110) Hz)` × `AD Envelope (Attack 0.002 s, Decay 0.065 s)` × `0.45`.
3. Connect `AD Envelope OnDone` → `On Finished` so one-shots auto-dispose with zero lingering voices.

### D. `MS_Foundry_PropImpact` (One-Shot Dynamic Collision MetaSound Source)
1. **Metallic Clang Branch (`IsMetallic == True`)**: Sum 4 inharmonic `Sine` partials (`312 Hz`, `548 Hz`, `894 Hz`, `1415 Hz` with subtle pitch randomization `±6%`) × `AD Envelope (Attack 0.001 s, Decay 0.42 s)` + `Noise (White)` transient (`0.035 s`).
2. **Concrete/Wood Thud Branch (`IsMetallic == False`)**: `Sine` swept `150 Hz → 52 Hz` over `0.14 s` + `LowPass (420 Hz)` filtered `Noise (Pink)` × `AD Envelope (0.16 s)`.
3. Scale final output by `ImpactIntensity` and route through `SA_FoundryImpact3D` (`HRTF`, `Falloff = 22 m`).
