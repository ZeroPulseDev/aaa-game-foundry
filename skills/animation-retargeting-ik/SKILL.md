---
name: animation-retargeting-ik
description: Animation production, retargeting and IK through Foundry registry ops (anim.procedural_clips, anim.validate_clip, anim.animator_simulate, anim.sample_clip, ...). Executable, contract-checked; PROTOTYPE mannequin / procedural clips, never photoreal or production characters.
---

# Animation production, retargeting and IK

Generate and validate procedural engineering clips (idle, walk, run, jump, fall, turns; labelled, not motion capture), run the runtime animator over a locomotion graph (blend space, transitions, events, root motion), retarget a clip onto a skeleton with different proportions, names and rest pose with bone-direction agreement, and solve IK (reachable + unreachable limb targets, terrain foot placement).

## Run

```
python skills/animation-retargeting-ik/scripts/run.py --out workspace/skills/animation
```

Optional `--job job.json` (schema: `schemas/job.schema.json`), `--report report.json`. Exit 0 = every check passed, 1 = a check failed (see `checks`), 2 = invalid input (structured error with a repair hint).

## Ops used (discover contracts with `python -m foundry op <name>`)

- `anim.procedural_clips`
- `anim.validate_clip`
- `anim.animator_simulate`
- `anim.sample_clip`
- `anim.retarget`
- `ik.limb`
- `ik.foot_placement`

The same ops are available through the CLI (`python -m foundry run-op`), recipes (`foundry/production/recipes/character_animation.json`, `third_person_gameplay.json`) and the MCP adapter.

## Rules

- Reports are labelled `quality: prototype`. Do not present the mannequin or procedural clips as production assets.
- Do not lower check thresholds to make a run pass; fix the input or the implementation.
