"""独立复算固定队列得失及候选池上界；不据目标赛果训练或激活。"""
import argparse
import hashlib
import json
from math import log, sqrt
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scipy.stats import binomtest
import numpy as np


def load(path):
    return json.loads(path.read_text())


def top(p):
    assert len(p) == 3 and all(0 < x < 1 for x in p) and abs(sum(p)-1) < 1e-10
    return max(range(3), key=lambda k: p[k])


def wilson(hits, samples):
    z = 1.959963984540054
    p = hits/samples
    d = 1+z*z/samples
    c = (p+z*z/(2*samples))/d
    r = z*sqrt(p*(1-p)/samples+z*z/(4*samples*samples))/d
    return [100*(c-r), 100*(c+r)]


def evaluate(rows, arm, baseline):
    counts = [[0]*3 for _ in range(3)]
    nll = brier = gain = loss = disagree_both_wrong = 0
    bins = [{"samples": 0, "correct": 0, "confidence_sum": 0.} for _ in range(10)]
    for r in rows:
        y, p = r["label"], r["arms"][arm]
        c, b = top(p), top(baseline[r["id"]])
        counts[y][c] += 1
        nll -= log(p[y])
        brier += sum((p[k]-int(k == y))**2 for k in range(3))
        gain += int(c == y and b != y)
        loss += int(c != y and b == y)
        disagree_both_wrong += int(c != b and c != y and b != y)
        bucket = bins[min(9, int(max(p)*10))]
        bucket["samples"] += 1
        bucket["correct"] += int(c == y)
        bucket["confidence_sum"] += max(p)
    samples = len(rows)
    hits = sum(counts[k][k] for k in range(3))
    ece = sum(abs(b["correct"]-b["confidence_sum"]) for b in bins)/samples
    return {"samples": samples, "hits": hits, "accuracy": round(100*hits/samples, 4),
        "nll": round(nll/samples, 6), "brier": round(brier/samples, 6),
        "confusion_actual_rows": counts, "draw_hits": counts[1][1],
        "draw_false_positives": counts[0][1]+counts[2][1],
        "away_hits": counts[2][2], "away_false_positives": counts[0][2]+counts[1][2],
        "gain_vs_round94": gain, "loss_vs_round94": loss, "net_vs_round94": gain-loss,
        "changed_both_wrong": disagree_both_wrong,
        "paired_exact_p_descriptive": float(binomtest(gain, gain+loss, .5).pvalue) if gain+loss else 1.,
        "wilson95_descriptive_percent": wilson(hits, samples),
        "ece10_descriptive": ece, "confidence_bins": bins,
        "goal_numeric_threshold_met": hits >= 168}


def day_block_bootstrap(rows, arm, baseline):
    days = sorted({r["date"] for r in rows})
    grouped = [[r for r in rows if r["date"] == day] for day in days]
    sizes = np.array([len(group) for group in grouped])
    hits = np.array([sum(top(r["arms"][arm]) == r["label"] for r in group) for group in grouped])
    base = np.array([sum(top(baseline[r["id"]]) == r["label"] for r in group) for group in grouped])
    rng = np.random.default_rng(731)
    indices = rng.integers(0, len(days), size=(10000, len(days)))
    denominator = sizes[indices].sum(axis=1)
    accuracy = hits[indices].sum(axis=1)/denominator
    difference = (hits-base)[indices].sum(axis=1)/denominator
    return {
        "method": "resample_whole_Beijing_days_across_leagues_with_replacement",
        "repetitions": 10000, "seed": 731, "blocks": len(days),
        "denominator": "variable_bootstrap_size_original_evaluation_remains_258",
        "accuracy_percentile95_percent": (100*np.quantile(accuracy, [.025, .975])).tolist(),
        "accuracy_delta_vs_round94_percentile95_points":
            (100*np.quantile(difference, [.025, .975])).tolist(),
        "positive_delta_fraction_descriptive_only": float(np.mean(difference > 0)),
        "selection_bias_corrected": False, "not_future_success_probability": True,
    }


def audit_folds(source, identities, native):
    folds = load(source/"folds.json")
    seen = []
    prior_checks = 0
    fold_keys = set()
    for f in folds:
        day, league = f["date"], f["league"]
        assert (day, league) not in fold_keys
        fold_keys.add((day, league))
        train, targets = f["training_ids"], f["target_ids"]
        assert len(train) == len(set(train)) and len(targets) == len(set(targets))
        assert targets and not set(train) & set(targets)
        for key in train:
            assert key in native and native[key]["league"] == league and native[key]["date"] < day
            prior_checks += 1
        for key in targets:
            assert key in native and native[key]["date"] == day and native[key]["league"] == league
            if key in identities:
                assert identities[key]["date"] == day and identities[key]["league"] == league
                seen.append(key)
    assert len(seen) == len(set(seen)) == 258 and set(seen) == set(identities)
    expected = {(r["date"], r["league"]) for r in identities.values()}
    assert expected <= fold_keys
    return {"folds": len(folds), "target_folds": len(expected),
            "all_target_ids_exactly_once": len(seen), "prior_date_league_identity_checks": prior_checks,
            "full_model_refits": "separately_proved_by_original_full_verification_receipt"}


