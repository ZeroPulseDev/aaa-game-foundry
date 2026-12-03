"""Entry point: QuadriFlow retopology + LOD chain of one object in a .blend, validated and measured."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from foundry.geometry.blender_cli import retopo_main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(retopo_main())
