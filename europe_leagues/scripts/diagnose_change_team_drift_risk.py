"""独立完整原生训练折与整日风险核验；不据结果改变模型。"""
import argparse
import hashlib
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.research_change_three_seasons import load, save
from scripts.diagnose_change_expanded_results import evaluate, day_block_bootstrap, audit_folds


def execute(workspace, output):
    assert not output.exists() and output.parent.is_dir()
    source = workspace/"change_direction_round100_2026-10-31"
    rows, summary = load(source/"predictions.json"), load(source/"summary.json")
    original = load(workspace/"change_direction_round94_2026-10-31/predictions.json")
    baseline = {r["id"]: r["arms"]["advantage_ridge3"] for r in original}
    identities = {r["id"]: {k: r[k] for k in
                  ("id", "league", "date", "label", "goals", "home", "away")} for r in original}
    raw_path = workspace/"change_direction_recovered_history_2026-10-31/raw.json"
    raw = load(raw_path)
    native = {r["id"]: r for r in raw}
    assert len(native) == len(raw) == 3908 and len(rows) == 258
    assert {r["id"] for r in rows} == set(identities)
    for r in rows:
        assert all(r[k] == v for k, v in identities[r["id"]].items())
    receipt = workspace/"change_direction_round100_verification_2026-10-31.json"
    metrics = workspace/"change_direction_round100_metrics_2026-10-31.json"
    verified = load(receipt)
    assert verified["status"] == load(metrics)["status"] == "PASS"
    assert verified["complete_refits"] == verified["target_pollution"] == 176
    assert verified["independent_training_designs"] == 176
    assert verified["scalar_score_distributions"] == 516
    hashes = load(source/"source_hashes.json")
    hashes.update({str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in (
        receipt, metrics, raw_path, source/"predictions.json", source/"summary.json",
        source/"folds.json", Path(__file__),
        ROOT/"scripts/diagnose_change_expanded_results.py")})
    for p, digest in hashes.items():
        assert hashlib.sha256(Path(p).read_bytes()).hexdigest() == digest
    groups = {"overall": {"all": rows},
              "by_league": {l: [r for r in rows if r["league"] == l] for l in summary["by_league"]},
              "by_month": {m: [r for r in rows if r["date"][:7] == m] for m in summary["by_month"]}}
    result, checks = {}, 0
    for scope, sub in groups.items():
        result[scope] = {}
        for group, data in sub.items():
            result[scope][group] = {}
            for name in rows[0]["arms"]:
                m = evaluate(data, name, baseline)
                expected = summary[scope][name] if scope == "overall" else summary[scope][group][name]
                assert all(m[k] == v for k, v in expected.items())
                result[scope][group][name] = m
                checks += 1
    result["whole_day_bootstrap_descriptive"] = {
        n: day_block_bootstrap(rows, n, baseline) for n in rows[0]["arms"]}
    result["independent_fold_coverage"] = audit_folds(source, identities, native)
    for p, digest in hashes.items():
        assert hashlib.sha256(Path(p).read_bytes()).hexdigest() == digest
    save(output, {"status": "PASS_POSTMATCH_DIAGNOSTIC_ONLY", "full_target_denominator": 258,
        "rounds": {"100": result}, "independent_scalar_metric_groups": checks,
        "source_hashes": hashes, "production_activation": False, "goal_achieved": False,
        "risk": ["Previously inspected cohort; model-search selection bias remains.",
                 "Whole-day bootstrap and paired tests are descriptive, not future guarantees.",
                 "No posthoc league winners or denominator filtering."]})
    print("PASS", checks, "independent groups", flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--workspace", type=Path, default=ROOT.parent)
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    execute(a.workspace.resolve(), a.output.resolve())
