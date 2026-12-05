"""Resource-aware execution for Foundry-owned jobs.

The machine is shared with other development work (other editors, game projects, test jobs).
Foundry never inspects, suspends, re-prioritises or terminates processes it did not start. It only
looks at system-wide free memory and CPU load before starting an expensive job of its own, and
either proceeds, waits a bounded time, or declines with a structured reason so the caller can fall
back to lightweight diagnostics.

    from foundry.resources import guard
    g = guard("phase2b23 benchmark", need_gb=4.5)
    if not g["ok"]:
        print(g["reason"]); return

Set ``FOUNDRY_IGNORE_RESOURCE_GUARD=1`` to bypass (for controlled machines / CI).
"""
from __future__ import annotations

import os
import time

# measured peaks of Foundry jobs (python peak RSS, GB) used as defaults by callers
KNOWN_PEAKS_GB = {
    "phase2b23_benchmark": 4.5,
    "full_test_suite": 3.0,
    "vehicle_v3_build": 3.0,
    "blender_render_batch": 2.0,
    "cpp_compile": 1.0,
    "headless_browser_runtime": 1.5,
}


def snapshot() -> dict:
    """System-wide free memory (GB) and CPU load (%) over a short window; no per-process data."""
    import psutil
    vm = psutil.virtual_memory()
    return {"free_gb": round(vm.available / 2 ** 30, 2), "total_gb": round(vm.total / 2 ** 30, 2),
            "cpu_percent": float(psutil.cpu_percent(interval=1.0)), "cpu_count": os.cpu_count()}


def guard(job: str, need_gb: float, max_cpu: float = 85.0, reserve_gb: float = 1.5,
          wait_s: float = 0.0, poll_s: float = 15.0) -> dict:
    """Decide whether a Foundry job may start now.

    ok when free memory >= need_gb + reserve_gb (the reserve keeps headroom for other work) and the
    CPU load is below max_cpu. Waits up to ``wait_s`` (polling) before declining. Never touches
    other processes."""
    if os.environ.get("FOUNDRY_IGNORE_RESOURCE_GUARD") == "1":
        return {"ok": True, "job": job, "reason": "guard bypassed by FOUNDRY_IGNORE_RESOURCE_GUARD", "snapshot": None}
    t0 = time.monotonic()
    while True:
        s = snapshot()
        mem_ok = s["free_gb"] >= need_gb + reserve_gb
        cpu_ok = s["cpu_percent"] < max_cpu
        if mem_ok and cpu_ok:
            return {"ok": True, "job": job, "reason": "resources available", "snapshot": s}
        if time.monotonic() - t0 >= wait_s:
            why = []
            if not mem_ok:
                why.append(f"free memory {s['free_gb']} GB < {need_gb} GB needed + {reserve_gb} GB reserve")
            if not cpu_ok:
                why.append(f"CPU load {s['cpu_percent']}% >= {max_cpu}%")
            return {"ok": False, "job": job, "reason": f"{job} deferred: " + "; ".join(why) +
                    " (machine shared with other work; run lightweight diagnostics instead)", "snapshot": s}
        time.sleep(poll_s)


def worker_count(per_worker_gb: float, max_workers: int | None = None) -> int:
    """Parallel workers a Foundry job may use given current free memory (at least 1)."""
    s = snapshot()
    n = int(max((s["free_gb"] - 1.5) // max(per_worker_gb, 0.1), 1))
    cap = max_workers or max((s["cpu_count"] or 2) // 2, 1)
    return max(1, min(n, cap))
