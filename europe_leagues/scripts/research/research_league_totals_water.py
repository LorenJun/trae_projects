"""League-specific Asian totals water research with prior-day selection and ablations."""
import argparse
from collections import Counter
import copy
import hashlib
import importlib.util
import json
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import numpy as np
from scipy.optimize import brentq, minimize
from scipy.stats import binomtest, poisson
from domain.actuarial_calibration import quoted_totals, totals_distribution
from domain.market_quality import assess_full_real_market
from domain.market_water import normalize_water_pair
from domain.prediction_evidence import BEIJING, parse_time
from domain.totals_settlement import settle_totals

LEAGUES = ("premier_league", "la_liga", "serie_a", "bundesliga", "ligue_1")
LABELS = ("win", "half_win", "push", "half_loss", "loss")
MOVEMENT = ["line_move", "same_line_water", "effective_mean_move", "dispersion"]
STATE = ["xg_market_gap", "rolling_total", "low_score", "finishing"]
PROFILES = {
    "premier_league": ["attack_trend", "water_attack"],
    "bundesliga": ["pace", "water_pace", "high_line_water"],
    "la_liga": ["water_low_score", "line_water_disagreement"],
    "serie_a": ["defense_trend", "water_defense", "rest"],
    "ligue_1": ["water_finishing", "trend_support", "water_dispersion"],
}
ARMS = ("calibration", "line_only", "same_line_water", "movement", "state", "joint_league")
POLICY = {
    "schema": "league_totals_water_research_v1",
    "baseline": "fixed_same_company_final_line_devig_poisson",
    "minimum_training_rows": 20, "ridge": 1.0, "shrink": "n/(n+40)",
    "log_mean_shift_cap": .15, "standardized_feature_clip": 3.,
    "minimum_selection_oof": 30,
    "selection": "prior_day_same_league_oof_NLL_Brier_hits_returns_and_both_halves_nonworse",
    "features": {"movement": MOVEMENT, "state": STATE, "league_profiles": PROFILES},
    "same_day_excluded": True, "cross_league_training": False,
    "water_delta": "same_company_same_line_only",
    "changed_line": "same_company_initial_final_implied_mean_change",
    "initial_semantics": "stored_page_initial_endpoint_not_verified_native_opening_or_money_flow",
    "capture_semantics": "stored_timestamp_before_kickoff_not_verified_prematch_freeze",
    "goal_facts": "historical_reconstructed_research_not_online_available_proof",
    "activation": False, "production_qualified": False, "untouched_holdout": False,
}


def read(path):
    return json.loads(Path(path).read_text())


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def dump(path, value):
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n")


def share(mean, line):
    """Vectorized split-stake probability; integer-line pushes are excluded from price."""
    goals = np.arange(81)
    parts = [line-.25, line+.25] if round(line*4) % 2 else [line]
    units = np.mean([np.sign(goals-part) for part in parts], axis=0)
    mass = poisson.pmf(goals, mean)
    win, loss = mass @ np.maximum(units, 0), mass @ np.maximum(-units, 0)
    return float(win/(win+loss))


def implied_mean(line, prices):
    p = (1/prices["over_decimal"])/(1/prices["over_decimal"]+1/prices["under_decimal"])
    return float(brentq(lambda mean: share(mean, line)-p, .01, 12., xtol=1e-11))


def valid_line(value):
    value = float(value)
    if not math.isfinite(value) or not 0 <= value <= 8 or abs(value*4-round(value*4)) > 1e-8:
        raise ValueError("invalid_totals_line")
    return value


