"""市场主体融合：固定小幅混合、去冗余受限权重、独立平局头与前序门控。

仅消费已核验逐日OOF；历史盘口研究不能授予赛前验收或生产资格。
"""
import argparse
from collections import Counter
import copy
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import numpy as np
from scipy.optimize import minimize
from scipy.special import expit
from domain.direction_market_training import market_features
from domain.prediction_evidence import parse_time
from scripts.train_fotmob_market_score_models import metrics

COMPONENTS = ("complete_chain", "xg12", "market_score")
CANDIDATES = ("chain25", "chain50", "xg10", "score10", "bounded_pool", "draw_head")
POLICY = {
    "schema": "market_advantage_fusion_research_v1",
    "baseline": "power_actual_three_markets",
    "fixed_arithmetic_blends": {"chain25": ["complete_chain", .25],
                               "chain50": ["complete_chain", .5],
                               "xg10": ["xg12", .1], "score10": ["market_score", .1]},
    "pool_components": list(COMPONENTS), "pool_nonmarket_weight_cap": .35,
    "pool_l2": .5, "fit_minimum_rows": 30,
    "draw_features": ["score_vs_market_draw_logit", "market_totals_centered",
                      "market_balance", "history_low_score_rate"],
    "draw_l2": 1., "draw_blend": .25,
    "selector": "prior_same_league_current_season_OOF",
    "selector_minimum_rows": 40,
    "selector_gate": "both_chronological_halves_positive_net_hits_and_nonworse_NLL_Brier_draw_FP",
    "selector_tiebreak": "minimum_prior_NLL_then_name",
    "same_beijing_day_excluded": True, "league_independent": True,
    "historical_markets": "observed_research_not_live_frozen",
    "legacy_chain": "Understat_complete_chain_OOF_only_research_component",
    "production_activation": False, "untouched_holdout": False,
    "parameter_search": False,
    "selective": "market_and_selected_confidence_prior_league_40percent_quantile_min30",
    "scope": "257_verified_real_three_market_intersection_no_posthoc_league_selection",
}


def read(path):
    return json.loads(Path(path).read_text())


def save(path, value):
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=2,
                                    allow_nan=False)+"\n")


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def top(p):
    return max(range(3), key=p.__getitem__)


def prepare(work):
    source = work/"fotmob_market_score_verified_2026-11-02"
    legacy = work/"complete_chain_oof_2026-11-01"
    paths = [source/n for n in ("training_rows.json", "walkforward_predictions.json",
             "walkforward_folds.json", "verification.json", "registration.json",
             "target_mutation_verification.json")]
    paths += [legacy/"oof.json", legacy/"final_verification.json",
              work/"direction_market_repair_2026-10-31/verified/predictions.json",
              Path(__file__), ROOT/"domain/direction_market_training.py",
              ROOT/"domain/market_devig.py", ROOT/"scripts/train_fotmob_market_score_models.py"]
    paths.append(source/"evidence_manifest.json")
    hashes = {str(p): digest(p) for p in paths}
    if read(source/"verification.json")["status"] != "PASS":
        raise ValueError("source_market_verification_not_passed")
    if read(legacy/"final_verification.json")["status"] != "PASS_RESEARCH_READBACK":
        raise ValueError("source_chain_verification_not_passed")
    manifest = read(source/"evidence_manifest.json")
    for name, sha in manifest["files"].items():
        if digest(source/name) != sha:
            raise ValueError("fusion_source_market_audit_hash_conflict:"+name)
    for name, sha in read(legacy/"final_verification.json")["verification_hashes"].items():
        if digest(legacy/name) != sha:
            raise ValueError("fusion_source_chain_audit_hash_conflict:"+name)
    old = {r["id"]: r for r in read(legacy/"oof.json") if r["reference_target"]}
    binding = {str(r["market_binding"]["match_id"]): r for r in read(paths[8])}
    prediction = {r["id"]: r for r in read(source/"walkforward_predictions.json")}
    folds = {(f["league"], f["date"]): f for f in read(source/"walkforward_folds.json")}
    rows = []
    for target in read(source/"training_rows.json"):
        b = binding[str(target["market_binding"]["match_id"])]
        chain = old[b["id"]]
        p = prediction[target["id"]]
        for item in (b, chain):
            if (item["league"] != target["league"] or item["date"] != target["date"]
                    or parse_time(item["kickoff"]) != parse_time(target["kickoff"])
                    or item["goals"] != target["goals"]):
                raise ValueError("fusion_legacy_identity_time_conflict")
        if [str(chain[k]) for k in ("home_id", "away_id")] != [
                str(b[k]) for k in ("home_id", "away_id")]:
            raise ValueError("fusion_legacy_home_away_conflict")
        if not chain["eligible"] or p["label"] != target["label"]:
            raise ValueError("fusion_source_OOF_unqualified")
        label = 0 if target["goals"][0] > target["goals"][1] else (
            2 if target["goals"][0] < target["goals"][1] else 1)
        if any(r["label"] != label for r in (target, chain, b)):
            raise ValueError("fusion_provider_label_conflict")
        observed = market_features(target["market_snapshot"])
        if not np.allclose(observed["market_prior"], p["arms"]["market_power"],
                           rtol=0, atol=1e-13):
            raise ValueError("fusion_actual_market_probability_conflict")
        if target["maximum_dependency_date"] >= target["date"]:
            raise ValueError("fusion_history_same_day_leakage")
        # The fitted source model is already audited as target-exclusive OOF.
        fold = folds[(target["league"], target["date"])]
        rows.append({k: target[k] for k in ("id", "league", "date", "label", "season")} | {
            "legacy_id": chain["id"], "match_id": str(target["market_binding"]["match_id"]),
            "source_fold": fold,
            "direction_features": target["direction_features"],
            "arms": {**p["arms"], "complete_chain": chain["arms"]["complete_chain"]}})
    rows.sort(key=lambda r: (r["league"], r["date"], r["id"]))
    if len(rows) != 257 or len({r["id"] for r in rows}) != 257:
        raise ValueError("fusion_fixed_denominator_conflict")
    return rows, hashes


