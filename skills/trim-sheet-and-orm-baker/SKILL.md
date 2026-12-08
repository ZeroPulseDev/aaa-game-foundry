---
name: trim-sheet-and-orm-baker
description: Bake and inspect reusable architectural trim sheets and packed ORM in Blender for repeated profiles and material transitions with consistent physical scale.
metadata:
  version: "1.2.0"
---

# Trim Sheet & ORM Baker

Bake one reusable `2 m × 2 m` PBR trim sheet + channel-packed ORM texture set per architectural style, then UV-map every modular building facade, cornice, ledge, mullion, beam, louver vent, and curb onto that single shared material. Resolve `scripts/bake_trim_sheet.py` and `scripts/trim_uv_mapper.py` relative to this skill's directory. Requires Blender 4.5 or newer with Cycles and zero external Python `pip` dependencies.

## Verify the applied shader

Follow the active material output to the actual base color, roughness, metallic and normal sockets. Verify image bindings, color spaces, UV source and scale, normal decode and convention, shader compatibility, and face or engine slot assignment. Verify source and native instance bindings where applicable. Record intentionally disconnected images with their reasons. A loaded texture or exported map list provides intake evidence only. Use the Director's material graph inspection route or equivalent native evidence. Use ORM where it suits the shader and target. Separate or procedural channels with equivalent verification are valid.

## When a trim sheet fits

Choose trims for physically repeatable surface profiles where strip direction, seams and texel scale hold up at the nearest view. Prototype one authored bay and inspect the neutral and intended views before committing the kit. For sculpted regions, hand-painted asymmetry or important silhouettes choose dedicated UVs, authored geometry or a hybrid. Material reuse can reduce permutations. Confirm actual draw counts in the renderer.

| Asset Category | Examples | Route | Rationale |
| --- | --- | --- | --- |
| **Modular Architecture** | Spandrels, lintels, cornices, window frames and repeatable metal beams | Shared trims | Repeat profile and scale consistently and keep enough physical geometry for reveals and joints. |
| **Hero and unique surfaces** | Vehicle body panels, unique weathering, sculpted parts | Dedicated UVs, licensed maps or hybrid | Use a repeatable trim for appropriate secondary parts while retaining unique hero surfaces. |

## Core AAA Technical Standards

1. **Locked Texel Density (`2 m × 2 m` Sheet)**:
   - **4K (`4096 × 4096`)**: `2048 px/m` = **`10.24 px/cm`**
   - **2K (`2048 × 2048`)**: `1024 px/m` = **`5.12 px/cm`**
   - **1K (`1024 × 1024`)**: `512 px/m` = **`2.56 px/cm`** (fast QA iteration)
   - Horizontal `U` always tiles proportionally to real-world face width (`U = width_m / 2.0`), while vertical `V` snaps cleanly inside the target strip's `[v_min, v_max]` band (inset by a 2 px mipmap-safe margin). Never squash or stretch a strip's `U` across arbitrary wall widths.
2. **45° Inward-Bevel Rule**:
   - Every extruded ledge, panel seam, rivet flange, vent frame, and cornice profile on the high-poly source sheet tapers inward at 45° rather than using 90° vertical walls. Front-facing orthographic Cycles rays therefore capture crisp, continuous normal-map bevel gradients without ray misses or hard stair-stepping.
3. **Power-of-Two Strip Layout (`2 m × 2 m` Vertical Stack)**:
   - `base_wall` (`V: 0.0000–0.2500`, `0.500 m`) — Base masonry / poured concrete wall courses with recessed horizontal seams.
   - `upper_wall` (`V: 0.2500–0.4375`, `0.375 m`) — Upper plaster / architectural precast panels with chamfered expansion joints.
   - `cornice_ledge` (`V: 0.4375–0.5625`, `0.250 m`) — 45°-beveled stone/concrete cornice, bracket relief, and overhanging drip ledge.
   - `louver_vent` (`V: 0.5625–0.6875`, `0.250 m`) — Recessed metallic louver vent, angled slats, and slotted grate frame.
   - `metal_beam` (`V: 0.6875–0.8125`, `0.250 m`) — Brushed metallic structural frame/beam with chamfered flanges and rivets.
   - `curb_trim` (`V: 0.8125–1.0000`, `0.375 m`) — Weathered curb/parapet coping trim and conduit/pipe hazard strip.