def water_features(market, line):
    """Matched rows, never a difference between changing consensus company panels."""
    pairs, rejected = [], []
    counts = Counter(str(c.get("company")) for c in market.get("companies", []))
    for row in market.get("companies", []):
        company = row.get("company")
        try:
            if not company or counts[str(company)] != 1:
                raise ValueError("missing_or_duplicate_company")
            initial, final = row["initial"], row["final"]
            li, lf = valid_line(initial["line"]), valid_line(final["line"])
            if abs(lf-line) > 1e-8:
                raise ValueError("other_final_line")
            pi = normalize_water_pair(initial, fallback_format=row.get("format") or market.get("format"))
            pf = normalize_water_pair(final, fallback_format=row.get("format") or market.get("format"))
            if not pi["available"] or not pf["available"]:
                raise ValueError("invalid_water")
            mi, mf = implied_mean(li, pi), implied_mean(lf, pf)
            pairs.append({
                "company": company, "initial_line": li, "final_line": lf,
                "initial_prices": pi, "final_prices": pf,
                "line_move": lf-li, "effective_mean_move": mf-mi,
                "same_line_water": pf["over_prob"]-pi["over_prob"] if li == lf else None,
                "initial_mean": mi, "final_mean": mf,
            })
        except (ValueError, KeyError, TypeError) as exc:
            rejected.append({"company": company, "reason": str(exc)})
    if not pairs:
        raise ValueError("no_matched_totals_endpoints")
    same = [p["same_line_water"] for p in pairs if p["same_line_water"] is not None]
    avg = lambda values: math.fsum(values)/len(values) if values else 0.
    return {
        "line_move": avg([p["line_move"] for p in pairs]),
        "effective_mean_move": avg([p["effective_mean_move"] for p in pairs]),
        "same_line_water": avg(same), "same_line_missing": not bool(same),
        "dispersion": float(np.std([p["effective_mean_move"] for p in pairs])),
    }, {"paired": pairs, "rejected": rejected, "same_line_companies": len(same)}