def draw_vector(row):
    f, market = row["direction_features"], row["arms"]["market_power"]
    def logit(p):
        p = min(max(p, 1e-8), 1-1e-8)
        return math.log(p/(1-p))
    return [logit(f[25])-logit(market[1]), f[19]-2.5,
            1-abs(market[0]-market[2]), f[6]]


def fit_models(past, alternative=False):
    if len(past) < POLICY["fit_minimum_rows"]:
        return {"trained": False}
    market = np.array([r["arms"]["market_power"] for r in past])
    components = np.array([[r["arms"][n] for n in COMPONENTS] for r in past])
    delta = components-market[:, None, :]
    y = np.array([r["label"] for r in past])
    n = len(past)
    def pool_objective(weights):
        p = market+np.einsum("nmc,m->nc", delta, weights)
        value = -np.log(p[np.arange(n), y]).mean()+.25*(weights@weights)
        gradient = -(delta[np.arange(n), :, y]/p[np.arange(n), y, None]).mean(axis=0)
        return float(value), gradient+.5*weights
    start = np.full(3, .02) if alternative else np.zeros(3)
    result = minimize(pool_objective, start, jac=True, method="SLSQP",
        bounds=[(0., .35)]*3,
        constraints={"type": "ineq", "fun": lambda w: .35-w.sum(),
                     "jac": lambda w: -np.ones(3)},
        options={"ftol": 1e-13, "maxiter": 500})
    if not result.success:
        raise ValueError("fusion_pool_fit_failed:"+result.message)
    weights = np.maximum(result.x, 0)
    if weights.sum() > .35+1e-8:
        raise ValueError("fusion_market_weight_cap_failed")
    raw = np.array([draw_vector(r) for r in past])
    mean, scale = raw.mean(axis=0), np.maximum(raw.std(axis=0), 1e-6)
    X = np.c_[np.ones(n), (raw-mean)/scale]
    offset = np.log(market[:, 1]/(1-market[:, 1]))
    truth = (y == 1).astype(float)
    def draw_objective(beta):
        z = offset+X@beta
        value = np.logaddexp(0, z).mean()-truth@z/n+.5*(beta@beta)
        gradient = X.T@(expit(z)-truth)/n+beta
        return float(value), gradient
    method = "BFGS" if alternative else "L-BFGS-B"
    options = {"gtol": 1e-9, "maxiter": 500}
    if not alternative:
        options["ftol"] = 1e-15
    result = minimize(draw_objective, np.zeros(X.shape[1]), jac=True, method=method,
        options=options)
    if not np.isfinite(result.fun) or np.max(abs(draw_objective(result.x)[1])) > 1e-6:
        raise ValueError("fusion_draw_fit_failed:"+result.message)
    return {"trained": True, "weights": weights.tolist(), "draw_beta": result.x.tolist(),
            "draw_mean": mean.tolist(), "draw_scale": scale.tolist()}


