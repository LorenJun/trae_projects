"""以真实当前组合的更早OOF收益训练门控，隔离旧季市场基准迁移。"""
import argparse
import copy
import hashlib
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scipy.special import expit
from scripts.research_change_expanded_advantage_gate import NAMES, fit_predict, vector
from scripts.research_change_spectral_advantage_gate import objective
from scripts.research_change_group_information import prepare_inputs
from scripts.research_change_three_seasons import load, save
from scripts.research_change_direction import summarize

SPECS = {"current_gain_ridge0.3": .3, "current_gain_ridge3": 3.}
POLICY = {
    "league_independent": True, "same_beijing_day_exclusive": True,
    "full_target_denominator": 258, "evaluation_filter": "none",
    "native_base_training_pool": 3686, "available_historical_oof": 1433,
    "gate_training_pool": "258_current_targets_with_actual_round94_OOF_only",
    "old_market_baseline_transfer": False, "current_weight": 1.,
    "candidate_names": NAMES, "vector_dimension": 40, "specs": SPECS,
    "minimum_decisive_pairs": 20, "required_decisive_classes": [0, 1],
    "cold_start": "retain_round94_probability_count_all_targets",
    "scaler": "all_earlier_current_disagreements_before_label_filter",
    "pair_weight": "one_divided_by_six",
    "intercept_l2": .1, "replacement_threshold": .55,
    "probability": "selected_original_probability",
    "scope": "previously_inspected_historical_research",
    "untouched_holdout": False, "production_activation": False,
}


