"""联赛独立两阶段方向模型和历史OOF可靠性融合；仅研究，不切换生产路由。"""
import argparse
import copy
import hashlib
import json
import math
from pathlib import Path
import sys

import numpy as np
from scipy.optimize import minimize
from scipy.special import expit, logsumexp

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from domain.direction_training import FEATURES, SETTINGS, fit as formal_fit, vector
from domain.research_walkforward import describe
from scripts.research_opponent_direction import feature_rows, POLICY as OPPONENT_POLICY

POLICY = {
    "schema": "direction_reliability_research_v1",
    "primary_arm": "learned_pool",
    "component_order": ["current_direction", "factorized_direction", "opponent_poisson"],
    "two_head_ridge": .15,
    "draw_indices": [1, 2, 5, 6, 7, 12, 13],
    "home_given_not_draw_indices": [0, 3, 4, 8, 9, 10, 11, 14],
    "pool_objective": "previous_day_OOF_NLL_plus_Brier",
    "pool_ridge": .05,
    "pool_prior_effective_rows": 50,
    "calibration_ridge": .15,
    "calibration_prior_effective_rows": 50,
    "calibration_method": "OOF_shared_temperature_and_centered_class_intercepts",
    "old_weight": .25,
    "minimum_training_rows": 12,
    "cutoff_exclusive": "2026-10-31",
    "market_features": False,
    "same_day_excluded": True,
    "league_independent": True,
    "untouched_holdout": False,
    "production_activation": False,
    "candidate_search": False,
    "opponent_settings": dict(OPPONENT_POLICY),
}


def read(path):
    return json.loads(Path(path).read_text())


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def write(path, value):
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=2,
                                   allow_nan=False) + "\n")


def row_weights(rows):
    return np.array([POLICY["old_weight"] if r["season"] == "2025" else 1.
                     for r in rows], dtype=float)


def design(rows, indices):
    values = np.array([r["extended_features"] for r in rows])[:, indices]
    weights = row_weights(rows)
    means = np.average(values, axis=0, weights=weights)
    scales = np.maximum(.1, np.sqrt(np.average((values-means)**2, axis=0, weights=weights)))
    xs = np.column_stack((np.ones(len(rows)), (values-means)/scales))
    return weights/weights.sum(), means, scales, xs


def current_fit(rows):
    """向量化原180步算法；交付前与真实生产训练器逐项独立复核。"""
    weights, means, scales, xs = design(rows, list(range(12)))
    labels = np.array([r["label"] for r in rows])
    counts = np.bincount(labels, weights=row_weights(rows), minlength=3)
    beta = np.zeros((3, 13))
    beta[:, 0] = np.log((counts+1)/(row_weights(rows).sum()+3))
    onehot = np.eye(3)[labels]
    for step in range(SETTINGS["steps"]):
        logits = xs @ beta.T
        prob = np.exp(logits-logsumexp(logits, axis=1)[:, None])
        gradient = ((prob-onehot)*weights[:, None]).T @ xs
        gradient[:, 1:] += SETTINGS["ridge"]*beta[:, 1:]
        beta -= SETTINGS["learning_rate"]/math.sqrt(1+step/60)*gradient
    return {"indices": list(range(12)), "means": means.tolist(),
            "scales": scales.tolist(), "coefficients": beta.tolist()}


def binary_objective(beta, xs, labels, weights):
    logits = xs @ beta
    loss = np.dot(weights, np.logaddexp(0, logits)-labels*logits)
    loss += POLICY["two_head_ridge"]/2*np.dot(beta[1:], beta[1:])
    gradient = xs.T @ (weights*(expit(logits)-labels))
    gradient[1:] += POLICY["two_head_ridge"]*beta[1:]
    return float(loss), gradient


def binary_fit(rows, indices, *, draw):
    weights, means, scales, xs = design(rows, indices)
    labels = np.array([r["label"] == (1 if draw else 0) for r in rows], dtype=float)
    rate = np.dot(weights, labels)
    if not 0 < rate < 1:
        raise ValueError("binary_head_missing_class")
    initial = np.zeros(xs.shape[1])
    initial[0] = math.log(rate/(1-rate))
    fitted = minimize(binary_objective, initial, args=(xs, labels, weights),
                      method="L-BFGS-B", jac=True,
                      options={"maxiter": 300, "ftol": 1e-13, "gtol": 1e-9})
    loss, gradient = binary_objective(fitted.x, xs, labels, weights)
    if not fitted.success or np.max(np.abs(gradient)) > 1e-6:
        raise ValueError("binary_head_not_converged:" + fitted.message)
    return {"indices": indices, "means": means.tolist(), "scales": scales.tolist(),
            "coefficients": fitted.x.tolist(), "objective": loss,
            "maximum_gradient": float(np.max(np.abs(gradient))),
            "training_ids": [r["id"] for r in rows]}