def predict(model, row):
    market = row["arms"]["market_power"]
    out = {}
    for name, (component, alpha) in POLICY["fixed_arithmetic_blends"].items():
        out[name] = [(1-alpha)*p+alpha*q for p, q in zip(market, row["arms"][component])]
    if not model["trained"]:
        return out | {"bounded_pool": list(market), "draw_head": list(market)}
    out["bounded_pool"] = [
        market[k]+math.fsum(w*(row["arms"][name][k]-market[k])
                            for w, name in zip(model["weights"], COMPONENTS)) for k in range(3)]
    x = [1.]+[(v-m)/s for v, m, s in zip(draw_vector(row),
                                        model["draw_mean"], model["draw_scale"])]
    z = math.log(market[1]/(1-market[1]))+math.fsum(
        a*b for a, b in zip(x, model["draw_beta"]))
    learned = float(expit(z))
    pd = .75*market[1]+.25*learned
    out["draw_head"] = [market[0]*(1-pd)/(1-market[1]), pd,
                        market[2]*(1-pd)/(1-market[1])]
    return out


def choose(previous):
    if len(previous) < POLICY["selector_minimum_rows"]:
        return "market_power", {"reason": "prior_OOF_coldstart", "qualified": []}
    # Split only between complete dates, so neither half uses a partial matchday.
    days = sorted({r["date"] for r in previous})
    split = min(days[1:], key=lambda d: abs(sum(r["date"] < d for r in previous)-len(previous)/2))
    halves = [[r for r in previous if r["date"] < split],
              [r for r in previous if r["date"] >= split]]
    qualified, diagnostics = [], {}
    for name in CANDIDATES:
        evidence = []
        for half in halves:
            base, candidate = metrics(half, "market_power"), metrics(half, name)
            passed = (len(half) >= 20 and candidate["hits"] > base["hits"]
                      and candidate["nll"] <= base["nll"]
                      and candidate["brier"] <= base["brier"]
                      and candidate["predicted_draws"]-candidate["draw_hits"]
                          <= base["predicted_draws"]-base["draw_hits"])
            evidence.append({"rows": len(half), "passed": passed,
                             "market": base, "candidate": candidate})
        diagnostics[name] = evidence
        if all(e["passed"] for e in evidence):
            qualified.append(name)
    winner = min(qualified, key=lambda n: (metrics(previous, n)["nll"], n)) if qualified else "market_power"
    return winner, {"qualified": qualified, "split_date": split, "halves": diagnostics,
                    "reason": "prior_stability_passed" if qualified else "prior_stability_failed"}


def evaluate(rows, alternative=False, mutate=False):
    predictions, folds = [], []
    for league in sorted({r["league"] for r in rows}):
        group = [r for r in rows if r["league"] == league]
        for day in sorted({r["date"] for r in group}):
            past = [r for r in group if r["date"] < day]
            targets = [r for r in group if r["date"] == day]
            prior = [r for r in predictions if r["league"] == league and r["date"] < day]
            model = fit_models(past, alternative)
            winner, gate = choose(prior)
            fold = {"league": league, "date": day, "training_ids": [r["id"] for r in past],
                    "selection_ids": [r["id"] for r in prior], "target_ids": [r["id"] for r in targets],
                    "model": model, "selected": winner, "gate": gate}
            folds.append(fold)
            for row in targets:
                target = copy.deepcopy(row) if mutate else row
                if mutate:
                    target["label"] = (target["label"]+1) % 3
                    target["goals"], target["xg"] = [99, 0], [99., 0.]
                arms = row["arms"] | predict(model, target)
                arms["selected"] = arms[winner]
                selective = {}
                for name in ("market_power", "selected"):
                    threshold = (float(np.quantile([max(r["arms"][name]) for r in prior], .4))
                                 if len(prior) >= 30 else None)
                    selective[name] = {"threshold": threshold,
                                       "emit": threshold is not None and max(arms[name]) >= threshold}
                predictions.append({k: row[k] for k in ("id", "league", "date", "label")} |
                    {"arms": arms, "selected": winner, "selective": selective})
    return predictions, folds