4. **ORM Channel Packing (3 Final Textures Only)**:
   - `<preset>_albedo.png` (sRGB, baked with all source `Metallic` forced to `0.0` so metallic strips never bake black)
   - `<preset>_normal.png` (Non-Color, OpenGL tangent-space `+Y` up)
   - `<preset>_orm.png` (Non-Color, **`R = Ambient Occlusion`**, **`G = Roughness`**, **`B = Metallic`**, `A = 1.0`)
   - `trim_manifest.json` (exact `[v_min, v_max]`, real-world height in meters, bevel polarity, Color ID, and texel density metadata)
   - `<preset>_trim_qa.png` (`1024 × 1024` 2×2 diagnostic QA contact sheet: Albedo, Normal, ORM, and 3D lit wall/cylinder preview)
5. **8×4 Wall Subdivisions & Vertex-Color Blending (`Col`)**:
   - Large modular walls are subdivided (default 8×4 grid via `subdivide_for_vertex_blend`) and painted into the `Col` color attribute:
     - `Col.R`: Bottom-up ground dampness & splash grime gradient near `Z = 0` (`1.0` at ground contact → `0.0` above dampness height, modulated by procedural noise).
     - `Col.G`: Procedural noise-driven surface wear/damage mask to break up horizontal `U` tiling across long city blocks.
     - `Col.B`: Subtle upper-edge / ambient variation (`0.5–1.0`).

## Step 1 · Bake a Reusable Trim Sheet

Choose a preset (`urban_concrete`, `industrial_scifi`, or `brick_historic`). Iterate at `--res 1024` or `--res 2048`, then bake production packs at `--res 4096`:

```sh
blender --background --python-exit-code 1 --python skills/trim-sheet-and-orm-baker/scripts/bake_trim_sheet.py -- --preset urban_concrete --res 2048 --out workspace/trims/urban_concrete
```

Verify process exit code `0` and `[TRIM_BAKE_OK]`, then open `<preset>_trim_qa.png` with vision to confirm:
- Metallic strips (`metal_beam`, `louver_vent` hardware) have non-black albedo and bright blue-channel values in the ORM panel.
- Top/bottom 45° bevels show clean bright-green (up) and magenta (down) gradients in the Normal panel.
- The 3D lit preview cylinder and wall show crisp specular highlights along beveled edges with zero horizontal wrap seams.

## Step 2 · Map Modular Architecture & Export

### Direct Integration with `arch_kit.py`

Pass `--trim-sheet <dir>` to `skills/aaa-game-director/lib/arch_kit.py` to map exterior walls, cornices, window frames, parapet trim, and louver vents onto the single shared ORM trim material with vertex-color ground grime—eliminating redundant per-building Cycles bakes:

```sh
blender --background --python-exit-code 1 --python skills/aaa-game-director/lib/arch_kit.py -- --config workspace/building.json --trim-sheet workspace/trims/urban_concrete --out workspace/exports/building_a/building_a.glb
```

You can also output a packed `.blend` (`--out workspace/building.blend`) or `.fbx` (`--out workspace/building.fbx`), and combine `--trim-sheet` with `--parallax-interiors`.

### Custom Generator Scripts (`trim_uv_mapper.py`)

```python
import sys
from pathlib import Path
sys.path.insert(0, str(Path("skills/trim-sheet-and-orm-baker/scripts").resolve()))
from trim_uv_mapper import (
    load_trim_manifest,
    create_trim_orm_material,
    map_faces_to_trim_strip,
    subdivide_for_vertex_blend,
)

manifest = load_trim_manifest("workspace/trims/urban_concrete")
trim_mat = create_trim_orm_material(manifest)

subdivide_for_vertex_blend(wall_obj, cuts=6, horizontal_cuts=8, vertical_cuts=4)
wall_obj.data.materials.clear()
wall_obj.data.materials.append(trim_mat)
map_faces_to_trim_strip(
    wall_obj,
    face_indices=range(len(wall_obj.data.polygons)),
    strip_name="base_wall",
    trim_manifest=manifest,
    texel_density_px_per_m=manifest["texel_density_px_per_m"],
    flip_v=False,
)
```

`map_faces_to_trim_strip` enforces upward world-`Z` UV orientation so top/bottom 45° normal bevels never invert into concave divots, insets `V` by 2 px to eliminate mipmap seam bleeding, and locks `U` scale strictly to real-world metric width.

## Step 3 · Engine Shaders (1 Material Draw Call)

Use the ready-to-paste Master Trim Material graphs in [Engine Trim Shaders](references/engine-trim-shaders.md) for Unreal Engine 5 (`VertexColor.R` grime/wetness lerp + split ORM) and Three.js / WebGL (`MeshStandardMaterial` sharing one `_orm.png` across `aoMap`, `roughnessMap`, and `metalnessMap` with vertex-color grime blending).