def execute(workspace, rounds, output):
    assert workspace.is_dir() and output.parent.is_dir() and not output.exists()
    base_dir = workspace/"change_direction_round94_2026-10-31"
    base_receipt = workspace/"change_direction_round94_verification_2026-10-31.json"
    assert load(base_receipt)["status"] == "PASS"
    base_rows = load(base_dir/"predictions.json")
    baseline = {r["id"]: r["arms"]["advantage_ridge3"] for r in base_rows}
    identities = {r["id"]: {k: r[k] for k in
                  ("id", "league", "date", "label", "goals", "home", "away")} for r in base_rows}
    assert len(baseline) == len(base_rows) == 258
    paths = [base_dir/"predictions.json", base_receipt, Path(__file__)]
    native_path = workspace/"change_direction_recovered_history_2026-10-31/features.json"
    native_rows = load(native_path)
    native = {r["id"]: r for r in native_rows}
    assert len(native) == len(native_rows) == 3686
    for key, identity in identities.items():
        assert all(native[key][k] == identity[k] for k in ("id", "date", "league", "label", "goals"))
    paths.append(native_path)
    results, checks = {}, 0
    all_pvalues = []
    pooled = {r["id"]: [baseline[r["id"]]] for r in base_rows}
    for number in rounds:
        source = workspace/f"change_direction_round{number}_2026-10-31"
        verification = workspace/f"change_direction_round{number}_verification_2026-10-31.json"
        metrics_receipt = workspace/f"change_direction_round{number}_metrics_2026-10-31.json"
        assert load(verification)["status"] == load(metrics_receipt)["status"] == "PASS"
        hashes = load(source/"source_hashes.json")
        for p, d in hashes.items():
            assert hashlib.sha256(Path(p).read_bytes()).hexdigest() == d
        paths += list(map(Path, hashes))+[
            source/"predictions.json", source/"summary.json", verification, metrics_receipt]
        rows, summary = load(source/"predictions.json"), load(source/"summary.json")
        assert len(rows) == len({r["id"] for r in rows}) == 258
        assert {r["id"] for r in rows} == set(baseline)
        for r in rows:
            assert all(r[k] == v for k, v in identities[r["id"]].items())
        names = list(rows[0]["arms"])
        groups = {"overall": {"all": rows},
                  "by_league": {l: [r for r in rows if r["league"] == l]
                                for l in sorted({r["league"] for r in rows})},
                  "by_month": {m: [r for r in rows if r["date"][:7] == m]
                               for m in sorted({r["date"][:7] for r in rows})}}
        detail = {}
        for scope, subgroups in groups.items():
            detail[scope] = {}
            for group, selected in subgroups.items():
                detail[scope][group] = {}
                for name in names:
                    m = evaluate(selected, name, baseline)
                    expected = summary[scope][name] if scope == "overall" else summary[scope][group][name]
                    assert all(m[k] == v for k, v in expected.items()), (number, scope, group, name)
                    detail[scope][group][name] = m
                    checks += 1
                    if scope == "overall" and name not in ("market", "round22_best", "round94_best"):
                        all_pvalues.append((f"round{number}:{name}", m["paired_exact_p_descriptive"]))
        detail["whole_day_bootstrap_descriptive"] = {
            name: day_block_bootstrap(rows, name, baseline) for name in names}
        detail["independent_fold_coverage"] = audit_folds(source, identities, native)
        paths.append(source/"folds.json")
        results[str(number)] = detail
        # Only round95 pure candidates and actual round94 define round97's selectable pool.
        if number == 95:
            candidates = ["native_linear003", "native_linear03", "native_rbf1",
                          "native_boost", "spectral_df10", "spectral_df30"]
            for r in rows:
                pooled[r["id"]] += [r["arms"][n] for n in candidates]
    holm, maximum = {}, 0.
    for rank, (name, value) in enumerate(sorted(all_pvalues, key=lambda v: v[1])):
        maximum = max(maximum, min(1., value*(len(all_pvalues)-rank)))
        holm[name] = maximum
    pool = None
    if 95 in rounds:
        covered = {k: any(top(p) == identities[k]["label"] for p in ps) for k, ps in pooled.items()}
        pool = {"oracle_uses_target_labels": True, "not_predictive_accuracy": True,
            "candidates": ["round94_best", "native_linear003", "native_linear03", "native_rbf1",
                           "native_boost", "spectral_df10", "spectral_df30"],
            "single_selection_upper_bound_hits": sum(covered.values()),
            "unreachable_for_this_single_selection_pool_ids_diagnostic_only":
                [k for k, reachable in covered.items() if not reachable],
            "upper_bound_by_league": {l: {"samples": sum(r["league"] == l for r in base_rows),
                "covered": sum(covered[r["id"]] for r in base_rows if r["league"] == l)}
                for l in sorted({r["league"] for r in base_rows})}}
    result = {"status": "PASS_POSTMATCH_DIAGNOSTIC_ONLY", "full_target_denominator": 258,
              "independent_scalar_metric_groups": checks, "rounds": results,
              "holm_p_descriptive_this_run_only": holm, "single_selection_pool": pool,
              "risk": [
                  "Repeatedly inspected cohort; no untouched holdout.",
                  "Wilson and paired tests are descriptive; same-day dependence and prior model search remain.",
                  "Holm covers only listed comparisons, not all prior research rounds.",
                  "168 hits is the numerical threshold; goal completion still needs full evidence audit.",
                  "Oracle coverage cannot train selection or count as actual accuracy."],
              "goal_achieved": False, "production_activation": False,
              "source_hashes": {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}}
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2)+"\n")
    print("PASS", checks, "independent scalar groups",
          {n: max((m["hits"], name) for name, m in d["overall"]["all"].items())
           for n, d in results.items()}, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=lambda v: Path(v).resolve(), default=ROOT.parent)
    parser.add_argument("--rounds", type=int, nargs="+", default=[95, 96, 97])
    parser.add_argument("--output", type=lambda v: Path(v).resolve(), required=True)
    args = parser.parse_args()
    execute(args.workspace, args.rounds, args.output)
