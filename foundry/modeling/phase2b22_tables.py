"""Print the report's measurement tables from benchmarks/v2/phase2b22/*.json (no hand-typed numbers)."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
s = json.loads((ROOT / "benchmarks/v2/phase2b22/component_benchmark.json").read_text())
g = json.loads((ROOT / "benchmarks/v2/phase2b22/generalization/generalization.json").read_text())


def ctrl(m):
    c = m["control"]
    if "cage_vertices" in c:
        return f"cage {c['cage_vertices']} v / {c['cage_faces']} f / {c['creased_edges']} creased"
    if "control_points" in c:
        return f"{c['control_points']} control pts / {c.get('patches', 1)} patch(es)"
    return f"{c.get('layout_nodes', '?')} layout nodes, {c.get('patches', '?')} patches, {c.get('sculpt_features', '?')} sculpt features"


print("| component | lane | triangles | valid | needles | self-x | sharp off declared (>8 deg) | excess section inflections | H-noise p95 (1/m) | ref RMS / max (mm) | build s | control |")
print("|---|---|---|---|---|---|---|---|---|---|---|---|")
for comp, c in s["components"].items():
    for l, m in c["lanes"].items():
        r = m["reference_agreement"]
        print(f"| {comp} | {l} | {m['triangles']:,} | {'yes' if m['valid'] else 'NO'} | {m['quality']['needles']} | {m['self_intersections']['hits']} | "
              f"{m['continuity']['sharp_off_declared']} | {m['curvature_defects']['excess_inflections']} | {m['curvature_noise']['mean_curvature_noise_p95_per_m']} | "
              f"{r['rms_mm']} / {r['max_mm']} | {m['construction_s']} | {ctrl(m)} |")
print()
print("| component | lane | edit | how | requested mm | achieved mm | changed area | valid after | rebuild s | variant: how | variant valid | variant ref RMS mm | GLB tris match / bad / overlaps |")
print("|---|---|---|---|---|---|---|---|---|---|---|---|---|")
for comp, c in s["components"].items():
    for l, m in c["lanes"].items():
        e, v, x = m["edit"], m["reusability"], m.get("export", {})
        how = e.get("how", {}).get("op", "") if isinstance(e.get("how"), dict) else ""
        req = "" if e.get("requested_m") is None else round(e["requested_m"] * 1000, 2)
        ach = "" if e.get("achieved_m") is None else round(e["achieved_m"] * 1000, 2)
        vh = "affine scale (no rebuild)" if v["how"].startswith("affine") else "recipe rebuilt"
        extra = f" (arch r {v['arch_radius_measured_m']} vs {v['arch_radius_target_m']})" if "arch_radius_measured_m" in v else ""
        print(f"| {comp} | {l} | {e['edit']} | {how} | {req} | {ach} | {e.get('changed_area_fraction')} | {e.get('valid_after_edit')} | {e.get('rebuild_s')} | "
              f"{vh}{extra} | {v['valid']} | {v['reference_agreement']['rms_mm']} | {x.get('triangles_match')} / {x.get('non_manifold_or_zero_area')} / {x.get('bvh_self_overlap_pairs')} |")
print()
print("subd cross-check:", json.dumps({k: v["max_dist_m"] for k, v in s["subd_cross_check"]["cages"].items()}))
print("machine:", s["machine"], "peak RSS MB:", s["python_peak_rss_mb"], "total s:", s["total_s"], "blender:", s.get("blender"))
print()
for k, b in g["builds"].items():
    print(k, b["params"], "guard", b["guard"]["topology"]["faces"], "faces passed", b["guard"]["passed"], "sx", b["guard"]["self_intersections"]["hits"],
          "cage", b["cage"], "interfaces", [(p["status"], p["penetration_m"]) for p in b["interfaces"]["pairs"]], "build_s", b["build_s"])
print("ops used:", g["ops_used"])
print("exports:", {k: {n: (o["triangles_after_reimport"], o["non_manifold_edges"], o["self_overlap_pairs"]) for n, o in e["objects"].items()}
                   for k, e in g.get("exports", {}).items()})
