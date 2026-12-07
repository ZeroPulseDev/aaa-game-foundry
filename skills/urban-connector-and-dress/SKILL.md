---
name: urban-connector-and-dress
description: Read scene_manifest.json building bounds and streetlamp placements to procedurally generate catenary overhead cables, perpendicular emissive neon wall signage, flush manhole covers, and curb-to-wall damp grime strips that tie disconnected buildings into a believable urban level.
metadata:
  version: "4.1.0"
---

# Urban Connector & Dress

Standalone buildings and street props still read as isolated kit pieces until overhead infrastructure, projecting signage, and street-level utility decals visually tie them together.

Start from plausible service routes. Terminate cables at insulators or service heads, connect conduit to equipment, attach signage to structure and place access covers where services need inspection. Keep signage and service hardware clear of thresholds, headroom and important sightlines. Inspect one approach and one close view before repeating a pattern. When using `scripts/build_urban_connectors.py`, pass the validated `scene_manifest.json` to drive the generator's anchors. Use native placement or authored parts for more specific supports and clearances.

## What This Module Builds

1. **Catenary Overhead Cables (`build_catenary_cables`)**:
   - Computes opposing building facade bounds and streetlamp coordinates from `scene_manifest.json`.
   - Spans multi-strand sagging cable bundles across the street between opposing building eaves/rooftops and diagonal utility feeder lines to streetlamp posts using hyperbolic cosine (`cosh`) catenary curves, complete with wall insulator brackets.

2. **Emissive Wall-Mounted Signage (`build_neon_signage`)**:
   - Mounts 2–3 weathered steel-bracket perpendicular neon blade signs and lightboxes directly onto opposing building facades (`Z = 3.5–5.8 m`).
   - Uses high-contrast magenta, electric cyan, and amber emissive tubes/faces baked cleanly into the portable `emission` atlas so they cast colored reflections onto wet puddles in WebGL (`UnrealBloomPass` + PMREM) and UE5 (Lumen GI & Reflections).

3. **Ground Decals & Curb Detail (`build_ground_decals`)**:
   - Generates flush cast-iron manhole covers (`Z = 0.004 m`) along the street centerline and subtle dark damp grime strips tucked along curb-to-wall seams.

## Usage

### Standalone Blender CLI

```sh
blender --background --python-exit-code 1 --python skills/urban-connector-and-dress/scripts/build_urban_connectors.py -- --manifest workspace/scene_manifest.json --mode all --out workspace/urban_connectors.blend
```

Modes: `aerial` (catenary cables + neon wall signage strictly above `Z >= 3.2 m`), `ground` (manhole covers + curb-to-wall grime strips), `all`.

### Inside a Manifest Generator Script (Phase 3.5)

```python
from build_urban_connectors import build_urban_connectors

# Place aerial connectors at their measured world XY center and min_z (>= 3.2 m)
# so their convex hull stays cleanly above player headroom in both UE5 and WebGL.
build_urban_connectors("workspace/rainy_alley/scene_manifest_webgl.json", mode="aerial")
```