def independent_metrics(rows, arm):
    n = len(rows)
    if not n:
        return {"rows": 0}
    hits = draws = emitted = actual = 0
    ll, squared = [], []
    for row in rows:
        p, y = row["arms"][arm], row["label"]
        if not all(0 < v < 1 for v in p) or abs(sum(p)-1) > 1e-10:
            raise ValueError("fusion_probability_invalid")
        pred = sorted(range(3), key=lambda k: (-p[k], k))[0]
        hits += pred == y
        draws += pred == y == 1
        emitted += pred == 1
        actual += y == 1
        ll.append(-math.log(p[y]))
        squared.append(math.fsum((p[k]-(k == y))**2 for k in range(3)))
    return {"rows": n, "hits": hits, "accuracy": hits/n, "draw_hits": draws,
            "predicted_draws": emitted, "true_draws": actual,
            "nll": math.fsum(ll)/n, "brier": math.fsum(squared)/n}


def results(predictions):
    arms = ("market_power", "complete_chain", *CANDIDATES, "selected")
    result = {"all": {name: metrics(predictions, name) for name in arms},
              "leagues": {}, "paired": {}, "selective": {}}
    for league in sorted({r["league"] for r in predictions}):
        result["leagues"][league] = {name: metrics([r for r in predictions if r["league"] == league], name)
                                    for name in arms}
    for name in arms:
        gained = [r["id"] for r in predictions if top(r["arms"][name]) == r["label"]
                  and top(r["arms"]["market_power"]) != r["label"]]
        lost = [r["id"] for r in predictions if top(r["arms"][name]) != r["label"]
                and top(r["arms"]["market_power"]) == r["label"]]
        discordant = len(gained)+len(lost)
        pvalue = min(1., 2*sum(math.comb(discordant, k) for k in range(min(len(gained), len(lost))+1))
                     /2**discordant) if discordant else 1.
        result["paired"][name] = {"gained": gained, "lost": lost, "net": len(gained)-len(lost),
                                 "mcnemar_exact_two_sided": pvalue}
    for name in ("market_power", "selected"):
        emitted = [r for r in predictions if r["selective"][name]["emit"]]
        m = metrics(emitted, name)
        if emitted:
            n, rate, z = len(emitted), m["accuracy"], 1.959963984540054
            center = (rate+z*z/(2*n))/(1+z*z/n)
            half = z*math.sqrt(rate*(1-rate)/n+z*z/(4*n*n))/(1+z*z/n)
            m["wilson95"] = [center-half, center+half]
        result["selective"][name] = m | {"coverage": len(emitted)/len(predictions)}
    return result


