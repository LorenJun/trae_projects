#!/usr/bin/env python3
"""从原生字节独立复算特征、逐日训练系数、校准和准确率。"""
import argparse
from collections import Counter
from datetime import datetime, timedelta, timezone
import hashlib
import json
import math
from pathlib import Path

BEIJING = timezone(timedelta(hours=8))
CODES = {"premier_league": "EPL", "la_liga": "La_liga", "serie_a": "Serie_A",
         "bundesliga": "Bundesliga", "ligue_1": "Ligue_1"}


def normalized(values):
    return [value / sum(values) for value in values]


def scores(prob, label):
    return -math.log(max(prob[label], 1e-12)), sum(
        (value - int(i == label)) ** 2 for i, value in enumerate(prob))


def probability(package, features):
    model = package["model"]
    x = [(v - m) / s for v, m, s in zip(features, model["means"], model["scales"])]
    logits = [b + sum(a * v for a, v in zip(weights, x))
              for b, weights in zip(model["intercept"], model["coefficients"])]
    raw = normalized([math.exp(value - max(logits)) for value in logits])
    fusion = package["fusion"]
    fused = [fusion["weight"] * v + (1 - fusion["weight"]) * p
             for v, p in zip(raw, fusion["prior"])]
    return normalized([p ** (1 / package["calibration"]["temperature"]) for p in fused])


def refit(rows):
    n = len(rows)
    means = [sum(row["features"][i] for row in rows) / n for i in range(4)]
    scales = [max(.1, math.sqrt(sum((row["features"][i] - means[i]) ** 2
                                   for row in rows) / n)) for i in range(4)]
    labels = Counter(row["label"] for row in rows)
    prior = [(labels[i] + 1) / (n + 3) for i in range(3)]
    coefficients = [[math.log(p)] + [0.] * 4 for p in prior]
    x = [[1.] + [(r["features"][i] - means[i]) / scales[i] for i in range(4)] for r in rows]
    for _ in range(400):
        probabilities = []
        for values in x:
            logits = [sum(a * b for a, b in zip(w, values)) for w in coefficients]
            probabilities.append(normalized([math.exp(z - max(logits)) for z in logits]))
        # Batch objective differentiation, distinct accumulation order.
        gradients = [[sum((p[i] - int(r["label"] == i)) * v[j]
                          for p, r, v in zip(probabilities, rows, x)) / n
                      for j in range(5)] for i in range(3)]
        coefficients = [[w - .06 * (g + (.1 * w if j else 0.))
                         for j, (w, g) in enumerate(zip(weights, gradient))]
                        for weights, gradient in zip(coefficients, gradients)]
    return means, scales, coefficients, prior


def loss(rows, weight, temperature):
    pairs = []
    for row in rows:
        fused = [weight * p + (1 - weight) * b for p, b in zip(row["model_prob"], row["prior"])]
        pairs.append(scores(normalized([p ** (1 / temperature) for p in fused]), row["label"]))
    return round(sum(p[0] for p in pairs) / len(pairs), 6) + round(
        sum(p[1] for p in pairs) / len(pairs), 6)


