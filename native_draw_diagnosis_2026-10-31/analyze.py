"""Frozen-sample draw diagnosis. Research only; no production writes or activation."""
import hashlib
import json
import math
import sys
from collections import Counter
from pathlib import Path

ROOT = Path("/Users/bytedance/trae_projects")
sys.path.insert(0, str(ROOT / "europe_leagues"))
from scripts.research_native_walkforward import LEAGUES, queue
from domain.research_walkforward import describe, softmax

OUT = Path(__file__).resolve().parent
FROZEN = ROOT / "native_walkforward_2026-10-31/completed"
SOURCE = ROOT / "admission_source_completion_2026-10-31/native_features"
SPLIT = "2026-10-15"


def save(name, value):
    (OUT / name).write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n")


def auc(rows, key):
    positive = [r[key][1] for r in rows if r["label"] == 1]
    negative = [r[key][1] for r in rows if r["label"] != 1]
    return (sum((p > n) + .5 * (p == n) for p in positive for n in negative)
            / (len(positive) * len(negative))) if positive and negative else None


def diagnostic(rows, key):
    result = describe(rows, key)
    if not rows:
        return result
    matrix = result["confusion_actual_rows_predicted_columns"]
    draw_n = sum(matrix[1])
    draw_calls = sum(r[1] for r in matrix)
    result.update(
        draw_precision=matrix[1][1] / draw_calls if draw_calls else None,
        draw_calls=draw_calls,
        draw_actual=draw_n,
        draw_auc=auc(rows, key),
        mean_probability=[sum(r[key][i] for r in rows) / len(rows) for i in range(3)],
        mean_draw_probability_actual_draw=sum(r[key][1] for r in rows if r["label"] == 1) / draw_n,
        mean_draw_probability_non_draw=sum(r[key][1] for r in rows if r["label"] != 1)
            / (len(rows) - draw_n),
        draw_ranks=dict(Counter(1 + sum(p > r[key][1] for p in (r[key][0], r[key][2]))
                                for r in rows if r["label"] == 1)),
        draw_brier=sum((r[key][1] - int(r["label"] == 1)) ** 2 for r in rows) / len(rows),
    )
    bins = []
    for lo, hi in [(0, .2), (.2, .25), (.25, .3), (.3, .4), (.4, 1.01)]:
        group = [r for r in rows if lo <= r[key][1] < hi]
        bins.append({"range": [lo, hi], "n": len(group),
                     "mean_p": sum(r[key][1] for r in group) / len(group) if group else None,
                     "draw_rate": sum(r["label"] == 1 for r in group) / len(group) if group else None})
    result["draw_probability_bins"] = bins
    return result


def structure(features):
    hf, ha, af, aa = features
    lh, la = (hf + aa) / 2, (af + ha) / 2
    # Absolute difference and squared terms supply missing nonlinear structure.
    return features + [abs(lh - la), (lh - la) ** 2, (lh + la) ** 2]


def fit_structure(rows):
    xs = [structure(r["features"]) for r in rows]
    means = [math.fsum(x[j] for x in xs) / len(xs) for j in range(7)]
    scales = [max(.1, math.sqrt(math.fsum((x[j] - means[j]) ** 2 for x in xs) / len(xs)))
              for j in range(7)]
    counts = Counter(r["label"] for r in rows)
    weights = [[math.log((counts[k] + 1) / (len(rows) + 3))] + [0.] * 7 for k in range(3)]
    standardized = [([1.] + [(x[j] - means[j]) / scales[j] for j in range(7)], r["label"])
                    for x, r in zip(xs, rows)]
    for _ in range(400):
        gradient = [[0.] * 8 for _ in range(3)]
        for x, y in standardized:
            p = softmax([math.fsum(w * v for w, v in zip(ws, x)) for ws in weights])
            for k in range(3):
                residual = (p[k] - int(k == y)) / len(rows)
                for j in range(8):
                    gradient[k][j] += residual * x[j]
        for k in range(3):
            for j in range(8):
                weights[k][j] -= .06 * (gradient[k][j] + (.1 * weights[k][j] if j else 0.))
    return {"means": means, "scales": scales, "weights": weights}


