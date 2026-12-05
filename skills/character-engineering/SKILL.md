---
name: character-engineering
description: Character engineering: construction, skeletal rigging and skinning through Foundry registry ops (character.build_skeleton, character.build_mesh, character.assemble, rig.rest_matrices, ...). Executable, contract-checked; PROTOTYPE mannequin / procedural clips, never photoreal or production characters.
---

# Character engineering: construction, skeletal rigging and skinning

Build a parametric humanoid (proportions, landmarks, 22-joint skeleton with joint orientation and constraints, sockets, capsule + hurtboxes, dimensions, T / A rest pose), validate rest / inverse bind matrices and skin weights, demonstrate linear-blend-skinning vertex deformation and constraint clamping, validate equipment attachment and export a skinned, animated glTF whose deformation is re-checked from the exported data. Mesh is a PROTOTYPE mannequin.

## Run

```
python skills/character-engineering/scripts/run.py --out workspace/skills/character
```

Optional `--job job.json` (schema: `schemas/job.schema.json`), `--report report.json`. Exit 0 = every check passed, 1 = a check failed (see `checks`), 2 = invalid input (structured error with a repair hint).

## Ops used (discover contracts with `python -m foundry op <name>`)

- `character.build_skeleton`
- `character.build_mesh`
- `character.assemble`
- `rig.rest_matrices`
- `rig.skin_weights_validate`
- `rig.skin_mesh`
- `rig.apply_constraints`
- `character.to_gltf`

The same ops are available through the CLI (`python -m foundry run-op`), recipes (`foundry/production/recipes/character_animation.json`, `third_person_gameplay.json`) and the MCP adapter.

## Rules

- Reports are labelled `quality: prototype`. Do not present the mannequin or procedural clips as production assets.
- Do not lower check thresholds to make a run pass; fix the input or the implementation.
