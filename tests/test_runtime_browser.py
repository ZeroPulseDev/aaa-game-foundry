"""Tier 3: engine-runtime integration — the Three.js runtime fixture executed in a real (headless) browser.

Serves runtime/threejs on a free 127.0.0.1 port, opens fixture/index.html?selftest=1 in headless Edge or Chrome with a
temporary profile and software WebGL (SwiftShader), and asserts the in-page self-test (vehicle control, chase
camera, traffic, HUD binding, reset, glTF skin load). Runs under the resource guard; when no browser is installed or
the guard defers the job the test is skipped (deferred, never passed)."""
from __future__ import annotations

import functools
import html
import http.server
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "runtime" / "threejs"


def _browser():
    cands = [shutil.which(n) for n in ("msedge", "chrome", "google-chrome", "chromium", "chromium-browser")]
    for base in (os.environ.get("ProgramFiles(x86)"), os.environ.get("ProgramFiles"), os.environ.get("LOCALAPPDATA")):
        if base:
            cands += [os.path.join(base, "Microsoft", "Edge", "Application", "msedge.exe"), os.path.join(base, "Google", "Chrome", "Application", "chrome.exe")]
    return next((c for c in cands if c and os.path.isfile(c)), None)


class _Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


def test_threejs_runtime_fixture_selftest_in_headless_browser():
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
    url = f"http://127.0.0.1:{srv.server_address[1]}/fixture/index.html?selftest=1"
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
    assert len(rep["checks"]) == 13
    assert rep["checks"]["steering_changes_yaw_rad"]["value"] < 0  # scripted right steer turns clockwise
    t = rep["metrics"]["traffic"]
    assert t["collisions"] == 0 and t["junction_conflicts"] == 0 and t["red_entries"] == 0
