"""Live Interactive WebGL Runtime Verifier & Unedited Gameplay Recorder.

Starts a local Vite preview server on an ephemeral port inside the same process tree,
drives real frame-stepped keyboard/mouse gameplay inputs in headless Chromium, verifies
absence of `<video>` spoofing or fake teleportation, captures runtime screenshots, and
encodes unedited real-time gameplay frames into an `.mp4` capture via FFmpeg.
"""

from __future__ import annotations

import argparse
import json
import mimetypes
import os
import re
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import time
from typing import Any
import urllib.error
import urllib.parse
import urllib.request


MIME_OVERRIDES = {
    ".html": "text/html; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".mjs": "application/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".glb": "model/gltf-binary",
    ".png": "image/png",
}


SAMPLER_JS = """() => {
                window.__foundryTelemetry = { deltas: [], positions: [] };
                let prev = performance.now();
                function sample(now) {
                    const dt = now - prev;
                    prev = now;
                    if (dt > 0 && dt < 500) window.__foundryTelemetry.deltas.push(dt);
                    if (window.foundry && window.foundry.physics && window.foundry.physics.playerPos) {
                        const p = window.foundry.physics.playerPos;
                        window.__foundryTelemetry.positions.push([
                            Number(p.x.toFixed(3)), Number(p.y.toFixed(3)), Number(p.z.toFixed(3))
                        ]);
                    }
                    requestAnimationFrame(sample);
                }
                requestAnimationFrame(sample);
            }"""


def _pick_free_port() -> int | None:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.bind(("127.0.0.1", 0))
            return int(sock.getsockname()[1])
    except OSError:
        return None


def _wait_http_ready(url: str, timeout_s: float = 8.0) -> bool:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=1.2) as resp:
                if resp.status == 200:
                    return True
        except urllib.error.URLError as exc:
            reason = getattr(exc, "reason", None)
            if isinstance(reason, PermissionError) or getattr(reason, "winerror", None) == 10013:
                return False
        except PermissionError:
            return False
        except Exception:
            pass
        time.sleep(0.2)
    return False


def _attach_dist_protocol_router(context: Any, dist_dir: Path, origin: str = "https://foundry.local") -> None:
    """Serve compiled Vite `dist/` assets directly via Playwright CDP routing when TCP sockets are sandboxed."""
    dist_dir = dist_dir.resolve()

    def _handle(route: Any) -> None:
        parsed = urllib.parse.urlparse(route.request.url)
        rel = urllib.parse.unquote(parsed.path.lstrip("/")) or "index.html"
        target = (dist_dir / rel).resolve()
        if not str(target).startswith(str(dist_dir)) or not target.is_file():
            route.fulfill(status=404, body="Not Found")
            return
        ext = target.suffix.lower()
        ctype = MIME_OVERRIDES.get(ext) or mimetypes.guess_type(target.name)[0] or "application/octet-stream"
        route.fulfill(status=200, headers={"Content-Type": ctype, "Access-Control-Allow-Origin": "*"}, body=target.read_bytes())

    context.route(f"{origin}/**", _handle)


