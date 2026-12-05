"""Tier 3: the Three.js character runtime fixture (PROTOTYPE mannequin) executed in a real headless browser.

Serves runtime/threejs on a free 127.0.0.1 port, opens character/index.html?selftest=1 in headless Edge or Chrome with a
temporary profile and software WebGL, and asserts the in-page self-test: the scripted session (run / sprint / jump /
turn-in-place root motion / camera look / NPC / targeting / reset) plus renderer checks - glTF character loaded (22 bones,
7 animations), three.js AnimationMixer playback of the exported samplers equals the Foundry clip sampler, and three.js
SkinnedMesh skinning equals rig.lbs. Runs under the resource guard; when no browser is installed or the guard defers the
job the test is skipped (deferred, never passed)."""
from __future__ import annotations

import functools
import html
import http.server
import json
import re
import subprocess
import tempfile
import threading
from pathlib import Path

import pytest

from tests.test_runtime_browser import _browser, _Quiet

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "runtime" / "threejs"


def test_threejs_character_fixture_selftest_in_headless_browser():
    exe = _browser()
    if not exe:
        pytest.skip("deferred (not passed): no Chromium-based browser found")
    from foundry.resources import KNOWN_PEAKS_GB, guard
    g = guard("headless browser runtime", KNOWN_PEAKS_GB["headless_browser_runtime"])
    if not g["ok"]:
        pytest.skip(f"deferred (not passed): {g['reason']}")
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(_Quiet, directory=str(WEB)))
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    url = f"http://127.0.0.1:{srv.server_address[1]}/character/index.html?selftest=1"
    try:
        with tempfile.TemporaryDirectory() as prof:
            r = subprocess.run([exe, "--headless=new", f"--user-data-dir={prof}", "--no-first-run", "--no-default-browser-check", "--disable-extensions",
                                "--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--virtual-time-budget=60000", "--dump-dom", url],
                               capture_output=True, text=True, timeout=180)
    finally:
        srv.shutdown()
        srv.server_close()
    m = re.search(r'<pre id="selftest"[^>]*>(.*?)</pre>', r.stdout, re.S)
    assert m and m.group(1).strip(), f"self-test did not report (rc={r.returncode}): {r.stdout[-1500:]} {r.stderr[-1500:]}"
    rep = json.loads(html.unescape(m.group(1)))
    failed = {k: v for k, v in rep["checks"].items() if not v["ok"]}
    assert rep["pass"] and not failed, failed
    assert len(rep["checks"]) == 18
    assert rep["checks"]["renderer_skinning_matches_lbs_m"]["value"] < 1e-4
    assert rep["checks"]["gltf_animation_playback_matches_sampler"]["value"] < 1e-6