def model_fit(rows):
    if (len(rows) < POLICY["minimum_training_rows"]
            or len({r["label"] for r in rows}) < 3):
        return None
    return {
        "current": current_fit(rows),
        "draw": binary_fit(rows, POLICY["draw_indices"], draw=True),
        "home_given_not_draw": binary_fit(
            [r for r in rows if r["label"] != 1],
            POLICY["home_given_not_draw_indices"], draw=False),
        "training_ids": [r["id"] for r in rows],
        "maximum_training_date": max(r["date"] for r in rows),
    }


def x_for(model, row):
    return [1.] + [(row["extended_features"][i]-m)/s for i, m, s in
                  zip(model["indices"], model["means"], model["scales"])]


def components(model, row):
    logits = np.array(model["current"]["coefficients"]) @ x_for(model["current"], row)
    current = np.exp(logits-logsumexp(logits)).tolist()
    draw = float(expit(np.dot(model["draw"]["coefficients"], x_for(model["draw"], row))))
    home = float(expit(np.dot(model["home_given_not_draw"]["coefficients"],
                             x_for(model["home_given_not_draw"], row))))
    return [current, [(1-draw)*home, draw, (1-draw)*(1-home)], row["offset"]]


def pool_objective(weights, ps, labels, importance):
    p = np.einsum("nck,c->nk", ps, weights)
    true = p[np.arange(len(p)), labels]
    residual = p-np.eye(3)[labels]
    value = np.dot(importance, -np.log(true)+np.sum(residual**2, axis=1))
    derivative = 2*residual
    derivative[np.arange(len(p)), labels] -= 1/true
    gradient = np.einsum("n,nk,nck->c", importance, derivative, ps)
    prior = np.full(3, 1/3)
    value += POLICY["pool_ridge"]/2*np.sum((weights-prior)**2)
    gradient += POLICY["pool_ridge"]*(weights-prior)
    return float(value), gradient


def pool_fit(past):
    prior = np.full(3, 1/3)
    if not past:
        return {"weights": prior.tolist(), "training_ids": [], "maximum_training_date": None,
                "effective_rows": 0., "raw_weights": prior.tolist()}
    ps = np.array([r["components"] for r in past])
    labels = np.array([r["label"] for r in past])
    weights = row_weights(past)
    fitted = minimize(pool_objective, prior, args=(ps, labels, weights/weights.sum()),
                      jac=True, method="SLSQP", bounds=[(0., 1.)]*3,
                      constraints=[{"type": "eq", "fun": lambda w: w.sum()-1,
                                    "jac": lambda w: np.ones(3)}],
                      options={"maxiter": 200, "ftol": 1e-12})
    if not fitted.success or abs(fitted.x.sum()-1) > 1e-8:
        raise ValueError("pool_fit_failed:" + fitted.message)
    raw = np.maximum(0, fitted.x)
    raw /= raw.sum()
    shrink = weights.sum()/(weights.sum()+POLICY["pool_prior_effective_rows"])
    final = shrink*raw+(1-shrink)*prior
    return {"weights": final.tolist(), "raw_weights": raw.tolist(),
            "training_ids": [r["id"] for r in past],
            "maximum_training_date": max(r["date"] for r in past),
            "effective_rows": float(weights.sum())}


def calibration_objective(parameters, logs, labels, weights):
    """有界共同温度和两自由度截距，不手工提高任何结果类别。"""
    temperature = parameters[0]
    biases = np.array([parameters[1], parameters[2], -parameters[1]-parameters[2]])
    logits = temperature*logs+biases
    ps = np.exp(logits-logsumexp(logits, axis=1)[:, None])
    residual = ps-np.eye(3)[labels]
    nll_gradient = residual
    squared_gradient = 2*ps*(residual-np.sum(residual*ps, axis=1)[:, None])
    errors = weights[:, None]*(nll_gradient+squared_gradient)
    loss = np.dot(weights, -np.log(ps[np.arange(len(ps)), labels]) + np.sum(residual**2, axis=1))
    value = parameters-np.array([1., 0., 0.])
    loss += POLICY["calibration_ridge"]/2*np.dot(value, value)
    gradients = np.array([np.sum(errors*logs), np.sum(errors[:, 0]-errors[:, 2]),
                          np.sum(errors[:, 1]-errors[:, 2])])
    gradients += POLICY["calibration_ridge"]*value
    return float(loss), gradients


