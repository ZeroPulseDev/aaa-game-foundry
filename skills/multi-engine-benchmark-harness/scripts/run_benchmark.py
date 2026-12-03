"""CLI wrapper for V2 Multi-Engine Benchmark Harness skill."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from foundry.benchmarks.harness import main


if __name__ == "__main__":
    raise SystemExit(main())