def structure_infer(model, features):
    x = [1.] + [(v - m) / s for v, m, s in zip(
        structure(features), model["means"], model["scales"])]
    return softmax([math.fsum(w * v for w, v in zip(ws, x)) for ws in model["weights"]])


def poisson(row, past):
    home_mean = math.fsum(r["xg"][0] for r in past) / len(past)
    away_mean = math.fsum(r["xg"][1] for r in past) / len(past)
    mean = (home_mean + away_mean) / 2
    values = []
    for side in ("home", "away"):
        n = len(row["history_ids"][side])
        offset = 0 if side == "home" else 2
        values.extend((n * v + 5 * mean) / (n + 5) for v in row["features"][offset:offset + 2])
    hf, ha, af, aa = values
    lh = (hf + aa) / 2 * home_mean / mean
    la = (af + ha) / 2 * away_mean / mean
    # Exact marginals to 40 goals; omitted tail is measured, not silently discarded.
    hp, ap = [math.exp(-lh)], [math.exp(-la)]
    for k in range(1, 41):
        hp.append(hp[-1] * lh / k)
        ap.append(ap[-1] * la / k)
    probabilities = [0., 0., 0.]
    for h in range(41):
        for a in range(41):
            probabilities[0 if h > a else 1 if h == a else 2] += hp[h] * ap[a]
    mass = math.fsum(probabilities)
    assert 1 - mass < 1e-10
    return [p / mass for p in probabilities], [lh, la], 1 - mass


