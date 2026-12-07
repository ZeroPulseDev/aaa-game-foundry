"""Build original sectional character prototypes, compare deformation, and emit receipts."""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
import math
from pathlib import Path
import shutil
import subprocess
from time import perf_counter

import numpy as np
from PIL import Image,ImageDraw,ImageFont
import psutil

from ..modeling.recipe import load,run
from ..production.asset_delivery import preview
from ..production.character_assembly import reference
from ..production.character_delivery import asset, inspect
from ..production.character_motion import gameplay,motion
from ..production.character_skin import deformation,deform_mesh
from ..production.character_stage7_examples import REFERENCE,authored_clip,poses
from ..production.functional_assets import compile_scene
from ..production.gameplay_examples import SCENE
from ..production.rig import Rig, lbs
from ..production.characters import build
from ..production.schemas import validate
from ..resources import guard

ROOT=Path(__file__).resolve().parents[2]
OUTPUT=ROOT/'workspace/stage7-character'
RECIPE=ROOT/'foundry/production/recipes/character_organic.json'
PROBES=['upperarm_L','forearm_L','hand_L','thigh_L','shin_L']


def figure(job,folder):
    panels=Image.new('RGB',(1040,447),'#19262d')
    labels=ImageDraw.Draw(panels)
    heading=ImageFont.load_default(size=27); sub=ImageFont.load_default(size=15)
    labels.text((24,14),'Sectional Operator',font=heading,fill='#f3f2e9')
    labels.text((24,49),'ORGANIC GEOMETRY AND POSE CHECK  /  CPU DIAGNOSTIC',font=sub,fill='#9cbbc3')
    for i,(name,rig,body,vest,pose,correct) in enumerate(job):
        mx=[]
        for label,data,blend in [('skin',body,correct),('vest',vest,correct)]:
            vertices=deform_mesh(rig,data,pose,blend).tolist()
            tris=np.asarray(data['indices']).reshape(-1,3).tolist()
            mx.append({'id':label,'vertices':vertices,'triangles':tris,'material_slots':[label],
                       'triangle_slots':[0]*len(tris)})
        identity={'position':[0,0,0],'scale':[1,1,1],'rotation':[0,0,0,1]}
        pkg={'meshes':mx,'components':[{'id':m['id'],'mesh':m['id'],'parent':None,'transform':identity,
             'pivot_m':[0,0,0]} for m in mx],'materials':[
             {'id':'skin','base_color':'#c5b197','metallic':.0,'roughness':.52},
             {'id':'vest','base_color':'#42717b','metallic':.04,'roughness':.78}],
             'evidence':{'smooth_faces':{m['id']:list(range(len(m['triangles']))) for m in mx}}}
        png=folder/f'view-{i}.png'
        preview(pkg,{'textures':{}},png,{'skin':1,'vest':1},260,325)
        with Image.open(png) as im: panels.paste(im,(i*260,74))
        labels.text((i*260+15,406),name,font=sub,fill='#e8e5db')
    target=folder/'sectional-operator.png'
    labels.text((24,430),'Engineering prototype. Sculpt detail, facial likeness and game-renderer appearance remain open.',font=sub,fill='#9cbbc3')
    panels.save(target,optimize=True)
    return target


def write_json(path,data):
    encoded=json.dumps(data,separators=(',',':'),allow_nan=False).encode()
    path.write_bytes(encoded)
    return {'file':path.name,'sha256':sha256(encoded).hexdigest(),'bytes':len(encoded)}


def parity(skeleton,mesh,pose,root=ROOT):
    node=shutil.which('node')
    if not node: return {'status':'deferred','reason':'Node not installed'}
    process=subprocess.run([node,str(root/'runtime/threejs/character/stage7-parity.mjs')],
        input=json.dumps({'skeleton':skeleton,'mesh':mesh,'pose':pose}),encoding='utf-8',capture_output=True,timeout=15)
    if process.returncode: return {'status':'failed','reason':process.stderr[-400:]}
    native=json.loads(process.stdout)['positions']
    expected=lbs(Rig(skeleton),mesh,pose)[0]
    error=max(math.dist(a,b) for a,b in zip(native,expected))
    return {'status':'passed' if len(native)==len(expected) and error<1e-9 else 'failed',
            'vertices':len(expected),'max_difference_m':error,'scope':'Python/Node LBS; DQS and native renderer verification separate'}