def calibration_fit(past):
    identity = np.array([1., 0., 0.])
    if not past:
        return {"parameters": identity.tolist(), "training_ids": [], "maximum_training_date": None}
    logs = np.log(np.array([r["pooled"] for r in past]))
    labels = np.array([r["label"] for r in past])
    weights = row_weights(past)
    fitted = minimize(calibration_objective, identity, args=(logs, labels, weights/weights.sum()),
                      method="L-BFGS-B", jac=True,
                      bounds=[(.5, 1.5), (-.5, .5), (-.5, .5)],
                      options={"maxiter": 200, "ftol": 1e-13, "gtol": 1e-9})
    if not fitted.success:
        raise ValueError("calibration_fit_failed:" + fitted.message)
    shrink = weights.sum()/(weights.sum()+POLICY["calibration_prior_effective_rows"])
    parameters = identity+shrink*(fitted.x-identity)
    return {"parameters": parameters.tolist(), "raw_parameters": fitted.x.tolist(),
            "training_ids": [r["id"] for r in past],
            "maximum_training_date": max(r["date"] for r in past)}


def calibrated(model, ps):
    t, h, d = model["parameters"]
    logits = t*np.log(ps)+np.array([h, d, -h-d])
    return np.exp(logits-logsumexp(logits)).tolist()


def stats(rows, arm):
    values = [{**r, "prob": r["arms"][arm]} for r in rows]
    result = describe(values)
    top = [int(np.argmax(r["prob"])) for r in values]
    result["draw_predictions"] = top.count(1)
    result["draw_false_alarms"] = sum(k == 1 and r["label"] != 1 for k, r in zip(top, rows))
    result["hda_prediction_counts"] = [top.count(k) for k in range(3)]
    result["hda_hit_counts"] = [sum(k == y == r["label"] for y, r in zip(top, rows))
                              for k in range(3)]
    result["mean_hda_probabilities"] = np.mean([r["prob"] for r in values], axis=0).tolist()
    return result


def paired(rows, arm):
    differences = np.array([
        int(np.argmax(r["arms"][arm]) == r["label"])
        - int(np.argmax(r["arms"]["current_direction"]) == r["label"]) for r in rows])
    groups = [[i for i, r in enumerate(rows) if r["date"] == day]
              for day in sorted({r["date"] for r in rows})]
    rng = np.random.default_rng(20261101)
    rates = []
    for _ in range(2500):
        selected = np.concatenate([groups[i] for i in rng.integers(0, len(groups), len(groups))])
        rates.append(100*float(differences[selected].mean()))
    return {"gained": int((differences == 1).sum()), "lost": int((differences == -1).sum()),
            "difference_percentage_points": 100*float(differences.mean()),
            "day_cluster_bootstrap95": np.quantile(rates, [.025, .975]).tolist(),
            "posthoc_repeated_research_not_confirmatory": True}


def sources_ok(hashes):
    bad = [path for path, expected in hashes.items() if sha(path) != expected]
    if bad:
        raise ValueError("source_changed:" + repr(bad))


def load_features(source, baseline):
    hashes = read(source/"source_hashes.json")
    hashes.update(read(baseline/"source_hashes.json"))
    paths = [source/"raw_rows.json", source/"training_rows.json", source/"market_cohort.json",
             baseline/"predictions.json", Path(__file__),
             ROOT/"domain/direction_training.py", ROOT/"scripts/research_opponent_direction.py"]
    hashes.update({str(p): sha(p) for p in paths})
    sources_ok(hashes)
    raw = read(source/"raw_rows.json")
    frozen = {r["id"]: r for r in read(source/"training_rows.json")}
    ready = feature_rows(raw)
    if set(frozen) != {r["id"] for r in ready}:
        raise ValueError("feature_cohort_changed")
    for r in ready:
        native = vector(r, raw)
        if native["direction_features"] != frozen[r["id"]]["direction_features"]:
            raise ValueError("direction_features_changed")
        r.update(native)
        r["extended_features"] = r["direction_features"] + [
            r["opponent_features"][2], r["opponent_features"][1], r["opponent_features"][0]]
        if r["maximum_dependency_date"] >= r["date"]:
            raise ValueError("feature_date_leakage")
    return ready, hashes