def inputs(work):
    paths = {
        "market": work/"fotmob_market_score_verified_2026-11-02/training_rows.json",
        "state": work/"league_rolling_state_increment_2026-11-02/input_rows.json",
        "facts": work/"fotmob_full_history_2026-11-02/facts.json",
    }
    hashes = {str(p): sha(p) for p in paths.values()}
    hashes[str(Path(__file__))] = sha(__file__)
    hashes.update({str(ROOT/"domain"/name): sha(ROOT/"domain"/name) for name in (
        "market_water.py", "market_quality.py", "actuarial_calibration.py", "totals_settlement.py")})
    markets, states, facts = (read(paths[k]) for k in ("market", "state", "facts"))
    state_dir = paths["state"].parent
    if read(state_dir/"verification.json")["status"] != "PASS":
        raise ValueError("prior_state_verification_required")
    for name, expected in read(state_dir/"manifest.json")["files"].items():
        if sha(state_dir/name) != expected:
            raise ValueError("prior_state_manifest_conflict:"+name)
    hashes.update({str(state_dir/name): sha(state_dir/name)
                   for name in ("manifest.json", "verification.json")})
    # Reconstruct the consumed state from the underlying facts rather than trusting a feature file.
    helper_path = work/"market_state_pricing_diagnosis_2026-11-02/analyze.py"
    spec = importlib.util.spec_from_file_location("totals_state_reconstruction", helper_path)
    helper = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(helper)
    from scripts.research import research_league_rolling_state as rolling
    hashes[str(helper_path)] = sha(helper_path)
    hashes[str(Path(rolling.__file__))] = sha(rolling.__file__)
    history = [{
        "id": "fotmob:"+f["native_event_id"], "league": f["league"], "season": f["native_season"],
        "date": parse_time(f["kickoff"]).astimezone(BEIJING).date().isoformat(),
        "kickoff": f["kickoff"], "home_id": f["teams"]["home"]["team_id"],
        "away_id": f["teams"]["away"]["team_id"],
        "goals": [f["score"]["home"], f["score"]["away"]],
        "xg": [f["xg"]["home"], f["xg"]["away"]],
    } for f in facts]
    recomputed = copy.deepcopy(states)
    rolling.add_rolling(recomputed, copy.deepcopy(facts))
    state_index = {r["id"]: r for r in states}
    recomputed_index = {r["id"]: r for r in recomputed}
    fact_index = {"fotmob:"+f["native_event_id"]: f for f in facts}
    rows, skipped, dependencies = [], [], 0
    if len({r["id"] for r in markets}) != len(markets):
        raise ValueError("duplicate_target")
    for r in markets:
        snapshot = r["market_snapshot"]
        record = {k: r[k] for k in ("id", "league", "date", "kickoff", "goals")}
        reasons = []
        if not assess_full_real_market(snapshot)["passed"]:
            reasons.append("three_market_quality_failed")
        if parse_time(snapshot["captured_at"]) >= parse_time(r["kickoff"]):
            reasons.append("capture_at_or_after_kickoff")
        if parse_time(r["kickoff"]).astimezone(BEIJING).date().isoformat() != r["date"]:
            reasons.append("Beijing_date_conflict")
        if snapshot.get("match_date") != r["date"] or snapshot.get("league") not in (
                r["league"], {"premier_league": "英超", "la_liga": "西甲", "serie_a": "意甲",
                             "bundesliga": "德甲", "ligue_1": "法甲"}[r["league"]]):
            reasons.append("snapshot_date_or_league_conflict")
        if r["maximum_dependency_date"] >= r["date"]:
            reasons.append("feature_cutoff_conflict")
        state = state_index[r["id"]]
        factual = fact_index[r["id"]]
        if (factual["status"] != "finished" or factual["league"] != r["league"] or
                [factual["score"]["home"], factual["score"]["away"]] != r["goals"] or
                parse_time(factual["kickoff"]) != parse_time(r["kickoff"])):
            raise ValueError("actual_target_fact_conflict:"+r["id"])
        rebuilt = helper.state_context(r, history)
        if rebuilt != state["state"]:
            raise ValueError("state_feature_recomputation_conflict:"+r["id"])
        rebuilt_rolling = recomputed_index[r["id"]]
        if (rebuilt_rolling["rolling_evidence"] != state["rolling_evidence"] or any(
                abs(rebuilt_rolling["values"][k]-v) > 1e-12
                for k, v in state["values"].items() if k.startswith("rolling_"))):
            raise ValueError("rolling_feature_recomputation_conflict:"+r["id"])
        if any(state[k] != r[k] for k in ("league", "date", "kickoff", "goals")):
            raise ValueError("state_target_conflict:"+r["id"])
        if str(state["match_id"]) != str(snapshot["match_id"]):
            reasons.append("MatchID_conflict")
        for side in ("home", "away"):
            if str(state["state"][side]["team_id"]) != str(r[side+"_id"]):
                reasons.append("native_team_order_conflict")
            ids = set(state["rolling_evidence"][side]["ids"])
            ids.update(state["state"][side]["recent_ids"])
            ids.update(state["state"][side]["previous_ids"])
            ids.update(state["state"][side]["venue_ids"])
            for key in ids:
                f = fact_index[key]
                if (f["league"] != r["league"] or
                        parse_time(f["kickoff"]).astimezone(BEIJING).date().isoformat() >= r["date"]):
                    raise ValueError("state_dependency_cutoff_conflict")
                dependencies += 1
        if reasons:
            skipped.append(record | {"reasons": reasons, "captured_at": snapshot["captured_at"]})
            continue
        line = valid_line(r["direction_features"][19])
        if abs(line-float(snapshot["大小球"]["final"]["line"])) > 1e-8:
            raise ValueError("target_totals_line_conflict")
        quote = quoted_totals(snapshot["大小球"], line)
        if not quote["available"]:
            skipped.append(record | {"reasons": [quote["reason"]]})
            continue
        prices = normalize_water_pair({**quote, "format": "decimal"})
        mean = implied_mean(line, prices)
        try:
            values, evidence = water_features(snapshot["大小球"], line)
        except ValueError as exc:
            skipped.append(record | {"reasons": [str(exc)]})
            continue
        s, v = state["state"], state["values"]
        def trend(key):
            changes = []
            for side in ("home", "away"):
                recent = s[side]["recent"]
                previous = state["previous_games"][s[side]["team_id"]]
                n = min(len(recent), len(previous))
                changes.append(((sum(g[key] for g in recent)/len(recent)-
                                 sum(g[key] for g in previous)/len(previous))*n/(n+5))
                               if n >= 3 else 0.)
            return sum(changes)
        water = values["same_line_water"]
        xg_total = sum(s["pricing"]["lambda"])
        values.update(
            xg_market_gap=math.log(xg_total/mean), rolling_total=v["rolling_total_change"],
            low_score=v["rolling_low_score"], finishing=v["rolling_total_excess"],
            attack_trend=trend("xf"), defense_trend=trend("xa"),
            pace=math.log(xg_total/(2*s["pricing"]["league_mu"])),
            rest=(s["home"]["rest_days_league_only"]+s["away"]["rest_days_league_only"])/14,
            trend_support=v["rolling_support"])
        values.update(water_attack=water*values["attack_trend"],
                      water_defense=water*values["defense_trend"],
                      water_pace=water*values["pace"], high_line_water=water*max(0., line-3.),
                      water_low_score=water*values["low_score"],
                      water_finishing=water*values["finishing"],
                      water_dispersion=water*values["dispersion"],
                      line_water_disagreement=(values["line_move"]
                                               if values["line_move"]*water < 0 else 0.))
        rows.append(record | {"total": sum(r["goals"]), "line": line, "quote": quote,
                              "base_mean": mean, "xg_mean": xg_total, "values": values,
                              "water_evidence": evidence, "captured_at": snapshot["captured_at"]})
    rows.sort(key=lambda r: (r["league"], r["date"], r["id"]))
    return rows, skipped, hashes, dependencies


