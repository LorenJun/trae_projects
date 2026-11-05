"""无阶段交互跨季方向模型重训及客胜、类别分布、特征冗余诊断。"""
import argparse
from collections import Counter
from datetime import date
import json
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.research_direction_season_transfer import (
    NAMES, POLICY as ORIGINAL_POLICY, direction_features, fit as original_fit,
    result, softmax,
)
from scripts.research_draw_season_transfer import dump, load_old, sha
from scripts.research_native_walkforward import LEAGUES, queue

ARMS = {
    "no_interaction": {"old_weight": .25, "ridge": .05, "indices": list(range(12)), "class_balance": False},
    "balanced_classes": {"old_weight": .25, "ridge": .05, "indices": list(range(12)), "class_balance": True},
    "lighter_old": {"old_weight": .10, "ridge": .05, "indices": list(range(12)), "class_balance": False},
    "stronger_ridge": {"old_weight": .25, "ridge": .15, "indices": list(range(12)), "class_balance": False},
    "direction_core": {"old_weight": .25, "ridge": .05, "indices": [0, 1, 2, 9, 10], "class_balance": False},
}
GROUP_SETTINGS = {"old_weight": .25, "ridge": .15, "indices": list(range(12)),
                  "class_balance": False,
                  "feature_ridge": [.15, .15, .15, .45, .45, .45, .45, .45, .45, .15, .15, .45]}
POLICY = {"schema": "no_phase_away_diagnosis_v1", "primary_arm": "no_interaction",
          "steps": 180, "learning_rate": .15, "arms": ARMS, "features": NAMES,
          "stage_features_consumed": False, "season_indicator_consumed": False,
          "class_balance_rule": "bounded_inverse_sqrt_training_class_frequency_.75_to_1.5_normalized",
          "diagnostic_arms_exploratory": True, "parameter_search": False,
          "untouched_holdout": False, "production_activation": False,
          "cutoff": "2026-10-31", "old_window_minimum_gap_days": 2,
          "current_window_minimum_gap_days": 1, "market_features": False}


def avg(values):
    return math.fsum(values)/len(values) if values else None


def stats(rows):
    counts = [sum(r["label"] == k for r in rows) for k in range(3)]
    return {"n": len(rows), "hda_counts": counts,
            "hda_rates": [v/len(rows) for v in counts] if rows else None}


def correlation(xs, ys):
    mx, my = avg(xs), avg(ys)
    vx, vy = sum((x-mx)**2 for x in xs), sum((y-my)**2 for y in ys)
    return sum((x-mx)*(y-my) for x, y in zip(xs, ys))/math.sqrt(vx*vy) if vx*vy else None


def auc_lower(rows, feature):
    pairs = sorted((-r["direction_features"][feature], r["label"] == 2) for r in rows)
    positive = sum(y for _, y in pairs)
    negative = len(pairs)-positive
    if not positive or not negative:
        return None
    score, start = 0., 0
    while start < len(pairs):
        end = start+1
        while end < len(pairs) and pairs[end][0] == pairs[start][0]:
            end += 1
        score += ((start+1+end)/2)*sum(y for _, y in pairs[start:end])
        start = end
    return (score-positive*(positive+1)/2)/(positive*negative)


def design(model, row):
    return [1.]+[(row["direction_features"][i]-m)/s for i, m, s in
                 zip(model["indices"], model["means"], model["scales"])]


def train_model(rows, settings):
    indices = settings["indices"]
    weights = [settings["old_weight"] if r["season"] == "2025" else 1. for r in rows]
    original_total = sum(weights)
    counts = [sum(w*(r["label"] == k) for w, r in zip(weights, rows)) for k in range(3)]
    factors = [1., 1., 1.]
    if settings["class_balance"]:
        factors = [max(.75, min(1.5, math.sqrt(original_total/(3*c)))) for c in counts]
        normalizer = sum(w*factors[r["label"]] for w, r in zip(weights, rows))/original_total
        factors = [f/normalizer for f in factors]
        weights = [w*factors[r["label"]] for w, r in zip(weights, rows)]
    total = sum(weights)
    means = [sum(w*r["direction_features"][i] for w, r in zip(weights, rows))/total for i in indices]
    scales = [max(.1, math.sqrt(sum(w*(r["direction_features"][i]-m)**2
               for w, r in zip(weights, rows))/total)) for i, m in zip(indices, means)]
    count = [sum(w*(r["label"] == k) for w, r in zip(weights, rows)) for k in range(3)]
    model = {"indices": indices, "means": means, "scales": scales}
    xs = [design(model, r) for r in rows]
    beta = [[math.log((n+1)/(total+3))]+[0.]*len(indices) for n in count]
    samples = [(x, r["label"], w/total) for x, r, w in zip(xs, rows, weights)]
    penalties = settings.get("feature_ridge", [settings["ridge"]]*len(indices))
    if len(penalties) != len(indices) or any(v < 0 or not math.isfinite(v) for v in penalties):
        raise ValueError("invalid_feature_ridge")
    for step in range(POLICY["steps"]):
        gradient = [[0.]*len(xs[0]) for _ in range(3)]
        for x, label, w in samples:
            p = softmax([sum(b*v for b, v in zip(coef, x)) for coef in beta])
            for k in range(3):
                error = w*(p[k]-int(k == label))
                g = gradient[k]
                for j, v in enumerate(x):
                    g[j] += error*v
        rate = POLICY["learning_rate"]/math.sqrt(1+step/60)
        beta = [[b-rate*(g+(penalties[j-1]*b if j else 0.))
                 for j, (b, g) in enumerate(zip(coef, grad))] for coef, grad in zip(beta, gradient)]
    return {**model, "coefficients": beta, "interaction": False, "settings": settings,
            "training_ids": [r["id"] for r in rows], "class_weight_factors": factors,
            "weighted_label_counts": count, "effective_rows": total,
            "maximum_training_date": max(r["date"] for r in rows)}


