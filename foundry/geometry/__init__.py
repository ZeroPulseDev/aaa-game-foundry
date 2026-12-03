"""Phase 2A geometry foundation.

Pure modules (numpy only, importable both in system Python and inside Blender):
    curves       Bezier, monotone cubic and polyline tools
    constraints  units, axes, dimension constraints
    loft         cross-section lofting into subdivision-ready quad cages
    meshdata     the plain mesh container shared by every module
    validate     topology, normal, UV and silhouette validators with per-component rule profiles
    silhouette   orthographic rasterisation and IoU against reference masks

System-Python only (needs Pillow):
    calibration      multi-view reference ingestion and calibration
    reference_sheets drawing reference sheets from a design intent

Blender only:
    blender_ops      mesh building, booleans, bevels, BVH intersection tests, export, renders
"""
