# Batch 5 handoff · Advanced graphics and materials

The owner accepted Batch 4 as an engineering checkpoint at `0a9a986da26f84ac6f1470ab603d67372794982b` and `5e90b9510be04e739400f2ac62ea2291a3c2ded5`. Batch 5 adds 19 executable operations, 14 inventory entries, and seven versioned department schemas. Foundry now exposes 173 operations, 97 capability entries, and 32 schemas. [Capability inventory](capability_inventory.md) · [Contract catalog](../modeling_ops.md) · [Schema index](../../foundry/schemas/departments/index.json)

## Try the graphics lab

Run these commands from the repository root with Python 3.11+, NumPy, Pillow, and psutil installed.

```powershell
$env:PYTHONPATH='.'
node runtime/threejs/graphics/sim_selftest.mjs
python -m foundry.production.graphics_fixture --check
python -m http.server 8000 --bind 127.0.0.1
```

Open `http://127.0.0.1:8000/runtime/threejs/graphics/`. Drag to orbit and use the arrow keys to travel between chunks. The lab uses the existing Crossroads world and includes a surface display, instanced vegetation, light and exposure controls, day/night, rain, and quality settings. Switch material AO, shadows, reflections, bloom, grading, and depth fog independently. The preset budgets limit lights, shadows, texture resolution, active chunks, and render targets. The HUD displays draw and triangle counters, renderer object counts, and an asset texture estimate. [Graphics lab](../../runtime/threejs/graphics/index.html)

Generate a texture pack with original PNG channels, a glTF material, and per-image provenance and hashes. The source recipes offer asphalt, concrete, brushed metal, painted metal, carbon fiber, leather, fabric, glass, wood, and stone/soil.

```powershell
python skills/graphics-engineering/scripts/run.py --preset painted-metal --size 64 --out workspace/painted-metal
python -m foundry recipe run foundry/production/recipes/graphics_surface_library.json
python -m foundry recipe run foundry/production/recipes/graphics_wet_lighting.json
```

## Reusable operations

| Area | Operations | Result |
| --- | --- | --- |
| Physical surfaces | `material.pbr_contract`, `material.normal_detail`, `material.pbr_gltf` | Linear-light PBR contract, dielectric Fresnel, optional conductor optical coefficients, RNM, and embedded glTF with explicit primitive assignment |
| Texture synthesis | `material.texture_pattern`, `material.surface_maps`, `material.surface_preset` | Periodic noise, fBm, cellular/Voronoi, grain and weave, derived normals, roughness, metallic masks, variation, scratches, dirt, wear, and optional input geometry masks |
| Texture processing | `material.texture_process`, `material.texture_combine`, `material.texture_atlas`, `material.texel_density`, `material.texture_manifest`, `material.texture_compress` | Linear-light filtering, normal conventions and mips, mask blending, channel packing, UV dilation and atlasing, density, provenance, decoded byte estimates, and optional local KTX2 encoding |
| Environment | `graphics.lighting_spec`, `graphics.weather_step`, `graphics.wet_surface`, `graphics.reflection_select` | Light/shadow descriptions, supplied probe selection, approximate sun and sky evolution, fog, wind, rain and drying, and wet material response |
| Rendering and streaming | `graphics.backend_mapping`, `graphics.quality_budget`, `graphics.streaming_policy` | WebGL bindings and fallbacks, budget accounting and measured-frame inputs, cancellable priority queue, deduplication, retries and resource residency |

The WebGL adapter binds physical materials, layered clearcoat, anisotropy, transmission, volume attenuation, sheen, normals and baked material AO. It supports an HDR PMREM environment, single-map shadows, exposure and tone mapping, spatial anti-aliasing and MSAA-capable target configuration, highlight bloom, saturation grading, and depth fog. The lab uses a procedural HDR sky and a local probe tint. Unreal has parameter, texture, actor, and unit mappings, and native C++ has data declarations. Chromium exposed WebGPU access. The verified vendor renderer used WebGL2. [Three.js physical-material reference](https://threejs.org/docs/pages/MeshPhysicalMaterial.html) · [glTF 2.0 specification](https://registry.khronos.org/glTF/specs/2.0/glTF-2.0.html) · [Native declarations](../../runtime/cpp/include/foundry_graphics.hpp)

## PNG regression resolution

The runtime and character sync tests both called the same fixture comparison. Their invariant is equivalent usable fixture data. Models, buffers, animation, external URIs, image descriptors, PNG headers and metadata retain exact comparisons. The old code also compared compressed image strings byte-for-byte. The single differed image at the accepted Batch 3 baseline decoded to the same 64×64 RGBA pixels with identical pre-filtered scanlines. Both valid encodings were 205 bytes.

The fixture check now validates every PNG chunk CRC, the bounded compressed stream and the decoder. It compares exact decoded samples and all non-IDAT chunks. Tests exercise independent compression levels, changed pixels, changed metadata, a corrupt CRC, trailing bytes and a changed glTF buffer reference. Package manifests retain a SHA-256 for each actual PNG payload. The existing checked mannequin and both original tests remain in place. [Original failure evidence and renderer counts](../../benchmarks/graphics/batch5-evidence.json)

## Verification boundaries

The combined Tier 1 and Tier 2 selection recorded 415 passes and one owner-deferred C++ deselection. Its sole failure was a discovery assertion that still required exactly five material operations. The assertion now checks every legacy and new material operation and retains the 140-character summary limit. The final affected selection passed all 107 cases, including both PNG regressions and the discovery check. Schema synchronization, capability inventory, compilation, graphics-fixture reproduction, and the existing Python/JavaScript conformance suite also passed.

The headless Node check covers asynchronous cancellation, stale-request rejection, request coalescing, priority, cache ownership, retries and 20 repeated release cycles. Python and Node agree on the weather and wetness sample vectors within `1e-12`. A guarded Chromium run with software WebGL2 executed the graphics lab and both earlier browser tests. The lab rendered three dry/wet/unload cycles. Each cycle returned from 62 geometries and 34 textures to the same 1 geometry and 7 textures before full teardown. The resource owner table was empty after teardown. A loaded medium-profile frame counted 151 draw calls and 10,548 submitted triangles including renderer passes. Wet pavement reduced its display roughness factor from 1.00 to 0.658.

Python's fixture export produced 41,975 bytes of JSON with ten surfaces and 27 bound textures. The Node run took 7.4 ms and sampled 57.6 MiB of process RSS. At browser verification the guard measured 4.68 GiB free memory and 5.3% host CPU. These results cover renderer-reported object counts and host/process measurements. Hardware GPU performance and VRAM remain open.

The texture outputs are engineering references. High-poly-to-low-poly projection, advanced ray AO, shader subsurface, cascaded shadows, SSR, temporal effects, volumetrics, motion blur, hardware ray tracing, global illumination and dynamic probe capture remain separate work. The `toktx` wrapper needs an installed compressor for encoding verification. Unreal and standalone native mapping remain uncompiled. Tier 3 browser acceptance remains an owner gate even though the registered browser tests passed on this host.

## Open work and next batch

Keep Kestrel GT V3 paused. Keep C++ conformance, Unreal compilation, external MCP acceptance, advanced character generation, automatic skin weighting, animation import, combat, opponent AI, traffic lane changes, menus, packaging, advanced LOD and retopology, bridge and tunnel production, and multi-floor traversal open.

Recommended Batch 6 is a single-scene hardware graphics acceptance pass with authored asset provenance, repeatable captures and measured frame times. Follow it with one production texture-baking path and texture compression verified end to end. [Machine-readable handoff](handoff.json) · [Regression backlog](../regression_backlog.md)
