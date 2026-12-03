"""CLI wrapper for V2 Reference-to-Game Decomposer skill."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from foundry.reference.gif_extractor import main


if __name__ == "__main__":
    raise SystemExit(main())
