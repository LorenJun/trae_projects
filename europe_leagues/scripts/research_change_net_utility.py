"""完整更早OOF直接学习六候选的净命中收益，含双方均错的零收益。"""
import argparse
import copy
import hashlib
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scipy.optimize import brentq
from sklearn.preprocessing import StandardScaler
from scripts.research_change_expanded_oof_error import vector, NAMES
from scripts.research_change_group_information import prepare_inputs, weights
from scripts.research_change_three_seasons import load, save
from scripts.research_change_direction import summarize

SPECS = {f"net_{scope}_{kind}": [scope, kind]
         for scope in ("all", "current") for kind in ("linear3", "kernel_df10")}
POLICY = {
    "league_independent": True, "same_beijing_day_exclusive": True,
    "full_target_denominator": 258, "available_historical_oof": 1433,
    "candidate_names": NAMES, "vector_dimension": 54, "specs": SPECS,
    "reward": "candidate_correct_minus_baseline_correct_including_both_wrong_zero",
    "training_rows": "all_eligible_prior_rows_no_decisive_pair_filter",
    "old_baseline": "actual_market", "current_baseline": "actual_round94_OOF",
    "all_scope_old_weight": .25, "current_weight": 1.,
    "minimum_prior_rows": 20, "cold_start": "retain_baseline_count_all_targets",
    "linear_ridge": 3., "kernel_effective_df": 10.,
    "kernel_width": "median_positive_prior_squared_distance_no_labels",
    "intercept": "unpenalized_prior_weighted_reward_mean",
    "replacement_threshold": .02, "choice": "largest_predicted_net_reward_else_baseline",
    "probability": "retain_selected_original_probability",
    "scope": "previously_inspected_historical_research",
    "untouched_holdout": False, "production_activation": False,
}


def rewards(rows):
    return np.array([[int(np.argmax(r["arms"][n]) == r["label"])-
                      int(np.argmax(r["baseline"]) == r["label"]) for n in NAMES] for r in rows])


def distance(x, t):
    return np.maximum(((t[:, None, :]-x[None, :, :])**2).mean(axis=2), 0)


def fit(past, targets, kind):
    if len(past) < 20:
        return np.zeros((len(targets), 6)), {"learned": False}, None
    w = weights(past)
    wn = w/w.sum()
    scaler = StandardScaler().fit([vector(r) for r in past], sample_weight=w)
    x = scaler.transform([vector(r) for r in past])
    t = scaler.transform([vector(r) for r in targets])
    y = rewards(past)
    mean = wn@y
    centered_y = y-mean
    if kind == "linear3":
        prior_mean = wn@x
        xc, tc = x-prior_mean, t-prior_mean
        matrix = xc.T@(wn[:, None]*xc)+3*np.eye(54)
        rhs = xc.T@(wn[:, None]*centered_y)
        beta = np.linalg.solve(matrix, rhs)
        scores = mean+tc@beta
        info = (scaler, x, t, wn, y, mean, matrix, rhs, beta, prior_mean)
        meta = {"learned": True, "ridge": 3.}
    else:
        d = distance(x, x)
        positive = d[np.triu_indices(len(x), 1)]
        width = float(np.median(positive[positive > 1e-12]))
        gram = np.exp(-d/width)
        means, grand = gram@wn, float(wn@gram@wn)
        centered = gram-means[:, None]-means[None, :]+grand
        sw = np.sqrt(wn)
        matrix = centered*sw[:, None]*sw[None, :]
        eigen = np.linalg.eigvalsh(matrix)
        eigen = eigen[eigen > 1e-12]
        capacity = min(10., .8*len(eigen))
        ridge = brentq(lambda a: float(sum(eigen/(eigen+a)))-capacity,
                       1e-14, max(1., float(eigen.sum())), xtol=1e-15)
        rhs = sw[:, None]*centered_y
        beta = np.linalg.solve(matrix+ridge*np.eye(len(x)), rhs)
        kt = np.exp(-distance(x, t)/width)
        ct = kt-(kt@wn)[:, None]-means[None, :]+grand
        scores = mean+(ct*sw[None, :])@beta
        meta = {"learned": True, "width": width, "ridge": ridge, "capacity": capacity}
        info = (scaler, x, t, wn, y, mean, matrix, rhs, beta, means, grand, eigen)
    return scores, meta, info


def choose(targets, scores):
    ps, names = [], []
    for i, r in enumerate(targets):
        candidates = [(float(scores[i, k]), k, n) for k, n in enumerate(NAMES)
                      if np.argmax(r["arms"][n]) != np.argmax(r["baseline"])
                      and scores[i, k] > .02]
        chosen = min(candidates, key=lambda x: (-x[0], x[1]))[2] if candidates else "round94_best"
        names.append(chosen)
        ps.append(r["baseline"] if chosen == "round94_best" else r["arms"][chosen])
    return ps, names


