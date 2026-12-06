---
name: unity-native-preparation
description: Prepare an isolated Unity 6 static asset fixture from technical and appearance requirements, with native Mesh API data, materials, ModelImporter inputs, Prefab, scene, collision, and LODGroup scaffolding. Use when qualifying portable assets for URP or HDRP.
---

# Unity native preparation

1. Use `native.inspect` for read-only project/package information. Compile attributed technical or appearance observations with `native.compile_asset`. Check the source package and engine material map before preparing the project.
2. Run `python skills/unity-native-preparation/scripts/run.py --profile urp --prepare`, or use HDRP for a compatible target. Include `--input` for a custom approved native-stage2-request. The inspection-console recipe can preview either engine without creating a project.
3. Python 3.11+ and NumPy prepare the exchange and direct Mesh API inputs. Open the generated project in Unity 6000.0.25f1 with its pinned pipeline package when the Editor is available. Assign a matching URP or HDRP asset in Graphics settings. Run `Foundry/Run Isolated Fixture Checks` or the documented batch entry point.
4. Check model import, dimensions, material slots, hierarchy, sockets, collision, the lever and the prefab/scene. A missing pipeline fails explicitly. Correct the requested pipeline or material issue and prepare a clean job. Use the scoped build command only after editor checks pass.

L2 covers portable input preparation. The C# bridge is L1 and requires native compilation and runtime acceptance. Skeletal data, packaged performance and visual fidelity remain separate gates. See `contract.json` for schemas and the Stage 2 checkpoint for execution details.
