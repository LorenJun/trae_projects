"""第128轮主报告、独立比较、固定分母与末次来源复验。"""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.research_change_three_seasons import load, save
from scripts.research_change_causal_pressure_conversion import digest
from scripts.build_change_causal_round_report import render
from scripts.verify_change_probability_metrics import metrics


def execute(workspace):
    directory = workspace/"change_direction_round128_2026-10-31"
    output = workspace/"change_direction_round128_final_audit_2026-11-01.json"
    assert not output.exists()
    pipeline = load(workspace/"change_direction_round128_pipeline_2026-11-01.json")
    verification = load(workspace/"change_direction_round128_verification_2026-10-31.json")
    independent_path = workspace/"change_direction_round128_tilt_comparison_2026-11-01.json"
    independent = load(independent_path)
    method = workspace/"change_direction_round128_method_2026-11-01.md"
    assert "双重核验已完成" in method.read_text(), "blocked_method_not_finalized"
    assert pipeline["status"] == verification["status"] == "PASS"
    assert independent["status"] == "PASS_DIAGNOSTIC_ONLY"
    assert verification["full_raw_three_market_targets"] == verification["full_target_denominator"] == 258
    assert verification["complete_refits"] == verification["all_fold_target_pollution"] == 264
    assert verification["exact_parent_records"] == verification["independent_projection_subspaces"] == 264
    assert verification["feature_future_pollution"] == 88 and verification["gradient_coordinates"] == 528
    assert verification["local_optimizer_fits"] == verification["scalar_root_solves"] == 774
    assert independent["independent_projection_kernel_refits"] == 264
    assert independent["independent_root_solves"] == independent["independent_bfgs_solves"] == 774
    assert independent["gradient_coordinates"] == 528 and independent["independent_report_rows"] == 57
    hashes = dict(independent["source_hashes"])
    for suffix in ("metrics_2026-10-31", "day_risk_audit_2026-10-31"):
        hashes.update(load(workspace/f"change_direction_round128_{suffix}.json")["source_hashes"])
    for p in (independent_path, independent_path.with_suffix(".md"), Path(__file__).resolve(),
              ROOT/"scripts/research/build_latent_verified_method.py",
              method):
        hashes[str(p)] = digest(p)
    for p, sha in hashes.items():
        assert digest(p) == sha, p
    assert digest(independent_path.with_suffix(".md")) == independent["report_sha256"]
    assert render(workspace, 128) in (workspace/"change_direction_research_2026-10-31.md").read_text()
    rows = load(directory/"predictions.json")
    policy = load(directory/"policy.json")
    summary = load(directory/"summary.json")["overall"]
    assert len(rows) == len({q["id"] for q in rows}) == 258 and len(summary) == 57
    for name in summary:
        assert metrics(rows, name) == summary[name]
    for comparison in independent["comparisons"].values():
        a, b = comparison["name"], comparison["parent"]
        assert comparison["samples"] == 258
        assert comparison["hits"] == summary[a]["hits"] and comparison["parent_hits"] == summary[b]["hits"]
        assert comparison["net"] == comparison["gain"]-comparison["loss"]
        assert len(comparison["gain_ids"]) == comparison["gain"]
        assert len(comparison["loss_ids"]) == comparison["loss"]
        assert comparison["paired_day_bootstrap"]["draws"] == 10000
        assert comparison["paired_day_bootstrap"]["blocks"] == 31
    arms = [name+s for name in policy["specs"] for s in ("", "_market25", "_round94_25")]
    assert len(arms) == len(independent["comparisons"]) == 9
    min_margin = min(sorted(q["arms"][name])[-1]-sorted(q["arms"][name])[-2]
                     for q in rows for name in arms)
    assert min_margin > 2*independent["max_probability_error"], "blocked_independent_top1_margin"
    caches = [str(p) for p in (ROOT/"scripts").rglob("*.pyc")
              if "latent_tilt" in p.name]
    assert caches == []
    best = max(summary[name]["hits"] for name in arms)
    result = {"status": "PASS_FINAL_READBACK", "sources_rechecked": len(hashes), "report_rows": 57,
        "full_target_denominator": 258, "matched_comparisons": 9, "candidate_best_hits": best,
        "historical_best_hits": summary["round94_best"]["hits"], "goal_required_hits": 168,
        "goal_achieved": max(best, summary["round94_best"]["hits"]) >= 168,
        "untouched_holdout": False, "production_activation": False, "runtime_caches": len(caches),
        "minimum_new_arm_top1_margin": min_margin,
        "independent_top1_error_bound": 2*independent["max_probability_error"],
        "new_arm_hits": {n: summary[n]["hits"] for n in arms}, "source_hashes": hashes}
    assert result["historical_best_hits"] == 153 and policy["production_activation"] is False
    save(output, result)
    assert load(output) == result
    print("FINAL_TILT_AUDIT_PASS", len(hashes), best, flush=True)


if __name__ == "__main__":
    execute(ROOT.parent)