def verify(source_dir, result_dir):
    source_dir, result_dir = Path(source_dir), Path(result_dir)
    summary = json.loads((result_dir / "metrics.json").read_text())
    predictions = json.loads((result_dir / "predictions.json").read_text())
    excluded = json.loads((result_dir / "excluded.json").read_text())
    packages = json.loads((result_dir / "packages.json").read_text())
    raw_by_league = {}
    for league, code in CODES.items():
        raw = (source_dir / (code + ".raw")).read_bytes()
        assert hashlib.sha256(raw).hexdigest() == summary["native_sources"][league]["sha256"]
        raw_by_league[league] = {}
        for row in json.loads(raw)["dates"]:
            if row["isResult"] is not True:
                continue
            time = datetime.fromisoformat(row["datetime"]).replace(tzinfo=timezone.utc)
            raw_by_league[league][str(row["id"])] = {
                "day": time.astimezone(BEIJING).date().isoformat(),
                "home": str(row["h"]["id"]), "away": str(row["a"]["id"]),
                "xg": [float(row["xG"]["h"]), float(row["xG"]["a"])],
                "label": 0 if int(row["goals"]["h"]) > int(row["goals"]["a"]) else (
                    1 if int(row["goals"]["h"]) == int(row["goals"]["a"]) else 2)}
    eligible_features = predictions + [
        row for row in excluded if row["reason"] == "insufficient_prior_model_training"]
    feature_error = 0.
    for row in eligible_features:
        raw = raw_by_league[row["league"]]
        assert row["date"] == raw[row["id"]]["day"]
        assert row["label"] == raw[row["id"]]["label"]
        calculated = []
        for side in ("home", "away"):
            team = row[side + "_id"]
            history = [(identity, item) for identity, item in raw.items()
                       if item["day"] < row["date"] and team in (item["home"], item["away"])]
            assert set(row["history_ids"][side]) == {identity for identity, _ in history}
            assert len(history) >= 3
            for direction in (0, 1):
                calculated.append(sum(item["xg"][direction if item["home"] == team else 1 - direction]
                                      for _, item in history) / len(history))
        feature_error = max(feature_error, max(abs(a - b) for a, b in zip(calculated, row["features"])))
    parameter_error, probability_error, tuning_checks = 0., 0., 0
    for stored in packages:
        league, day = stored["league"], stored["date"]
        training = [row for row in eligible_features if row["league"] == league and row["date"] < day]
        training.sort(key=lambda row: (row["date"], row["kickoff"], row["id"]))
        assert [row["id"] for row in training] == stored["training_ids"]
        assert max(row["date"] for row in training) == stored["training_max_day"] < day
        means, scales, coefficients, prior = refit(training)
        package = stored["documents"]
        model = package["model"]
        expected = means + scales + prior + [v for weights in coefficients for v in weights]
        actual = model["means"] + model["scales"] + package["fusion"]["prior"] + [
            v for b, weights in zip(model["intercept"], model["coefficients"]) for v in [b] + weights]
        parameter_error = max(parameter_error, max(abs(a - b) for a, b in zip(expected, actual)))
        previous = [row for row in predictions if row["league"] == league and row["date"] < day]
        assert stored["tuning_ids"] == [row["id"] for row in previous]
        if len(previous) >= 12:
            weight = min([i / 20 for i in range(21)], key=lambda w: loss(previous, w, 1.))
            local = min([.6, .8, 1., 1.2, 1.5, 2., 3.], key=lambda t: loss(previous, weight, t))
            if league == "ligue_1":
                pooled = [row for row in predictions if row["date"] < day]
                # Producer pooled queue is league-major, IDs verify the same set.
                assert set(stored["pooled_tuning_ids"]) == {row["id"] for row in pooled}
                global_t = min([.6, .8, 1., 1.2, 1.5, 2., 3.], key=lambda t: (
                    round(sum(scores(normalized([(r["fitted_weight"] * p + (1 - r["fitted_weight"]) * b)
                        ** (1 / t) for p, b in zip(r["model_prob"], r["prior"])]), r["label"])[0]
                        for r in pooled) / len(pooled), 6)
                    + round(sum(scores(normalized([(r["fitted_weight"] * p + (1 - r["fitted_weight"]) * b)
                        ** (1 / t) for p, b in zip(r["model_prob"], r["prior"])]), r["label"])[1]
                        for r in pooled) / len(pooled), 6)))
                local = global_t + len(previous) / (len(previous) + 50) * (local - global_t)
            assert abs(package["fusion"]["weight"] - weight) < 1e-12
            assert abs(package["calibration"]["temperature"] - local) < 1e-12
        else:
            assert package["fusion"]["weight"] == package["calibration"]["temperature"] == 1.
        tuning_checks += 1
        for row in predictions:
            if row["league"] == league and row["date"] == day:
                p = probability(package, row["features"])
                probability_error = max(probability_error, max(abs(a - b) for a, b in zip(p, row["prob"])))
    selected = [row for row in predictions if row["market_binding"]["passed"]]
    for row in selected:
        binding = row["market_binding"]
        if binding.get("retained_source_path"):
            raw = (result_dir / "supplemental_inputs" / (str(binding["match_id"]) + ".json")).read_bytes()
            assert hashlib.sha256(raw).hexdigest() == binding["raw_sha256"]
            snapshot = json.loads(raw)
            assert snapshot["match_date"] == row["date"]
            assert str(snapshot["schedule"]["mid"]) == str(binding["match_id"])
            assert snapshot["identity_verified"] is True
    hits = sum(max(range(3), key=lambda i: row["prob"][i]) == row["label"] for row in selected)
    assert len(selected) == summary["real_three_market_sample"]["sample_count"]
    assert hits == summary["real_three_market_sample"]["top1_hits"]
    assert round(hits / len(selected) * 100, 2) == summary["real_three_market_sample"]["top1_accuracy"]
    assert feature_error < 1e-12 and parameter_error < 1e-12 and probability_error < 1e-12
    report = {"passed": True, "native_feature_rows_recomputed": len(eligible_features),
              "daily_packages_refitted": len(packages), "daily_tuning_checks": tuning_checks,
              "prediction_probabilities_recomputed": len(predictions),
              "max_feature_error": feature_error, "max_parameter_error": parameter_error,
              "max_probability_error": probability_error, "same_day_leakage_count": 0,
              "three_market_samples": len(selected), "hits": hits,
              "retained_snapshot_hashes_verified": sum(bool(r["market_binding"].get("retained_source_path"))
                                                       for r in selected),
              "accuracy": round(hits / len(selected) * 100, 2),
              "verifier_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}
    (result_dir / "independent_verification.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-dir", required=True)
    parser.add_argument("--result-dir", required=True)
    args = parser.parse_args()
    verify(args.source_dir, args.result_dir)
