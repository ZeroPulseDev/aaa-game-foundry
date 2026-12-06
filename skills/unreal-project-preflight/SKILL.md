---
name: unreal-project-preflight
description: Read metadata for one selected Unreal project, check official integration dependencies, and prepare a Foundry qualification route before native production.
---

# Unreal project preflight

Run `python skills/unreal-project-preflight/scripts/run.py --project tests/fixtures/native/unreal/FoundryAudit.uproject` from a Foundry checkout for the deterministic fixture. For an actual preflight use the selected Unreal .uproject descriptor.

Use `native.detect` to collect installed-editor evidence and `native.route` to combine it with the inspected metadata, platform, asset rights, budget, and target hardware. Add classified observations and uncertainties with `native.reference_spec`. The six quality pillars and independent evidence gates apply to every specialist track.

The executable skill only inspects project metadata. Use the [official tooling audit](../../docs/agents/native-engine-audit.md) for version requirements and the [production roadmap](../../docs/production-roadmap.md) for the editor fixtures that qualify individual specialist workflows.