def predict(model, row):
    x = design(model, row)
    return softmax([sum(b*v for b, v in zip(beta, x)) for beta in model["coefficients"]])


def load_raw(source):
    verified = json.loads((source/"verification.json").read_text())
    for path, expected in verified["source_hashes"].items():
        if sha(path) != expected:
            raise ValueError("frozen_source_changed:"+path)
    old, current, phases = [], [], []
    for code, league in LEAGUES.items():
        rows, fixtures, _ = load_old(league)
        old.extend(rows)
        path = next(Path(p) for p in verified["source_hashes"]
                    if Path(p).stem == code and Path(p).suffix == ".raw")
        native, _, _ = queue(json.loads(path.read_text()), league=league, cutoff=POLICY["cutoff"])
        current.extend({**r, "season": "2026"} for r in native)
        phases.extend({"id": f"local2025:{league}:{i}", "season": "2025", "league": league,
                       "date": f["date"],
                       "label": 0 if f["home_goals"] > f["away_goals"] else
                                1 if f["home_goals"] == f["away_goals"] else 2}
                      for i, f in enumerate(fixtures)
                      if f["home_goals"] is not None and f["away_goals"] is not None)
    phases.extend(current)
    ready_old = [f for r in old if (f := direction_features(r, old, phases)) is not None]
    ready_current = [f for r in current if (f := direction_features(r, current, phases)) is not None]
    return ready_old, ready_current, phases, verified["source_hashes"]