def verify_fit(past, targets, kind, scores, meta, info, stats):
    if info is None:
        assert not meta["learned"] and len(past) < 20 and not scores.any()
        return
    scaler, x, t, wn, y, mean, matrix, rhs, beta = info[:9]
    raw = np.array([vector(r) for r in past])
    independent_mean = np.sum(wn[:, None]*raw, axis=0)
    independent_var = np.sum(wn[:, None]*(raw-independent_mean)**2, axis=0)
    np.testing.assert_allclose(independent_mean, scaler.mean_, atol=1e-10, rtol=0)
    np.testing.assert_allclose(independent_var, scaler.var_, atol=1e-10, rtol=0)
    independent_rewards = []
    for r in past:
        b = max(range(3), key=lambda k: r["baseline"][k])
        independent_rewards.append([int(max(range(3), key=lambda k: r["arms"][n][k])==r["label"])-
                                    int(b==r["label"]) for n in NAMES])
    np.testing.assert_array_equal(y, independent_rewards)
    if kind == "linear3":
        residual = matrix@beta-rhs
        independent = mean+(t-info[9])@beta
    else:
        residual = (matrix+meta["ridge"]*np.eye(len(x)))@beta-rhs
        assert abs(sum(info[11]/(info[11]+meta["ridge"]))-meta["capacity"]) < 1e-8
        # Independent Gram construction by algebraic squared distances.
        d = (np.sum(x*x, axis=1)[:, None]+np.sum(x*x, axis=1)[None, :]-2*x@x.T)/54
        gram = np.exp(-np.maximum(d, 0)/meta["width"])
        means, grand = gram@wn, float(wn@gram@wn)
        sw = np.sqrt(wn)
        check = (gram-means[:, None]-means[None, :]+grand)*sw[:, None]*sw[None, :]
        np.testing.assert_allclose(check, matrix, atol=1e-11, rtol=0)
        independent = []
        for v in t:
            kv = np.array([float(np.exp(-sum((a-b)**2 for a, b in zip(v, old))/54/meta["width"]))
                           for old in x])
            ct = kv-float(kv@wn)-means+grand
            independent.append(mean+(ct*sw)@beta)
        stats["kernel_capacity_checks"] += 1
    assert abs(residual).max() < 1e-8
    np.testing.assert_allclose(scores, independent, atol=1e-10, rtol=0)
    stats["normal_equation_checks"] += 1
    stats["scalar_rewards"] += len(targets)*6
    stats["prior_reward_checks"] += len(past)*6