def verify_and_capture_webgl_build(
    *,
    webgl_dir: Path,
    out_dir: Path,
    duration_s: float = 4.5,
    capture_fps: int = 10,
    build_first: bool = True,
    perf_window_s: float = 8.0,
) -> dict[str, Any]:
    """Build (optional), serve, interactively play, and record a WebGL Vite build."""
    from playwright.sync_api import sync_playwright

    webgl_dir = webgl_dir.resolve()
    out_dir = out_dir.resolve()
    frames_dir = out_dir / "gameplay_frames"
    frames_dir.mkdir(parents=True, exist_ok=True)

    npm_exe = shutil.which("npm.cmd" if sys.platform == "win32" else "npm") or "npm"
    if build_first:
        subprocess.run([npm_exe, "run", "build"], cwd=str(webgl_dir), check=True)

    port = _pick_free_port()
    server: subprocess.Popen[str] | None = None
    use_cdp_dist_router = True
    base_url = "https://foundry.local/index.html"

    if port is not None:
        candidate_url = f"http://127.0.0.1:{port}/"
        vite_bin = webgl_dir / "node_modules" / "vite" / "bin" / "vite.js"
        node_exe = shutil.which("node") or "node"
        server_cmd = (
            [node_exe, str(vite_bin), "preview", "--host", "127.0.0.1", "--port", str(port), "--strictPort"]
            if vite_bin.is_file()
            else [npm_exe, "run", "preview", "--", "--host", "127.0.0.1", "--port", str(port), "--strictPort"]
        )
        try:
            server = subprocess.Popen(
                server_cmd,
                cwd=str(webgl_dir),
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
            )
            if _wait_http_ready(candidate_url, timeout_s=6.0):
                base_url = candidate_url
                use_cdp_dist_router = False
            else:
                server.terminate()
                server = None
        except Exception:
            server = None

    console_errors: list[str] = []
    page_errors: list[str] = []
    inputs_dispatched: list[str] = []
    frame_paths: list[Path] = []
    raw_video: Path | None = None
    stream_paths: list[tuple[float, Path]] = []
    capture_timestamps: list[float] = []

    try:
        with sync_playwright() as pw:
            launch_kwargs: dict[str, Any] = {
                "headless": True,
                "args": [
                    "--use-gl=angle",
                    *(["--use-angle=d3d11"] if sys.platform == "win32" else []),
                    "--enable-webgl",
                    "--ignore-gpu-blocklist",
                ],
            }
            browser = None
            exe_candidates: list[str | None] = [None]
            if sys.platform == "win32":
                exe_candidates.extend([
                    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
                    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
                    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
                ])
            for exe_path in exe_candidates:
                try:
                    kw = dict(launch_kwargs)
                    if exe_path:
                        if not Path(exe_path).is_file():
                            continue
                        kw["executable_path"] = exe_path
                    browser = pw.chromium.launch(**kw)
                    break
                except Exception:
                    continue
            if browser is None:
                raise RuntimeError("Could not launch headless Chromium/Chrome/Edge via Playwright")

            context = browser.new_context(viewport={"width": 1280, "height": 720}, device_scale_factor=1)
            if use_cdp_dist_router:
                _attach_dist_protocol_router(context, webgl_dir / "dist")
            page = context.new_page()
            page.on("console", lambda msg: console_errors.append(f"{msg.text} @ {(msg.location or {}).get('url', '')}") if msg.type == "error" else None)
            page.on("pageerror", lambda err: page_errors.append(str(err)))
            failed_requests: list[str] = []
            context.on("response", lambda resp: failed_requests.append(f"{resp.status} {resp.url}") if resp.status >= 400 else None)
            context.on("requestfailed", lambda req: failed_requests.append(f"failed {req.url}"))

            # Load interactive runtime WITHOUT `?playtest=1` first to record genuine real-time input!
            t0 = time.perf_counter()
            page.goto(base_url, wait_until="domcontentloaded", timeout=30000)
            page.wait_for_function("() => window.foundryReady === true", timeout=30000)
            load_time_ms = round((time.perf_counter() - t0) * 1000.0, 1)

            # Inspect scene & DOM for anti-fake-gameplay invariants and V1 capabilities
            initial_probe = page.evaluate("""() => {
                const videos = document.querySelectorAll('video').length;
                const vw = Math.max(1, window.innerWidth);
                const vh = Math.max(1, window.innerHeight);
                let hudArea = 0;
                for (const sel of ['.hud', '.controls', '.complete-card:not([hidden])']) {
                    for (const el of document.querySelectorAll(sel)) {
                        const r = el.getBoundingClientRect();
                        hudArea += Math.max(0, r.width) * Math.max(0, r.height);
                    }
                }
                const f = window.foundry || {};
                const phys = f.physics || {};
                const startPos = phys.playerPos ? [phys.playerPos.x, phys.playerPos.y, phys.playerPos.z] : null;
                // Check source of playtest() for synchronous step-loop teleportation
                const playtestSrc = f.playtest ? String(f.playtest) : '';
                const hasTeleportLoop = playtestSrc.includes('clampLength(0, 0.12)') && playtestSrc.includes('frameHeroCorridor');
                return {
                    video_elements_detected: videos,
                    hud_screen_fraction: Number((hudArea / (vw * vh)).toFixed(4)),
                    mode: phys.mode || 'unknown',
                    physics_backend: phys.backend || 'unknown',
                    dynamic_props_count: Array.isArray(phys.dynamicProps) ? phys.dynamicProps.length : 0,
                    start_pos: startPos,
                    v1_playtest_uses_teleport_loop: hasTeleportLoop,
                };
            }""")

            # Which GPU actually rendered: software rasterisers make performance numbers meaningless.
            gpu_probe = page.evaluate("""() => {
                const c = document.querySelector('canvas');
                if (!c) return { renderer: null, vendor: null, webgl_version: null };
                const gl = c.getContext('webgl2') || c.getContext('webgl');
                if (!gl) return { renderer: null, vendor: null, webgl_version: null };
                const ext = gl.getExtension('WEBGL_debug_renderer_info');
                return {
                    renderer: ext ? gl.getParameter(ext.UNMASKED_RENDERER_WEBGL) : gl.getParameter(gl.RENDERER),
                    vendor: ext ? gl.getParameter(ext.UNMASKED_VENDOR_WEBGL) : gl.getParameter(gl.VENDOR),
                    webgl_version: gl.getParameter(gl.VERSION),
                };
            }""")

            # Detect hero content from the live scene graph instead of assuming it.
            scene_probe = page.evaluate("""() => {
                const f = window.foundry || {};
                let scene = null;
                for (const v of Object.values(f)) {
                    if (v && v.isScene) { scene = v; break; }
                    if (v && v.scene && v.scene.isScene) { scene = v.scene; break; }
                }
                if (!scene) return { scene_found: false };
                let skinned = 0, bones = 0, meshes = 0, vehicleNamed = 0, wheelNamed = 0, mirrorLike = 0;
                scene.traverse((o) => {
                    if (o.isMesh) meshes += 1;
                    if (o.isSkinnedMesh) { skinned += 1; bones = Math.max(bones, (o.skeleton && o.skeleton.bones.length) || 0); }
                    const n = String(o.name || '').toLowerCase();
                    if (/(vehicle|car_|chassis|coupe|_car)/.test(n)) vehicleNamed += 1;
                    if (/wheel/.test(n)) wheelNamed += 1;
                    if (o.isReflector || o.isMirror || /reflector|ssr/.test(n)) mirrorLike += 1;
                });
                return { scene_found: true, meshes, skinned_meshes: skinned, max_bones: bones,
                         vehicle_named_nodes: vehicleNamed, wheel_named_nodes: wheelNamed,
                         planar_or_ssr_nodes: mirrorLike };
            }""")

            # Install frame-time & renderer telemetry sampler inside requestAnimationFrame
            page.evaluate(SAMPLER_JS)

            # Capture initial idle beauty frame
            hero_shot = out_dir / "webgl_runtime_initial.png"
            page.screenshot(path=str(hero_shot))

            # Performance window: real input, no screenshots. Screenshots stall the compositor,
            # so frame times sampled during capture are not representative of gameplay.
            page.evaluate("() => { window.__foundryTelemetry.deltas = []; window.__foundryTelemetry.positions = []; }")
            page.mouse.click(640, 360)
            page.keyboard.down("KeyW")
            perf_t0 = time.perf_counter()
            while time.perf_counter() - perf_t0 < perf_window_s:
                page.wait_for_timeout(250)
            page.keyboard.up("KeyW")
            perf_probe = page.evaluate("() => ({ deltas: window.__foundryTelemetry.deltas.slice(), positions: window.__foundryTelemetry.positions.slice() })")
            page.evaluate("() => { window.__foundryTelemetry.deltas = []; window.__foundryTelemetry.positions = []; }")

            # Gameplay capture runs in a second browser context with Playwright's real-time screen
            # recording. Nothing is screenshotted during play, so the video is unedited real time.
            video_raw_dir = out_dir / "video_raw"
            if video_raw_dir.exists():
                shutil.rmtree(video_raw_dir)
            video_raw_dir.mkdir(parents=True, exist_ok=True)
            cap_ctx = browser.new_context(viewport={"width": 1280, "height": 720}, device_scale_factor=1)
            if use_cdp_dist_router:
                _attach_dist_protocol_router(cap_ctx, webgl_dir / "dist")
            cap = cap_ctx.new_page()
            cap.on("console", lambda msg: console_errors.append(f"{msg.text} @ {(msg.location or {}).get('url', '')}") if msg.type == "error" else None)
            cap.on("pageerror", lambda err: page_errors.append(str(err)))
            cap_ctx.on("response", lambda resp: failed_requests.append(f"{resp.status} {resp.url}") if resp.status >= 400 else None)
            cap.goto(base_url, wait_until="domcontentloaded", timeout=30000)
            cap.wait_for_function("() => window.foundryReady === true", timeout=30000)
            cap.evaluate(SAMPLER_JS)

            # Stream compositor frames over CDP. Each frame carries the browser's own timestamp,
            # which is used to encode the video at true speed.
            cdp = cap_ctx.new_cdp_session(cap)
            screencast: list[tuple[float, str]] = []

            def _on_frame(ev: dict[str, Any]) -> None:
                screencast.append((float(ev["metadata"]["timestamp"]), ev["data"]))
                try:
                    cdp.send("Page.screencastFrameAck", {"sessionId": ev["sessionId"]})
                except Exception:
                    pass

            cdp.on("Page.screencastFrame", _on_frame)
            cdp.send("Page.startScreencast", {"format": "jpeg", "quality": 88, "maxWidth": 1280, "maxHeight": 720, "everyNthFrame": 1})

            schedule = [
                (0.00, "click"), (0.00, "w_down"), (0.25, "shift_down"),
                (0.50, "push"), (0.75, "jump_orbit"),
            ]
            cap_t0 = time.perf_counter()
            capture_timestamps.append(cap_t0)
            for frac, action in schedule:
                wait_s = cap_t0 + frac * duration_s - time.perf_counter()
                if wait_s > 0:
                    cap.wait_for_timeout(wait_s * 1000.0)
                if action == "click":
                    cap.mouse.click(640, 360); inputs_dispatched.append("MouseClick(640,360)")
                elif action == "w_down":
                    cap.keyboard.down("KeyW"); inputs_dispatched.append("KeyDown(KeyW)")
                elif action == "shift_down":
                    cap.keyboard.down("ShiftLeft"); inputs_dispatched.append("KeyDown(ShiftLeft)")
                elif action == "push":
                    cap.keyboard.press("KeyE"); inputs_dispatched.append("KeyPress(KeyE)")
                elif action == "jump_orbit":
                    cap.keyboard.press("Space"); inputs_dispatched.append("KeyPress(Space)")
                    cap.mouse.move(640, 360); cap.mouse.down(); cap.mouse.move(720, 352, steps=4); cap.mouse.up()
                    inputs_dispatched.append("OrbitDrag(640->720)")
            remaining = cap_t0 + duration_s - time.perf_counter()
            if remaining > 0:
                cap.wait_for_timeout(remaining * 1000.0)
            cap.keyboard.up("ShiftLeft")
            cap.keyboard.up("KeyW")
            inputs_dispatched.extend(["KeyUp(ShiftLeft)", "KeyUp(KeyW)"])
            capture_timestamps.append(time.perf_counter())

            active_shot = out_dir / "webgl_runtime_gameplay_active.png"
            cap.screenshot(path=str(active_shot))
            interval_s = 1.0 / max(1, capture_fps)

            # Read measured renderer & trajectory telemetry
            post_probe = cap.evaluate("""() => {
                const statsText = (document.getElementById('stats') || {}).textContent || '';
                const trisMatch = statsText.match(/([\\d,]+)\\s*tris/i);
                const drawsMatch = statsText.match(/(\\d+)\\s*draws/i);
                const t = window.__foundryTelemetry || { deltas: [], positions: [] };
                const f = window.foundry || {};
                const phys = f.physics || {};
                const endPos = phys.playerPos ? [phys.playerPos.x, phys.playerPos.y, phys.playerPos.z] : null;
                const glState = f.gameLoop ? f.gameLoop.getState() : null;
                return {
                    stats_text: statsText,
                    live_triangles: trisMatch ? Number(trisMatch[1].replaceAll(',', '')) : 0,
                    draw_calls: drawsMatch ? Number(drawsMatch[1]) : 0,
                    frame_deltas_ms: t.deltas,
                    sampled_positions: t.positions,
                    end_pos: endPos,
                    props_knocked: phys.knockedCount || 0,
                    game_loop_state: glState,
                };
            }""")

            cdp.send("Page.stopScreencast")
            cap_ctx.close()
            import base64
            for old in video_raw_dir.glob("*.jpg"):
                old.unlink()
            screencast.sort(key=lambda fr: fr[0])
            for i, (ts, data) in enumerate(screencast):
                fp = video_raw_dir / f"sc_{i:05d}.jpg"
                fp.write_bytes(base64.b64decode(data))
                stream_paths.append((ts, fp))
            if stream_paths:
                concat = video_raw_dir / "screencast.ffconcat"
                lines = ["ffconcat version 1.0"]
                for i, (ts, fp) in enumerate(stream_paths):
                    nxt = stream_paths[i + 1][0] if i + 1 < len(stream_paths) else ts + 1.0 / 30.0
                    lines += [f"file '{fp.as_posix()}'", f"duration {max(0.001, nxt - ts):.4f}"]
                lines.append(f"file '{stream_paths[-1][1].as_posix()}'")
                concat.write_text("\n".join(lines) + "\n", encoding="utf-8")
                raw_video = concat

            # Also run legacy `?playtest=1` route check on a clean reload to verify V1 preservation
            page.goto(base_url + "?playtest=1", wait_until="domcontentloaded", timeout=30000)
            page.wait_for_function("() => Boolean(window.foundryPlaytestReport)", timeout=30000)
            v1_playtest_report = page.evaluate("() => window.foundryPlaytestReport")
            v1_complete_shot = out_dir / "webgl_v1_playtest_complete.png"
            page.screenshot(path=str(v1_complete_shot))

            browser.close()

        # Encode unedited real-time gameplay MP4 if FFmpeg is installed
        ffmpeg_exe = shutil.which("ffmpeg")
        video_path: Path | None = None
        if ffmpeg_exe and raw_video is not None and raw_video.is_file():
            mp4_out = out_dir / "webgl_unedited_gameplay.mp4"
            subprocess.run(
                [ffmpeg_exe, "-y", "-f", "concat", "-safe", "0", "-i", str(raw_video), "-fps_mode", "vfr",
                 "-c:v", "libx264", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(mp4_out)],
                check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
            # QA frames are sampled from the real-time recording, not captured separately.
            for old in frames_dir.glob("frame_*.png"):
                old.unlink()
            subprocess.run(
                [ffmpeg_exe, "-y", "-i", str(mp4_out), "-vf", f"fps={capture_fps}", str(frames_dir / "frame_%04d.png")],
                check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
            frame_paths = sorted(frames_dir.glob("frame_*.png"))
            video_path = mp4_out

        def _frame_stats(raw: list[float]) -> dict[str, Any]:
            vals = sorted(float(d) for d in raw if d > 0)
            if not vals:
                return {"samples": 0, "fps_mean": None, "fps_min": None, "fps_p01_low": None, "frame_time_ms_p95": None}
            mean_dt = sum(vals) / len(vals)
            return {
                "samples": len(vals),
                "fps_mean": round(1000.0 / max(1e-3, mean_dt), 2),
                "fps_min": round(1000.0 / max(1e-3, vals[-1]), 2),
                "fps_p01_low": round(1000.0 / max(1e-3, vals[min(len(vals) - 1, int(0.99 * len(vals)))]), 2),
                "frame_time_ms_p95": round(vals[min(len(vals) - 1, int(0.95 * len(vals)))], 2),
            }

        perf_stats = _frame_stats(perf_probe["deltas"])
        capture_stats = _frame_stats(post_probe["frame_deltas_ms"])
        p95_dt = perf_stats["frame_time_ms_p95"]
        fps_mean = perf_stats["fps_mean"]
        fps_min = perf_stats["fps_min"]

        # Teleport check from the measured trajectory: no per-frame step may exceed a plausible speed.
        max_speed_mps = 0.0
        pos = perf_probe["positions"]
        dts = [float(d) for d in perf_probe["deltas"]]
        for i in range(1, min(len(pos), len(dts))):
            step = sum((float(a) - float(b)) ** 2 for a, b in zip(pos[i], pos[i - 1])) ** 0.5
            if dts[i] > 0:
                max_speed_mps = max(max_speed_mps, step / (dts[i] / 1000.0))
        teleport_in_realtime_play = max_speed_mps > 40.0
        renderer_name = str(gpu_probe.get("renderer") or "")
        software_renderer = bool(re.search(r"swiftshader|llvmpipe|software|basic render", renderer_name, re.I)) or not renderer_name

        s_pos = initial_probe["start_pos"] or [0.0, 0.0, 0.0]
        e_pos = post_probe["end_pos"] or s_pos
        displacement_m = round(
            sum((float(a) - float(b)) ** 2 for a, b in zip(e_pos, s_pos)) ** 0.5,
            3,
        )

        return {
            "load_time_ms": load_time_ms,
            "screenshots": [str(hero_shot), str(active_shot), str(v1_complete_shot)],
            "sequence_frames": [str(p) for p in frame_paths],
            "gameplay_video": str(video_path) if video_path else None,
            "capture_duration_s": round(capture_timestamps[-1] - capture_timestamps[0], 2) if len(capture_timestamps) > 1 else None,
            "capture_frame_count": len(frame_paths),
            "inputs_dispatched": inputs_dispatched,
            "player_displacement_m": displacement_m,
            "props_knocked_realtime": post_probe["props_knocked"],
            "performance": {
                "engine": "threejs_webgl2",
                "measurement_window": f"{perf_window_s:.1f}s of live WASD input with no screenshot capture",
                "webgl_renderer": gpu_probe.get("renderer"),
                "webgl_vendor": gpu_probe.get("vendor"),
                "software_renderer": software_renderer,
                "frame_samples": perf_stats["samples"],
                "fps_mean": fps_mean,
                "fps_min": fps_min,
                "fps_p01_low": perf_stats["fps_p01_low"],
                "frame_time_ms_p95": p95_dt,
                "during_screenshot_capture": capture_stats,
                "live_triangles": int(post_probe["live_triangles"]),
                "draw_calls": int(post_probe["draw_calls"]),
                "console_errors": len(console_errors) + len(page_errors),
            },
            "console_error_messages": console_errors + page_errors,
            "failed_requests": failed_requests,
            "capture_timing": {
                "method": "cdp_page_screencast_with_browser_timestamps",
                "screencast_frames": len(stream_paths),
                "screencast_fps_mean": round((len(stream_paths) - 1) / max(1e-3, stream_paths[-1][0] - stream_paths[0][0]), 2)
                if len(stream_paths) > 1 else None,
                "qa_frame_sample_fps": capture_fps,
                "raw_recording": str(raw_video) if raw_video else None,
            },
            "scene_probe": scene_probe,
            "telemetry_flags": {
                "video_elements_detected": initial_probe["video_elements_detected"],
                "teleport_playtest_detected": teleport_in_realtime_play,
                "max_player_speed_mps": round(max_speed_mps, 2),
                "v1_builtin_playtest_uses_teleport_loop": initial_probe["v1_playtest_uses_teleport_loop"],
                "hud_screen_fraction": initial_probe["hud_screen_fraction"],
                # None means the scene graph could not be inspected, which QA treats as unverified.
                "screen_space_or_lumen_reflections": (scene_probe.get("planar_or_ssr_nodes", 0) > 0) if scene_probe.get("scene_found") else None,
                "rigged_character_present": (scene_probe.get("skinned_meshes", 0) > 0) if scene_probe.get("scene_found") else None,
                "hero_vehicle_mesh_present": (scene_probe.get("vehicle_named_nodes", 0) > 0 and scene_probe.get("wheel_named_nodes", 0) >= 4) if scene_probe.get("scene_found") else None,
                # No detector exists yet for reference-style HUD widgets; it is reported as unverified.
                "reference_hud_widgets_present": None,
            },
            "v1_legacy_playtest_report": v1_playtest_report,
        }
    finally:
        if server is not None:
            server.terminate()
            try:
                server.wait(timeout=5.0)
            except Exception:
                server.kill()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--webgl-dir", required=True, type=Path)
    parser.add_argument("--out-dir", required=True, type=Path)
    parser.add_argument("--duration", type=float, default=4.5)
    parser.add_argument("--fps", type=int, default=10)
    parser.add_argument("--no-build", action="store_true")
    parser.add_argument("--perf-window", type=float, default=8.0)
    args = parser.parse_args()

    result = verify_and_capture_webgl_build(
        webgl_dir=args.webgl_dir,
        out_dir=args.out_dir,
        duration_s=args.duration,
        capture_fps=args.fps,
        build_first=not args.no_build,
        perf_window_s=args.perf_window,
    )
    (args.out_dir / "webgl_runtime_verification.json").write_text(
        json.dumps(result, indent=2) + "\n",
        encoding="utf-8",
    )
    print("[WEBGL_RUNTIME_VERIFIED]", json.dumps({
        "fps_mean": result["performance"]["fps_mean"],
        "triangles": result["performance"]["live_triangles"],
        "draws": result["performance"]["draw_calls"],
        "displacement_m": result["player_displacement_m"],
        "video": result["gameplay_video"],
        "console_errors": result["performance"]["console_errors"],
    }))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