def execute(workspace, output, verify, receipt):
    baseline = workspace/"change_direction_round94_2026-10-31"
    oof = workspace/"change_direction_round95_2026-10-31"
    source = workspace/"change_direction_recovered_history_2026-10-31"
    priced = workspace/"change_direction_round39_2026-10-31"
    incumbent = workspace/"change_direction_round22_2026-10-31"
    features, before = prepare_inputs(source, priced, incumbent)
    fi = {r["id"]: r for r in features}
    raw = {r["id"]: r for r in load(oof/"oof.json")}
    br = {r["id"]: r for r in load(baseline/"predictions.json")}
    assert len(raw) == 1433 and len(br) == len(before) == 258
    assert set(br) == {r["id"] for r in before}
    paths = {str(Path(__file__)),
             str(ROOT/"scripts/research_change_expanded_advantage_gate.py"),
             str(ROOT/"scripts/research_change_spectral_advantage_gate.py")}
    for parent, number in ((baseline, 94), (oof, 95)):
        for p, digest in load(parent/"source_hashes.json").items():
            assert hashlib.sha256(Path(p).read_bytes()).hexdigest() == digest
            paths.add(p)
        for suffix in ("verification", "metrics"):
            p = workspace/f"change_direction_round{number}_{suffix}_2026-10-31.json"
            assert load(p)["status"] == "PASS"
            paths.add(str(p))
    paths.update(map(str, (oof/"oof.json", baseline/"predictions.json")))
    hashes = {p: hashlib.sha256(Path(p).read_bytes()).hexdigest() for p in paths}
    data = []
    for r in before:
        k = r["id"]
        for other in (fi[k], raw[k], br[k]):
            assert all(r[n] == other[n] for n in ("id", "date", "league", "label", "goals"))
        assert raw[k]["eligible"] and raw[k]["season"] == "2026"
        data.append({**fi[k], **raw[k], "baseline": br[k]["arms"]["advantage_ridge3"]})
    di = {r["id"]: r for r in data}
    if verify:
        assert not receipt.exists()
        assert hashes == load(output/"source_hashes.json")
        assert POLICY == load(output/"policy.json")
        saved = load(output/"predictions.json")
        saved_folds = load(output/"folds.json")
    else:
        assert output.parent.is_dir() and not output.exists()
        output.mkdir()
        save(output/"source_hashes.json", hashes)
        save(output/"policy.json", POLICY)
    rows, folds, probed = [], [], set()
    stats = {"complete_folds": 0, "complete_refits": 0, "cold_arm_targets": 0,
             "all_fold_target_pollution": 0, "scalar_gain_probabilities": 0,
             "independent_choices": 0, "independent_scalers": 0,
             "independent_prior_pairs": 0, "likelihood_probes": 0,
             "gradient_coordinates": 0, "max_gradient_error": 0.}
    for day in sorted({r["date"] for r in before}):
        for league in sorted({r["league"] for r in before if r["date"] == day}):
            past = [r for r in data if r["league"] == league and r["date"] < day]
            originals = [r for r in before if r["league"] == league and r["date"] == day]
            targets = [di[r["id"]] for r in originals]
            assert all(r["season"] == "2026" and r["id"] in br for r in past)
            fold = {"date": day, "league": league, "training_ids": [r["id"] for r in past],
                    "target_ids": [r["id"] for r in targets], "selection": {}}
            results = {}
            for name, ridge in SPECS.items():
                results[name], meta, info = fit_predict(past, targets, ridge)
                fold["selection"][name] = meta
                stats["complete_refits"] += int(info is not None)
                stats["cold_arm_targets"] += len(targets)*int(info is None)
                if verify:
                    changed = copy.deepcopy(targets)
                    for r in changed:
                        r.update(label=2, goals=[90, 80], xg=[50., 60.], season="1900",
                                 process_statistics=[[99.]*8]*2)
                    p, m, _ = fit_predict(past, changed, ridge)
                    assert p == results[name] and m == meta
                    stats["all_fold_target_pollution"] += 1
                    pairs, decisive = [], []
                    for r in past:
                        for n in NAMES:
                            b, c = int(np.argmax(r["baseline"])), int(np.argmax(r["arms"][n]))
                            if b != c:
                                pairs.append((r, n))
                                if (b == r["label"]) != (c == r["label"]):
                                    decisive.append([r["id"], n])
                    assert [[r["id"], n] for r, n in pairs] == meta["disagreement_pairs"]
                    assert decisive == meta["decisive_pairs"]
                    stats["independent_prior_pairs"] += len(pairs)
                    if info is not None:
                        scaler, beta, args = info
                        x = np.array([vector(r, n) for r, n in pairs])
                        mean, var = x.mean(axis=0), x.var(axis=0)
                        np.testing.assert_allclose(mean, scaler.mean_, atol=1e-10, rtol=0)
                        np.testing.assert_allclose(var, scaler.var_, atol=1e-10, rtol=0)
                        scale = np.sqrt(var)
                        effective_n = len(x)/6
                        constant = var <= (effective_n*np.finfo(float).eps*var +
                                           (effective_n*mean*np.finfo(float).eps)**2)
                        scale[constant] = 1.
                        np.testing.assert_allclose(scale, scaler.scale_, atol=1e-10, rtol=0)
                        stats["independent_scalers"] += 1
                        ps = []
                        for r in targets:
                            ps.append([float(expit(beta[0]+sum(
                                ((a-b)/c)*d for a, b, c, d in zip(
                                    vector(r, n), mean, scale, beta[1:])))) for n in NAMES])
                        np.testing.assert_allclose(ps, meta["gain_probabilities"], atol=1e-11, rtol=0)
                        stats["scalar_gain_probabilities"] += len(targets)*6
                        key = (league, name)
                        if key not in probed:
                            X, y, w, penalty = args
                            q = np.random.default_rng(731).normal(0, .005, 41)
                            value, gradient = objective(q, *args)
                            ll = [np.log1p(np.exp(float(v@q)))-k*float(v@q)
                                  for v, k in zip(X, y)]
                            expected = np.average(ll, weights=w)+.5*sum(penalty*q*q)
                            np.testing.assert_allclose(value, expected, atol=1e-12, rtol=0)
                            stats["likelihood_probes"] += 1
                            for k in range(41):
                                hi, lo = q.copy(), q.copy()
                                hi[k] += 1e-5
                                lo[k] -= 1e-5
                                err = abs((objective(hi, *args)[0]-objective(lo, *args)[0])/2e-5-gradient[k])
                                assert err < 1e-6
                                stats["gradient_coordinates"] += 1
                                stats["max_gradient_error"] = max(stats["max_gradient_error"], err)
                            probed.add(key)
                    for j, r in enumerate(targets):
                        choices = [(float(meta["gain_probabilities"][j][k]), k, n)
                                   for k, n in enumerate(NAMES)
                                   if np.argmax(r["baseline"]) != np.argmax(r["arms"][n])
                                   and meta["gain_probabilities"][j][k] > .55]
                        chosen = min(choices, key=lambda x: (-x[0], x[1]))[2] if choices else "round94_best"
                        assert chosen == meta["selected"][j]
                        assert results[name][j] == (r["baseline"] if chosen == "round94_best"
                                                   else r["arms"][chosen])
                        stats["independent_choices"] += 1
            if verify:
                assert fold == saved_folds[len(folds)]
            folds.append(fold)
            for j, r in enumerate(originals):
                arms = {"market": r["arms"]["market"], "round22_best": r["arms"]["gate_ridge3.0"],
                        "round94_best": di[r["id"]]["baseline"]}
                arms.update({n: p[j] for n, p in results.items()})
                row = {**{k: r[k] for k in ("id", "date", "league", "label", "goals", "home", "away")},
                       "arms": arms}
                rows.append(row)
        print(day, len(rows), stats["complete_refits"], "verify" if verify else "train", flush=True)
    assert len(rows) == len({r["id"] for r in rows}) == 258
    assert all(hashlib.sha256(Path(p).read_bytes()).hexdigest() == d for p, d in hashes.items())
    summary = {**summarize(rows, list(rows[0]["arms"])), "policy": POLICY}
    if verify:
        assert rows == saved and folds == saved_folds and summary == load(output/"summary.json")
        stats["complete_folds"] = len(folds)
        save(receipt, {"status": "PASS", "full_target_denominator": 258,
                       **stats, "source_hashes": len(hashes), "production_activation": False})
    else:
        for name, obj in (("predictions", rows), ("folds", folds), ("summary", summary)):
            save(output/(name+".json"), obj)
    print("PASS" if verify else [(n, m["hits"]) for n, m in summary["overall"].items()], flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, default=ROOT.parent)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--verify", action="store_true")
    parser.add_argument("--receipt", type=Path)
    args = parser.parse_args()
    execute(args.workspace.resolve(), args.output.resolve(), args.verify,
            args.receipt.resolve() if args.receipt else None)
