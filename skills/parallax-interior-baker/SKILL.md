---
name: parallax-interior-baker
description: Bake two-triangle parallax window interiors for architectural facades, city blocks, apartments, and storefronts in Blender, Unreal Engine 5, or Three.js. Use when a facade needs visible room depth from changing viewpoints, using modeled rooms or calibrated 360-degree interior images.
---

# Parallax Interior Baker

Choose one path per room bundle. Keep the final window at two triangles. Resolve `scripts/bake_parallax_room.py` relative to this skill's directory. Use Blender 4.5 or newer with Cycles.

## Path A · 3D room to cubemap

Choose `office`, `apartment`, or `cyber_loft`. The baker creates a closed room shell, a separate `Assets` furniture collection, and warm and cool light sources. Review at 512 per face before baking at 1024 or 2048.

```sh
blender --background --python-exit-code 1 --python skills/parallax-interior-baker/scripts/bake_parallax_room.py -- --preset apartment --res 512 --out workspace/parallax/apartment
```

Use the room blend to revise the set, materials, and lights. Keep all six cubemap cameras at the panoramic camera's optical center. Use square 90-degree perspective faces to produce a continuous cubemap.

## Path B · Equirectangular photo to parallax

Provide a licensed, full 2:1 360-degree image. Mark four floor corners in image-top-origin normalized UVs, in front-left, front-right, back-right, back-left order as seen facing inward from the selected window. Supply `ceiling_height_ratio` as ceiling height divided by the front wall width. The camera must be inside the room and above the floor. The calibration corrects panorama tilt and reports relative dimensions and the offset of the camera.

```json
{
  "floor_corners": [[0.125, 0.6402], [0.875, 0.6402], [0.625, 0.6402], [0.375, 0.6402]],
  "ceiling_height_ratio": 0.7,
  "prop_cards": [{"path": "plant.png", "position": [0.7, 0.42, 0.32], "size": [0.24, 0.45]}]
}
```

`prop_cards` is optional. PNG cards use straight alpha. Coordinates are normalized X from the left, depth from the window, and Z from the floor. Card size is relative to room width and height. Paths in calibration JSON are relative to that file. For either path, add one extra card with `--prop-png workspace/input/plant.png --prop-pos 0.7,0.42,0.32`.

```sh
blender --background --python-exit-code 1 --python skills/parallax-interior-baker/scripts/bake_parallax_room.py -- --photo workspace/input/room.jpg --calibration workspace/input/room.json --res 1024 --out workspace/parallax/photo
```

## Verify and integrate

Require exit code 0 and `[PARALLAX_OK]`. Check the 2:1 panorama, both cross atlases and the six individual faces. Inspect `*_qa.png` and its left/right source frames. The far wall and props should shift relative to the frame, the side walls should trade prominence, and atlas boundaries should show neither rotation errors nor bleed. Check transparent card edges and occlusion if used.

Keep the JSON, the atlases and any cards together. Open `*_window.blend` to use the reusable `ZP_ParallaxInterior` node group. The GLB and FBX are two-triangle carriers with a frontal preview. Apply the native material using the accompanying metadata for runtime parallax. The Radiance `*_unreal.hdr` file is a long-lat TextureCube import source. [Engine shaders](references/engine-shaders.md)

For architectural facades, pass the bundle JSON to `arch_kit.py --parallax-interiors` or `build_building(parallax_interiors=...)`. Review the resulting building from street level at opposing angles. Pack shared atlas textures when handing off a Blender file. For realtime assembly, put the native material on each exported window carrier and preserve a unique room seed per window.

```sh
blender --background --python-exit-code 1 --python skills/aaa-game-director/lib/arch_kit.py -- --config workspace/building.json --parallax-interiors workspace/parallax/apartment/apartment.json --out workspace/building.blend
```
