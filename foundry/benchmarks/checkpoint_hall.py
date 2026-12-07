"""One guarded browser launch with trusted key input and real framebuffer PNG captures."""
from __future__ import annotations

import argparse
import functools
import hashlib
import http.server
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading
import time

from ..resources import KNOWN_PEAKS_GB, guard

ROOT=Path(__file__).resolve().parents[2]
WEB=ROOT/'runtime/threejs/checkpoint-hall'
OUTPUT=ROOT/'workspace'/'checkpoint-hall'


def browser():
    candidates=[shutil.which(n) for n in ('msedge','chrome','chromium','google-chrome')]
    for variable in ('ProgramFiles(x86)','ProgramFiles','LOCALAPPDATA'):
        if os.environ.get(variable):
            base=Path(os.environ[variable])
            candidates.extend([base/'Microsoft/Edge/Application/msedge.exe',base/'Google/Chrome/Application/chrome.exe'])
    return next((str(p) for p in candidates if p and Path(p).is_file()),None)


class FixtureHTTP(http.server.SimpleHTTPRequestHandler):
    def log_message(self,*args):
        pass

    def do_GET(self):
        route=self.path.split('?',1)[0]
        valid=(route.startswith('/runtime/threejs/checkpoint-hall/') or route.startswith('/runtime/threejs/vendor/three/') or
               route=='/examples/reference-intelligence/game.json')
        translated=Path(self.translate_path(route)).resolve()
        if not valid or not translated.is_relative_to(ROOT) or not translated.is_file():
            self.send_error(404)
        else:
            super().do_GET()


def run():
    exe=browser(); node=shutil.which('node')
    admission=guard('Checkpoint Hall Chromium acceptance',KNOWN_PEAKS_GB['headless_browser_runtime'])
    if not admission['ok'] or admission['snapshot'] is None:
        return {'status':'deferred','reason':admission['reason'],'guard':admission,'browser_launches':0}
    if not exe or not node:
        return {'status':'deferred','reason':'Chromium and Node with a WebSocket client are needed','guard':admission,'browser_launches':0}
    try:
        server=http.server.ThreadingHTTPServer(('127.0.0.1',0),functools.partial(FixtureHTTP,directory=str(ROOT)))
    except OSError as exc:
        return {'status':'deferred','reason':f'loopback HTTP could not bind ({exc.strerror})','guard':admission,'browser_launches':0}
    thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    OUTPUT.mkdir(parents=True,exist_ok=True)
    attempt=Path(tempfile.mkdtemp(prefix='attempt-',dir=OUTPUT))
    start=time.perf_counter()
    result={'status':'failed','guard':admission,'browser_launches':0,'path':attempt.relative_to(ROOT).as_posix()}
    try:
        with tempfile.TemporaryDirectory(prefix='hall-browser-') as profile, (attempt/'chromium.log').open('wb') as log:
            process=subprocess.Popen([exe,'--headless=new',f'--user-data-dir={profile}','--remote-debugging-address=127.0.0.1',
                '--remote-debugging-port=0','--no-first-run','--no-default-browser-check','--disable-extensions',
                '--disable-background-networking','--use-angle=swiftshader','--enable-unsafe-swiftshader','about:blank'],
                stdout=log,stderr=log)
            result['browser_launches']=1
            url=f'http://127.0.0.1:{server.server_port}/runtime/threejs/checkpoint-hall/index.html'
            try:
                run=subprocess.run([node,str(WEB/'accept.mjs'),profile,url,str(attempt)],capture_output=True,text=True,timeout=40)
                (attempt/'driver.log').write_text(run.stderr[-8000:],encoding='utf-8')
                if run.returncode==0:
                    receipt=json.loads((attempt/'browser.json').read_text(encoding='utf-8'))
                    result.update(receipt)
                    result['captures']={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(attempt.glob('*.png'))}
                else:
                    result['reason']='browser or keyboard acceptance failed; see driver.log'
            finally:
                if process.poll() is None: process.terminate()
                try:
                    process.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    process.kill();process.wait()
    except (OSError,subprocess.TimeoutExpired,ValueError) as exc:
        result['reason']=f'{type(exc).__name__} during browser acceptance'
    finally:
        server.shutdown();server.server_close()
    return {**result,'elapsed_s':round(time.perf_counter()-start,3)}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    report=run()
    OUTPUT.mkdir(parents=True,exist_ok=True)
    (OUTPUT/'latest.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(report))
    return 0 if report['status'] in ('passed','deferred') else 1


if __name__=='__main__':
    raise SystemExit(main())
