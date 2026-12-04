"""Host side of the Blender adapter: bundles meshes and tasks, runs Blender headless, reads results.

The numpy subdivision core is the reference implementation the recipes use; Blender is used to
(1) cross-check it against Blender's Subdivision Surface modifier (OpenSubdiv), (2) render matched
camera clay / zebra / wire / cage views and (3) export and re-import GLB. Blender is optional for
modeling itself; it is required for renders and export evidence.

Crease mapping: Blender stores an edge crease c in [0, 1]; the adapter writes
``c = sqrt(min(s, 10) / 10)`` for an OpenSubdiv sharpness s. The subd check measures whether that
mapping reproduces the numpy result (see ``subd_cross_check``)."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
from pathlib import Path

import numpy as np

from .mesh import PolyMesh

BLENDER_DEFAULT = r"C:\Program Files\Blender Foundation\Blender 5.3\blender.exe"
JOB = Path(__file__).with_name("blender_job.py")


def find_blender() -> str | None:
    for c in (os.environ.get("BLENDER"), BLENDER_DEFAULT, shutil.which("blender")):
        if c and Path(c).exists():
            return c
    return None


def sharp_to_crease(s: float, mapping: str = "sqrt") -> float:
    s = min(float(s), 10.0)
    return float(np.sqrt(s / 10.0)) if mapping == "sqrt" else s / 10.0


class Bundle:
    def __init__(self):
        self.arrays: dict = {}
        self.tasks: list = []

    def add_mesh(self, key: str, m: PolyMesh, creases: bool = True, mapping: str = "sqrt") -> str:
        self.arrays[f"{key}_v"] = np.asarray(m.verts, float)
        self.arrays[f"{key}_fs"] = np.array([len(f) for f in m.faces], np.int32)
        self.arrays[f"{key}_fi"] = np.array([i for f in m.faces for i in f], np.int64)
        if creases and m.creases:
            ks = [k for k, s in m.creases.items() if s > 0]
            self.arrays[f"{key}_ce"] = np.array(ks, np.int64).reshape(-1, 2)
            self.arrays[f"{key}_cv"] = np.array([sharp_to_crease(m.creases[k], mapping) for k in ks], np.float32)
        if creases and m.corners:
            # declared corner vertices (infinitely sharp in the numpy core) -> Blender vertex crease 1.0
            self.arrays[f"{key}_cn"] = np.array(sorted(m.corners), np.int64)
        return key

    def save(self, path: Path) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        np.savez_compressed(path, manifest=np.frombuffer(json.dumps(self.tasks).encode(), np.uint8), **self.arrays)
        return path


def run(bundle: Bundle, out: Path, blender: str | None = None, timeout: int = 3600) -> dict:
    blender = blender or find_blender()
    if not blender:
        return {"ok": False, "error": "Blender not found (set BLENDER)"}
    out = Path(out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    bp = bundle.save(out / "job.npz")
    t = time.perf_counter()
    proc = subprocess.run([blender, "--background", "--factory-startup", "--python-exit-code", "1", "--python", str(JOB), "--",
                           "--bundle", str(bp), "--out", str(out)], capture_output=True, text=True, timeout=timeout)
    (out / "blender_job.log").write_text(proc.stdout[-20000:] + "\n--- stderr ---\n" + proc.stderr[-20000:], encoding="utf-8")
    ok = proc.returncode == 0 and "[MODELING_BLENDER_OK]" in proc.stdout
    res = json.loads((out / "blender_job_result.json").read_text()) if ok else {}
    try:
        bp.unlink()
    except OSError:
        pass
    return {"ok": ok, "seconds": round(time.perf_counter() - t, 1), "result": res, "returncode": proc.returncode}


def subd_cross_check(cages: dict, levels: int = 3, out: Path | None = None, blender: str | None = None) -> dict:
    """Compare numpy Catmull-Clark (limit) with Blender's modifier for each cage. Reports max and
    RMS vertex distance after matching vertices by nearest neighbour (vertex order differs)."""
    from .geom import TriGrid
    from .subd import evaluate
    out = Path(out or "workspace/modeling_subd_check").resolve()
    b = Bundle()
    for k, m in cages.items():
        b.add_mesh(k, m)
        b.tasks.append({"type": "subd_check", "key": k, "levels": levels, "limit": True})
    r = run(b, out, blender)
    if not r["ok"]:
        return {"ok": False, "detail": r}
    rep = {}
    for k, m in cages.items():
        ev = evaluate(m, levels, True)
        bl = np.load(out / f"subd_{k}.npy")
        g = TriGrid(ev.verts, ev.triangles())
        d = g.nearest(bl)[2]  # Blender vertices to the numpy surface
        size = float(np.linalg.norm(ev.verts.max(0) - ev.verts.min(0)))
        rep[k] = {"numpy_verts": int(len(ev.verts)), "blender_verts": int(len(bl)), "max_dist_m": round(float(d.max()), 7),
                  "rms_dist_m": round(float(np.sqrt((d ** 2).mean())), 7), "max_rel_to_size": round(float(d.max()) / size, 7),
                  "creased_edges": int(sum(1 for s in m.creases.values() if s > 0))}
    return {"ok": True, "levels": levels, "seconds": r["seconds"], "cages": rep}
