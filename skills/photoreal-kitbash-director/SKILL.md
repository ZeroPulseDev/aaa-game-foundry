---
name: photoreal-kitbash-director
description: Refine existing vehicles in Blender with matched clay views, panel fitting and pivot validation. Route new 3D asset requests to the right photoreal production path — CC0 Poly Haven kitbash models, open-source 3D diffusion (Hunyuan3D-2 / TRELLIS 2), or weathered parametric architecture — so agents never default to blocky primitives.
metadata:
  version: "3.1.0"
---

# Photoreal Kitbash Director

For an existing vehicle or articulated model, start with the [vehicle revision workflow](references/vehicle-revision.md). Preserve the editable source and shipped controls. Use matched clay renders to assess contour and lamp fit, reversible offsets to adjust panels, and sampled sweeps to check moving parts. Review the exported model again before runtime testing.

**Hard rule: Never hand-code blocky real-world props out of raw `bmesh` cubes or cylinders.** For newly sourced assets, follow the 3-lane Photoreal Hybrid Foundry routing table below. Resolve sibling `aaa-game-director` paths relative to `skills/aaa-game-director/`.

## Decision Matrix: Choose the Right Lane

| Asset category | Examples | Required lane | Tool / API |
| --- | --- | --- | --- |
| **Everyday & street props** | Concrete barriers, dumpsters, barrels, streetlights, benches, crates, pallets, plants, rocks, chairs, tables, lamps, cables, debris | **Lane 1 · CC0 Photoscanned Kitbash** | `scripts/kitbash_fetcher.py` |
| **Hero sculpted / organic / bespoke assets** | Statues, creatures, gnarled trees, custom sci-fi machinery, damaged rubble piles, bespoke weapons, stylized hero furniture | **Lane 2 · Open-Source 3D Diffusion** | `scripts/ai_3d_bridge.py` (`hunyuan3d` / `trellis2`) |
| **Architecture, facades, roads & modular shells** | Multi-story buildings, storefronts, interiors, sidewalks, curbs, bridges, industrial gantries | **Lane 3 · Parametric + AAA Weathering** | `lib/arch_kit.py` + `lib/weathering_shader.py` + `parallax-interior-baker` |

When an asset spans two lanes (for example, a weathered urban storefront with street barriers and a hero rooftop statue), **compose the lanes together**: build the structural shell with Lane 3, dress it with Lane 1 kitbash props, and drop in Lane 2 hero centerpieces.

---

## Lane 1 · CC0 Photoscanned Kitbash (Poly Haven Models)

Search the live Poly Haven CC0 3D catalog first before writing a single line of geometry. Keep queries short and limit results to 3–5 entries to stay token-efficient.

```sh
python skills/aaa-game-director/scripts/kitbash_fetcher.py --search "concrete barrier" --limit 5
python skills/aaa-game-director/scripts/kitbash_fetcher.py --fetch concrete_road_barrier --res 2k
```

Inside a Blender generator script, import and place cached CC0 models directly in world-space meters (grounded automatically at `Z = 0` before translation):

```python
from kitbash_fetcher import import_kitbash_asset

import_kitbash_asset(
    "concrete_road_barrier",
    location=(2.4, -3.5, 0.0),
    rotation=(0.0, 0.0, 12.0),
    scale=(1.0, 1.0, 1.0),
    res="2k",
    apply_weathering=True,
    weathering_preset="concrete",
)
```

Use `res="2k"` during visual iteration and `res="4k"` for final hero releases. Do not build barrels, lights, barriers, furniture, or plants from `bmesh` primitives when a real CC0 scan exists.

---

## Lane 2 · Open-Source 3D Diffusion (Hero Sculpted & Organic Props)

Use `ai_3d_bridge.py` when no real-world CC0 scan matches the brief's unique organic or sculpted silhouette. The bridge calls a local or self-hosted **Hunyuan3D-2** or **TRELLIS 2** API server and automatically pipes the returned `.glb` through `blender_factory.py` for metric scaling, `Z = 0` grounding, LOD0–LOD2 decimation, and `UCX_` convex collision.

```sh
# Local / self-hosted Hunyuan3D-2 API server
python skills/aaa-game-director/scripts/ai_3d_bridge.py \
  --provider hunyuan3d --endpoint http://localhost:8080 \
  --prompt "weathered bronze gargoyle statue perched on cracked stone plinth" \
  --target-height 1.8 --weathering metal --tex-res 2k \
  --out workspace/staging/gargoyle/1/gargoyle.glb

# Local / self-hosted TRELLIS 2 server from a reference concept image
python skills/aaa-game-director/scripts/ai_3d_bridge.py \
  --provider trellis2 --endpoint http://localhost:7860 \
  --image workspace/refs/hero_monolith.png \
  --target-height 2.4 --weathering concrete --tex-res 2k \
  --out workspace/staging/monolith/1/monolith.glb
```

Already have a locally generated `.glb` from ComfyUI or a standalone diffusion UI? Pass `--input-glb path/to/raw.glb` to run the exact same metric scaling, grounding, weathering, LOD, and collision pipeline.

---

## Lane 3 · Parametric Architecture + AAA Weathering

Use `lib/arch_kit.py` and `lib/hard_surface.py` for repeatable, exact-dimension architectural shells, facades, storefronts, and modular structural tiles.

- **Always wrap exterior surfaces with `ZP_AAA_Weathering`** (`lib/weathering_shader.py`):
  - Triplanar/box-mapped 2K–4K PBR breakup & vertical rain streaks (zero stretched UVs or flat walls).
  - Crevice dirt (`ShaderNodeAmbientOcclusion`, `distance=0.45m`) darkening corners, window sills, and pipe joints while pushing crevice roughness to `0.85–0.95`.
  - Ground dampness & grime gradient (`Z = 0.0m` to `1.2m`) modulated by multi-scale noise so every wall grounds naturally into the street.
  - Edge wear (`ShaderNodeNewGeometry` Pointiness) subtly exposing worn concrete or scuffed bare metal edges.
- **Pair facades with `parallax-interior-baker`** when windows need realistic room depth on two triangles without oblique lighting seams or backface shadow bleed.
- **Never leave clean flat roofs or blank side walls**: use `arch_kit.py`'s beveled rooftop mechanical detail, wall vents, meter boxes, stringcourses, and `kitbash_props=[...]` to dress roofs and sidewalks with real CC0 scans.

```python
from weathering_shader import apply_weathering

apply_weathering(my_pbr_material, preset="concrete")  # presets: concrete, brick, trim, metal, roof, default
```

---

## Verification & Showcase

1. **2×2 Visual QA Gate**: Run `visual_qa_sheet.py` and inspect every asset for flat/plastic shading, clean unweathered ground seams, stretched UVs, or blocky silhouettes. Reject any "Robloxy" primitive asset and re-route it to Lane 1, Lane 2, or weathered Lane 3.
2. **360° Turntable Showcase**: For approved hero assets, render a 72-frame dark-studio `.mp4` turntable with `scripts/render_turntable.py` using AgX tone mapping, raking key lighting, subtle floor reflections, and denoising.
