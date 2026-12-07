"""Fixed, label-blind cover rules on real D0 inputs; no production mutation."""
import argparse
import collections
import copy
import csv
from datetime import datetime
import hashlib
import json
import math
from pathlib import Path
import sys
from zoneinfo import ZoneInfo

import numpy as np

APP = Path(__file__).resolve().parents[2]
WORK = APP.parent
sys.path.insert(0, str(APP))
from domain.market_quality import assess_full_real_market
from domain.selection_policy import build_selection_policy, build_tail_audit, required_protection

SOURCE = WORK / "jingcai_official_research_20261106"
LABELS = ("主胜", "平局", "客胜")
LEAGUES = {"premier_league": "英超", "la_liga": "西甲", "serie_a": "意甲",
           "bundesliga": "德甲", "ligue_1": "法甲"}
ARMS = ("A1", "A2", "B1", "B2")


def read(path):
    return json.loads(Path(path).read_text())


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                    separators=(",", ":")).encode()).hexdigest()


def probability(prices):
    values = [float(p) for p in prices]
    if len(values) != 3 or not all(math.isfinite(p) and p > 1 for p in values):
        raise ValueError("invalid_real_quote")
    inv = [1/p for p in values]
    return [p/math.fsum(inv) for p in inv]


def quote_probabilities(row):
    groups = collections.defaultdict(set)
    official = {}
    for quote in row["quotes"]:
        name = quote["company"]
        values = tuple(quote["final"])
        probability(values)
        groups[name].add(values)
        official[name] = bool(quote["is_official_alias"])
    valid = [(name, next(iter(values))) for name, values in groups.items() if len(values) == 1]
    jc = [probability(values) for name, values in valid if official[name]]
    other = [probability(values) for name, values in valid if not official[name]]
    if len(jc) != 1 or len(other) < 3:
        raise ValueError("official_or_control_ambiguous_or_missing")
    c = [math.fsum(p[i] for p in other)/len(other) for i in range(3)]
    return jc[0], c


def score(p, j, c, b, d, arm, spec):
    eps = spec["epsilon"]
    u, v, w = [min(1-eps, max(eps, a[b]/(a[b]+a[d]))) for a in (p, j, c)]
    if arm == "A2":
        q = (1-spec["weight"])*u+spec["weight"]*v
    else:
        logit = lambda x: math.log(x/(1-x))
        z = logit(u)+spec["weight"]*(logit(v)-logit(w))
        q = 1/(1+math.exp(-z))
    return {"u": u, "v": v, "w": w, "q": q}


def select(inputs, baseline, arm, spec):
    """Accept only pre-match fields; labels are joined by the evaluator later."""
    if any(k in inputs for k in ("label", "goals", "actual", "result")):
        raise ValueError("target_label_in_selector")
    p, j, c, a = [inputs[k] for k in ("p", "j", "c", "primary")]
    original = list(baseline)
    out = {"selections": original, "trigger": False, "reason": "unchanged",
           "score": None}
    if arm.startswith("B"):
        if inputs["league"] != "la_liga":
            return out | {"reason": "other_league"}
        if a == 1 or 1 in original:
            return out | {"reason": "existing_draw_preserved"}
        line, total = inputs["asian_line"], inputs["totals_line"]
        if line is None or total is None:
            return out | {"reason": "missing_numeric_market"}
        if not (p[1] >= spec["B1_model_draw_minimum"]
                and abs(line) <= spec["B1_absolute_asian_line_maximum"]
                and total <= spec["B1_totals_line_maximum"]):
            return out | {"reason": "scenario_not_triggered"}
        b, d = 1, next(i for i in original if i != a)
        calculated = score(p, j, c, b, d, "A1", spec)
        q = calculated["u"] if arm == "B2" else calculated["q"]
        if q < spec["B1_conditional_draw_score_minimum"]:
            return out | {"reason": "conditional_draw_below_threshold", "score": calculated}
        selected = [a, 1]
    else:
        b, d = [i for i in range(3) if i != a]
        calculated = score(p, j, c, b, d, arm, spec)
        q = calculated["q"]
        selected = original if q == .5 else [a, b if q > .5 else d]
    return {"selections": selected, "trigger": True,
            "reason": "swap" if set(selected) != set(original) else "same_second",
            "score": calculated}


def numeric(snapshot):
    def number(v):
        try:
            n = float(v)
            return n if math.isfinite(n) else None
        except (TypeError, ValueError):
            return None
    return number(snapshot["亚值"]["final"].get("handicap_value")), number(
        snapshot["大小球"]["final"].get("line"))


