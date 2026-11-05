"""旧季固定分桶、联赛独立前序平局分型训练与八组固定对照。"""
import argparse
import copy
import hashlib
import json
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import numpy as np
from scipy.special import softmax, logsumexp
from scripts.research.research_draw_pattern_changes import matches
from scripts.research.research_draw_pattern_head import objective as binary_objective, fit as binary_fit
from scripts.research.research_draw_subtype_features import BASE, ARM, LEAGUES
from scripts.research.research_draw_one_one_diagnosis import auc
from scripts.research.research_incumbent_residual import save, stats, changes

SPECS = {f"{mode}_ridge{ridge}": (mode, ridge) for ridge in (3., 12.)
         for mode in ("augmented_half", "subtype_half", "subtype_full", "one_one_replace_half")}
POLICY = {
    "specs": SPECS, "same_beijing_day_exclusive": True, "same_league": True,
    "season_weight": {"2025": .25, "2026": 1.}, "intercept_penalty": 12.,
    "delta_clip": .7, "old_rules": "complete_rows_early_late_total_draw_union_one_one",
    "classes": ["non_draw", "0:0", "1:1", "2:2+"],
    "subtype_offset": "real_market_draw_times_prior_recent_poisson_conditional_draw_shares",
    "existing_top1_draw": "keep_original_probabilities_including_original_false_alarms",
    "missing_market": "no_training_target_returns_baseline_separate_256_complete_metrics",
    "conditional_home_away": "unchanged",
    "previously_inspected_cohort": True, "untouched_holdout": False,
    "production_activation": False,
}


def complete(r):
    return all(math.isfinite(r["market_features"][k]) for k in [0, 1, 2, 6, 8])


def category(r):
    if r["label"] != 1:
        return 0
    return 1 if r["goals"][0] == 0 else 2 if r["goals"][0] == 1 else 3


def shares(r):
    h, a = r["change_features"][52:54]
    assert min(h, a) > 0 and all(math.isfinite(v) for v in (h, a))
    terms = [1.]
    for k in range(1, 80):
        terms.append(terms[-1]*h*a/(k*k))
    total = math.fsum(terms)
    return [terms[0]/total, terms[1]/total, math.fsum(terms[2:])/total]


def prior(r):
    d = r["arms"]["market"][1]
    return [1-d, *[d*s for s in shares(r)]]


def union_rules(d, fi):
    early = [fi[i] for i in d["early_ids"] if complete(fi[i])]
    late = [fi[i] for i in d["validation_ids"] if complete(fi[i])]
    rules, audit = [], []
    for q in d["rules"]:
        segments = []
        for rows in (early, late):
            hit = [r for r in rows if matches(r, q)]
            segments.append({"n": len(hit), "draws": sum(r["label"] == 1 for r in hit),
                             "one_one": sum(category(r) == 2 for r in hit),
                             "market": math.fsum(r["arms"]["market"][1] for r in hit)})
        support = segments[0]["n"] >= 15 and segments[1]["n"] >= 10
        draw_ok = support and all(s["draws"]/s["n"] > max(
            sum(r["label"] == 1 for r in rows)/len(rows), s["market"]/s["n"])
                                  for s, rows in zip(segments, (early, late)))
        one_ok = support and all(s["one_one"] >= 3 and s["one_one"]/s["n"] >
                                  sum(category(r) == 2 for r in rows)/len(rows)
                                 for s, rows in zip(segments, (early, late)))
        audit.append({"name": q["name"], "draw_eligible": draw_ok, "one_one_eligible": one_ok,
                      "early": segments[0], "validation": segments[1]})
        if draw_ok or one_ok:
            rules.append(q)
    return rules, audit


def multi_objective(beta, X, y, w, offsets, penalty):
    z = offsets + X @ beta.T
    full = np.c_[np.zeros(len(X)), z]
    q = softmax(full, axis=1)[:, 1:]
    loss = float(np.sum(w*(logsumexp(full, axis=1)-np.sum(y*z, axis=1)))
                 + .5*np.sum(penalty[None, :]*beta**2))
    grad = (X.T @ (w[:, None]*(q-y))).T + penalty[None, :]*beta
    return loss, grad, q