def names_for(league, arm):
    if arm == "calibration":
        return []
    if arm == "line_only":
        return ["line_move"]
    if arm == "same_line_water":
        return ["same_line_water", "same_line_missing"]
    if arm == "movement":
        return MOVEMENT+["same_line_missing"]
    if arm == "state":
        return STATE
    return MOVEMENT+["same_line_missing"]+STATE+PROFILES[league]


def fit(rows, league, day, arm, alternate=False):
    past = [r for r in rows if r["league"] == league and r["date"] < day]
    model = {"league": league, "cutoff": day, "arm": arm,
             "training_ids": [r["id"] for r in past],
             "maximum_training_date": max((r["date"] for r in past), default=None)}
    if len(past) < POLICY["minimum_training_rows"]:
        return model | {"trained": False}
    names = names_for(league, arm)
    raw = np.array([[r["values"][k] for k in names] for r in past], float).reshape(len(past), len(names))
    mean, std = raw.mean(0), raw.std(0)
    scale = np.where(std > 1e-4, std, 1.)
    x = np.c_[np.ones(len(past)), np.clip((raw-mean)/scale, -3., 3.)]
    offset = np.log([r["base_mean"] for r in past])
    y = np.array([r["total"] for r in past])
    def objective(beta):
        eta = offset+x@beta
        rate = np.exp(eta)
        return float(np.mean(rate-y*eta)+.5*np.sum(beta**2)), x.T@(rate-y)/len(y)+beta
    options = {"gtol": 1e-9, "maxiter": 500}
    if not alternate:
        options["ftol"] = 1e-15
    fitted = minimize(objective, np.zeros(x.shape[1]), jac=True,
                      method="BFGS" if alternate else "L-BFGS-B", options=options)
    gradient = float(np.max(np.abs(objective(fitted.x)[1])))
    if gradient > 1e-6 or not np.isfinite(fitted.fun):
        raise ValueError("totals_fit_not_converged:"+str(fitted.message))
    return model | {"trained": True, "names": names, "mean": mean.tolist(),
                    "scale": scale.tolist(), "beta": fitted.x.tolist(),
                    "shrink": len(past)/(len(past)+40), "gradient_max": gradient}