def policy_diagnostic(pre, snapshot):
    """Current policy recomputation, explicitly not an original historical policy."""
    result = {"league_name": LEAGUES[pre["league"]], "league_code": pre["league"],
              "market_snapshot": copy.deepcopy(snapshot),
              "final_probabilities": dict(zip(("home_win", "draw", "away_win"), pre["p"]))}
    policy = build_selection_policy(result)
    original = [LABELS.index(x) for x in policy["selections"]]
    mandatory = set(required_protection(result, policy["primary"], policy["secondary"]))
    if policy["scenario"] == "draw_protection":
        mandatory.add("平局")
    # The policy itself explicitly forces its secondary below .45.
    if policy["top_probability"] < .45:
        mandatory.add(policy["secondary"])
    return result, policy, original, {LABELS.index(x) for x in mandatory}


def constrained(pre, proposed, result, policy, original, mandatory):
    record = copy.deepcopy(proposed)
    record["shadow_selections"] = record["selections"]
    record["policy_eligible"] = (len(original) == 2 and policy["action"] not in
                                 ("avoid", "blocked", "insufficient_probabilities")
                                 and mandatory.issubset({pre["primary"]}))
    reason = None
    if not record["policy_eligible"]:
        reason = "original_second_mandatory_or_no_replaceable_double"
    elif not mandatory.issubset(record["selections"]) or len(record["selections"]) != len(original):
        reason = "mandatory_or_budget_conflict"
    elif not build_tail_audit(result, [LABELS[i] for i in record["selections"]])[
            "mandatory_covers_passed"]:
        reason = "original_probability_omission_gate"
    if reason:
        record.update(selections=original, rejected_reason=reason)
    else:
        record["rejected_reason"] = None
    return record