def multi_fit(past, rules, ridge):
    X = np.array([[1.]+[float(matches(r, q)) for q in rules] for r in past])
    y = np.eye(4)[[category(r) for r in past]][:, 1:]
    w = np.array([.25 if r["season"] == "2025" else 1. for r in past])
    priors = np.array([prior(r) for r in past])
    offsets = np.log(priors[:, 1:]/priors[:, :1])
    penalty = np.r_[12., np.full(len(rules), ridge)]
    args = X, y, w, offsets, penalty
    beta = np.zeros((3, X.shape[1]))
    for _ in range(80):
        loss, grad, q = multi_objective(beta, *args)
        if np.max(np.abs(grad)) < 1e-7:
            break
        blocks = []
        for k in range(3):
            line = []
            for j in range(3):
                weight = w*q[:, k]*((1 if k == j else 0)-q[:, j])
                block = X.T@(weight[:, None]*X)
                if j == k:
                    block += np.diag(penalty)
                line.append(block)
            blocks.append(line)
        hessian = np.block(blocks)
        step = np.linalg.solve(hessian, grad.ravel()).reshape(beta.shape)
        scale = 1.
        for _ in range(40):
            candidate = beta-scale*step
            if multi_objective(candidate, *args)[0] <= loss+1e-12:
                break
            scale *= .5
        beta = candidate
    assert np.max(np.abs(multi_objective(beta, *args)[1])) < 1e-6
    return {"beta": beta.tolist()}, args


def predict(r, rules, model, mode):
    b = r["baseline"]
    if not complete(r) or int(np.argmax(b)) == 1:
        return b
    x = np.array([1.]+[float(matches(r, q)) for q in rules])
    if mode == "augmented_half":
        delta = float(np.clip(x@np.array(model["beta"]), -.7, .7))
        m = r["arms"]["market"][1]
        odds = m/(1-m)*math.exp(delta)
        d = .5*b[1]+.5*odds/(1+odds)
    else:
        delta = np.clip(np.array(model["beta"])@x, -.7, .7)
        p = np.array(prior(r))
        q = softmax(np.log(p)+np.r_[0., delta])
        if mode == "one_one_replace_half":
            s = shares(r)
            # 保留非平、0:0、高比分平的基准质量，只混合1:1分型后统一归一化。
            b11 = b[1]*s[1]
            new11 = .5*b11+.5*q[2]
            norm = 1-b11+new11
            d = (b[1]-b11+new11)/norm
        else:
            blend = .5 if mode == "subtype_half" else 1.
            d = (1-blend)*b[1]+blend*(1-q[0])
    return [(1-d)*b[0]/(b[0]+b[2]), float(d), (1-d)*b[2]/(b[0]+b[2])]


def scalar_predict(r, rules, model, mode):
    b = r["baseline"]
    if not complete(r) or max(range(3), key=lambda k: b[k]) == 1:
        return b
    x = [1.]+[float(matches(r, q)) for q in rules]
    if mode == "augmented_half":
        delta = max(-.7, min(.7, math.fsum(v*a for v, a in zip(model["beta"], x))))
        m = r["arms"]["market"][1]
        odd = m/(1-m)*math.exp(delta)
        d = .5*b[1]+.5*odd/(1+odd)
    else:
        delta = [max(-.7, min(.7, math.fsum(v*a for v, a in zip(beta, x))))
                 for beta in model["beta"]]
        pri = prior(r)
        masses = [pri[0]]+[p*math.exp(t) for p, t in zip(pri[1:], delta)]
        q = [v/math.fsum(masses) for v in masses]
        if mode == "one_one_replace_half":
            old = b[1]*shares(r)[1]
            new = .5*old+.5*q[2]
            d = (b[1]-old+new)/(1-old+new)
        else:
            blend = .5 if mode == "subtype_half" else 1.
            d = (1-blend)*b[1]+blend*(1-q[0])
    return [(1-d)*b[0]/(b[0]+b[2]), d, (1-d)*b[2]/(b[0]+b[2])]


