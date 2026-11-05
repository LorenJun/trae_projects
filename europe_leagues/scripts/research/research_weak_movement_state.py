"""五联赛独立弱优势变盘/攻防残差训练；固定消融、前日OOF和独立复拟合。"""
import argparse
import copy
from datetime import date, timedelta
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
from scipy.stats import binomtest
from domain.prediction_evidence import parse_time

MOVEMENT = ["initial_edge", "movement_edge", "asian_line_move", "asian_same_line_price_move"]
STATE = ["attack_edge", "defense_edge", "adjusted_xgd_edge", "venue_edge", "finishing_edge"]
GENERIC = ["initial_edge", "movement_edge", "asian_line_move",
           "attack_edge", "defense_edge", "adjusted_xgd_edge"]
PROFILES = {
    "premier_league": ["attack_trend_edge", "finishing_edge", "movement_state_interaction"],
    "bundesliga": ["pace_above_league", "totals_move_state_interaction", "finishing_edge"],
    "la_liga": ["venue_edge", "euro_asian_disagreement", "totals_move"],
    "serie_a": ["defense_trend_edge", "rest_edge", "low_score_rate"],
    "ligue_1": ["finishing_edge", "trend_reliability", "movement_state_interaction"],
}
FAMILIES = ("movement", "state", "joint_generic", "joint_league", "joint_twohead")
SPECS = {f"{family}_l2_{int(ridge)}": {"family": family, "ridge": ridge}
         for family in FAMILIES for ridge in (1., 4.)}
DRAW = ["initial_final_draw_logit", "totals_move", "state_draw_logit_residual", "low_score_rate"]
POLICY = {
    "schema": "weak_movement_league_state_research_v1",
    "baseline": "market_power_plus_four_feature_draw_L2_1_alpha100",
    "weak": {"max_probability_lte": .45, "absolute_home_away_gap_lte": .10},
    "families": SPECS, "league_feature_profiles": PROFILES,
    "minimum_prior_admitted_rows": 20, "minimum_prior_non_draw_rows": 12,
    "direction_offset": "baseline_conditional_home_away_logodds",
    "draw_offset": "baseline_draw_logodds_twohead_only",
    "direction_logodds_shift_cap": .4, "draw_logodds_shift_cap": .25,
    "standardized_feature_clip": 3., "small_sample_shrink": "n/(n+40)",
    "target_mask": "weak_and_current_snapshot_timestamp_before_kickoff",
    "train_mask": "snapshot_timestamp_before_kickoff_same_league_earlier_Beijing_day",
    "nonweak_targets": "preserve_baseline", "direction_arms_preserve_draw_probability": True,
    "trend": "recent5_vs_preceding5_minimum3_each_reliability_n/(n+5)",
    "venue": "venue_xgd_toward_all_venue_xgd_n/(n+5)",
    "league_traits": "prior_same_season_xG_pace_home_away_baselines_and_independent_parameters",
    "selector": {"min_prior_actual_oof_rows": 30, "min_prior_weak_rows": 8,
                 "whole_net_hits_positive": True, "weak_net_hits_nonnegative": True,
                 "whole_NLL_Brier_nonworse": True, "draw_false_positives_nonincrease": True,
                 "each_chronological_half_net_nonnegative": True,
                 "tiebreak": "prior_NLL_Brier_name"},
    "same_day_excluded": True, "cross_league_training": False,
    "old_season_market_substitution": False,
    "profile_hypotheses_inspired_by_preceding_diagnosis": True,
    "cohort_previously_observed": True, "untouched_holdout": False,
    "model_activation": False, "prematch_frozen_acceptance_claimed": False,
    "main_optimizer": "L-BFGS-B", "verification_optimizer": "BFGS",
}


def read(p):
    return json.loads(Path(p).read_text())


def dump(p, value):
    Path(p).write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False)+"\n")


