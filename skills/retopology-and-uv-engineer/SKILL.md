---
name: retopology-and-uv-engineer
description: Validate meshes in Blender or in GLB, FBX and OBJ files against per-component rule profiles: closure, manifoldness, degenerate and micro faces, winding, normals, islands, quads and poles, surface continuity, UV presence, range, degeneracy and overlap, and BVH self-intersection. Retopology and LOD generation arrive in Phase 2D.
metadata:
  version: "2.0.0-phase2a"
---

# Retopology and UV Engineer (Phase 2A: validation)

Phase 2A delivers the validators. Retopology, LOD generation and UV packing are planned for Phase 2D and are not claimed here.

## Execution contract

`python skills/retopology-and-uv-engineer/scripts/validate_asset.py --input <file.glb|.fbx|.obj> --profile <profile> [--profiles JSON] --out report.json`

Exchange formats split vertices at UV seams and hard edges; exact duplicates are welded before topology checks and the weld count is reported.

## Profiles (`foundry/geometry/validate.py`)

| Profile | For |
| --- | --- |
| `subd_cage` | subdivision cages: closed, quads only except caps, continuity, UVs |
| `class_a_shell` | smooth outer skins: continuity p99 dihedral ≤ 20° |
| `class_a_shell_cut` | outer skins with deliberate cut-outs |
| `mechanical_part` | closed machined or cast solids |
| `open_panel` | glass and decals: boundaries allowed |

Every check reports `pass`, `fail` or `unverified`; `unverified` fails.

## Dependencies

Python 3.10+ with NumPy; Blender 4.2+ for file import and BVH self-intersection.