def metrics(rows, arm):
    s = stats(rows, arm)
    p = [r["arms"][arm][1] for r in rows if r["goals"] == [1, 1]]
    n = [r["arms"][arm][1] for r in rows if r["label"] != 1]
    s["one_one_auc"] = auc(p, n)
    s["one_one_hits"] = int(sum(r["goals"] == [1, 1] and
                              np.argmax(r["arms"][arm]) == 1 for r in rows))
    s["one_one_n"] = len(p)
    return s


def execute(work, verify):
    out = work/"draw_subtype_optimization_2026-11-01"
    files = [work/"change_direction_round139_2026-11-01/features.json",
             work/"change_direction_round39_2026-10-31/features.json",
             work/"change_direction_round139_2026-11-01/predictions.json",
             work/"draw_pattern_changes_2026-11-01/discovery.json",
             work/"draw_pattern_head_final_2026-11-01/predictions.json", Path(__file__),
             ROOT/"scripts/research/research_draw_pattern_head.py",
             ROOT/"scripts/research/research_draw_pattern_changes.py",
             ROOT/"scripts/research/research_draw_one_one_diagnosis.py",
             work/"draw_subtype_optimization_method_2026-11-01.md"]
    hashes = {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in files}
    raw, market, original, discovery, previous = [json.loads(p.read_text()) for p in files[:5]]
    mi, pi = {r["id"]: r for r in market}, {r["id"]: r for r in previous}
    fi = {}
    for r in raw:
        m = mi[r["id"]]
        assert all(r[k] == m[k] for k in ("id", "date", "league", "label", "season", "goals"))
        fi[r["id"]] = {**r, "market_features": m["market_features"]}
    targets = []
    for r in original:
        f = fi[r["id"]]
        assert all(r[k] == f[k] for k in ("date", "league", "label", "goals"))
        targets.append({**f, "baseline": r["arms"][BASE]})
    assert len(targets) == len({r["id"] for r in targets}) == 258
    rules, discovery_audit = {}, {}
    for l, d in discovery.items():
        assert max(fi[i]["date"] for i in d["early_ids"]+d["validation_ids"]) < min(
            r["date"] for r in targets)
        rules[l], discovery_audit[l] = union_rules(d, fi)
    if verify:
        assert hashes == json.loads((out/"source_hashes.json").read_text())
        saved = json.loads((out/"predictions.json").read_text())
        old_folds = json.loads((out/"folds.json").read_text())
    else:
        assert out.parent.is_dir()
        if out.exists():
            assert out.is_dir() and {p.name for p in out.iterdir()} <= {
                "source_hashes.json", "policy.json", "discovery_audit.json",
                "predictions.json", "folds.json", "summary.json", "verification.json"}
        else:
            out.mkdir()
        save(out/"source_hashes.json", hashes)
        save(out/"policy.json", POLICY)
        save(out/"discovery_audit.json", discovery_audit)
    checks = {"prior_relationships": 0, "target_mutations": 0, "scalar_predictions": 0,
              "gradient_coordinates": 0, "scalar_metric_groups": 0}
    rows, folds, probed = [], [], set()
    for day in sorted({r["date"] for r in targets}):
        for l in sorted({r["league"] for r in targets if r["date"] == day}):
            past = [r for r in fi.values() if r["league"] == l and r["date"] < day and complete(r)]
            today = [r for r in targets if r["league"] == l and r["date"] == day]
            assert len(past) >= 30 and len({category(r) for r in past}) == 4
            checks["prior_relationships"] += len(past)
            fold = {"date": day, "league": l, "training_ids": [r["id"] for r in past],
                    "target_ids": [r["id"] for r in today],
                    "rule_names": [q["name"] for q in rules[l]], "models": {}}
            models = {}
            for ridge in (3., 12.):
                bm, ba = binary_fit(past, rules[l], ridge)
                mm, ma = multi_fit(past, rules[l], ridge)
                models[ridge] = {"binary": bm, "multi": mm}
                fold["models"][str(ridge)] = models[ridge]
                if verify and (l, ridge) not in probed:
                    for args, beta, func in [
                            (ba, np.linspace(-.01, .01, len(bm["beta"])), binary_objective),
                            (ma, np.linspace(-.01, .01, np.size(mm["beta"])).reshape(
                                np.shape(mm["beta"])), multi_objective)]:
                        grad = func(beta, *args)[1].ravel()
                        for k in range(beta.size):
                            hi, lo = beta.copy(), beta.copy()
                            hi.flat[k] += 1e-5
                            lo.flat[k] -= 1e-5
                            error = abs((func(hi, *args)[0]-func(lo, *args)[0])/2e-5-grad[k])
                            assert error < 1e-6
                            checks["gradient_coordinates"] += 1
                    probed.add((l, ridge))
            if verify:
                assert fold == old_folds[len(folds)]
            folds.append(fold)
            for r in today:
                arms = {BASE: r["baseline"], "previous_draw_head": pi[r["id"]]["arms"][ARM]}
                for name, (mode, ridge) in SPECS.items():
                    model = models[ridge]["binary" if mode == "augmented_half" else "multi"]
                    p = predict(r, rules[l], model, mode)
                    if verify:
                        dirty = copy.deepcopy(r)
                        dirty.update(label=2, goals=[999, 998], xg=[999., 998.],
                                     process_statistics=[[999.]*8]*2)
                        assert p == predict(dirty, rules[l], model, mode)
                        assert max(abs(a-b) for a, b in zip(
                            p, scalar_predict(r, rules[l], model, mode))) < 1e-12
                        checks["target_mutations"] += 1
                        checks["scalar_predictions"] += 1
                    assert min(p) > 0 and abs(sum(p)-1) < 1e-12
                    assert abs(p[0]/p[2]-r["baseline"][0]/r["baseline"][2]) < 1e-12
                    arms[name] = p
                rows.append({**{k: r[k] for k in ("id", "date", "league", "label", "goals",
                                                  "home", "away")}, "complete": complete(r), "arms": arms})
        print(day, len(rows), "verified" if verify else "subtype fitted", flush=True)
    names = list(rows[0]["arms"])
    summary = {"overall": {n: metrics(rows, n) for n in names},
               "complete_256": {n: metrics([r for r in rows if r["complete"]], n) for n in names},
               "by_league": {l: {n: metrics([r for r in rows if r["league"] == l], n)
                                  for n in names} for l in LEAGUES},
               "changes": {n: changes(rows, n) for n in names}}
    summary["qualification"] = {}
    b = summary["overall"][BASE]
    for n in SPECS:
        s = summary["overall"][n]
        summary["qualification"][n] = {
            "accuracy_not_lower": s["hits"] >= b["hits"], "draw_hits_increased": s["draw_hits"] > b["draw_hits"],
            "false_alarms_not_higher": s["draw_false_alarms"] <= b["draw_false_alarms"],
            "nll_not_worse": s["nll"] <= b["nll"], "brier_not_worse": s["brier"] <= b["brier"],
            "one_one_hits_increased": s["one_one_hits"] > b["one_one_hits"],
            "one_one_auc_not_worse": s["one_one_auc"] >= b["one_one_auc"],
            "three_leagues_quality_improved": sum(
                summary["by_league"][l][n]["nll"] <= summary["by_league"][l][BASE]["nll"]
                and summary["by_league"][l][n]["brier"] <= summary["by_league"][l][BASE]["brier"]
                for l in LEAGUES) >= 3}
    if verify:
        assert rows == saved and summary == json.loads((out/"summary.json").read_text())
        assert discovery_audit == json.loads((out/"discovery_audit.json").read_text())
        for pool in [rows, [r for r in rows if r["complete"]]]:
            for n in names:
                s = metrics(pool, n)
                nll = math.fsum(-math.log(r["arms"][n][r["label"]]) for r in pool)/len(pool)
                brier = math.fsum(math.fsum((r["arms"][n][k]-int(r["label"] == k))**2
                                           for k in range(3)) for r in pool)/len(pool)
                assert abs(nll-s["nll"]) < 1e-12 and abs(brier-s["brier"]) < 1e-12
                checks["scalar_metric_groups"] += 1
        save(out/"verification.json", {"status": "PASS", **checks})
    else:
        save(out/"predictions.json", rows)
        save(out/"folds.json", folds)
        save(out/"summary.json", summary)
    print(json.dumps(summary["overall"], ensure_ascii=False), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", type=Path, default=ROOT.parent)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    execute(args.work.resolve(), args.verify)
