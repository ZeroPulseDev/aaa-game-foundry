"""hybrid-surface-modeling skill entrypoint.

    python skills/hybrid-surface-modeling/scripts/run_recipe.py --recipe R.json --out DIR [--params '{"length": 0.4}'] [--render] [--export]
    python skills/hybrid-surface-modeling/scripts/run_recipe.py --choose rounded_recess split_line shell_thickness
    python skills/hybrid-surface-modeling/scripts/run_recipe.py --list-ops [--out DIR]
    python skills/hybrid-surface-modeling/scripts/run_recipe.py --inspect render.png [render2.png ...]

Exit codes: 0 passed; 1 built but failed validation / interface contracts / render inspection;
2 rejected (schema error, unknown op, failing step - the report carries the error code and the
op contract's repair hint)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--recipe")
    ap.add_argument("--params", default=None, help="JSON object of parameter overrides")
    ap.add_argument("--out", default="workspace/hybrid_surface_modeling")
    ap.add_argument("--render", action="store_true", help="clay / zebra / wire renders from two matched cameras (Blender)")
    ap.add_argument("--export", action="store_true", help="GLB export + re-import check (Blender)")
    ap.add_argument("--choose", nargs="+", metavar="FEATURE", help="recommend construction lanes for these features")
    ap.add_argument("--list-ops", action="store_true", help="write the op contracts (JSON + Markdown)")
    ap.add_argument("--inspect", nargs="+", metavar="PNG", help="objective render sanity checks")
    a = ap.parse_args(argv)
    from foundry.modeling import skill_tools as T
    if a.choose:
        r = T.choose_method(a.choose)
        print(json.dumps(r, indent=1))
        return 0 if r["ok"] else 2
    if a.list_ops:
        from foundry.modeling.registry import export
        out = Path(a.out)
        out.mkdir(parents=True, exist_ok=True)
        export(out / "contracts.json", out / "modeling_ops.md")
        print(json.dumps({"contracts": str(out / "contracts.json"), "markdown": str(out / "modeling_ops.md")}))
        return 0
    if a.inspect:
        res = [T.inspect_render(Path(p)) for p in a.inspect]
        print(json.dumps(res, indent=1))
        return 0 if all(r["passed"] for r in res) else 1
    if not a.recipe:
        ap.error("--recipe is required (or use --choose / --list-ops / --inspect)")
    try:
        over = json.loads(a.params) if a.params else None
    except json.JSONDecodeError as e:
        print(json.dumps({"ok": False, "error": {"code": "E_PARAM", "message": f"--params is not JSON: {e}"}}))
        return 2
    rep = T.run(Path(a.recipe), over, Path(a.out), render=a.render, export=a.export)
    print(json.dumps({k: rep.get(k) for k in ("recipe", "ok", "passed", "failed_step", "error", "repair", "validation", "interfaces")},
                     indent=1, default=str))
    if not rep["ok"]:
        return 2
    return 0 if rep["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
