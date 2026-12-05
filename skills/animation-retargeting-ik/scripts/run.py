"""Entrypoint of the animation-retargeting-ik skill: python skills/animation-retargeting-ik/scripts/run.py [--job job.json] [--out DIR] [--report FILE]
Exit codes: 0 all checks pass, 1 a check failed, 2 invalid job (structured OpError). Pipeline: foundry/production/character_skills.py."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from foundry.production.character_skills import cli


if __name__ == "__main__":
    raise SystemExit(cli("animation-retargeting-ik"))