def execute(workspace, output, verify, receipt):
    source = workspace/"change_direction_recovered_history_2026-10-31"
    features, before = prepare_inputs(source, workspace/"change_direction_round39_2026-10-31",
                                     workspace/"change_direction_round22_2026-10-31")
    fi = {r["id"]: r for r in features}
    baseline = workspace/"change_direction_round94_2026-10-31"
    oof = workspace/"change_direction_round95_2026-10-31"
    bi = {r["id"]: r for r in load(baseline/"predictions.json")}
    raw = load(oof/"oof.json")
    assert len(raw) == 1433 and len(bi) == len(before) == 258
    assert set(bi) == {r["id"] for r in before}
    paths = {str(Path(__file__)), str(ROOT/"scripts/research_change_expanded_oof_error.py")}
    for parent, n in ((baseline, 94), (oof, 95)):
        for p, digest in load(parent/"source_hashes.json").items():
            assert hashlib.sha256(Path(p).read_bytes()).hexdigest() == digest
            paths.add(p)
        for suffix in ("verification", "metrics"):
            p = workspace/f"change_direction_round{n}_{suffix}_2026-10-31.json"
            assert load(p)["status"] == "PASS"
            paths.add(str(p))
    paths.update(map(str, (baseline/"predictions.json", oof/"oof.json")))
    hashes = {p: hashlib.sha256(Path(p).read_bytes()).hexdigest() for p in paths}
    data = []
    for r in raw:
        assert all(r[k] == fi[r["id"]][k] for k in ("id", "date", "league", "label", "goals", "season"))
        if r["id"] in bi:
            assert all(r[k] == bi[r["id"]][k] for k in ("id", "date", "league", "label", "goals"))
        b = bi[r["id"]]["arms"]["advantage_ridge3"] if r["id"] in bi else r["arms"]["market"]
        data.append({**fi[r["id"]], **r, "baseline": b})
    di = {r["id"]: r for r in data}
    if verify:
        assert not receipt.exists() and POLICY == load(output/"policy.json")
        assert hashes == load(output/"source_hashes.json")
    else:
        assert not output.exists() and output.parent.is_dir()
        output.mkdir()
        save(output/"source_hashes.json", hashes)
        save(output/"policy.json", POLICY)
    rows, folds = [], []
    stats = {"complete_refits": 0, "cold_arm_targets": 0, "target_pollution": 0,
             "normal_equation_checks": 0, "kernel_capacity_checks": 0,
             "scalar_rewards": 0, "independent_choices": 0, "prior_reward_checks": 0,
             "label_independent_preprocessing": 0}
    for day in sorted({r["date"] for r in before}):
        for league in sorted({r["league"] for r in before if r["date"] == day}):
            past = [r for r in data if r["date"] < day and r["league"] == league and r["eligible"]]
            originals = [r for r in before if r["date"] == day and r["league"] == league]
            targets = [di[r["id"]] for r in originals]
            assert all(r["eligible"] for r in targets)
            fold = {"date": day, "league": league, "training_ids": [r["id"] for r in past],
                    "target_ids": [r["id"] for r in targets], "spec_training_ids": {}, "selection": {}}
            results = {}
            for name, (scope, kind) in SPECS.items():
                prior = past if scope == "all" else [r for r in past if r["id"] in bi]
                fold["spec_training_ids"][name] = [r["id"] for r in prior]
                scores, meta, info = fit(prior, targets, kind)
                results[name], chosen = choose(targets, scores)
                fold["selection"][name] = {**meta, "scores": scores.tolist(), "selected": chosen}
                stats["complete_refits"] += int(info is not None)
                stats["cold_arm_targets"] += len(targets)*int(info is None)
                if verify:
                    verify_fit(prior, targets, kind, scores, meta, info, stats)
                    changed = copy.deepcopy(targets)
                    for r in changed:
                        r.update(label=2, goals=[80,90], xg=[50.,60.], season="1900",
                                 process_statistics=[[99.]*8]*2)
                    other, tune, _ = fit(prior, changed, kind)
                    np.testing.assert_allclose(other, scores, atol=1e-12, rtol=0)
                    assert tune == meta
                    stats["target_pollution"] += 1
                    # On first eligible fold per league and arm, labels cannot change width/ridge/scaler.
                    if info is not None and not any(
                            name in f.get("preprocessing_probes", []) and f["league"] == league for f in folds):
                        changed_prior = copy.deepcopy(prior)
                        for r in changed_prior:
                            r["label"] = (r["label"]+1)%3
                        _, other_meta, other_info = fit(changed_prior, targets, kind)
                        assert meta == other_meta
                        for idx in (1, 2, 3, 6):
                            np.testing.assert_array_equal(info[idx], other_info[idx])
                        stats["label_independent_preprocessing"] += 1
                        fold.setdefault("preprocessing_probes", []).append(name)
                    for i, r in enumerate(targets):
                        eligible = [k for k,n in enumerate(NAMES)
                                    if np.argmax(r["arms"][n]) != np.argmax(r["baseline"]) and scores[i,k] > .02]
                        k = max(eligible, key=lambda k: (scores[i,k], -k)) if eligible else None
                        n = NAMES[k] if k is not None else "round94_best"
                        assert n == chosen[i]
                        assert results[name][i] == (r["baseline"] if k is None else r["arms"][n])
                        stats["independent_choices"] += 1
            folds.append(fold)
            for j,r in enumerate(originals):
                arms = {"market": r["arms"]["market"], "round22_best": r["arms"]["gate_ridge3.0"],
                        "round94_best": di[r["id"]]["baseline"]}
                arms.update({n:p[j] for n,p in results.items()})
                rows.append({**{k:r[k] for k in ("id","date","league","label","goals","home","away")}, "arms":arms})
        print(day, len(rows), stats["complete_refits"], "verify" if verify else "train", flush=True)
    assert len(rows) == len({r["id"] for r in rows}) == 258
    assert all(hashlib.sha256(Path(p).read_bytes()).hexdigest()==d for p,d in hashes.items())
    summary = {**summarize(rows, list(rows[0]["arms"])), "policy": POLICY}
    if verify:
        assert rows == load(output/"predictions.json") and summary == load(output/"summary.json")
        cleaned = [{k:v for k,v in f.items() if k != "preprocessing_probes"} for f in folds]
        assert cleaned == load(output/"folds.json")
        save(receipt, {"status":"PASS", "full_target_denominator":258, "complete_folds":len(folds),
                       **stats, "source_hashes":len(hashes), "production_activation":False})
    else:
        for n,v in (("predictions",rows),("summary",summary),("folds",folds)):
            save(output/(n+".json"),v)
    print("PASS" if verify else [(n,m["hits"]) for n,m in summary["overall"].items()],flush=True)


if __name__ == "__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--workspace",type=Path,default=ROOT.parent)
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--verify",action="store_true")
    p.add_argument("--receipt",type=Path)
    a=p.parse_args()
    execute(a.workspace.resolve(),a.output.resolve(),a.verify,a.receipt.resolve() if a.receipt else None)