def stats(rows, arm, layer, seed):
    delta, dates = [], []
    gain = loss = swaps = baseline = candidate = actual_draws = covered_draws = base_draws = 0
    for r in rows:
        a = r[layer]["baseline"]
        b = r[layer][arm]["selections"]
        y = r["label"]
        before, after = y in a, y in b
        baseline += before
        candidate += after
        gain += after and not before
        loss += before and not after
        swaps += set(a) != set(b)
        delta.append(int(after)-int(before))
        dates.append(r["date"])
        actual_draws += y == 1
        covered_draws += y == 1 and 1 in b
        base_draws += y == 1 and 1 in a
    n = len(rows)
    if not n:
        return {"n": 0, "status": "no_eligible_rows"}
    groups = collections.defaultdict(list)
    for d, change in zip(dates, delta):
        groups[d].append(change)
    totals = np.array([sum(v) for v in groups.values()], dtype=float)
    counts = np.array([len(v) for v in groups.values()], dtype=float)
    rng = np.random.default_rng(seed)
    indexes = rng.integers(0, len(totals), size=(10000, len(totals)))
    sample = totals[indexes].sum(axis=1)/counts[indexes].sum(axis=1)
    lo, hi = np.quantile(sample, [.025, .975])
    nonzero = totals[totals != 0]
    observed = abs(totals.sum())
    if len(nonzero) <= 20:
        values = np.array([0.])
        for v in nonzero:
            values = np.concatenate((values-v, values+v))
        pvalue = float((np.abs(values) >= observed-1e-12).mean())
        method = "exact_date_sign_permutation"
    else:
        signed = rng.choice((-1, 1), size=(10000, len(nonzero)))
        pvalue = float((1+(np.abs(signed@nonzero) >= observed-1e-12).sum())/10001)
        method = "monte_carlo_date_sign_permutation"
    return {"n": n, "dates": len(groups), "baseline_covered": int(baseline),
            "candidate_covered": int(candidate), "gain": int(gain), "loss": int(loss),
            "swaps": int(swaps), "coverage_delta": (candidate-baseline)/n,
            "date_bootstrap_95": [float(lo), float(hi)], "date_sign_p": pvalue,
            "test_method": method, "actual_draws": int(actual_draws),
            "baseline_draw_covered": int(base_draws), "candidate_draw_covered": int(covered_draws)}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    out = Path(args.output).resolve()
    if out.exists():
        raise ValueError("output_must_be_new")
    if not out.parent.is_dir():
        raise ValueError("output_parent_missing")
    paths = [SOURCE/"second_option_laliga_validation_plan.md",
             SOURCE/"second_option_laliga_validation_manifest.json",
             SOURCE/"model_research_opportunities.json",
             SOURCE/"historical_official_matches.json",
             WORK/"league_data_routes_verified_2026-11-02/predictions.json",
             WORK/"fotmob_market_score_verified_2026-11-02/training_rows.json",
             APP/"domain/selection_policy.py", APP/"domain/market_quality.py",
             Path(__file__)]
    hashes = {str(p): sha(p) for p in paths}
    manifest = read(paths[1])
    prior, history, model, training = [read(p) for p in paths[2:6]]
    h = {r["id"]: r for r in history}
    m = {r["id"]: r for r in model}
    t = {r["id"]: r for r in training}
    records, audit = [], collections.Counter()
    for r in prior["rows"]:
        ident = r["id"]
        old, target, measured = h[ident], t[ident], m[ident]
        assert all(r[k] == old[k] == target[k] == measured[k] for k in ("id","league","date","label"))
        assert all(old[k] == target[k] for k in ("home_id","away_id","kickoff"))
        assert old["eligible_for_walkforward"] and not old["live_prematch_freeze_proven"]
        assert target["maximum_dependency_date"] < target["date"]
        snapshot = target["market_snapshot"]
        assert assess_full_real_market(snapshot)["passed"]
        p = list(measured["arms"]["recommended"])
        assert max(abs(a-b) for a,b in zip(p, r["arms"]["recipe143_oof"])) < 1e-12
        j, c = quote_probabilities(old)
        assert max(abs(a-b) for a,b in zip(j, old["official_probability"])) < 1e-12
        assert max(abs(a-b) for a,b in zip(c, old["market_probability"])) < 1e-12
        a = max(range(3), key=p.__getitem__)
        original = sorted(range(3), key=p.__getitem__, reverse=True)[:2]
        line, total = numeric(snapshot)
        pre = {"id":ident,"league":r["league"],"date":r["date"],"p":p,"j":j,"c":c,
               "primary":a,"asian_line":line,"totals_line":total}
        frozen_hash = digest(pre)
        raw = {arm:select(pre, original, arm, manifest["formula"]) for arm in ARMS}
        result, policy, selected, mandatory = policy_diagnostic(pre, snapshot)
        proposals = {arm:select(pre, selected, arm, manifest["formula"]) for arm in ARMS
                     if len(selected) == 2}
        policy_arms = {arm:constrained(pre, proposals[arm], result, policy, selected, mandatory)
                       if arm in proposals else {
                           "selections": selected, "shadow_selections": selected,
                           "trigger":False,"policy_eligible":False,"reason":"not_double",
                           "rejected_reason":"original_not_double"} for arm in ARMS}
        # Freeze the label-blind output before evaluation reads the target label.
        assert digest(pre) == frozen_hash
        for arm in ARMS:
            assert len(raw[arm]["selections"]) == 2 and a in raw[arm]["selections"]
            assert len(policy_arms[arm]["selections"]) == len(selected)
            assert mandatory.issubset(policy_arms[arm]["selections"])
            audit[policy_arms[arm]["rejected_reason"] or "policy_passed"] += 1
        records.append({"id":ident,"date":r["date"],"league":r["league"],"event":r["event"],
                        "prematch_inputs":pre,"selector_input_sha256":frozen_hash,
                        "label":r["label"],"historical_original_selection_policy_available":False,
                        "mechanism":{"baseline":original,**raw},
                        "reconstructed_current_policy":{"baseline":selected,"policy":policy,
                                                        "mandatory":sorted(mandatory),**policy_arms}})
    assert len(records) == len({r["id"] for r in records}) == 215
    queue_hash = hashlib.sha256(json.dumps(sorted(
        (r["id"],r["league"],r["date"],r["label"]) for r in records)).encode()).hexdigest()
    assert queue_hash == manifest["development_queue_sha256"]
    grouped = {"all": records} | {name:[r for r in records if r["league"] == name] for name in LEAGUES}
    measurements = {}
    for layer in ("mechanism","reconstructed_current_policy"):
        measurements[layer] = {name:{arm:stats(queue, arm, layer, manifest["acceptance"]["seed"])
                                      for arm in ARMS} for name,queue in grouped.items()}
    # B-specific scope excludes pre-existing draw protection, before trigger testing.
    scope = [r for r in records if r["league"] == "la_liga"
             and r["prematch_inputs"]["primary"] != 1 and 1 not in r["mechanism"]["baseline"]]
    measurements["B_mechanism_scope"] = {a:stats(scope,a,"mechanism",20261106) for a in ("B1","B2")}
    eligible = [r for r in records if r["reconstructed_current_policy"]["A1"]["policy_eligible"]]
    measurements["policy_replaceable_scope"] = {name:{a:stats(
        [r for r in eligible if r["league"] == name],a,"reconstructed_current_policy",20261106)
        for a in ARMS} for name in ("all",*LEAGUES) if name != "all"}
    measurements["policy_replaceable_scope"]["all"] = {
        a:stats(eligible,a,"reconstructed_current_policy",20261106) for a in ARMS}
    test_keys = [("premier_league","A1"),("la_liga","A1"),("la_liga","B1")]
    ps = [measurements["mechanism"][league][arm]["date_sign_p"] for league,arm in test_keys]
    running = 0
    for rank,i in enumerate(sorted(range(3),key=lambda i:ps[i])):
        running = max(running,min(1,(3-rank)*ps[i]))
        league,arm = test_keys[i]
        measurements["mechanism"][league][arm]["development_holm_p"] = running
    freeze_root = APP/".okooo-scraper/runtime/prematch_freeze"
    freezes = []
    for path in sorted(freeze_root.glob("*/*.json")):
        value = read(path)
        freezes.append({"path":str(path),"sha256":sha(path),"frozen_at":value.get("frozen_at"),
                        "has_probabilities":bool(value.get("probabilities")),
                        "has_original_selection_policy":isinstance(value.get("selection_policy"),dict),
                        "prediction_status":value.get("prediction_status"),
                        "evaluable_D1":False,
                        "reason":"predates_protocol_and_missing_complete_original_execution"})
    code_config = [APP/"daily_auto_predict.py", APP/"domain/prematch_freeze.py"]
    registration = datetime.now(ZoneInfo("Asia/Shanghai")).isoformat()
    protocol_lock = {"schema":"second_option_laliga_protocol_lock_v1",
                     "registered_at":registration,"experiment_started_at":None,
                     "status":"development_executed_prospective_capture_not_ready",
                     "locked_sources":hashes | {str(p):sha(p) for p in code_config},
                     "D1_requirements":["actual_T30_freeze","full_final_probabilities",
                                        "original_selection_policy_and_mandatory_set"],
                     "scheduler_default_window_minutes":[50,60],
                     "existing_freezes":freezes,"eligible_forward_records":0,
                     "automatic_collection_enabled":False,
                     "production_changes":False}
    summary = {"schema":"second_option_laliga_D0_results_v1",
               "evidence":"posthoc_development_not_independent_acceptance",
               "queue_n":215,"source_sha256":hashes,"queue_sha256":queue_hash,
               "measurements":measurements,"policy_reasons":dict(audit),
               "prospective_status":protocol_lock["status"],
               "evaluable_D1":0,"production_qualified":False,
               "parameters_fitted_or_searched":False}
    assert hashes == {str(p):sha(p) for p in paths}
    out.mkdir()
    for name,value in (("results.json",summary),("protocol_lock.json",protocol_lock),
                       ("eligibility_audit.json",{
                           "historical_source_rows":len(history),"eligible_before_ties":217,
                           "official_tie_exclusions":prior["unique_top1_exclusions"],
                           "development_n":215,"historical_original_policy_missing":215,
                           "reconstructed_policy_replaceable_n":len(eligible),
                           "B_mechanism_scope_n":len(scope),"existing_freezes":freezes}),
                       ("development_records.json",records)):
        (out/name).write_text(json.dumps(value,ensure_ascii=False,indent=2)+"\n")
    with (out/"paired_outcomes.csv").open("w",newline="",encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        writer.writerow(["id","date","league","event","actual","layer","arm","baseline",
                         "candidate","swapped","gain","loss","trigger","reason","rejected_reason"])
        for r in records:
            for layer in ("mechanism","reconstructed_current_policy"):
                for arm in ARMS:
                    baseline = r[layer]["baseline"]
                    item = r[layer][arm]
                    candidate = item["selections"]
                    before,after = r["label"] in baseline,r["label"] in candidate
                    writer.writerow([r["id"],r["date"],r["league"],r["event"],LABELS[r["label"]],
                                     layer,arm,"/".join(LABELS[i] for i in baseline),
                                     "/".join(LABELS[i] for i in candidate),
                                     int(set(baseline)!=set(candidate)),int(after and not before),
                                     int(before and not after),item["trigger"],item["reason"],
                                     item.get("rejected_reason")])
    print(json.dumps({"output":str(out),"measurements":measurements,
                      "policy_replaceable_n":len(eligible),"B_scope":len(scope),
                      "prospective":protocol_lock["status"]},ensure_ascii=False,indent=2))


if __name__ == "__main__":
    main()