def run(source, baseline, output):
    if output.exists() or not output.parent.is_dir():
        raise ValueError("output_must_be_new_directory")
    output.mkdir()
    write(output/"policy.json", POLICY)
    ready, hashes = load_features(source, baseline)
    write(output/"features.json", ready)
    frozen = {r["id"]: r for r in read(baseline/"predictions.json")}
    markets = {r["id"]: r["market_binding"] for r in read(source/"market_cohort.json")}
    if set(frozen) != {r["id"] for r in ready if r["season"] == "2026"}:
        raise ValueError("target_queue_changed")
    oof, predictions, packages = [], [], []
    baseline_error = 0.
    folds = sorted({(r["date"], r["league"]) for r in ready})
    for index, (day, league) in enumerate(folds):
        past = [r for r in ready if r["league"] == league and r["date"] < day]
        model = model_fit(past)
        if model is None:
            continue
        previous_oof = [r for r in oof if r["league"] == league and r["date"] < day]
        pool = pool_fit(previous_oof)
        calibration = calibration_fit(previous_oof)
        targets = [r for r in ready if r["league"] == league and r["date"] == day]
        packages.append({"date": day, "league": league, "model": model, "pool": pool,
                         "calibration": calibration})
        # 全部同日目标推理完成后才可加入OOF；训练及融合均不读取当日标签。
        todays = []
        for row in targets:
            ps = components(model, row)
            pooled = (np.array(pool["weights"]) @ np.array(ps)).tolist()
            todays.append({"id": row["id"], "date": day, "season": row["season"],
                           "league": league, "label": row["label"], "components": ps,
                           "pooled": pooled})
            if row["season"] != "2026":
                continue
            original = frozen[row["id"]]
            baseline_error = max(baseline_error, max(abs(a-b) for a, b in zip(ps[0], original["prob"])))
            if baseline_error > 1e-12:
                raise ValueError("official_baseline_mismatch")
            arms = dict(zip(POLICY["component_order"], ps))
            arms["equal_pool"] = np.mean(ps, axis=0).tolist()
            arms["learned_pool"] = pooled
            arms["calibrated_pool"] = calibrated(calibration, pooled)
            arms["market_reference_only"] = markets[row["id"]].get("market_prob") or None
            predictions.append({k: row[k] for k in ("id", "date", "league", "season", "label", "goals")} | {
                "arms": arms, "market_passed": original["market_passed"],
                "training_cutoff_exclusive": day,
                "maximum_training_date": model["maximum_training_date"],
                "maximum_pool_training_date": pool["maximum_training_date"],
                "maximum_calibration_training_date": calibration["maximum_training_date"],
                "maximum_feature_date": row["maximum_dependency_date"]})
        oof.extend(todays)
        if index % 50 == 0 or any(r["season"] == "2026" for r in targets):
            print(json.dumps({"fold": index+1, "of": len(folds), "day": day,
                              "league": league, "oof_rows": len(oof),
                              "current_predictions": len(predictions)}, ensure_ascii=False), flush=True)
    if len(predictions) != 260:
        raise ValueError("target_denominator_changed")
    qualified = [r for r in predictions if r["market_passed"]]
    arms = POLICY["component_order"] + ["equal_pool", "learned_pool", "calibrated_pool",
                                       "market_reference_only"]
    summary = {
        "policy": POLICY, "baseline_maximum_probability_error": baseline_error,
        "fold_count": len(packages), "oof_count": len(oof),
        "three_market": {a: stats(qualified, a) for a in arms},
        "feature_only": {a: stats(predictions, a) for a in arms if a != "market_reference_only"},
        "by_league": {l: {a: stats([r for r in qualified if r["league"] == l], a) for a in arms}
                      for l in sorted({r["league"] for r in qualified})},
        "by_month": {m: {a: stats([r for r in qualified if r["date"][:7] == m], a) for a in arms}
                     for m in sorted({r["date"][:7] for r in qualified})},
        "paired_to_current": {a: paired(qualified, a) for a in arms if a != "current_direction"},
        "production_activation": False,
        "scope": "posthoc_expanding_walkforward_no_market_training",
    }
    final = []
    cutoff = POLICY["cutoff_exclusive"]
    for league in sorted({r["league"] for r in ready}):
        training = [r for r in ready if r["league"] == league and r["date"] < cutoff]
        pool_rows = [r for r in oof if r["league"] == league and r["date"] < cutoff]
        final.append({"league": league, "cutoff_exclusive": cutoff, "model": model_fit(training),
                      "pool": pool_fit(pool_rows), "calibration": calibration_fit(pool_rows),
                      "status": "RESEARCH_CANDIDATE",
                      "production_activation": False})
    sources_ok(hashes)
    for name, value in (("predictions", predictions), ("packages", packages),
                        ("oof", oof), ("summary", summary), ("candidates", final),
                        ("source_hashes", hashes)):
        write(output/(name+".json"), value)
    verify(source, baseline, output)
    print(json.dumps(summary["three_market"], ensure_ascii=False, indent=2), flush=True)