def verify(work, output):
    rows, hashes = prepare(work)
    registration = read(output/"registration.json")
    if registration["source_hashes"] != hashes or registration["policy"] != POLICY:
        raise ValueError("fusion_frozen_registration_changed")
    saved, saved_folds = read(output/"predictions.json"), read(output/"folds.json")
    repeated, folds = evaluate(rows, alternative=True)
    # Independent optimizer starts pool away from zero and fits draw head with BFGS.
    max_error = max(abs(p-q) for a, b in zip(saved, repeated)
                    for name in a["arms"] for p, q in zip(a["arms"][name], b["arms"][name]))
    if max_error > 2e-6 or [r["id"] for r in saved] != [r["id"] for r in repeated]:
        raise ValueError("fusion_independent_refit_conflict")
    for a, b in zip(saved_folds, folds):
        for key in ("training_ids", "selection_ids", "target_ids", "selected"):
            if a[key] != b[key]:
                raise ValueError("fusion_fold_dependency_conflict:"+key)
    index = {r["id"]: r for r in rows}
    edges = 0
    for f in saved_folds:
        expected = [r["id"] for r in rows if r["league"] == f["league"] and r["date"] < f["date"]]
        if f["training_ids"] != expected or f["selection_ids"] != expected:
            raise ValueError("fusion_denominator_or_date_leakage")
        edges += len(expected)
        for id_ in expected:
            if index[id_]["date"] >= f["date"] or index[id_]["league"] != f["league"]:
                raise ValueError("fusion_cross_league_or_same_day_leakage")
    mutated, _ = evaluate(rows, mutate=True)
    if mutated != saved:
        raise ValueError("fusion_target_outcome_consumed")
    # Every fold also recomputes against a queue whose same-day/future outcomes are poisoned.
    for f in saved_folds:
        changed = copy.deepcopy(rows)
        for r in changed:
            if r["date"] >= f["date"]:
                r["label"] = (r["label"]+1) % 3
                r["goals"], r["xg"] = [0, 99], [0., 99.]
        past = [r for r in changed if r["league"] == f["league"] and r["date"] < f["date"]]
        model = fit_models(past)
        if model != f["model"]:
            raise ValueError("fusion_future_outcome_consumed")
    summary = read(output/"summary.json")
    if digest(output/"registration.json") != summary["registration_sha256"]:
        raise ValueError("fusion_registration_hash_conflict")
    if read(output/"aligned_inputs.json") != rows:
        raise ValueError("fusion_aligned_inputs_conflict")
    checked = {}
    for name in summary["all"]:
        checked[name] = independent_metrics(saved, name)
        for k, v in checked[name].items():
            if abs(v-summary["all"][name][k]) > 1e-12:
                raise ValueError("fusion_independent_metric_conflict")
    for row in saved:
        prior = [r for r in saved if r["league"] == row["league"] and r["date"] < row["date"]]
        for name in ("market_power", "selected"):
            values = sorted(max(r["arms"][name]) for r in prior)
            threshold = None
            if len(values) >= 30:
                position = .4*(len(values)-1)
                lower = int(position)
                threshold = values[lower]+(values[min(lower+1, len(values)-1)]-values[lower])*(position-lower)
            observed = row["selective"][name]
            if (observed["threshold"] is None) != (threshold is None):
                raise ValueError("fusion_selective_coldstart_conflict")
            if threshold is not None and abs(observed["threshold"]-threshold) > 1e-12:
                raise ValueError("fusion_selective_threshold_conflict")
            if observed["emit"] != (threshold is not None and max(row["arms"][name]) >= threshold):
                raise ValueError("fusion_selective_emission_conflict")
    for name in ("market_power", "selected"):
        emitted = [r for r in saved if r["selective"][name]["emit"]]
        for k, v in independent_metrics(emitted, name).items():
            if abs(v-summary["selective"][name][k]) > 1e-12:
                raise ValueError("fusion_selective_metric_conflict")
    if hashes != {p: digest(p) for p in hashes}:
        raise ValueError("fusion_source_changed_during_audit")
    audit = {"status": "PASS", "rows": len(rows), "folds": len(folds),
             "prior_same_league_edges": edges, "independent_optimizer_refit": True,
             "maximum_probability_error": max_error, "target_mutation_rows": len(rows),
             "same_day_future_mutation_folds": len(folds), "independent_metrics": checked,
             "source_hashes": hashes, "production_activation": False,
             "untouched_holdout": False}
    save(output/"verification.json", audit)
    print(json.dumps({k: v for k, v in audit.items() if k not in ("source_hashes", "independent_metrics")}))


def run(work, output):
    if output.exists() or not output.parent.is_dir():
        raise ValueError("fusion_output_must_be_new")
    rows, hashes = prepare(work)
    output.mkdir()
    save(output/"registration.json", {"policy": POLICY, "source_hashes": hashes,
         "registered_at": datetime.now(timezone.utc).isoformat()})
    registration_sha = digest(output/"registration.json")
    save(output/"aligned_inputs.json", rows)
    prediction, folds = evaluate(rows)
    save(output/"predictions.json", prediction)
    save(output/"folds.json", folds)
    result = results(prediction)
    result["selection_counts"] = dict(Counter(r["selected"] for r in prediction))
    result["registration_sha256"] = registration_sha
    result["source_hashes"] = hashes
    save(output/"summary.json", result)
    if digest(output/"registration.json") != registration_sha or hashes != {p: digest(p) for p in hashes}:
        raise ValueError("fusion_registration_or_inputs_changed")
    print(json.dumps(result["all"], ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", type=Path, default=ROOT.parent)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    (verify if args.verify else run)(args.work.resolve(), args.output.resolve())
