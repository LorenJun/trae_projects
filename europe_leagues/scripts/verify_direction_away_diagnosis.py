"""独立复核无阶段交互重训、分布、客胜差异与固定权重对照。"""
import argparse
from collections import defaultdict
from datetime import date
import hashlib
import json
import math
from pathlib import Path
import random
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.verify_direction_season_transfer import raw_sources, independent_features


def read(path):
    return json.loads(Path(path).read_text())


def mean(values):
    return sum(values)/len(values)


def softmax(values):
    exps = [math.exp(v-max(values)) for v in values]
    return [v/sum(exps) for v in exps]


def values(row, model):
    return [1.]+[(row["direction_features"][i]-m)/s
                 for i, m, s in zip(model["indices"], model["means"], model["scales"])]


def infer(row, model):
    x = values(row, model)
    return softmax([sum(b*v for b, v in zip(beta, x)) for beta in model["coefficients"]])


def refit(train, model, policy):
    settings = model["settings"]
    weights = [settings["old_weight"] if r["season"] == "2025" else 1. for r in train]
    total = sum(weights)
    counts = [sum(w for w, r in zip(weights, train) if r["label"] == k) for k in range(3)]
    factors = [1., 1., 1.]
    if settings["class_balance"]:
        factors = [min(1.5, max(.75, math.sqrt(total/(3*n)))) for n in counts]
        norm = sum(w*factors[r["label"]] for w, r in zip(weights, train))/total
        factors = [f/norm for f in factors]
        weights = [w*factors[r["label"]] for w, r in zip(weights, train)]
    assert factors == model["class_weight_factors"]
    total = sum(weights)
    indices = model["indices"]
    means = [sum(w*r["direction_features"][i] for w, r in zip(weights, train))/total for i in indices]
    scales = [max(.1, math.sqrt(sum(w*(r["direction_features"][i]-m)**2
              for w, r in zip(weights, train))/total)) for i, m in zip(indices, means)]
    assert max(abs(a-b) for a, b in zip(means, model["means"])) < 1e-10
    assert max(abs(a-b) for a, b in zip(scales, model["scales"])) < 1e-10
    counts = [sum(w*(r["label"] == k) for w, r in zip(weights, train)) for k in range(3)]
    assert counts == model["weighted_label_counts"] and all(n > 0 for n in counts)
    beta = [[math.log((n+1)/(total+3))]+[0.]*len(indices) for n in counts]
    xs = [values(r, {**model, "means": means, "scales": scales}) for r in train]
    penalties = settings.get("feature_ridge", [settings["ridge"]]*len(indices))
    assert len(penalties) == len(indices) and all(math.isfinite(p) and p >= 0 for p in penalties)
    for step in range(policy["steps"]):
        grad = [[0.]*len(xs[0]) for _ in range(3)]
        for r, w, x in zip(train, weights, xs):
            p = softmax([sum(b*v for b, v in zip(coef, x)) for coef in beta])
            for k in range(3):
                error = (w/total)*(p[k]-int(r["label"] == k))
                for j, v in enumerate(x):
                    grad[k][j] += error*v
        rate = policy["learning_rate"]/math.sqrt(1+step/60)
        for k in range(3):
            beta[k] = [b-rate*(g+(penalties[j-1]*b if j else 0.))
                       for j, (b, g) in enumerate(zip(beta[k], grad[k]))]
    return max(abs(a-b) for ba, bb in zip(beta, model["coefficients"]) for a, b in zip(ba, bb))


def interval(samples):
    samples = sorted(samples)
    return [samples[int((len(samples)-1)*p)] for p in (.025, .975)]