def diagnostic(rows, predictions, source_packages):
    cohort = [r for r in predictions if r["market_passed"]]
    top = lambda r, arm: max(range(3), key=r["probabilities"][arm].__getitem__)
    lost = [r for r in cohort if r["label"] == 2 and top(r, "reference") == 2 and top(r, "no_interaction") != 2]
    gained = [r for r in cohort if r["label"] == 2 and top(r, "reference") != 2 and top(r, "no_interaction") == 2]
    away = [r for r in cohort if r["label"] == 2]
    old = [r for r in rows if r["season"] == "2025"]
    package_index = {(p["league"], p["date"]): p["models"] for p in source_packages}
    decomposition = []
    for row in cohort:
        models = package_index[(row["league"], row["date"])]
        plain, phase_model = models["warm_direction"], models["warm_phase"]
        base = [(v-m)/s for v, m, s in zip(row["direction_features"], plain["means"], plain["scales"])]
        assert plain["means"] == phase_model["means"] and plain["scales"] == phase_model["scales"]
        extras = [row["phase"]-ORIGINAL_POLICY["phase_center"]]+[
            (row["phase"]-ORIGINAL_POLICY["phase_center"])*base[i]
            for i in ORIGINAL_POLICY["phase_interaction_indices"]]+[1.]+[
            base[i] for i in ORIGINAL_POLICY["current_season_interaction_indices"]]
        original_logits = [sum(b*x for b, x in zip(beta, [1.]+base)) for beta in plain["coefficients"]]
        base_logits = [sum(b*x for b, x in zip(beta[:13], [1.]+base)) for beta in phase_model["coefficients"]]
        extra_logits = [sum(b*x for b, x in zip(beta[13:], extras)) for beta in phase_model["coefficients"]]
        base_p = softmax(base_logits)
        full_p = softmax([b+e for b, e in zip(base_logits, extra_logits)])
        y = row["label"]
        decomposition.append({"id": row["id"], "league": row["league"], "label": y,
            "old_logit_away_minus_home": original_logits[2]-original_logits[0],
            "base_coefficient_shift_away_minus_home": base_logits[2]-base_logits[0]-
                                                   original_logits[2]+original_logits[0],
            "extra_terms_away_minus_home": extra_logits[2]-extra_logits[0],
            "base_only_nll": -math.log(base_p[y]), "full_nll": -math.log(full_p[y]),
            "plain_nll": -math.log(row["probabilities"]["no_interaction"][y]),
            "base_only_probability": base_p, "full_probability": full_p})
    signals = {}
    for league in LEAGUES.values():
        signals[league] = {}
        for name, subset in (
            ("old_all", [r for r in old if r["league"] == league]),
            ("old_early_phase", [r for r in old if r["league"] == league and r["phase"] <= .3]),
            ("current_three_markets", [r for r in cohort if r["league"] == league])):
            signals[league][name] = {**stats(subset),
                "mean_features_by_label": {str(k): [avg([r["direction_features"][i] for r in subset if r["label"] == k])
                                                     for i in range(12)] for k in range(3)},
                "away_auc_lower_signed_gap": auc_lower(subset, 0),
                "positive_home_gap_on_away_fraction": avg([float(r["direction_features"][0] > 0)
                                                          for r in subset if r["label"] == 2])}
    correlations = {}
    for league in LEAGUES.values():
        train = [r for r in rows if r["league"] == league]
        pairs = [{"a": NAMES[i], "b": NAMES[j], "r": correlation(
            [r["direction_features"][i] for r in train], [r["direction_features"][j] for r in train])}
            for i in range(12) for j in range(i+1, 12)]
        correlations[league] = sorted(pairs, key=lambda p: abs(p["r"] or 0), reverse=True)[:8]
        correlations[league].append({"a": "phase", "b": "current_season_indicator",
            "r": correlation([r["phase"] for r in train], [float(r["season"] == "2026") for r in train])})
    def details(group):
        return [{"id": r["id"], "league": r["league"], "date": r["date"],
                 "home": r["home"], "away": r["away"], "goals": r["goals"],
                 "features": r["direction_features"], "probabilities": r["probabilities"],
                 "new_top1": top(r, "no_interaction")} for r in group]
    return {"away_lost": details(lost), "away_gained": details(gained),
            "away_total": len(away), "away_actual_positive_home_gap": sum(r["direction_features"][0] > 0 for r in away),
            "actual_away_predicted_home": sum(top(r, "no_interaction") == 0 for r in away),
            "actual_away_predicted_draw": sum(top(r, "no_interaction") == 1 for r in away),
            "signals_by_league": signals, "feature_correlations": correlations,
            "phase_logit_decomposition": decomposition,
            "phase_base_coefficient_nll_delta": avg([d["base_only_nll"]-d["plain_nll"] for d in decomposition]),
            "phase_extra_terms_nll_delta": avg([d["full_nll"]-d["base_only_nll"] for d in decomposition]),
            "aggregate_distribution": {"old": stats(old), "current_same_180": stats(cohort)}}