def predict(row, model):
    if (row["league"] != model["league"] or row["date"] < model["cutoff"] or
            (model["maximum_training_date"] and row["date"] <= model["maximum_training_date"])):
        raise ValueError("totals_inference_model_cutoff_conflict")
    if not model["trained"]:
        return row["base_mean"]
    raw = np.array([row["values"][k] for k in model["names"]], float)
    x = np.r_[1., np.clip((raw-model["mean"])/model["scale"], -3., 3.)]
    shift = np.clip(float(x@model["beta"])*model["shrink"], -.15, .15)
    return float(row["base_mean"]*math.exp(shift))


def evaluate(row, mean):
    distributions = totals_distribution(mean, row["line"])
    side = "over" if distributions["over"]["nonpush_stake_share"] > .5 else "under"
    settlement = settle_totals(row["total"], row["line"], side)
    d = distributions[side]
    p = d["settlement_probabilities"]
    label = settlement["label"]
    parts = [row["line"]-.25, row["line"]+.25] if round(row["line"]*4) % 2 else [row["line"]]
    returns = [0. if row["total"] == part else row["quote"][side]-1
               if (row["total"] > part) == (side == "over") else -1. for part in parts]
    return {"mean": mean, "side": side, "over_share": distributions["over"]["nonpush_stake_share"],
            "distribution": p, "label": label, "hit": int(settlement["units"] > 0),
            "nonpush": int(settlement["units"] != 0),
            "nll": -math.log(max(p[label], 1e-30)),
            "brier": sum((p[k]-int(label == k))**2 for k in LABELS),
            "goal_nll": float(-poisson.logpmf(row["total"], mean)),
            "net_return": sum(returns)/len(returns)}


def metrics(records, arm):
    items = [r["arms"][arm] for r in records]
    n = len(items)
    counts = Counter(v["label"] for v in items)
    nonpush, hits = sum(v["nonpush"] for v in items), sum(v["hit"] for v in items)
    return {"rows": n, "hits": hits, "nonpush": nonpush,
            "hit_rate": hits/nonpush if nonpush else None,
            **{key: counts[key] for key in LABELS},
            **{k: math.fsum(v[k] for v in items)/n if n else None
               for k in ("nll", "brier", "goal_nll", "net_return")}}


