"""Run the shared Stage 6 recipe from the repository or a caller-supplied scene."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(ROOT))

from foundry.modeling.recipe import load,run


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    fixture=ROOT/'examples/stage6-gameplay'
    ap.add_argument('--scene',type=Path,default=fixture/'service-bay.json')
    ap.add_argument('--timeline',type=Path,default=fixture/'service-run.json')
    ap.add_argument('--mechanism',action='append',default=[])
    ap.add_argument('--travel',action='append',default=[])
    ap.add_argument('--animation',action='append',default=[])
    args=ap.parse_args()
    try:
        spec={'scene':load(args.scene),'timeline':load(args.timeline),'mechanisms':args.mechanism,
              'travel':args.travel,'animation':args.animation}
        if args.scene==fixture/'service-bay.json' and args.timeline==fixture/'service-run.json':
            spec['mechanisms']=args.mechanism or ['badge','gate_switch','pump','exit']
            spec['travel']=args.travel or ['service_gate','pump_slide']
            spec['animation']=args.animation or ['pump_engage']
        result=run(load(ROOT/'foundry/production/recipes/service_gameplay.json'),spec)
    except (OSError,ValueError):
        result={'error':{'code':'E_SCENE_FILE','message':'Could not read scene or timeline JSON',
                         'hint':'supply accessible UTF-8 JSON files'}}
    report=result['outputs']['inspection'] if result.get('ok') else {'error':result['error']}
    print(json.dumps(report))
    return 2 if 'error' in report else 0 if report['status']=='technical-review-ready' else 1


if __name__=='__main__':
    raise SystemExit(main())
