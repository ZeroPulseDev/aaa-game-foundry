"""Derive the small checked-in Three.js fixture from a world recipe."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from ..modeling.recipe import load, run
from ..resources import guard

ROOT = Path(__file__).resolve().parents[2]
FIXTURE = ROOT / 'runtime/threejs/world/scene.json'


def fixture(recipe='crossroads'):
    source = ROOT / f'foundry/production/recipes/world_{recipe}.json'
    report = run(load(source))
    if not report['ok']:
        raise RuntimeError(report)
    return report['outputs']['fixture']


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--recipe', choices=['crossroads', 'ridge'], default='crossroads')
    ap.add_argument('--out', type=Path, default=FIXTURE)
    ap.add_argument('--check', action='store_true')
    args = ap.parse_args()
    decision = guard('World fixture export', need_gb=.10)
    if not decision['ok']:
        print(json.dumps(decision))
        return 2
    value = fixture(args.recipe)
    text = json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False)+'\n'
    if args.check:
        ok = args.out.is_file() and args.out.read_text(encoding='utf-8') == text
    else:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text, encoding='utf-8', newline='\n')
        ok = True
    print(json.dumps({'ok': ok, 'recipe': args.recipe, 'revision': value['world']['revision'],
                      'bytes': len(text.encode()), 'chunks': len(value['world']['chunks']),
                      'buildings': len(value['buildings']), 'guard': decision['snapshot']}))
    return 0 if ok else 1


if __name__ == '__main__':
    raise SystemExit(main())
