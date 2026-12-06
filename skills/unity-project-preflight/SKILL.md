---
name: unity-project-preflight
description: Read metadata for one selected Unity project, check official integration dependencies, and prepare a Foundry qualification route before native production.
---

# Unity project preflight

Run `python skills/unity-project-preflight/scripts/run.py --project tests/fixtures/native/unity` from a Foundry checkout for the deterministic fixture. For an actual preflight use the selected Unity project directory.

Use `native.detect` to collect installed-editor evidence and `native.route` to combine it with the inspected metadata, platform, asset rights, budget, and target hardware. Add classified observations and uncertainties with `native.reference_spec`. The six quality pillars and independent evidence gates apply to every specialist track.

The executable skill only inspects project metadata. Use the [official tooling audit](../../docs/agents/native-engine-audit.md) for version requirements and the [production roadmap](../../docs/production-roadmap.md) for the editor fixtures that qualify individual specialist workflows.
