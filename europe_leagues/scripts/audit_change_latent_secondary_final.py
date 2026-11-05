"""第131轮双重通过后的84项指标、九项配对及完整来源复读。"""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.research_change_three_seasons import load, save
from scripts.research_change_causal_pressure_conversion import digest
from scripts.research.build_secondary_round_report import render
from scripts.verify_change_probability_metrics import metrics
from scripts.diagnose_change_latent_secondary_comparison import compare


def execute(workspace):
    directory = workspace/"change_direction_round131_2026-10-31"
    output = workspace/"change_direction_round131_final_audit_2026-11-01.json"
    assert not output.exists()
    method = workspace/"change_direction_round131_method_2026-11-01.md"
    assert "双重核验已完成" in method.read_text(), "blocked_method_not_finalized"
    assert load(workspace/"change_direction_round131_pipeline_2026-11-01.json")["status"] == "PASS"
    verification = load(workspace/"change_direction_round131_verification_2026-10-31.json")
    ip = workspace/"change_direction_round131_secondary_comparison_2026-11-01.json"
    independent = load(ip)
    assert verification["status"] == "PASS" and independent["status"] == "PASS_DIAGNOSTIC_ONLY"
    assert verification["full_target_denominator"] == verification["full_raw_three_market_targets"] == 258
    for key in ("complete_refits", "all_fold_target_pollution", "independent_projection_subspaces",
                "parent_invariant_records"):
        assert verification[key] == 264
    assert verification["feature_future_pollution"] == 88
    assert verification["gradient_coordinates"] == independent["gradient_coordinates"] == 1936
    assert verification["local_optimizer_fits"] == 774
    assert independent["independent_projection_kernel_refits"] == 264
    assert independent["independent_bfgs_solves"] == independent["independent_root_solves"] == 774
    assert independent["independent_report_rows"] == 84
    for key in ("independent_market_context_coordinates", "independent_secondary_context_coordinates",
                "raw_secondary_market_fields"):
        assert independent[key] == verification[key]
    assert independent["raw_secondary_market_fields"] == 5732
    hashes = dict(independent["source_hashes"])
    for suffix in ("metrics_2026-10-31", "day_risk_audit_2026-10-31"):
        receipt = load(workspace/f"change_direction_round131_{suffix}.json")
        assert receipt["status"].startswith("PASS")
        hashes.update(receipt["source_hashes"])
    for p in (ip, ip.with_suffix(".md"), Path(__file__).resolve(), method,
              ROOT/"scripts/research/build_secondary_verified_method.py"):
        hashes[str(p)] = digest(p)
    for p, sha in hashes.items():
        assert digest(p) == sha, p
    assert digest(ip.with_suffix(".md")) == independent["report_sha256"]
    assert render(workspace) in (workspace/"change_direction_research_2026-10-31.md").read_text()
    rows, policy = load(directory/"predictions.json"), load(directory/"policy.json")
    summary = load(directory/"summary.json")["overall"]
    assert len(rows) == len({q["id"] for q in rows}) == 258 and len(summary) == 84
    assert policy["feature_dimension"] == 43 and policy["production_activation"] is False
    assert list(policy["coefficient_dimensions"].values()) == [6, 6, 10]
    for name in summary:
        assert metrics(rows, name) == summary[name]
    comparisons = compare(rows, policy["projection_parents"])
    assert comparisons == independent["comparisons"]
    arms = [name+s for name in policy["specs"] for s in ("", "_market25", "_round94_25")]
    assert len(arms) == len(comparisons) == 9
    for c in comparisons.values():
        assert c["samples"] == 258
        assert c["hits"] == summary[c["name"]]["hits"] and c["parent_hits"] == summary[c["parent"]]["hits"]
        assert c["net"] == c["gain"]-c["loss"]
        assert c["paired_day_bootstrap"]["blocks"] == 31 and c["paired_day_bootstrap"]["draws"] == 10000
    margin = min(sorted(q["arms"][name])[-1]-sorted(q["arms"][name])[-2]
                 for q in rows for name in arms)
    bound = 2*independent["max_probability_error"]
    assert margin > bound, "blocked_independent_top1_margin"
    caches = [str(p) for p in (ROOT/"scripts").rglob("*.pyc") if "latent_secondary" in p.name]
    assert not caches
    best = max(summary[name]["hits"] for name in arms)
    historical = max(m["hits"] for name, m in summary.items() if name not in arms)
    assert summary["round94_best"]["hits"] == 153
    result = {"status": "PASS_FINAL_READBACK", "sources_rechecked": len(hashes),
        "report_rows": 84, "full_target_denominator": 258, "matched_comparisons": 9,
        "candidate_best_hits": best, "historical_best_hits": historical, "goal_required_hits": 168,
        "goal_achieved": max(best, historical) >= 168, "production_activation": False,
        "untouched_holdout": False, "runtime_caches": len(caches),
        "minimum_new_arm_top1_margin": margin, "independent_top1_error_bound": bound,
        "new_arm_hits": {n: summary[n]["hits"] for n in arms}, "source_hashes": hashes}
    save(output, result)
    assert load(output) == result
    print("FINAL_SECONDARY_AUDIT_PASS", len(hashes), best, flush=True)


if __name__ == "__main__":
    execute(ROOT.parent)
