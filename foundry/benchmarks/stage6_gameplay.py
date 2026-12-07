"""Prepare or verify the original Service Bay engineering prototype."""
from __future__ import annotations

import argparse
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import shutil
import subprocess
from time import perf_counter

import psutil

from ..production.asset_delivery import byte_hash
from ..production.functional_assets import compile_scene
from ..production.gameplay_acceptance import inspect
from ..production.gameplay_simulation import simulate

ROOT=Path(__file__).resolve().parents[2]
FIXTURE=ROOT/'examples/stage6-gameplay'
OUTPUT=ROOT/'workspace/stage6-runtime'


class ServiceHTTP(SimpleHTTPRequestHandler):
    """Serve only reviewed runtime files and generated scene outputs."""
    def __init__(self,*args,**kwargs):
        super().__init__(*args,directory=str(ROOT),**kwargs)

    def allowed(self):
        route=self.path.split('?',1)[0]
        file=Path(self.translate_path(route)).resolve()
        try:
            name=file.relative_to(ROOT).as_posix()
        except ValueError:
            return False
        return file.is_file() and (name in {
            'runtime/threejs/foundry-character.mjs','runtime/threejs/foundry-runtime.mjs','runtime/threejs/foundry-gameplay.mjs',
            'workspace/stage6-runtime/scene.json','workspace/stage6-runtime/pump-stock.gltf',
        } or name.startswith(('runtime/threejs/service-bay/','runtime/threejs/vendor/three/')))

    def do_GET(self):
        if self.allowed(): super().do_GET()
        else: self.send_error(404)

    def do_HEAD(self):
        if self.allowed(): super().do_HEAD()
        else: self.send_error(404)

    def log_message(self,*args):
        pass


def load(path):
    return json.loads(path.read_text(encoding='utf-8'))


def prepare():
    OUTPUT.mkdir(parents=True,exist_ok=True)
    compiled=compile_scene(load(FIXTURE/'service-bay.json'))
    asset=ROOT/'workspace/stage5-assets/tideway_union-716b26e11677/asset.gltf'
    stock=OUTPUT/'pump-stock.gltf'
    if asset.is_file() and (not stock.is_file() or byte_hash(stock)!=byte_hash(asset)):
        shutil.copyfile(asset,stock)
    (OUTPUT/'scene.json').write_text(json.dumps(compiled['scene'],separators=(',',':')),encoding='utf-8')
    return compiled


def draw_trace(scene,simulation,target):
    """Plot recorded player movement and actual mission activation coordinates."""
    from PIL import Image,ImageDraw,ImageFont

    grid=scene['grid']; scale=68; left,top=54,104
    canvas=Image.new('RGB',(len(grid[0])*scale+left*2,len(grid)*scale+199),'#111b21')
    draw=ImageDraw.Draw(canvas)
    heading=ImageFont.load_default(size=34)
    small=ImageFont.load_default(size=16)
    draw.text((left,22),'Service Bay',font=heading,fill='#ebf7f1')
    draw.text((left,66),'ENGINEERING PROTOTYPE   /   RECORDED FIXED-STEP SIMULATION',font=small,fill='#8fbeb9')
    for y,row in enumerate(grid):
        for x,cell in enumerate(row):
            a,b=left+x*scale,top+y*scale
            draw.rectangle([a,b,a+scale-1,b+scale-1],fill='#29353a' if cell=='#' else '#1b3337',outline='#34484c')
    pf=lambda p:(left+p[0]*scale,top+p[1]*scale)
    route=[pf(scene['spawn'])]+[pf(seg['state']['player']['pos']) for seg in simulation['history']]
    draw.line(route,fill='#76c7ad',width=5)
    npc_route=[pf(scene['npc']['route'][0])]+[pf(seg['state']['npc']['pawn']['pos']) for seg in simulation['history']]
    draw.line(npc_route,fill='#a389ad',width=3)
    ids={o['id']:o for o in scene['objects']}
    for ident,label in [('badge','Badge'),('gate_switch','Switch'),('service_gate','Gate'),
                         ('pump','Pump'),('exit','Exit')]:
        p=ids[ident]['position']; x,y=pf(p)
        draw.ellipse([x-6,y-6,x+6,y+6],fill='#ffd086',outline='#493828')
        dy=-22 if ident=='service_gate' else 12
        draw.text((x+8,y+dy),label,font=small,fill='#f5e4c7')
    nx,ny=pf(scene['npc']['route'][0])
    draw.rectangle((nx-4,ny-4,nx+4,ny+4),fill='#caabd8')
    draw.text((nx+7,ny-21),'NPC patrol start',font=small,fill='#e0c4ed')
    bottom=top+len(grid)*scale
    draw.text((left,bottom+14),f"{simulation['hud']['count']} objectives completed   /   gate and pump slide reached end stops",
              font=small,fill='#e7f2ec')
    draw.text((left,bottom+43),'Path plotted from Python state and checked against Node. Browser rendering pending.',
              font=small,fill='#a6bfbe')
    canvas.save(target,optimize=True)


def run():
    start=perf_counter()
    compiled=prepare()
    timeline=load(FIXTURE/'service-run.json')
    sim=simulate({'compiled':compiled,'timeline':timeline})
    with (OUTPUT/'oracle.json').open('w',encoding='utf-8') as stream:
        json.dump(sim,stream,separators=(',',':'))
    trace=OUTPUT/'service-bay-trace.png'
    draw_trace(compiled['scene'],sim,trace)
    technical=inspect({'compiled':compiled,'timeline':timeline,'mechanisms':['badge','gate_switch','pump','exit'],
                       'travel':['service_gate','pump_slide'],'animation':['pump_engage']})
    node=shutil.which('node')
    javascript={'status':'deferred','reason':'Node unavailable'}
    if node:
        process=subprocess.run([node,'runtime/threejs/service-bay/sim_selftest.mjs'],cwd=ROOT,
                               capture_output=True,text=True,timeout=15,check=False)
        javascript=json.loads(process.stdout) if process.returncode==0 else {
            'status':'failed','reason':process.stderr[-1200:]}
    mem=psutil.Process().memory_info()
    return {'status':technical['status'],'fixture':'service-bay','technical':technical,'parity':javascript,
            'resources':{'wall_s':round(perf_counter()-start,3),'process_rss_mib':round(mem.rss/2**20,2),
                         **({'python_peak_working_set_mib':round(mem.peak_wset/2**20,2)} if hasattr(mem,'peak_wset') else {})},
            'output':OUTPUT.relative_to(ROOT).as_posix(),'cached_stock':(OUTPUT/'pump-stock.gltf').is_file(),
            'trace':{'path':trace.relative_to(ROOT).as_posix(),'sha256':byte_hash(trace),'bytes':trace.stat().st_size}}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--prepare',action='store_true',help='write only the shared browser scene')
    parser.add_argument('--serve',type=int,metavar='PORT',help='serve only Service Bay files on localhost')
    args=parser.parse_args()
    if args.serve:
        prepare()
        with ThreadingHTTPServer(('127.0.0.1',args.serve),ServiceHTTP) as server:
            print(f'http://127.0.0.1:{args.serve}/runtime/threejs/service-bay/index.html',flush=True)
            try: server.serve_forever()
            except KeyboardInterrupt: pass
        return 0
    report={'status':'prepared','scene':prepare()['scene']['id']} if args.prepare else run()
    print(json.dumps(report,indent=2))
    return 0 if report['status'] in ('prepared','technical-review-ready') and report.get('parity',{}).get('status')!='failed' else 1


if __name__=='__main__':
    raise SystemExit(main())
