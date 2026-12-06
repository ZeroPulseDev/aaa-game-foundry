"""Build compact, reproducible material and lighting data for the Crossroads graphics lab."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from .graphics import backend_mapping, lighting_spec, quality_budget, streaming_policy, weather_step
from .pbr import PRESETS, surface_preset, texture_manifest
from .png_contract import same_texture_manifest
from ..resources import guard

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT/'runtime/threejs/graphics/scene.json'


def build():
    surfaces = [surface_preset({'preset':name,'size':16,'seed':11+i}) for i,name in enumerate(PRESETS)]
    textures = {tid:{'raster': s['maps'][slot], 'provenance':s['provenance'],'levels':5}
                for s in surfaces for slot,tid in s['material']['textures'].items()}
    manifest = texture_manifest({'textures':textures})
    # Tool detection is host-specific and intentionally excluded from portable fixture data.
    manifest.pop('compression_tools')
    lighting = lighting_spec({'shadow_distance_m':55,'lights':[
        {'id':'sky-fill','type':'ambient','intensity':.37,'color':'#a6c9ff'},
        {'id':'sun','type':'directional','intensity':3.4,'temperature_k':5000,
         'shadow':{'enabled':True,'resolution':1024,'normal_bias_m':.07}},
        {'id':'street-lamp','type':'point','position':[16,11,4],'range_m':24,'intensity':72,'temperature_k':2850},
        {'id':'entrance-fill','type':'spot','position':[30,12,6],'direction':[0,.8,-.45],'range_m':23,'intensity':85,'temperature_k':4700}],
        'environment':{'intensity':1,'texture':'sky'},'probes':[{'id':'storefront','asset':'street','position':[22,14,1],
                                                              'radius_m':12,'priority':2}]})
    return {'quality':'graphics-engineering-demonstration','crossroads':'../world/scene.json',
            'materials':{s['material']['id']:s['material'] for s in surfaces},'manifest':manifest,'lighting':lighting,
            'quality_profiles':{k:quality_budget({'profile':k})['budgets'] for k in ('low','medium','high','ultra')},
            'post':backend_mapping({'post':{'bloom':.6,'grading':1.12,'depth_fog':.12}})['post'],
            'weather':weather_step({'hour':9},{'hours_per_s':0},0),'scheduler':streaming_policy({'cache_entries':0})}


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--out',type=Path,default=OUT)
    cli.add_argument('--check',action='store_true')
    args=cli.parse_args()
    decision=guard('Graphics fixture export',need_gb=.12)
    if not decision['ok']:
        print(json.dumps(decision))
        return 2
    data=build()
    payload=json.dumps(data,sort_keys=True,separators=(',',':'),allow_nan=False)+'\n'
    if args.check:
        try:
            current=json.loads(args.out.read_text(encoding='utf-8'))
            old_manifest=current.pop('manifest')
            ok=current=={k:v for k,v in data.items() if k!='manifest'} and same_texture_manifest(old_manifest,data['manifest'])
        except (ValueError,OSError,KeyError,AttributeError,TypeError):
            ok=False
    else:
        args.out.parent.mkdir(parents=True,exist_ok=True)
        args.out.write_text(payload,encoding='utf-8',newline='\n')
        ok=True
    print(json.dumps({'ok':ok,'bytes':len(payload.encode()),'swatches':len(data['materials']),
                      'textures':len(data['manifest']['textures']),'guard':decision['snapshot']}))
    return 0 if ok else 1


if __name__=='__main__':
    raise SystemExit(main())