def digest(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def top(p):
    return max(range(3), key=p.__getitem__)


def logit(p):
    p = min(max(float(p), 1e-12), 1-1e-12)
    return math.log(p/(1-p))


def state_values(row):
    """Only prior-day state inputs; trend missingness is explicit, never inferred from outcomes."""
    s, m = row["state"], row["market"]
    home, away = s["home"], s["away"]
    initial, final = m["initial"], m["final"]
    ei, ef = math.log(initial[0]/initial[2]), math.log(final[0]/final[2])
    adjusted = home["opponent_adjusted_xgd"]-away["opponent_adjusted_xgd"]
    same_line = [c["same_line_home_price_probability_change"] for c in m["paired_ah"]
                 if c["same_line_home_price_probability_change"] is not None]
    ahprice = math.fsum(same_line)/len(same_line) if same_line else 0.
    def trend(team, key):
        n = len(team["previous_ids"])
        if n < 3 or len(team["recent"]) < 3:
            return 0., 0.
        past = row["previous_games"][team["team_id"]]
        recent = team["recent"]
        reliability = min(n, len(recent))/(min(n, len(recent))+5)
        return (math.fsum(g[key] for g in recent)/len(recent)-
                math.fsum(g[key] for g in past)/len(past))*reliability, reliability
    ht, hr = trend(home, "xf")
    at, ar = trend(away, "xf")
    hd, _ = trend(home, "xa")
    ad, _ = trend(away, "xa")
    def venue(team):
        n = team["venue_n"]
        if not n:
            return team["xgd"]
        return (n*team["venue_xgd"]+5*team["xgd"])/(n+5)
    low = [int(g["gf"]+g["ga"] <= 2) for t in (home, away) for g in t["recent"]]
    direction_state = adjusted
    values = {
        "initial_edge": ei, "movement_edge": ef-ei,
        "asian_line_move": m["asian_home_support_line_change"],
        "asian_same_line_price_move": ahprice,
        "attack_edge": math.log(home["shrunk_adjusted_attack"]/away["shrunk_adjusted_attack"]),
        "defense_edge": math.log(away["shrunk_adjusted_defense"]/home["shrunk_adjusted_defense"]),
        "adjusted_xgd_edge": adjusted,
        "venue_edge": venue(home)-venue(away),
        "finishing_edge": (home["finishing_excess"]*home["recent_n"]/(home["recent_n"]+5)-
                           away["finishing_excess"]*away["recent_n"]/(away["recent_n"]+5)),
        "attack_trend_edge": ht-at, "defense_trend_edge": ad-hd,
        "trend_reliability": (hr+ar)/2,
        "movement_state_interaction": (ef-ei)*abs(direction_state),
        "pace_above_league": math.log(sum(s["pricing"]["lambda"])/(2*s["pricing"]["league_mu"])),
        "totals_move_state_interaction": m["totals_line_change"]*direction_state,
        "euro_asian_disagreement": (ef-ei) if (ef-ei)*m["asian_home_support_line_change"] < 0 else 0.,
        "totals_move": m["totals_line_change"],
        "rest_edge": (home["rest_days_league_only"]-away["rest_days_league_only"])/7,
        "low_score_rate": math.fsum(low)/len(low),
        "initial_final_draw_logit": logit(initial[1])-logit(final[1]),
        "state_draw_logit_residual": logit(s["pricing"]["probability"][1])-logit(row["base"][1]),
    }
    return values


def inputs(work):
    source = work/"market_state_pricing_diagnosis_2026-11-02"
    verification = read(source/"verification.json")
    if verification["status"] != "PASS_DESCRIPTIVE_AUDIT":
        raise ValueError("source_state_audit_required")
    for name, sha in read(source/"manifest.json")["files"].items():
        if digest(source/name) != sha:
            raise ValueError("source_state_hash_conflict:"+name)
    raw = read(source/"matches.json")
    facts = read(work/"fotmob_full_history_2026-11-02/facts.json")
    fact_index = {"fotmob:"+f["native_event_id"]: f for f in facts}
    rows = []
    for r in raw:
        previous = {}
        for side in ("home", "away"):
            team = r["state"][side]["team_id"]
            games = []
            for key in r["state"][side]["previous_ids"]:
                f = fact_index[key]
                if f["league"] != r["league"] or parse_time(f["kickoff"]).astimezone(
                        parse_time(r["date"]+"T00:00:00").tzinfo).date().isoformat() >= r["date"]:
                    raise ValueError("previous_window_cutoff_conflict")
                own = "home" if f["teams"]["home"]["team_id"] == team else "away"
                other = "away" if own == "home" else "home"
                games.append({"id": key, "xf": f["xg"][own], "xa": f["xg"][other]})
            previous[team] = games
        item = {k: r[k] for k in ("id", "league", "date", "kickoff", "goals", "label", "event", "match_id")}
        item.update({"base": r["baseline_probability"], "market": r["market"],
                     "state": r["state"], "previous_games": previous,
                     "weak": max(r["final_probability"]) <= .45
                             and abs(r["final_probability"][0]-r["final_probability"][2]) <= .10,
                     "admitted": r["market"]["capture_before_kickoff"],
                     "initial_final_switch": top(r["initial_probability"]) != top(r["final_probability"])})
        item["values"] = state_values(item)
        rows.append(item)
    rows.sort(key=lambda r: (r["league"], r["date"], r["id"]))
    paths = [source/n for n in ("matches.json", "summary.json", "manifest.json", "verification.json")]
    paths += [work/"fotmob_full_history_2026-11-02/facts.json", Path(__file__)]
    return rows, {str(p): digest(p) for p in paths}


def features(league, family):
    if family == "movement":
        return MOVEMENT
    if family == "state":
        return STATE
    if family == "joint_generic":
        return GENERIC
    return GENERIC+PROFILES[league]


def head(past, names, ridge, kind, alternate=False):
    eligible = [r for r in past if r["admitted"] and (kind == "draw" or r["label"] != 1)]
    ids = [r["id"] for r in eligible]
    if len([r for r in past if r["admitted"]]) < 20 or len(eligible) < (12 if kind == "direction" else 20):
        return {"trained": False, "training_ids": ids, "kind": kind, "reason": "coldstart"}
    raw = np.array([[r["values"][k] for k in names] for r in eligible])
    mean, std = raw.mean(0), raw.std(0)
    scale = np.where(std >= 1e-4, std, 1.)
    X = np.c_[np.ones(len(raw)), np.clip((raw-mean)/scale, -3., 3.)]
    offset = np.array([math.log(r["base"][0]/r["base"][2]) if kind == "direction"
                       else logit(r["base"][1]) for r in eligible])
    y = np.array([r["label"] == (0 if kind == "direction" else 1) for r in eligible], float)
    def objective(beta):
        z = offset+X@beta
        loss = np.mean(np.logaddexp(0, z)-y*z)+ridge/2*np.sum(beta*beta)
        gradient = X.T@(expit(z)-y)/len(y)+ridge*beta
        return float(loss), gradient
    options = {"gtol": 1e-9, "maxiter": 600}
    if not alternate:
        options["ftol"] = 1e-15
    result = minimize(objective, np.zeros(X.shape[1]), jac=True,
                      method="BFGS" if alternate else "L-BFGS-B", options=options)
    gradient = float(max(abs(objective(result.x)[1])))
    if gradient > 1e-6 or not np.isfinite(result.fun):
        raise ValueError("weak_state_head_not_converged:"+str(result.message))
    return {"trained": True, "training_ids": ids, "kind": kind, "names": names,
            "ridge": ridge, "mean": mean.tolist(), "scale": scale.tolist(),
            "beta": result.x.tolist(), "gradient_max": gradient, "objective": float(result.fun),
            "shrink": len(eligible)/(len(eligible)+40)}


def fit(past, league, spec, alternate=False):
    return {"direction": head(past, features(league, spec["family"]), spec["ridge"], "direction", alternate),
            "draw": head(past, DRAW, spec["ridge"], "draw", alternate)
                    if spec["family"] == "joint_twohead" else {"trained": False, "reason": "disabled"}}


def shift(row, model, cap):
    if not model["trained"]:
        return 0.
    x = [1.]+[min(max((row["values"][k]-m)/s, -3.), 3.)
               for k, m, s in zip(model["names"], model["mean"], model["scale"])]
    value = math.fsum(a*b for a, b in zip(x, model["beta"]))*model["shrink"]
    return min(max(value, -cap), cap)


def predict(row, model):
    if not row["admitted"]:
        return list(row["base"]), {"reason": "market_capture_after_kickoff", "direction_shift": 0., "draw_shift": 0.}
    if not row["weak"]:
        return list(row["base"]), {"reason": "outside_weak_mask", "direction_shift": 0., "draw_shift": 0.}
    if not model["direction"]["trained"]:
        return list(row["base"]), {"reason": "training_coldstart", "direction_shift": 0., "draw_shift": 0.}
    ds, ps = shift(row, model["direction"], .4), shift(row, model["draw"], .25)
    pd = float(expit(logit(row["base"][1])+ps)) if model["draw"]["trained"] else row["base"][1]
    cond = float(expit(math.log(row["base"][0]/row["base"][2])+ds))
    return [(1-pd)*cond, pd, (1-pd)*(1-cond)], {
        "reason": "weak_trained", "direction_shift": ds, "draw_shift": ps}


def metrics(rows, arm):
    if not rows:
        return {"rows": 0}
    p = [r["arms"][arm] for r in rows]
    labels = [r["label"] for r in rows]
    hits = sum(top(q) == y for q, y in zip(p, labels))
    return {"rows": len(rows), "hits": hits, "accuracy": hits/len(rows),
            "nll": math.fsum(-math.log(q[y]) for q, y in zip(p, labels))/len(rows),
            "brier": math.fsum(math.fsum((v-int(k == y))**2 for k, v in enumerate(q))
                               for q, y in zip(p, labels))/len(rows),
            "draw_hits": sum(top(q) == y == 1 for q, y in zip(p, labels)),
            "draw_false_positives": sum(top(q) == 1 and y != 1 for q, y in zip(p, labels))}


def choose(prior):
    prior = [r for r in prior if r["admitted"]]
    if len(prior) < 30 or sum(r["weak"] for r in prior) < 8:
        return "base", {"reason": "selector_support_insufficient", "prior_n": len(prior)}
    days = sorted({r["date"] for r in prior})
    middle = min(days[1:], key=lambda d: abs(sum(r["date"] < d for r in prior)-len(prior)/2))
    halves = [[r for r in prior if r["date"] < middle], [r for r in prior if r["date"] >= middle]]
    weak = [r for r in prior if r["weak"]]
    b, wb = metrics(prior, "base"), metrics(weak, "base")
    good = []
    for name in SPECS:
        m, wm = metrics(prior, name), metrics(weak, name)
        if (m["hits"] > b["hits"] and wm["hits"] >= wb["hits"]
                and m["nll"] <= b["nll"]+1e-12 and m["brier"] <= b["brier"]+1e-12
                and m["draw_false_positives"] <= b["draw_false_positives"]
                and all(metrics(h, name)["hits"] >= metrics(h, "base")["hits"] for h in halves)):
            good.append((m["nll"], m["brier"], name))
    return (min(good)[2], {"reason": "prior_OOF_qualified", "qualified": [g[2] for g in good]}) if good else (
        "base", {"reason": "prior_OOF_no_qualified_candidate", "qualified": []})


def evaluate(rows, alternate=False, poison=False):
    outputs, folds = [], []
    for league, day in sorted({(r["league"], r["date"]) for r in rows}):
        queue = copy.deepcopy(rows) if poison else rows
        if poison:
            for r in queue:
                if r["date"] >= day:
                    r["label"], r["goals"] = (r["label"]+1) % 3, [99, 0]
        past = [r for r in queue if r["league"] == league and r["date"] < day]
        models = {name: fit(past, league, spec, alternate) for name, spec in SPECS.items()}
        prior_oof = [r for r in outputs if r["league"] == league and r["date"] < day]
        selected, receipt = choose(prior_oof)
        targets = [r for r in rows if r["league"] == league and r["date"] == day]
        folds.append({"league": league, "date": day, "past_ids": [r["id"] for r in past],
                      "target_ids": [r["id"] for r in targets], "models": models,
                      "selected": selected, "selection_receipt": receipt,
                      "selector_prior_ids": [r["id"] for r in prior_oof if r["admitted"]]})
        for r in targets:
            arms, modes = {"base": r["base"]}, {}
            for name, model in models.items():
                arms[name], modes[name] = predict(r, model)
            arms["prequential_selected"] = list(arms[selected])
            outputs.append({k: r[k] for k in ("id", "league", "date", "event", "match_id",
                "label", "goals", "weak", "admitted", "initial_final_switch")} |
                {"arms": arms, "modes": modes, "selected": selected})
    return outputs, folds


def statistics(outputs):
    names = ("base", *SPECS, "prequential_selected")
    groups = {"full257": outputs, "admitted_market": [r for r in outputs if r["admitted"]],
              "weak_all": [r for r in outputs if r["weak"]],
              "weak_admitted": [r for r in outputs if r["weak"] and r["admitted"]],
              "switch_all": [r for r in outputs if r["initial_final_switch"]],
              "outside_weak": [r for r in outputs if not r["weak"]]}
    result = {g: {name: metrics(rows, name) for name in names} for g, rows in groups.items()}
    result["leagues"] = {league: {g: {name: metrics([r for r in rows if r["league"] == league], name)
                                      for name in names} for g, rows in groups.items()}
                         for league in sorted({r["league"] for r in outputs})}
    result["paired"] = {}
    for name in names[1:]:
        new = [r["id"] for r in outputs if top(r["arms"][name]) == r["label"] and top(r["arms"]["base"]) != r["label"]]
        lost = [r["id"] for r in outputs if top(r["arms"][name]) != r["label"] and top(r["arms"]["base"]) == r["label"]]
        changed = [r["id"] for r in outputs if top(r["arms"][name]) != top(r["arms"]["base"])]
        result["paired"][name] = {"new_hits": new, "lost_hits": lost, "changed_top1": changed,
            "mcnemar_exact_p": float(binomtest(len(new), len(new)+len(lost), .5).pvalue) if new or lost else 1.,
            "executed_targets": sum(r["modes"][name]["reason"] == "weak_trained" for r in outputs) if name in SPECS else
                                sum(r["selected"] != "base" for r in outputs)}
    return result


def run(work, out):
    if out.exists():
        raise ValueError("output_must_be_new")
    rows, hashes = inputs(work)
    out.mkdir()
    dump(out/"registration.json", POLICY | {"source_hashes": hashes})
    dump(out/"input_rows.json", rows)
    outputs, folds = evaluate(rows)
    dump(out/"predictions.json", outputs)
    dump(out/"folds.json", folds)
    dump(out/"summary.json", statistics(outputs))
    cutoff = (date.fromisoformat(max(r["date"] for r in rows))+timedelta(days=1)).isoformat()
    finals = {league: {"cutoff": cutoff, "research_only": True,
                      "models": {name: fit([r for r in rows if r["league"] == league], league, spec)
                                 for name, spec in SPECS.items()}}
              for league in sorted({r["league"] for r in rows})}
    dump(out/"latest_models.json", finals)
    print(json.dumps({"all": statistics(outputs)["full257"],
                      "paired": statistics(outputs)["paired"]}, ensure_ascii=False, indent=2))


def verify(work, out):
    registered = read(out/"registration.json")
    rows, hashes = inputs(work)
    if hashes != registered["source_hashes"] or read(out/"input_rows.json") != rows:
        raise ValueError("weak_state_frozen_inputs_changed")
    actual, folds = read(out/"predictions.json"), read(out/"folds.json")
    alternate, alt_folds = evaluate(rows, alternate=True)
    poison, poison_folds = evaluate(rows, poison=True)
    maximum = 0.
    trained, dependencies = 0, 0
    for fold, alt, corrupt in zip(folds, alt_folds, poison_folds):
        if fold != corrupt:
            raise ValueError("target_future_poison_changed_model")
        assert fold["selected"] == alt["selected"]
        expected_past = [r for r in rows if r["league"] == fold["league"] and r["date"] < fold["date"]]
        assert fold["past_ids"] == [r["id"] for r in expected_past]
        assert fold["target_ids"] == [r["id"] for r in rows if r["league"] == fold["league"] and r["date"] == fold["date"]]
        for name in SPECS:
            for kind in ("direction", "draw"):
                model = fold["models"][name][kind]
                if kind == "draw" and SPECS[name]["family"] != "joint_twohead":
                    continue
                expected = [r["id"] for r in expected_past if r["admitted"] and
                            (kind == "draw" or r["label"] != 1)]
                assert model["training_ids"] == expected
                dependencies += len(expected)
                if model["trained"]:
                    trained += 1
                    maximum = max(maximum, max(abs(a-b) for a, b in
                        zip(model["beta"], alt["models"][name][kind]["beta"])))
    for a, b, c in zip(actual, alternate, poison):
        assert a["id"] == b["id"] == c["id"]
        assert a == c
        for name in a["arms"]:
            maximum = max(maximum, max(abs(p-q) for p, q in zip(a["arms"][name], b["arms"][name])))
            assert top(a["arms"][name]) == top(b["arms"][name])
            assert abs(sum(a["arms"][name])-1) < 1e-12
            if not a["weak"] or not a["admitted"]:
                assert a["arms"][name] == a["arms"]["base"]
            if name in SPECS and SPECS[name]["family"] != "joint_twohead":
                assert a["arms"][name][1] == a["arms"]["base"][1]
    assert maximum < 1e-7
    assert statistics(actual) == read(out/"summary.json")
    # Independent basic scalar counts and NLL do not use the metric helper.
    for name, metric in read(out/"summary.json")["full257"].items():
        hits = sum(max(range(3), key=lambda k: r["arms"][name][k]) == r["label"] for r in actual)
        loss = sum(-math.log(r["arms"][name][r["label"]]) for r in actual)/len(actual)
        assert hits == metric["hits"] and abs(loss-metric["nll"]) < 1e-12
    raw = read(work/"fotmob_full_history_2026-11-02/facts.json")
    native = {"fotmob:"+f["native_event_id"]: f for f in raw}
    for r in rows:
        assert all(native[key]["league"] == r["league"] and
                   parse_time(native[key]["kickoff"]).astimezone(parse_time(
                       r["date"]+"T00:00:00").tzinfo).date().isoformat() < r["date"]
                   for key in r["state"]["denominator_ids"])
        # Raw trend recomputation uses every referenced event, not target outcomes.
        assert state_values(r) == r["values"]
    finals = read(out/"latest_models.json")
    for league, entry in finals.items():
        for name, spec in SPECS.items():
            assert fit([r for r in rows if r["league"] == league], league, spec) == entry["models"][name]
    verification = {"status": "PASS", "folds": len(folds), "actual_fitted_heads": trained,
        "training_dependency_checks": dependencies, "targets": len(rows),
        "weak_targets": sum(r["weak"] for r in rows),
        "feature_vectors_recomputed": len(rows), "nonweak_preserved": True,
        "after_kickoff_markets_excluded_from_training": True,
        "target_same_day_future_label_poison_checks": len(folds),
        "maximum_alternative_optimizer_error": maximum, "final_league_packages": len(finals),
        "production_activation": False,
        "feature_cutoff_source_audit": read(work/"market_state_pricing_diagnosis_2026-11-02/verification.json")}
    dump(out/"verification.json", verification)
    dump(out/"manifest.json", {"files": {p.name: digest(p) for p in sorted(out.iterdir())
                                        if p.is_file() and p.name != "manifest.json"}})
    print(json.dumps(verification, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    (verify if args.verify else run)(ROOT.parent, args.output)
