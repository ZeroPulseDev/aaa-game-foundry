"""Tier 3: local WebGL graphics and real renderer counters under the shared guard."""
import http.server
import json
import os
from pathlib import Path
import subprocess
import tempfile
import threading

import pytest

from foundry.resources import KNOWN_PEAKS_GB, guard
from test_runtime_browser import WEB, _Quiet, _browser


def test_graphics_lab_webgl_resources():
    exe=_browser()
    if not exe:
        pytest.skip('deferred: Chromium-based browser unavailable')
    decision=guard('Graphics lab browser runtime',KNOWN_PEAKS_GB['headless_browser_runtime'])
    if not decision['ok']:
        pytest.skip(decision['reason'])
    finished=threading.Event(); result={}

    class FixtureHandler(_Quiet):
        def __init__(self,*args,**kwargs):
            super().__init__(*args,directory=str(WEB),**kwargs)

        def do_POST(self):
            length=int(self.headers.get('Content-Length','0'))
            if self.path!='/graphics/_evidence' or not 0<length<2_000_000:
                self.send_error(400)
                return
            result.update(json.loads(self.rfile.read(length)))
            self.send_response(204); self.end_headers()
            finished.set()

    try:
        server=http.server.ThreadingHTTPServer(('127.0.0.1',0),FixtureHandler)
    except PermissionError as exc:
        pytest.skip(f'deferred: local browser fixture server cannot bind ({exc})')
    threading.Thread(target=server.serve_forever,daemon=True).start()
    url=f'http://127.0.0.1:{server.server_address[1]}/graphics/index.html?selftest=1'
    try:
        with tempfile.TemporaryDirectory(prefix='foundry-graphics-browser-') as profile:
            log=Path(profile)/'test-browser.log'
            with log.open('wb') as output:
                process=subprocess.Popen([exe,'--headless=new',f'--user-data-dir={profile}','--no-first-run',
                                           '--disable-extensions','--use-angle=swiftshader','--enable-unsafe-swiftshader',url],
                                         stdout=output,stderr=output)
                try:
                    success=finished.wait(75)
                finally:
                    if process.poll() is None:
                        process.terminate()
                    process.wait(timeout=10)
            assert success,f'Graphics lab produced no renderer report: {log.read_text(errors="replace")[-1200:]}'
    finally:
        server.shutdown(); server.server_close()
    result['guard']=decision['snapshot']
    if 'FOUNDRY_GRAPHICS_BROWSER_REPORT' in os.environ:
        Path(os.environ['FOUNDRY_GRAPHICS_BROWSER_REPORT']).write_text(json.dumps(result,indent=1),encoding='utf-8')
    assert result['pass'],{k:v for k,v in result.items() if k!='images'}
    assert result['after']['live']=={}
