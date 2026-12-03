"""Entry point: reference sheets -> calibrated profile -> validated geometry and evidence."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from foundry.geometry.pipeline import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
