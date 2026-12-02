"""Reusable Blender hard-surface modeling operations in meters."""

import math

import bpy


def add_weighted_bevel(obj, width=0.012, segments=2):
    """Add angle-limited edge highlights followed by weighted corner normals."""
    if obj.type != "MESH" or not math.isfinite(width) or width <= 0 or type(segments) is not int or segments < 1:
        raise ValueError("provide a mesh, positive bevel width, and at least one segment")
    for face in obj.data.polygons:
        face.use_smooth = True
    # Blender 4.0 requires Auto Smooth for custom normals. Newer versions always support them.
    if hasattr(obj.data, "use_auto_smooth"):
        obj.data.use_auto_smooth = True
    bevel = obj.modifiers.new("Foundry Edge Bevel", "BEVEL")
    bevel.width = width
    bevel.segments = segments
    bevel.limit_method = "ANGLE"
    bevel.harden_normals = True
    normals = obj.modifiers.new("Foundry Weighted Normals", "WEIGHTED_NORMAL")
    normals.keep_sharp = True
    obj["foundry_beveled"] = True
    return bevel, normals


def boolean_cut(target, cutter):
    """Apply an exact difference before bevels. Keep the cutter for subsequent edits."""
    if target == cutter or target.type != "MESH" or cutter.type != "MESH":
        raise ValueError("boolean difference requires two distinct mesh objects")
    if bpy.context.mode != "OBJECT" or target.name not in bpy.context.view_layer.objects:
        raise ValueError("the target must be in the active view layer in Object Mode")
    modifier = target.modifiers.new("Foundry Recess", "BOOLEAN")
    modifier.operation = "DIFFERENCE"
    modifier.solver = "EXACT"
    modifier.object = cutter
    name = modifier.name
    target.modifiers.move(len(target.modifiers) - 1, 0)
    try:
        with bpy.context.temp_override(object=target, active_object=target):
            if "FINISHED" not in bpy.ops.object.modifier_apply(modifier=name):
                raise RuntimeError(f"failed to cut {target.name}")
    except Exception:
        remaining = target.modifiers.get(name)
        if remaining is not None:
            target.modifiers.remove(remaining)
        raise
    cutter.hide_render = True
    cutter.hide_set(True)
    cutter["foundry_helper"] = True
    return target