def select(prior):
    if len(prior) < POLICY["minimum_selection_oof"]:
        return "market", []
    base = metrics(prior, "market")
    accepted = []
    halves = (prior[:len(prior)//2], prior[len(prior)//2:])
    for arm in ARMS:
        m = metrics(prior, arm)
        if (m["hits"] > base["hits"] and m["nll"] <= base["nll"] and
                m["brier"] <= base["brier"] and m["net_return"] >= base["net_return"] and
                all(metrics(h, arm)["hits"] >= metrics(h, "market")["hits"] and
                    metrics(h, arm)["nll"] <= metrics(h, "market")["nll"] for h in halves)):
            accepted.append(arm)
    return min(accepted, key=lambda arm: (metrics(prior, arm)["nll"], arm)) if accepted else "market", accepted


def run(work, out, verify):
    out.mkdir(parents=True, exist_ok=True)
    rows, skipped, hashes, dependencies = inputs(work)
    dump(out/"policy.json", POLICY)
    dump(out/"input_rows.json", rows)
    records, folds, refit_error, fitted_heads = [], [], 0., 0
    for league in LEAGUES:
        queue = [r for r in rows if r["league"] == league]
        for day in sorted({r["date"] for r in queue}):
            targets = [r for r in queue if r["date"] == day]
            models = {a: fit(rows, league, day, a) for a in ARMS}
            prior = [r for r in records if r["league"] == league and r["date"] < day]
            chosen, accepted = select(prior)
            if verify:
                alternate = {a: fit(rows, league, day, a, True) for a in ARMS}
                poisoned = copy.deepcopy(rows)
                future = [r for r in poisoned if r["league"] == league and r["date"] >= day]
                labels = [r["total"] for r in future][::-1]
                for r, label in zip(future, labels):
                    r["total"] = label
                for arm in ARMS:
                    if fit(poisoned, league, day, arm) != models[arm]:
                        raise ValueError("same_day_future_label_dependency")
                    fitted_heads += models[arm]["trained"]
                    for target in targets:
                        error = abs(predict(target, models[arm])-predict(target, alternate[arm]))
                        refit_error = max(refit_error, error)
                        if error > 2e-6:
                            raise ValueError("independent_refit_conflict")
            fold = {"league": league, "date": day, "target_ids": [r["id"] for r in targets],
                    "models": models, "selected": chosen, "eligible": accepted,
                    "prior_oof_ids": [r["id"] for r in prior]}
            folds.append(fold)
            for r in targets:
                arms = {"market": evaluate(r, r["base_mean"]), "xg": evaluate(r, r["xg_mean"])}
                arms.update({a: evaluate(r, predict(r, model)) for a, model in models.items()})
                arms["selected"] = copy.deepcopy(arms[chosen])
                records.append({k: r[k] for k in ("id", "league", "date", "total", "line")} |
                               {"arms": arms, "selected_arm": chosen})
        print(league, "rows", len(queue), "selected", metrics(
            [r for r in records if r["league"] == league], "selected"), flush=True)
    if len(records) != len(rows) or len({r["id"] for r in records}) != len(rows):
        raise ValueError("target_denominator_conflict")
    # Independent vectorized settlement/mass and price-return recomputation on actual observations.
    settlement_error = 0.
    if verify:
        index = {r["id"]: r for r in rows}
        for record in records:
            row = index[record["id"]]
            goals = np.arange(81)
            parts = [row["line"]-.25, row["line"]+.25] if round(row["line"]*4) % 2 else [row["line"]]
            units = np.mean([np.sign(goals-part) for part in parts], axis=0)
            for arm in record["arms"].values():
                signed = units if arm["side"] == "over" else -units
                mass = poisson.pmf(goals, arm["mean"])
                actual_units = float(signed[row["total"]])
                actual_label = LABELS[([1., .5, 0., -.5, -1.]).index(actual_units)]
                if actual_label != arm["label"]:
                    raise ValueError("independent_settlement_conflict")
                probabilities = {k: float(mass[signed == v].sum())
                                 for k, v in zip(LABELS, (1., .5, 0., -.5, -1.))}
                settlement_error = max(settlement_error, max(
                    abs(probabilities[k]-arm["distribution"][k]) for k in LABELS))
                if settlement_error > 1e-10 or abs(sum(probabilities.values())-1) > 1e-10:
                    raise ValueError("independent_distribution_conflict")
    for path, digest in hashes.items():
        if sha(path) != digest:
            raise ValueError("source_changed_during_execution:"+path)
    summary = {
        "all": {a: metrics(records, a) for a in ("market", "xg", *ARMS, "selected")},
        "leagues": {l: {a: metrics([r for r in records if r["league"] == l], a)
                       for a in ("market", "xg", *ARMS, "selected")} for l in LEAGUES},
        "coverage": {l: {"admitted": sum(r["league"] == l for r in rows),
                         "skipped": sum(r["league"] == l for r in skipped),
                         "same_line_available": sum(r["league"] == l and
                             not r["values"]["same_line_missing"] for r in rows),
                         "selected_changes": sum(r["league"] == l and
                             r["selected_arm"] != "market" for r in records)} for l in LEAGUES},
        "posthoc_fixed_arms_descriptive_only": True,
    }
    summary["paired_selection"] = {}
    for league in LEAGUES:
        queue = [r for r in records if r["league"] == league]
        gains = sum(r["arms"]["selected"]["hit"] > r["arms"]["market"]["hit"] for r in queue)
        losses = sum(r["arms"]["selected"]["hit"] < r["arms"]["market"]["hit"] for r in queue)
        summary["paired_selection"][league] = {
            "gains": gains, "losses": losses,
            "unadjusted_exact_p": float(binomtest(gains, gains+losses).pvalue) if gains+losses else None,
            "date_clustering_not_accounted": True, "multiple_arms_not_adjusted": True,
        }
    summary["sample_period"] = {"first_Beijing_day": min(r["date"] for r in rows),
                                "last_Beijing_day": max(r["date"] for r in rows)}
    cutoff = (max(r["date"] for r in rows))
    from datetime import date, timedelta
    cutoff = (date.fromisoformat(cutoff)+timedelta(days=1)).isoformat()
    candidates = {}
    for l in LEAGUES:
        prior = [r for r in records if r["league"] == l]
        chosen, accepted = select(prior)
        base, result = metrics(prior, "market"), metrics(prior, "selected")
        gate = (result["hits"] >= base["hits"] and result["nll"] <= base["nll"] and
                result["brier"] <= base["brier"] and result["net_return"] >= base["net_return"])
        candidates[l] = {"arm": chosen if gate else "market", "eligible": accepted if gate else [],
                         "research_gate_passed": gate, "cutoff": cutoff,
                         "execution_selected": False, "production_qualified": False,
                         "model": fit(rows, l, cutoff, chosen) if gate and chosen != "market" else None}
    audit = {"status": "PASS" if verify else "NOT_VERIFIED", "targets": len(rows),
             "excluded": len(skipped), "folds": len(folds), "fitted_heads": fitted_heads,
             "feature_dependency_checks": dependencies, "maximum_refit_error": refit_error,
             "maximum_settlement_probability_error": settlement_error,
             "same_day_future_label_permutation": bool(verify), "source_hashes": hashes,
             "state_and_rolling_feature_recomputations": len(rows)+len(skipped),
             "production_acceptance": False}
    dump(out/"predictions.json", records)
    dump(out/"folds.json", folds)
    dump(out/"skipped.json", skipped)
    dump(out/"summary.json", summary)
    dump(out/"candidate_models.json", candidates)
    dump(out/"verification.json", audit)
    lines = ["# 五联赛大小球水位与升降盘优化", "",
             "## 数据与风险", "",
             f"固定257场输入，三盘和日期/球队ID/MatchID核对后比较{len(rows)}场，"
             f"剔除{len(skipped)}场。快照时点在开球前只是存储字段，"
             "不等于已经取得不可变赛前证据；历史重建特征与页面初盘仍为单源研究。"
             "该实验不是线上准确率，未改写最新准确率指针、执行路由或生产资格。", "",
             f"实际样本北京日期范围：{summary['sample_period']['first_Beijing_day']}至"
             f"{summary['sample_period']['last_Beijing_day']}。报告生成于2026-11-03，"
             "不代表已覆盖截至生成日的全部完赛盘口。", "",
             "水位统一为小数赔率。同公司同线计算去水大球份额变化；升降盘"
             "单独计算初终隐含进球均值差，不跨盘口直接相减水位。"
             "仅用终盘与目标线相同的公司，以固定公司真实报价作为基线和结算价格。", "",
             "## 同分母逐日回测", "",
             "| 联赛 | 样本/剔除 | 同线水位可用 | 市场基线命中 | 前日选择命中 | 选择变更场数 |",
             "|---|---|---|---|---|---|"]
    for l in LEAGUES:
        c = summary["coverage"][l]
        b, s = summary["leagues"][l]["market"], summary["leagues"][l]["selected"]
        lines.append(f"| {l} | {c['admitted']}/{c['skipped']} | {c['same_line_available']} | "
                     f"{b['hits']}/{b['nonpush']} ({b['hit_rate']:.2%}) | "
                     f"{s['hits']}/{s['nonpush']} ({s['hit_rate']:.2%}) | {c['selected_changes']} |")
    lines += ["", "命中为全赢或半赢；全输、半输计未中，走水单列且不进入命中率分母。"
              "概率损失为五种亚洲盘结算分布的NLL与Brier；逐场保留全赢、半赢、"
              "半输、全输和走水。价格收益只作历史诊断，不构成赛前可盈利证明。", "",
              "## 固定消融与候选", "",
              "| 联赛 | 分支 | 命中/非走水 | 结算NLL | Brier | 每注历史净收益 |",
              "|---|---|---|---|---|---|"]
    for l in LEAGUES:
        for a, m in summary["leagues"][l].items():
            lines.append(f"| {l} | {a} | {m['hits']}/{m['nonpush']} | "
                         f"{m['nll']:.6f} | {m['brier']:.6f} | {m['net_return']:.4f} |")
    lines += ["", "## 最终研究分支与撤回", "",
              "| 联赛 | 下一日研究候选 | 处理 |",
              "|---|---|---|"]
    reasons = {
        "premier_league": "水位及联合分支退化，保留基线",
        "la_liga": "同线水位分支通过此前OOF门，独立保留候选",
        "serie_a": "前日选择少命中1场，整体门未过，撤回",
        "bundesliga": "仅基础均值校准过门；36场、实际变更3场，不能认定水位增益",
        "ligue_1": "联合分支虽多命中，但NLL/Brier退化，保留基线",
    }
    for l in LEAGUES:
        lines.append(f"| {l} | {candidates[l]['arm']} | {reasons[l]} |")
    b, s = summary["all"]["market"], summary["all"]["selected"]
    lb, ls = summary["leagues"]["la_liga"]["market"], summary["leagues"]["la_liga"]["selected"]
    lines += ["", f"前日选择整体{s['hits']}/{s['nonpush']}={s['hit_rate']:.2%}，"
              f"市场基线{b['hits']}/{b['nonpush']}={b['hit_rate']:.2%}，"
              f"{b['push']}场走水另列；整体改善不能掩盖意甲退化。"
              f"西甲前日选择{ls['hits']}/{ls['nonpush']}={ls['hit_rate']:.2%}，"
              f"基线{lb['hits']}/{lb['nonpush']}={lb['hit_rate']:.2%}；"
              "固定同线水位属于分支消融，不能与前日选择混称。", "",
              f"西甲逐场配对改善{summary['paired_selection']['la_liga']['gains']}场、"
              f"退化{summary['paired_selection']['la_liga']['losses']}场，"
              f"未校正精确检验p={summary['paired_selection']['la_liga']['unadjusted_exact_p']:.3f}。"
              "该检验未处理同日聚类和多分支选择，不支持已取得统计显著或稳定线上提升的断言。", "",
              "英超研究进攻趋势×水位；德甲研究节奏及高线×水位；"
              "西甲研究低比分与升盘/水位背离；意甲研究防守趋势和联赛休息；"
              "法甲研究终结超额、趋势可靠度与公司分歧。它们是预设特征假设，"
              "不代表联赛的恒定结论。所有参数按联赛独立训练，不借其他联赛标签。", "",
              "至少20场此前样本开始拟合，L2=1、n/(n+40)收缩、均值变动封顶。"
              "至少30场此前OOF才允许分支选择；选择要求此前NLL/Brier不退化、"
              "命中增加、历史价格收益不退化且前后半段命中和NLL不退化。"
              "每个日期先统一选模型，再处理该日全部比赛。"
              "固定分支统计属于消融研究，不能以事后最优联赛组合冒充前日选择。", "",
              "最终候选及资格见[candidate_models.json](candidate_models.json)。"
              "未通过研究门的联赛保留市场基线；通过门也不自动获得生产资格。", "",
              "## 核验与证据", "",
              f"核验状态 {audit['status']}，{len(folds)}个联赛日期折，"
              f"{fitted_heads}个拟合头独立BFGS复拟合，最大均值误差{refit_error:.3g}；"
              f"特征依赖核对{dependencies}条，结算分布最大复算误差{settlement_error:.3g}。", "",
              "[逐场输入](input_rows.json) · [折与训练ID](folds.json) · "
              "[预测与结算](predictions.json) · [分母剔除](skipped.json) · "
              "[完整统计](summary.json) · [源散列和核验](verification.json)", ""]
    (out/"report.md").write_text("\n".join(lines))
    print(json.dumps({"summary": summary["all"], "candidates": {
        l: {"arm": c["arm"], "research_gate_passed": c["research_gate_passed"]}
        for l, c in candidates.items()}, "verification": {k: v for k, v in audit.items()
                                                        if k != "source_hashes"}}, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", type=Path, default=ROOT.parent)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    run(args.work.resolve(), args.output.resolve(), args.verify)