def benchmark(job):
    contract=validate('character-stage7-job',job)
    if not contract['valid']:
        return {'status':'failed','error':{'code':'E_STAGE7_JOB','details':contract['errors']}}
    started=perf_counter()
    OUTPUT.mkdir(parents=True,exist_ok=True)
    recipe=load(RECIPE)
    published=[]; metrics=[]; environments=[]
    for i in ('character','companion'):
        rig=build(job[i])
        r=run(recipe,{'character':job[i],'materials':job['materials'],'poses':poses(rig),
                     'clips':[authored_clip(rig)] if i=='character' else []})
        if not r['ok']: return {'status':'failed','step':r['failed_step'],'error':r['error']}
        environments.append(r['env'])
        metrics.append(r['outputs'])
    source,target=environments
    sc=source['body']['character']; tc=target['body']['character']
    sk=sc['skeleton']; tk=tc['skeleton']
    clip=motion({'gltf':source['asset']['gltf'],'source':sk,'target':tk,'origin':'authored',
                 'events':authored_clip(sc)['events'],'root_joint':'root','trim_s':[.04,.96],
                 'contacts':[{'chain':['thigh_L','shin_L','foot_L'],'window_s':[.14,.52],'blend_s':.05}]})
    delivered=asset({'character':tc,'body':target['weights']['mesh'],'materials':target['material'],
                     'parts':[{'mesh':target['garment']['mesh'],'slot':'vest'}],'clips':[clip['clip']]})
    metrics[1]['asset']=delivered['metrics']
    published.append(write_json(OUTPUT/'sectional-operator.gltf',source['asset']['gltf']))
    published.append(write_json(OUTPUT/'sectional-variant.gltf',delivered['gltf']))
    bends=poses(sc)
    deep=deformation({'mesh':source['weights']['mesh'],'skeleton':sk,'poses':bends,
                      'probe_joints':PROBES,'check_intersections':True})
    activity=gameplay({'compiled':compile_scene(SCENE),'clip':clip['clip'],'cue':'press','interval_s':[.57,.66]})
    quality=inspect({'geometry':source['surface']['geometry'],'deformation':deep,'motion':clip,
                     'clearance':source['garment']['clearance'],'materials':source['material'],'reference':reference(REFERENCE),
                     'gameplay':activity})
    cross=parity(sk,source['weights']['mesh'],bends[-1]['pose'])
    figure_path=figure([
        ('Rest / base proportions',Rig(sk),source['weights']['mesh'],source['garment']['mesh'],{},0),
        ('Combined bend / LBS',Rig(sk),source['weights']['mesh'],source['garment']['mesh'],bends[-1]['pose'],0),
        ('Combined bend / corrected',Rig(sk),source['weights']['mesh'],source['garment']['mesh'],bends[-1]['pose'],1),
        ('Rest / variant proportions',Rig(tk),target['weights']['mesh'],target['garment']['mesh'],{},0),
    ],OUTPUT)
    published.append({'file':figure_path.name,'sha256':sha256(figure_path.read_bytes()).hexdigest(),'bytes':figure_path.stat().st_size})
    proc=psutil.Process().memory_info()
    return {'status':'passed' if cross['status']!='failed' else 'failed','prototype':True,'characters':metrics,
            'deformation':deep,'motion':{k:v for k,v in clip.items() if k!='clip'},
            'gameplay':{k:activity[k] for k in ('changed_objectives','trace')},'quality':quality,'parity':cross,
            'output':OUTPUT.relative_to(ROOT).as_posix(),'artifacts':published,'wall_s':round(perf_counter()-started,3),
            'memory_mib':round(proc.rss/2**20,2),'peak_working_set_mib':round(getattr(proc,'peak_wset',proc.rss)/2**20,2)}


def blender_job(executable,source):
    if not executable.is_file():
        return {'status':'failed','reason':'Provide the reviewed local Blender executable','launches':0}
    admission=guard('Stage 7 isolated Blender import',1.0)
    if not admission['ok']:
        return {'status':'deferred','guard':admission,'launches':0}
    src=Path(source).resolve()
    if not (src.is_relative_to(OUTPUT.resolve()) and src.suffix=='.gltf' and src.is_file()):
        return {'status':'failed','reason':'Blender benchmark accepts a generated Stage 7 glTF only','launches':0}
    target=src.with_suffix('.blend')
    if target.exists():
        return {'status':'deferred','reason':'Use a fresh named output for independent import evidence','launches':0}
    script=ROOT/'skills/organic-character-production/scripts/blender_sculpt.py'
    try:
        p=subprocess.run([str(executable.resolve()),'--background','--factory-startup','--disable-autoexec','--python-exit-code','5',
                          '--python',str(script),'--',str(src),str(target)],encoding='utf-8',errors='replace',
                         capture_output=True,timeout=75)
    except subprocess.TimeoutExpired:
        return {'status':'failed','guard':admission,'launches':1,'reason':'Isolated Blender import timed out'}
    except OSError:
        return {'status':'failed','guard':admission,'launches':0,'reason':'Unable to start the reviewed Blender executable'}
    if p.returncode or not target.exists():
        return {'status':'failed','guard':admission,'launches':1,'reason':p.stderr[-400:] or p.stdout[-400:]}
    data=next((json.loads(line) for line in p.stdout.splitlines() if line.startswith('{"version":')),None)
    if not data or data['armatures']!=1 or data['meshes']<1 or data['actions']<1:
        return {'status':'failed','guard':admission,'launches':1,'reason':'Expected skinned mesh, armature and action counts'}
    return {'status':'passed','guard':admission,'launches':1,'data':data,'artifact':target.relative_to(ROOT).as_posix(),
            'sha256':sha256(target.read_bytes()).hexdigest(),'source_sha256':sha256(src.read_bytes()).hexdigest(),
            'scope':'editable Blender import only'}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--job',type=Path,default=ROOT/'examples/stage7-character/sectional.json')
    parser.add_argument('--blender',type=Path,help='optional reviewed Blender executable, tested against an existing export')
    args=parser.parse_args()
    if args.blender:
        data=blender_job(args.blender,OUTPUT/'sectional-variant.gltf')
        write_json(OUTPUT/'blender.json',data)
    else:
        data=benchmark(load(args.job))
        write_json(OUTPUT/'report.json',data)
    print(json.dumps({k:v for k,v in data.items() if k in (
        'status','output','artifacts','wall_s','memory_mib','peak_working_set_mib','parity','guard','data','reason','error')},indent=2))
    return int(data['status']=='failed')


if __name__=='__main__':
    raise SystemExit(main())
