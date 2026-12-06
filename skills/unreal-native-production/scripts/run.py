"""Entry point for isolated Unreal fixture preparation and execution."""
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[3]))
from foundry.production.native_stage2_skill import main

if __name__=='__main__':
    raise SystemExit(main('unreal'))
