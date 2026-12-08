---
name: world-ground-and-road-architect
description: Plan and build visible roads, curbs, drainage, pavement transitions and urban structure with believable grades, coordinated pedestrian clearance and surface weathering. Use the Blender generator when it fits the reference.
metadata:
  version: "4.2.0"
---

# World Ground & Road Architect

Establish the reference's section, pedestrian route, threshold heights, drainage paths and near-camera ground features. Inspect a representative transition from façade to pavement and gutter before repeating it. Keep a flush, raised or irregular curb where the reference and route support that choice. Treat generator offsets and material values below as presets. See the [construction guidance](../aaa-game-director/references/production-craft.md) for roads, viaducts and surface response.

Resolve `scripts/build_street_ground.py` relative to this skill's directory. Use Blender 4.5 or newer with Cycles/EEVEE and cached Poly Haven PBR maps via `skills/aaa-game-director/scripts/pbr_fetcher.py`.

## Ground transition review

At player viewing distance, inspect a representative transition spanning the applicable paving, joints, curb, gutter, drainage and thresholds. Repeat at a grazing light angle with the same geometry and camera. Review wet and dry breakup, grade, slab irregularity, believable joint widths, runoff and localized wear. Check standing water sits flush in depressions and channels. Raised-looking water and exaggerated paving gaps require an explicit reference observation and a documented interpretation.

Inspect the visible surface and collision proxy independently. Check slopes, steps and seam transitions with visible geometry first. Then compare the collision surface against grades and thresholds and test the authored route in runtime where required. A sweep or sampled proxy does not establish appearance or route completion.

## What This Module Builds

1. **Wet Asphalt Road Deck (`build_road_deck`)**:
   - Uses cached 2K/4K Poly Haven asphalt PBR textures (`asphalt_02` / `asphalt_03`) mapped at real-world metric scale.
   - Injects a multi-scale procedural **puddle mask** directly into the Principled BSDF graph:
     - Standing puddles: `Roughness = 0.03–0.08` (mirror-like wet reflections), flattened normal relief, darkened wet-asphalt albedo.
     - Damp surrounding asphalt: `Roughness = 0.35–0.65`, preserved aggregate normal detail, subtle worn tire-track variation and rain-soaked gutter darkening.
   - Bakes cleanly through `blender_factory.py` into portable glTF/FBX roughness, normal, and base-color atlases.

2. **Raised Sidewalks, Beveled Curbs & Storm Drains (`build_sidewalk_curb`)**:
   - `0.15 m` raised concrete walkways running flush against building footprints with slab expansion joints and `ZP_AAA_Weathering` damp grime along curb and wall seams.
   - `2`-segment beveled granite curb stones (`add_weighted_bevel`) separating road from sidewalk.
   - Recessed cast-iron curb storm drains with iron grate bars tucked into the curb gutter at realistic drainage intervals.

3. **Horizon Skyline & Flank Silhouette Framing (`build_skyline_cluster` / `build_skyline_ring` / `build_flank_shells`)**:
   - Low-poly dark silhouette towers placed `40–90 m` outside the playable bounds so street-level and elevated cameras never see an empty void.
   - `build_flank_shells` adds 2–4 dark perimeter silhouette shells just behind hero alley buildings so high-angle camera orbits never expose an empty void on the flanks.
   - Sparse faint warm and cyan emissive window strips baked into the skyline emission atlas to catch distant dusk fog and bloom.

## Usage

### Standalone Blender CLI

```sh
blender --background --python-exit-code 1 --python skills/world-ground-and-road-architect/scripts/build_street_ground.py -- --mode all --length 24 --road-width 4.6 --sidewalk-width 4.8 --out workspace/world_ground.blend
```

Modes: `road`, `sidewalk`, `skyline_cluster`, `skyline_ring`, `flanks`, `all`.

### Inside Manifest Generator Scripts (Recommended for Phase 3.5)

```python
from build_street_ground import build_road_deck, build_sidewalk_curb, build_skyline_cluster

# 1. Playable wet asphalt road deck (place at Z = -0.06 so top sits at Z = 0.00 m)
build_road_deck(length=24.0, width=4.6, thickness=0.06, puddle_coverage=0.42)

# 2. Raised 0.15 m beveled sidewalk + storm drains (place flanking road along ±Y)
build_sidewalk_curb(length=24.0, width=4.8, height=0.15, drain_count=3)

# 3. Distant horizon skyline silhouette cluster (place 45–75 m outside playable bounds)
build_skyline_cluster(span_x=86.0, depth_y=22.0, min_height=18.0, max_height=46.0, seed=41)
```

## Collision & Grounding Contract

- Place the road deck so its asphalt surface sits at `Z = 0.0 m` (`position: [0, 0, -0.06]` for a `0.06 m` slab) so neither UE5's standing capsule sweep (`Z >= 0.10 m`) nor WebGL collision (`Z >= 0.23 m`) is obstructed.
- Place raised `0.15 m` sidewalks strictly outside the central walkable carriageway, and rest sidewalk props (`z = 0.15 m`) cleanly on top of the sidewalk surface.
- Place skyline backdrop clusters `45–75 m` outside the playable perimeter so their hulls never intersect the playtest route.
