---
name: third-person-locomotion
description: Locomotion and third-person gameplay foundations through Foundry registry ops (character.controller_simulate, camera.orbit_follow, gameplay.npc_follow_path, gameplay.target_select, ...). Executable, contract-checked; PROTOTYPE mannequin / procedural clips, never photoreal or production characters.
---

# Locomotion and third-person gameplay foundations

Run the deterministic character controller (walk / run / sprint, acceleration, gravity, exact jump apex, walls, steps, slopes, camera-relative input, fixed step) on an arena, the obstruction-aware orbit camera, an NPC following a nav.grid_path route, target selection with line of sight, interaction prompts and the combat hit-query interface (interface only; no combat system).

## Run

```
python skills/third-person-locomotion/scripts/run.py --out workspace/skills/third_person
```

Optional `--job job.json` (schema: `schemas/job.schema.json`), `--report report.json`. Exit 0 = every check passed, 1 = a check failed (see `checks`), 2 = invalid input (structured error with a repair hint).

## Ops used (discover contracts with `python -m foundry op <name>`)

- `character.controller_simulate`
- `camera.orbit_follow`
- `gameplay.npc_follow_path`
- `gameplay.target_select`
- `gameplay.interaction_query`
- `combat.hit_query`

The same ops are available through the CLI (`python -m foundry run-op`), recipes (`foundry/production/recipes/character_animation.json`, `third_person_gameplay.json`) and the MCP adapter.

## Rules

- Reports are labelled `quality: prototype`. Do not present the mannequin or procedural clips as production assets.
- Do not lower check thresholds to make a run pass; fix the input or the implementation.
