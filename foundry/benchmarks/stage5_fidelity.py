"""Render and measure one small, original geometry and surface fixture per run."""
from __future__ import annotations

import argparse
import base64
import json
from pathlib import Path
import tempfile
from time import perf_counter

from PIL import Image, ImageDraw, ImageFont
import psutil

from ..modeling.recipe import load, run
from ..production.asset_delivery import byte_hash, preview
from ..production.fidelity_projection import lods, project
from ..production.manufactured_geometry import manufacture
from ..production.fidelity_geometry import construct
from ..production.textures import png_asset
from ..resources import guard

ROOT=Path(__file__).resolve().parents[2]
RECIPE=ROOT/'foundry/production/recipes/asset_fidelity.json'


def comparison(target):
    """Render equal-size stock with one finish, matching camera and matching lighting."""
    size=[.48,.35,.12]
    old=manufacture({'id':'edge_stock','kind':'panel','size_m':size,'bevel_m':.019,
                    'corner_m':.05,'regions':{'surface':'coat','edge':'coat'}})
    new=construct({'id':'edge_stock','kind':'rolled_panel','size_m':size,'roll_m':.019,
                   'corner_radii_m':[.05]*4,'regions':{'body':'coat','roll':'coat'}})
    pose={'position':[0,0,0],'rotation':[0,0,0,1],'scale':[1,1,1]}
    panel=Image.new('RGB',(944,416),'#121b26')
    draw=ImageDraw.Draw(panel)
    font=ImageFont.load_default(size=19)
    labels=('SINGLE CHAMFER','MULTI-SEGMENT ROLL')
    with tempfile.TemporaryDirectory(dir=target.parent) as scratch:
        for index,part in enumerate((old,new)):
            pkg={'components':[{'id':'edge_stock','mesh':'edge_stock','parent':None,'pivot_m':[0,0,0],'transform':pose}],
                 'meshes':[part['mesh']],'materials':[{'id':'coat','base_color':'#b17e59','roughness':.33,'metallic':.58}],
                 'evidence':{'smooth_faces':{'edge_stock':part.get('smooth_faces',[])}}}
            shot=Path(scratch)/f'edge{index}.png'
            preview(pkg,{'textures':{}},shot,{'edge_stock':.14},460,322)
            x=8+468*index
            with Image.open(shot) as im:
                panel.paste(im,(x,42))
            draw.text((x+14,11),labels[index],font=font,fill='#eff3f0')
        draw.text((22,378),'Same dimensions, surface, camera and lighting. CPU geometry comparison.',
                  font=font,fill='#c6d6df')
        panel.save(target,optimize=True)


def execute(name):
    start=perf_counter()
    src=ROOT/f'examples/stage5-fidelity/{name}.json'
    spec=load(src)
    result=run(load(RECIPE),{**spec,'write':True})
    if not result['ok']:
        return {'status':'failed','step':result['failed_step'],'error':result['error']}
    env=result['env']; summary=result['outputs']
    folder=ROOT/summary['delivery']['path']
    root=spec['parts'][0]
    part={'id':root['id'],**root['geometry']}
    variants=lods({'part':part,'segments':[48,36,24] if name=='union' else [6,4,2]})
    source=variants['levels'][0]['mesh']
    baked=project({'mesh':source,'size':48})
    witness=folder.parent/f'{folder.name}-diagnostics'
    witness.mkdir(exist_ok=True)
    for role,data in baked['maps'].items():
        uri,_,_,_=png_asset(data)
        (witness/f'{role}.png').write_bytes(base64.b64decode(uri.split(',',1)[1],validate=True))
    if name=='louver':
        comparison(witness/'edge-comparison.png')
    files={path.relative_to(ROOT).as_posix():{'sha256':byte_hash(path),'bytes':path.stat().st_size}
           for scope in (folder,witness) for path in sorted(scope.rglob('*')) if path.is_file()}
    mem=psutil.Process().memory_info()
    return {'status':summary['status'],'fixture':summary['id'],'source_sha256':byte_hash(src),
            'asset_dir':summary['delivery']['path'],'stats':summary['stats'],'interaction':summary['interaction'],
            'artistic':env['inspection']['artistic'],'projection_coverage':baked['coverage'],
            'uv_projected_texels_per_m':baked['texel_density']['texels_per_m'],
            'lod_levels':[{key:value for key,value in row.items() if key!='mesh'} for row in variants['levels']],
            'file_evidence':files,'wall_s':round(perf_counter()-start,3),
            'process_rss_mib_at_end':round(mem.rss/2**20,1),
            **({'process_peak_working_set_mib':round(mem.peak_wset/2**20,1)} if hasattr(mem,'peak_wset') else {})}


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('fixture',choices=('union','louver'))
    args=ap.parse_args()
    limits=guard('Stage 5 CPU fixture',.6)
    data=execute(args.fixture) if limits['ok'] else {'status':'deferred','reason':limits['reason']}
    print(json.dumps({**data,'resource_guard':limits},indent=2))
    return 0 if data['status']=='constructed-offline' else 1


if __name__=='__main__':
    raise SystemExit(main())