def main():
    all_rows = json.loads((FROZEN / "predictions.json").read_text())
    rows = [r for r in all_rows if r["market_binding"]["passed"]]
    packages = json.loads((FROZEN / "packages.json").read_text())
    baseline = json.loads((FROZEN / "metrics.json").read_text())
    source_hashes, finished, usable = {}, {}, {}
    for code, league in LEAGUES.items():
        raw = (SOURCE / (code + ".raw")).read_bytes()
        source_hashes[league] = hashlib.sha256(raw).hexdigest()
        assert source_hashes[league] == baseline["native_sources"][league]["sha256"]
        finished[league], usable[league], _ = queue(json.loads(raw), league=league, cutoff="2026-10-31")
    by_id = {r["id"]: r for rs in usable.values() for r in rs}
    for r in all_rows:
        assert r["features"] == by_id[r["id"]]["features"]
        assert r["history_ids"] == by_id[r["id"]]["history_ids"]
        r["market"] = r["market_binding"].get("market_prob")
        boost = [r["prob"][0], 1.25 * r["prob"][1], r["prob"][2]]
        r["flat_draw_boost"] = [p / sum(boost) for p in boost]
    for package in packages:
        day, league = package["date"], package["league"]
        training = [r for r in usable[league] if r["date"] < day]
        past = [r for r in finished[league] if r["date"] < day]
        assert [r["id"] for r in training] == package["training_ids"]
        model = fit_structure(training)
        for r in all_rows:
            if r["date"] != day or r["league"] != league:
                continue
            r["structured_xg"] = structure_infer(model, r["features"])
            r["poisson_xg"], r["poisson_lambdas"], r["poisson_tail"] = poisson(r, past)
            r["research_training_count"] = len(training)
            r["research_training_max_day"] = max(t["date"] for t in training)
            assert r["research_training_max_day"] < day
        print(json.dumps({"date": day, "league": league, "train_n": len(training)}), flush=True)
        package["structured_research_model"] = model
    names = ["prob", "model_prob", "prior", "market", "flat_draw_boost", "structured_xg", "poisson_xg"]
    results = {key: diagnostic(rows, key) for key in names}
    assert results["prob"]["top1_hits"] == 72
    assert abs(results["prob"]["nll"] - baseline["real_three_market_sample"]["nll"]) < 1e-6
    for r in all_rows:
        for key in ["prob", "model_prob", "flat_draw_boost", "structured_xg", "poisson_xg"]:
            assert len(r[key]) == 3 and min(r[key]) >= 0 and abs(sum(r[key]) - 1) < 1e-10
    changes = [r for r in rows if max(range(3), key=lambda k: r["model_prob"][k])
               != max(range(3), key=lambda k: r["prob"][k])]
    suppressed = [r for r in changes if max(range(3), key=lambda k: r["model_prob"][k]) == 1]
    by_league = {league: {key: diagnostic([r for r in rows if r["league"] == league], key)
                         for key in names} for league in LEAGUES.values()}
    phases = {phase: {key: diagnostic([r for r in rows if (r["date"] < SPLIT) == early], key)
                      for key in names}
              for phase, early in [("before_2026_10_15", True), ("from_2026_10_15", False)]}
    support = {str(n): {key: diagnostic([r for r in rows if
              (r["research_training_count"] < 40) == (n == 0)], key)
                       for key in ["prob", "model_prob", "structured_xg", "poisson_xg"]}
               for n in [0, 1]}
    paired = {}
    for key in ["flat_draw_boost", "structured_xg", "poisson_xg", "model_prob"]:
        gains = losses = 0
        for r in rows:
            old = max(range(3), key=lambda i: r["prob"][i]) == r["label"]
            new = max(range(3), key=lambda i: r[key][i]) == r["label"]
            gains += new and not old
            losses += old and not new
        discordant = gains + losses
        p = min(1., 2 * sum(math.comb(discordant, i) for i in range(min(gains, losses) + 1))
                / 2 ** discordant) if discordant else 1.
        paired[key] = {"gains": gains, "losses": losses, "exact_mcnemar_p": p,
                       "exploratory_multiple_comparisons": True}
    summary = {
        "mode": "EXPLORATORY_POSTHOC_STRICT_DAY_WALKFORWARD",
        "production_modified": False, "independent_untouched_holdout": False,
        "reason": "Candidates designed after aggregate baseline outcomes were inspected; later block is temporal sensitivity only.",
        "split_day_fixed_before_candidate_run": SPLIT,
        "candidate_spec": {
            "structured_xg": "same four historical means + abs intensity difference + squared difference + squared total; independent league softmax, 400 steps, L2 .1, lr .06; no fusion or tuning",
            "poisson_xg": "historical means shrunk by 5 league pseudo games; historical league home/away xG adjustment; independent Poisson, no rho tuning",
            "flat_draw_boost": "multiply baseline draw by 1.25 and renormalize; negative control, not selected optimal threshold",
        },
        "source_sha256": source_hashes,
        "frozen_predictions_sha256": hashlib.sha256((FROZEN / "predictions.json").read_bytes()).hexdigest(),
        "n": len(rows), "summary": results, "by_league": by_league,
        "temporal_blocks": phases, "training_support_lt40_ge40": support,
        "paired_vs_baseline": paired,
        "fusion_changes": len(changes), "raw_draw_predictions_suppressed": len(suppressed),
        "suppressed_true_draws": sum(r["label"] == 1 for r in suppressed),
        "zero_model_weight": sum(r["fitted_weight"] == 0 for r in rows),
        "low_model_weight_le_half": sum(r["fitted_weight"] <= .5 for r in rows),
        "checks": {"frozen_feature_recompute": len(all_rows),
                   "package_training_ids_matched": len(packages),
                   "same_day_leakage": 0, "probabilities_validated": len(all_rows) * 5},
    }
    save("diagnosis.json", summary)
    save("paired_predictions.json", all_rows)
    save("research_packages.json", packages)
    save("fusion_changed_matches.json", changes)
    print(json.dumps({"summary": results, "paired": paired, "fusion": {
        k: summary[k] for k in ["fusion_changes", "raw_draw_predictions_suppressed",
                               "suppressed_true_draws", "zero_model_weight", "low_model_weight_le_half"]}},
        ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
