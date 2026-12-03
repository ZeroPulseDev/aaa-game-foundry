"""Entry point: parametric cross-drilled brake disc and hat (exact booleans, controlled bevels, validation)."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from foundry.geometry.blender_cli import brake_main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(brake_main())
