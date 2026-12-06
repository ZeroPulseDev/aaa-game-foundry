---
name: unreal-native-production
description: Prepare and run a project-scoped Unreal 5.8 static asset import and Geometry Scripting fixture with PBR material instances, UV and collision checks, scene assembly, and editor evidence. Use for native Unreal authoring and qualification of validated portable assets.
---

# Unreal native production

1. Run `native.inspect` for read-only metadata of the explicitly selected project. Use `native.compile_asset` to turn technical or appearance references into authored requirements.
2. Run `python skills/unreal-native-production/scripts/run.py` for the isolated preparation preview. Run with `--prepare` for the original inspection console, or include `--input` with an approved native-stage2-request. Resolve unsupported features using `native.material_bindings`.
3. For an authorized job, use `--run-job <generated-job> --authorize --experimental` to submit the generated project to the resource guard. The bridge requires Unreal 5.8, PythonScriptPlugin, GeometryScripting, Interchange and InterchangeEditor. Geometry Scripting editor bindings require experimental opt-in. A resource deferral leaves the project available for a later review.
4. Check the receipt for native construction and external import, scale, materials, UVs, collision, hierarchy, interaction and level save. Review the editor log on failure. Repair the named component or qualified engine mismatch, then prepare a fresh isolated project.

Reuse the inspection-console recipe and the schemas in `contract.json`. Python 3.11+ and NumPy handle preparation. L2 covers the portable data and guard behavior. L1 covers editor execution code until a native receipt passes. The commandlet verifies editor-side data. Runtime input, shader appearance, gameplay captures and production sign-off require separate native evidence.
