"""Open a qualified skinned glTF or licensed FBX/BVH file in a fresh local Blender job.

Run with --background --factory-startup --disable-autoexec --python this_file -- input output.blend.
"""
from pathlib import Path
import sys

import bpy


def main():
    if bpy.app.version < (4, 5, 0) or bpy.app.version[0] not in (4, 5):
        raise RuntimeError("Stage 7 supports the Blender 4.5/5.x adapter contract")
    source, target = map(lambda p: Path(p).resolve(), sys.argv[sys.argv.index("--") + 1:])
    if target.suffix.lower() != ".blend" or target.exists() or not source.is_file():
        raise ValueError("Supply an existing input and a new .blend in an approved workspace")
    bpy.ops.wm.read_factory_settings(use_empty=True)
    fmt = source.suffix.lower()
    if fmt in (".glb", ".gltf"):
        bpy.ops.import_scene.gltf(filepath=str(source))
    elif fmt == ".fbx":
        bpy.ops.import_scene.fbx(filepath=str(source))
    elif fmt == ".bvh":
        if not hasattr(bpy.types, "IMPORT_ANIM_OT_bvh"):
            raise RuntimeError("Install or enable a compatible local BVH importer first")
        bpy.ops.import_anim.bvh(filepath=str(source))
    else:
        raise ValueError("Choose a scoped, rights-approved glTF/GLB, FBX or BVH")
    armatures = [o for o in bpy.context.scene.objects if o.type == "ARMATURE"]
    meshes = [o for o in bpy.context.scene.objects if o.type == "MESH"]
    if "FINISHED" not in bpy.ops.wm.save_as_mainfile(filepath=str(target)):
        raise RuntimeError("Blender did not save the editable job")
    import json

    print(json.dumps({"version": bpy.app.version_string, "armatures": len(armatures), "meshes": len(meshes),
                      "actions": len(bpy.data.actions), "editable_project": target.name}))


if __name__ == "__main__":
    main()
