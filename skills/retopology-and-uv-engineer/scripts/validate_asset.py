"""Entry point: validate the meshes in a GLB, FBX or OBJ file (topology, normals, UVs, self-intersection)."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from foundry.geometry.blender_cli import validate_main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(validate_main())