def run(source, output, *, primary_only=False, grouped_shrink=False):
    if output.exists() or not output.parent.is_dir():
        raise ValueError("output_must_be_new_directory")
    output.mkdir()
    active_arms = {"no_interaction": ARMS["no_interaction"]} if primary_only else ARMS
    if grouped_shrink:
        active_arms = {"no_interaction": ARMS["no_interaction"],
                       "stronger_ridge": ARMS["stronger_ridge"], "grouped_shrink": GROUP_SETTINGS}
    dump(output/"policy.json", {**POLICY, "arms": active_arms, "primary_only": primary_only,
         "primary_arm": "grouped_shrink" if grouped_shrink else "no_interaction",
         "grouped_shrink": grouped_shrink})
    old, current, phases, sources = load_raw(source)
    previous_old = json.loads((source/"old_features.json").read_text())
    previous_current = json.loads((source/"current_features.json").read_text())
    assert [(r["id"], r["direction_features"]) for r in old] == [(r["id"], r["direction_features"]) for r in previous_old]
    assert [(r["id"], r["direction_features"]) for r in current] == [(r["id"], r["direction_features"]) for r in previous_current]
    frozen = {(r["league"], r["id"]): r for r in json.loads((source/"predictions.json").read_text())}
    prior_packages = json.loads((source/"packages.json").read_text())
    prior_index = {(p["league"], p["date"]): p["models"]["warm_direction"] for p in prior_packages}
    dump(output/"old_features.json", old)
    dump(output/"current_features.json", current)
    predictions, packages, distributions, difference = [], [], [], 0.
    for day in sorted({r["date"] for r in current}):
        for league in LEAGUES.values():
            queries = [r for r in current if r["date"] == day and r["league"] == league]
            if not queries:
                continue
            old_train = [r for r in old if r["league"] == league and r["date"] < day]
            current_train = [r for r in current if r["league"] == league and r["date"] < day]
            train = old_train+current_train
            # 主方案重新执行原生产者的无交互训练，诊断头不替代主方案。
            rebuilt = original_fit(train, interaction=False)
            expected = prior_index[(league, day)]
            assert rebuilt == expected
            base = {**rebuilt, "indices": list(range(12)), "settings": ARMS["no_interaction"],
                    "class_weight_factors": [1., 1., 1.]}
            models = {"no_interaction": base}
            models.update({arm: train_model(train, settings) for arm, settings in active_arms.items()
                           if arm != "no_interaction"})
            packages.append({"date": day, "league": league, "models": models})
            distributions.append({"date": day, "league": league, "old": stats(old_train),
                "current_prior_only": stats(current_train), "weighted_hda": rebuilt["weighted_label_counts"],
                "weighted_hda_rates": [v/rebuilt["effective_rows"] for v in rebuilt["weighted_label_counts"]],
                "old_effective_fraction": .25*len(old_train)/rebuilt["effective_rows"],
                "phase_ranges": {name: [min(r["phase"] for r in subset), max(r["phase"] for r in subset)]
                                 if subset else None for name, subset in (("old", old_train), ("current", current_train))}})
            for r in queries:
                ref = frozen[(league, r["id"])]
                ps = {arm: predict(m, r) for arm, m in models.items()}
                difference = max(difference, max(abs(a-b) for a, b in zip(
                    ps["no_interaction"], ref["probabilities"]["warm_direction"])))
                for arm in ("reference", "market", "dynamic_attack", "warm_phase", "current_direction"):
                    if arm in ref["probabilities"]:
                        ps[arm] = ref["probabilities"][arm]
                predictions.append({**r, "probabilities": ps, "market_passed": ref["market_passed"],
                                    "matched_reference": ref["matched_reference"]})
        print(json.dumps({"day": day, "completed_rows": len(predictions)}), flush=True)
    dump(output/"packages.json", packages)
    dump(output/"predictions.json", predictions)
    dump(output/"training_distributions.json", distributions)
    full_stats = {}
    for league in LEAGUES.values():
        full_stats[league] = {"old_full_results": stats([r for r in phases if r["league"] == league and r["season"] == "2025"]),
                             "old_feature_ready": stats([r for r in old if r["league"] == league]),
                             "current_finished": stats([r for r in phases if r["league"] == league and r["season"] == "2026"]),
                             "current_feature_ready": stats([r for r in current if r["league"] == league])}
    dump(output/"coverage_distributions.json", full_stats)
    cohorts = {"same_180_three_markets": [r for r in predictions if r["market_passed"]],
               "all_260_feature_diagnostic": predictions,
               "additional_74_feature_diagnostic": [r for r in predictions if not r["matched_reference"]]}
    scores = {}
    for name, rows in cohorts.items():
        arms = sorted({a for r in rows for a in r["probabilities"]})
        scores[name] = {a: result(subset, a) for a in arms
                        if (subset := [r for r in rows if a in r["probabilities"]])}
        scores[name]["by_league"] = {league: {a: result(subset, a) for a in arms
            if (subset := [r for r in rows if r["league"] == league and a in r["probabilities"]])}
            for league in LEAGUES.values()}
    dump(output/"metrics.json", scores)
    dump(output/"away_diagnosis.json", diagnostic(old+current, predictions, prior_packages))
    source_paths = [source/n for n in ("policy.json", "predictions.json", "packages.json",
                                       "old_features.json", "current_features.json", "verification.json")]
    for path in source_paths+[Path(__file__)]:
        sources[str(path)] = sha(path)
    dump(output/"verification.json", {"source_hashes": sources, "rerun_probability_difference": difference,
         "rerun_all_plain_coefficients_equal": True, "primary_model_has_13_columns": all(
             len(m["models"]["no_interaction"]["coefficients"][0]) == 13 for m in packages),
         "production_activation": False})
    assert difference == 0.


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--primary-only", action="store_true",
                        help="只重新训练无阶段/赛季交互的12特征主方案，其他概率仅作冻结对照")
    parser.add_argument("--grouped-shrink", action="store_true",
                        help="固定比较无交互、统一L2及动态/转化特征分组收缩")
    args = parser.parse_args()
    if args.primary_only and args.grouped_shrink:
        parser.error("--primary-only与--grouped-shrink不能同时使用")
    run(args.source.resolve(), args.output.resolve(), primary_only=args.primary_only,
        grouped_shrink=args.grouped_shrink)