def run(source, folder):
    verification, policy = read(folder/"verification.json"), read(folder/"policy.json")
    for path, expected in verification["source_hashes"].items():
        assert hashlib.sha256(Path(path).read_bytes()).hexdigest() == expected, path
    raw, phases = raw_sources(source)
    previous_policy = read(source/"policy.json")
    old, current = read(folder/"old_features.json"), read(folder/"current_features.json")
    rows = old+current
    predictions, packages = read(folder/"predictions.json"), read(folder/"packages.json")
    previous = {(r["league"], r["id"]): r for r in read(source/"predictions.json")}
    index = {(r["league"], r["id"]): r for r in rows}
    raw_index = {(r["league"], r["id"]): r for r in raw}
    f_diff, p_diff, coefficient_diff = 0., 0., 0.
    for r in rows:
        f, phase, histories, denominators, phase_ids = independent_features(r, raw, phases, previous_policy)
        f_diff = max(f_diff, max(abs(a-b) for a, b in zip(f, r["direction_features"])))
        assert histories == r["history_dependencies"] and denominators == set(r["denominator_ids"])
        assert phase_ids == set(r["phase_dependency_ids"]) and phase == r["phase"]
        original = raw_index[(r["league"], r["id"])]
        assert original["date"] == r["date"] and original["goals"] == r["goals"] and original["xg"] == r["xg"]
        assert r["label"] == (0 if r["goals"][0] > r["goals"][1] else 1 if r["goals"][0] == r["goals"][1] else 2)
    package_index = {(p["league"], p["date"]): p["models"] for p in packages}
    refits = []
    last = {league: max(p["date"] for p in packages if p["league"] == league)
            for league in {p["league"] for p in packages}}
    for pack in packages:
        train = [r for r in rows if r["league"] == pack["league"] and r["date"] < pack["date"]]
        for arm, model in pack["models"].items():
            assert model["training_ids"] == [r["id"] for r in train]
            assert all(r["date"] < pack["date"] for r in train)
            assert model["interaction"] is False and len(model["coefficients"][0]) == len(model["indices"])+1
            if pack["date"] == last[pack["league"]]:
                delta = refit(train, model, policy)
                coefficient_diff = max(coefficient_diff, delta)
                refits.append({"league": pack["league"], "date": pack["date"], "arm": arm, "difference": delta})
    for r in predictions:
        models = package_index[(r["league"], r["date"])]
        for arm, model in models.items():
            p = infer(r, model)
            p_diff = max(p_diff, max(abs(a-b) for a, b in zip(p, r["probabilities"][arm])))
            assert min(p) > 0 and abs(sum(p)-1) < 1e-12
        ref = previous[(r["league"], r["id"])]
        assert r["probabilities"]["no_interaction"] == ref["probabilities"]["warm_direction"]
        assert r["market_passed"] == ref["market_passed"]
        for arm in ("reference", "market", "dynamic_attack", "warm_phase", "current_direction"):
            if arm in r["probabilities"]:
                assert r["probabilities"][arm] == ref["probabilities"][arm]
    metrics = read(folder/"metrics.json")
    cohorts = {"same_180_three_markets": [r for r in predictions if r["market_passed"]],
               "all_260_feature_diagnostic": predictions,
               "additional_74_feature_diagnostic": [r for r in predictions if not r["matched_reference"]]}
    for cohort, selection in cohorts.items():
        for arm, metric in metrics[cohort].items():
            if arm == "by_league":
                continue
            group = [r for r in selection if arm in r["probabilities"]]
            matrix = [[sum(r["label"] == k and max(range(3), key=r["probabilities"][arm].__getitem__) == j
                           for r in group) for j in range(3)] for k in range(3)]
            nll = mean([-math.log(r["probabilities"][arm][r["label"]]) for r in group])
            brier = mean([sum((p-int(k == r["label"]))**2
                             for k, p in enumerate(r["probabilities"][arm])) for r in group])
            assert matrix == metric["confusion_actual_hda_predicted_hda"]
            assert sum(matrix[k][k] for k in range(3)) == metric["top1_hits"]
            assert abs(nll-metric["nll"]) <= 5.01e-7 and abs(brier-metric["brier"]) <= 5.01e-7
    diagnosis = read(folder/"away_diagnosis.json")
    cohort = cohorts["same_180_three_markets"]
    top = lambda r, arm: max(range(3), key=r["probabilities"][arm].__getitem__)
    lost = [r["id"] for r in cohort if r["label"] == 2 and top(r, "reference") == 2 and top(r, "no_interaction") != 2]
    gained = [r["id"] for r in cohort if r["label"] == 2 and top(r, "reference") != 2 and top(r, "no_interaction") == 2]
    assert lost == [r["id"] for r in diagnosis["away_lost"]]
    assert gained == [r["id"] for r in diagnosis["away_gained"]]
    for d in diagnosis["phase_logit_decomposition"]:
        r = next(r for r in cohort if r["league"] == d["league"] and r["id"] == d["id"])
        assert max(abs(a-b) for a, b in zip(d["full_probability"], r["probabilities"]["warm_phase"])) < 1e-10
    contributions = []
    for r in diagnosis["away_lost"]:
        model = package_index[(r["league"], r["date"])]["no_interaction"]
        x = values(index[(r["league"], r["id"])], model)
        parts = [(model["coefficients"][2][j]-model["coefficients"][0][j])*v for j, v in enumerate(x)]
        assert abs(sum(parts)-math.log(r["probabilities"]["no_interaction"][2]/
                                      r["probabilities"]["no_interaction"][0])) < 1e-10
        contributions.append({"id": r["id"], "league": r["league"], "home": r["home"], "away": r["away"],
            "away_minus_home_logit": sum(parts),
            "contributions": dict(zip(["intercept"]+policy["features"], parts))})
    groups = defaultdict(list)
    for r in cohort:
        groups[r["date"]].append(r)
    days, rng, comparisons = list(groups), random.Random(20261031), {}
    def delta(r, arm, reference):
        a, b, y = r["probabilities"][arm], r["probabilities"][reference], r["label"]
        ap, bp = max(range(3), key=a.__getitem__), max(range(3), key=b.__getitem__)
        return [int(ap == y)-int(bp == y), -math.log(a[y])+math.log(b[y]),
                sum((a[k]-int(y == k))**2-(b[k]-int(y == k))**2 for k in range(3)),
                int(y == 2 and ap == 2)-int(y == 2 and bp == 2)]
    comparison_pairs = [("no_interaction", "reference"), ("warm_phase", "no_interaction")]+[
        (a, "no_interaction") for a in policy["arms"] if a != "no_interaction"]
    if "grouped_shrink" in policy["arms"]:
        comparison_pairs += [("grouped_shrink", "stronger_ridge"), ("grouped_shrink", "reference")]
    for arm, reference in comparison_pairs:
        daily = {day: [sum(delta(r, arm, reference)[i] for r in groups[day]) for i in range(4)] for day in days}
        samples = []
        for _ in range(5000):
            selected = rng.choices(days, k=len(days))
            n = sum(len(groups[d]) for d in selected)
            naway = sum(sum(r["label"] == 2 for r in groups[d]) for d in selected)
            samples.append([sum(daily[d][i] for d in selected)/(naway if i == 3 else n) for i in range(4)])
        comparisons[arm+"_minus_"+reference] = {
            "accuracy_delta_ci95": interval([s[0] for s in samples]),
            "nll_delta_ci95": interval([s[1] for s in samples]),
            "brier_delta_ci95": interval([s[2] for s in samples]),
            "away_recall_delta_ci95": interval([s[3] for s in samples]),
            "rescued": sum(delta(r, arm, reference)[0] == 1 for r in cohort),
            "damaged": sum(delta(r, arm, reference)[0] == -1 for r in cohort)}
    assert f_diff < 1e-10 and p_diff < 1e-10 and coefficient_diff < 1e-10
    out = {"passed": True, "independent_raw_feature_difference": f_diff, "probability_difference": p_diff,
           "independent_refit_coefficient_difference": coefficient_diff, "refits": refits,
           "leakage_violations": 0, "paired_day_cluster_intervals": comparisons,
           "lost_away_logit_contributions": contributions, "source_hashes_checked": True,
           "no_interaction_rerun_identical": True, "production_activation": False,
           "verifier_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}
    (folder/"independent_verification.json").write_text(json.dumps(out, ensure_ascii=False, indent=2)+"\n")
    print(json.dumps({k: v for k, v in out.items() if k not in ("refits", "lost_away_logit_contributions")},
                     ensure_ascii=False), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    run(args.source.resolve(), args.output.resolve())