def verify(source, baseline, output):
    """真实数据梯度检查、末折官方训练器复核及目标污染不变性检验。"""
    sources_ok(read(output/"source_hashes.json"))
    ready = read(output/"features.json")
    packages = read(output/"packages.json")
    predictions = read(output/"predictions.json")
    oof = read(output/"oof.json")
    by_id = {r["id"]: r for r in ready}
    raw = read(source/"raw_rows.json")
    package_index = {(p["league"], p["date"]): p for p in packages}
    maximum_formal_error = maximum_mutation_error = maximum_gradient_error = 0.
    for league in sorted({r["league"] for r in ready}):
        package = max((p for p in packages if p["league"] == league), key=lambda p: p["date"])
        day = package["date"]
        train = [r for r in ready if r["league"] == league and r["date"] < day]
        expected = formal_fit(train, league=league, cutoff=day)
        for key in ("means", "scales", "coefficients"):
            maximum_formal_error = max(maximum_formal_error, float(np.max(np.abs(
                np.array(expected[key])-np.array(package["model"]["current"][key])))))
        if maximum_formal_error > 1e-12:
            raise ValueError("formal_training_mismatch")
        mutated = copy.deepcopy(ready)
        for r in mutated:
            if r["date"] >= day:
                r.update(label=-999, xg=[-999, -999], goals=[-999, -999])
        retrain = [r for r in mutated if r["league"] == league and r["date"] < day]
        rebuilt = model_fit(retrain)
        mutated_raw = copy.deepcopy([r for r in raw if r["league"] == league and r["date"] <= day])
        for r in mutated_raw:
            if r["date"] == day:
                r.update(label=-999, xg=[-999, -999], goals=[-999, -999])
        rebuilt_features = {r["id"]: r for r in feature_rows(mutated_raw)}
        mutated_oof = copy.deepcopy(oof)
        for r in mutated_oof:
            if r["date"] >= day:
                r["label"] = -999
        rebuilt_pool = pool_fit([r for r in mutated_oof if r["league"] == league and r["date"] < day])
        rebuilt_calibration = calibration_fit(
            [r for r in mutated_oof if r["league"] == league and r["date"] < day])
        maximum_mutation_error = max(maximum_mutation_error, float(np.max(np.abs(
            np.array(rebuilt_pool["weights"])-np.array(package["pool"]["weights"])))))
        maximum_mutation_error = max(maximum_mutation_error, float(np.max(np.abs(
            np.array(rebuilt_calibration["parameters"])
            -np.array(package["calibration"]["parameters"])))))
        for r in ready:
            if r["league"] == league and r["date"] == day:
                feature = rebuilt_features[r["id"]]
                direction = vector(feature, mutated_raw)
                feature["extended_features"] = direction["direction_features"] + [
                    feature["opponent_features"][2], feature["opponent_features"][1],
                    feature["opponent_features"][0]]
                before = np.array(components(package["model"], r))
                after = np.array(components(rebuilt, feature))
                maximum_mutation_error = max(maximum_mutation_error, float(np.max(np.abs(before-after))))
        weights, _, _, xs = design(train, POLICY["draw_indices"])
        labels = np.array([r["label"] == 1 for r in train], dtype=float)
        beta = np.array(package["model"]["draw"]["coefficients"])
        _, gradient = binary_objective(beta, xs, labels, weights)
        for i in range(len(beta)):
            change = np.zeros(len(beta))
            change[i] = 1e-5
            numeric = (binary_objective(beta+change, xs, labels, weights)[0]
                       - binary_objective(beta-change, xs, labels, weights)[0])/2e-5
            maximum_gradient_error = max(maximum_gradient_error, abs(numeric-gradient[i]))
    for p in packages:
        expected_ids = {r["id"] for r in ready if r["league"] == p["league"] and r["date"] < p["date"]}
        if set(p["model"]["training_ids"]) != expected_ids:
            raise ValueError("fold_training_queue_mismatch")
        expected_oof = {r["id"] for r in oof if r["league"] == p["league"] and r["date"] < p["date"]}
        if set(p["pool"]["training_ids"]) != expected_oof:
            raise ValueError("pool_training_queue_mismatch")
        if set(p["calibration"]["training_ids"]) != expected_oof:
            raise ValueError("calibration_training_queue_mismatch")
        pool_past = [r for r in oof if r["id"] in expected_oof]
        if pool_past:
            ps = np.array([r["components"] for r in pool_past])
            labels = np.array([r["label"] for r in pool_past])
            importance = row_weights(pool_past)
            importance /= importance.sum()
            # 沿单纯形切向量校验融合目标梯度，避免测试非法权重。
            w = np.full(3, 1/3)
            _, gradient = pool_objective(w, ps, labels, importance)
            for i in (0, 1):
                direction = np.zeros(3)
                direction[i], direction[2] = 1, -1
                change = 1e-5*direction
                numeric = (pool_objective(w+change, ps, labels, importance)[0]
                           - pool_objective(w-change, ps, labels, importance)[0])/2e-5
                maximum_gradient_error = max(maximum_gradient_error, abs(numeric-np.dot(gradient, direction)))
            logs = np.log(np.array([r["pooled"] for r in pool_past]))
            params = np.array([1., .01, -.01])
            _, gradient = calibration_objective(params, logs, labels, importance)
            for i in range(3):
                change = np.zeros(3)
                change[i] = 1e-5
                numeric = (calibration_objective(params+change, logs, labels, importance)[0]
                           - calibration_objective(params-change, logs, labels, importance)[0])/2e-5
                maximum_gradient_error = max(maximum_gradient_error, abs(numeric-gradient[i]))
    for r in predictions:
        for key in ("maximum_training_date", "maximum_pool_training_date",
                    "maximum_calibration_training_date", "maximum_feature_date"):
            if r[key] is not None and r[key] >= r["date"]:
                raise ValueError("date_leakage:" + key)
        for arm, ps in r["arms"].items():
            if ps is None and not r["market_passed"]:
                continue
            if ps is None or len(ps) != 3 or min(ps) <= 0 or abs(sum(ps)-1) > 1e-10:
                raise ValueError("invalid_probability:" + arm)
        package = package_index[(r["league"], r["date"])]
        ps = components(package["model"], by_id[r["id"]])
        expected_pool = np.array(package["pool"]["weights"]) @ np.array(ps)
        if np.max(np.abs(expected_pool-np.array(r["arms"]["learned_pool"]))) > 1e-12:
            raise ValueError("prediction_readback_failed")
        expected_calibration = calibrated(package["calibration"], expected_pool)
        if np.max(np.abs(np.array(expected_calibration)-np.array(r["arms"]["calibrated_pool"]))) > 1e-12:
            raise ValueError("calibration_readback_failed")
    if maximum_gradient_error > 1e-8 or maximum_mutation_error > 1e-12:
        raise ValueError("independent_numerical_check_failed")
    summary = read(output/"summary.json")
    qualified = [r for r in predictions if r["market_passed"]]
    for arm, expected in summary["three_market"].items():
        if expected != stats(qualified, arm):
            raise ValueError("metrics_readback_failed")
    sources_ok(read(output/"source_hashes.json"))
    write(output/"verification.json", {
        "status": "PASS", "folds_checked": len(packages),
        "official_last_fold_retrains": 5,
        "maximum_formal_parameter_error": maximum_formal_error,
        "target_mutation_fold_checks": 5,
        "maximum_target_mutation_probability_error": maximum_mutation_error,
        "maximum_objective_gradient_error": maximum_gradient_error,
        "time_leakage_violations": 0,
        "verification_limit": "目标突变检验覆盖末日5联赛；全折核对队列。未宣称所有折独立重训。",
        "production_activation": False,
        "output_hashes": {p.name: sha(p) for p in output.glob("*.json") if p.name != "verification.json"},
    })


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True,
                        help="Current frozen direction training directory")
    parser.add_argument("--baseline", type=Path, required=True,
                        help="Verified current-model recalculation directory")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    if args.verify:
        verify(args.source.resolve(), args.baseline.resolve(), args.output.resolve())
    else:
        run(args.source.resolve(), args.baseline.resolve(), args.output.resolve())
