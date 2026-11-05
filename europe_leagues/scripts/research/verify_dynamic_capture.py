"""独立复算动态门控、制品推理、指标与按北京比赛日配对区间。"""
import argparse
from datetime import date
import hashlib
import json
import math
from pathlib import Path
import random


def verify(source, output):
    source, output = Path(source), Path(output)
    original = json.loads((source/"predictions.json").read_text())
    rows = json.loads((output/"predictions.json").read_text())
    packages = json.loads((output/"packages.json").read_text())
    spec = json.loads((output/"spec.json").read_text())
    metrics = json.loads((output/"metrics.json").read_text())
    assert hashlib.sha256((source/"predictions.json").read_bytes()).hexdigest() == spec["input_sha256"]
    originals = {(r["league"], r["id"]): r for r in original}
    result = {(r["league"], r["id"]): r for r in rows}
    assert len(result) == len(originals) == len(rows)
    maximum, violations = 0., 0
    folds = {(p["league"], p["date"]): p for p in packages}

    def feature(r):
        h, a = r["score_offsets"]
        return [h+a, abs(h-a), r["enriched_features"][8]]

    def logistic(x):
        return 1/(1+math.exp(-max(-40, min(40, x))))

    for row in rows:
        league, day = row["league"], row["date"]
        original_row = originals[(league, row["id"])]
        for key in ("label", "goals", "features", "enriched_features", "market_binding",
                    "score_offsets", "feature_max_day"):
            assert row[key] == original_row[key]
        assert row["arms"]["baseline"] == original_row["arms"]["baseline"]
        assert row["arms"]["full"] == original_row["arms"]["full"]
        previous = [r for r in rows if r["league"] == league and r["date"] < day]
        assert row["prior_oof_ids"] == [r["id"] for r in previous]
        assert row["prior_max_day"] == max((r["date"] for r in previous), default=None)
        violations += int(row["feature_max_day"] >= day)
        penalties = []
        local_n = 0.
        sums = [0.]*3
        for old in previous:
            age = (date.fromisoformat(day)-date.fromisoformat(old["date"])).days
            distance = sum(((x-y)/s)**2 for x, y, s in
                           zip(feature(row), feature(old), [1., 1., .2]))
            similarity = math.exp(-math.log(2)*age/30-distance/2)
            local_n += similarity
            for j, arm in enumerate(("fusion", "features", "dc")):
                p = originals[(league, old["id"])]["arms"][arm]["prob"]
                sums[j] += similarity*(-math.log(p[old["label"]]) +
                    .2*sum((v-int(i == old["label"]))**2 for i, v in enumerate(p)))
        penalties = [v/(local_n+20) for v in sums]
        weights = [p*math.exp(-4*(v-min(penalties))) for p, v in
                   zip([.25, .25, .5], penalties)]
        weights = [v/sum(weights) for v in weights]
        maximum = max(maximum, *(abs(a-b) for a, b in zip(weights, row["dynamic_weights"])))
        gate = [sum(w*original_row["arms"][a]["prob"][i] for w, a in
                    zip(weights, ("fusion", "features", "dc"))) for i in range(3)]
        maximum = max(maximum, *(abs(a-b) for a, b in zip(gate, row["arms"]["local_gate"]["prob"])))
        q = []
        for head, offset_prob in (("draw", gate[1]), ("side", gate[0]/(gate[0]+gate[2]))):
            artifact = folds[(league, day)]["heads"][head]
            delta = 0.
            if artifact:
                expected = [r for r in previous if head == "draw" or r["label"] != 1]
                assert artifact["training_ids"] == [r["id"] for r in expected]
                violations += int(artifact["training_max_day"] >= day)
                x = [1.] + [(v-m)/s for v, m, s in
                             zip(feature(row), artifact["means"], artifact["scales"])]
                delta = artifact["shrink"]*sum(a*b for a, b in zip(x, artifact["beta"]))
            q.append(logistic(math.log(offset_prob/(1-offset_prob))+delta))
        expected = [(1-q[0])*q[1], q[0], (1-q[0])*(1-q[1])]
        maximum = max(maximum, *(abs(a-b) for a, b in zip(expected, row["arms"]["factorized"]["prob"])))
        for arm in metrics["arms"]:
            p = row["arms"][arm]["prob"]
            assert min(p) > 0 and abs(sum(p)-1) < 1e-12
    assert violations == 0 and maximum < 1e-12
    eligible = [r for r in rows if r["market_binding"]["passed"]]
    for arm, measured in metrics["arms"].items():
        n, hits, tp, fp, nll, brier = len(eligible), 0, 0, 0, 0., 0.
        for r in eligible:
            p, y = r["arms"][arm]["prob"], r["label"]
            pick = max(range(3), key=p.__getitem__)
            hits += pick == y
            tp += pick == y == 1
            fp += pick == 1 and y != 1
            nll -= math.log(p[y])
            brier += sum((v-int(i == y))**2 for i, v in enumerate(p))
        assert (hits, tp, fp) == (measured["top1_hits"], measured["draw_tp"], measured["draw_fp"])
        assert abs(nll/n-measured["nll"]) < .00000051
        assert abs(brier/n-measured["brier"]) < .00000051
    intervals = {}
    for reference in ("baseline", "fixed_family"):
        by_day = {}
        rescued = damaged = 0
        for r in eligible:
            a, b = r["arms"][reference]["prob"], r["arms"]["local_gate"]["prob"]
            y = r["label"]
            correct_a, correct_b = max(range(3), key=a.__getitem__) == y, max(range(3), key=b.__getitem__) == y
            rescued += correct_b and not correct_a
            damaged += correct_a and not correct_b
            by_day.setdefault(r["date"], []).append([
                int(correct_b)-int(correct_a), math.log(a[y]/b[y]),
                sum((b[i]-int(i == y))**2-(a[i]-int(i == y))**2 for i in range(3))])
        clusters = list(by_day.values())
        rng, samples = random.Random(20261031), [[], [], []]
        for _ in range(5000):
            sampled = [r for _ in clusters for r in rng.choice(clusters)]
            for i in range(3):
                samples[i].append(sum(r[i] for r in sampled)/len(sampled))
        ci = {name: [sorted(values)[124], sorted(values)[4874]]
              for name, values in zip(("accuracy_delta", "nll_delta", "brier_delta"), samples)}
        discordant = rescued+damaged
        p = min(1., 2*sum(math.comb(discordant, k) for k in range(min(rescued, damaged)+1)) /
                2**discordant) if discordant else 1.
        intervals[reference] = {"rescued": rescued, "damaged": damaged,
                               "mcnemar_exact_two_sided_p": p, "day_cluster_95_ci": ci}
    evidence = {"passed": True, "prediction_count": len(rows), "three_market_count": len(eligible),
                "fold_count": len(packages), "same_day_violations": violations,
                "max_probability_or_weight_difference": maximum,
                "coverage": "input bindings, gate independent math, stored head inference, metrics, "
                            "not independent optimizer refit or raw feature recapture",
                "bootstrap_seed": 20261031, "bootstrap_samples": 5000,
                "date_clusters": len({r["date"] for r in eligible}),
                "paired_local_gate": intervals}
    (output/"verification.json").write_text(json.dumps(evidence, indent=2)+"\n")
    print(json.dumps(evidence, ensure_ascii=False))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--input-dir", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    verify(args.input_dir, args.output)
