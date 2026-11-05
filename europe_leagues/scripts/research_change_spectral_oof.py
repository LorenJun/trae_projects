"""完整1433条真实三盘交集的同联赛逐日谱核OOF，冷启动保留分母。"""
import argparse
import copy
import hashlib
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scripts.research_change_group_information import prepare_inputs
from scripts.research_change_local_error_kernel import vectors
from scripts.research_change_spectral_error_kernel import prepare, fit_predict, objective, BOUND
from scripts.research_change_three_seasons import load, save
from scripts.research_change_direction import summarize
from scripts.verify_change_probability_metrics import metrics

SPECS = {"spectral_df10": 10., "spectral_df30": 30.}
POLICY = {
    "league_independent": True, "same_beijing_day_exclusive": True,
    "real_three_market_intersection": 1433, "current_target_denominator": 258,
    "minimum_training_rows": 30, "required_prior_classes": [0, 1, 2],
    "cold_start": "actual_market_probability_retained_in_full_denominator",
    "meta_training_eligible": "only_real_prior_out_of_day_fitted_predictions",
    "offset": "actual_euro_probability_not_in_sample_fit",
    "specs": SPECS, "prior_old_weight": .25, "prior_current_weight": 1.,
    "spectrum_and_scaler": "same_prior_only_preprocessing_as_round90",
    "scope": "previously_inspected_historical_research",
    "untouched_holdout": False, "production_activation": False,
}


def scalar_predictions(targets, prepared, beta):
    scaler, x, projection, wn, means, grand, width, _ = prepared[-1]
    out = []
    for r in targets:
        v = scaler.transform(vectors([r]))[0]
        kv = np.array([np.exp(-sum(
            sum((v[i]-old[i])**2 for i in range(lo, hi))/(hi-lo)
            for lo, hi in ((0, 28), (28, 58), (58, 98)))/3/width) for old in x])
        ct = kv-float(kv@wn)-means+grand
        z = np.log(r["market_probability"])+BOUND*np.tanh(np.r_[1., ct@projection]@beta/BOUND)
        ex = np.array([float(np.exp(v-max(z))) for v in z])
        out.append((ex/ex.sum()).tolist())
    return out


def execute(source, priced, incumbent, reference, output, verify, receipt):
    features, before = prepare_inputs(source, priced, incumbent)
    assert len(features) == len({r["id"] for r in features}) == 1433
    reference_rows = {r["id"]: r for r in load(reference/"predictions.json")}
    assert set(reference_rows) == {r["id"] for r in before} and len(before) == 258
    reference_receipt = load(reference.parent/"change_direction_round90_verification_2026-10-31.json")
    assert reference_receipt["status"] == "PASS"
    for key in ("window_receipt", "pricing_receipt"):
        assert load(Path(reference_receipt[key]))["status"] == "PASS"
    paths = list(load(reference/"source_hashes.json")) + [
        str(Path(__file__)), str(ROOT/"scripts/verify_change_probability_metrics.py"),
        str(reference/"predictions.json"),
        str(reference.parent/"change_direction_round90_verification_2026-10-31.json"),
        reference_receipt["window_receipt"], reference_receipt["pricing_receipt"],
    ]
    hashes = {p: hashlib.sha256(Path(p).read_bytes()).hexdigest() for p in paths}
    for p, digest in load(reference/"source_hashes.json").items():
        assert hashes[p] == digest
    if verify:
        assert receipt.parent.is_dir() and not receipt.exists()
        assert hashes == load(output/"source_hashes.json")
        saved_rows = {r["id"]: r for r in load(output/"predictions.json")}
        assert set(saved_rows) == {r["id"] for r in features} and len(saved_rows) == 1433
        saved_folds = load(output/"folds.json")
        assert POLICY == load(output/"policy.json")
    else:
        assert output.parent.is_dir() and not output.exists()
        output.mkdir()
        save(output/"policy.json", POLICY)
        save(output/"source_hashes.json", hashes)
    rows, folds, probes = [], [], set()
    checks = dict(refits=0, scalar_predictions=0, capacity_checks=0,
                  target_pollution=0, prior_label_independent_preprocessing=0,
                  independent_likelihood=0, gradient_coordinates=0, reference_probabilities=0)
    max_error = 0.
    for day in sorted({r["date"] for r in features}):
        for league in sorted({r["league"] for r in features if r["date"] == day}):
            past = [r for r in features if r["league"] == league and r["date"] < day]
            targets = [r for r in features if r["league"] == league and r["date"] == day]
            eligible = len(past) >= 30 and {r["label"] for r in past} == {0, 1, 2}
            assert all(r["date"] < day and r["league"] == league for r in past)
            assert not ({r["id"] for r in past} & {r["id"] for r in targets})
            fold = {"date": day, "league": league, "eligible": eligible,
                    "training_ids": [r["id"] for r in past],
                    "target_ids": [r["id"] for r in targets], "tuning": {}}
            results = {"market": [r["market_probability"] for r in targets]}
            if eligible:
                prep = prepare(past, targets)
                fold["squared_distance_width"] = prep[-1][-2]
                for name, df in SPECS.items():
                    results[name], fold["tuning"][name], info = fit_predict(past, targets, df, prep)
                    checks["refits"] += 1
                    if verify:
                        beta, args, flat = info
                        np.testing.assert_allclose(scalar_predictions(targets, prep, beta),
                                                   results[name], atol=1e-10, rtol=0)
                        checks["scalar_predictions"] += len(targets)
                        capacity = sum(float(e/(e+fold["tuning"][name]["ridge"])) for e in prep[-1][-1])
                        assert abs(capacity-fold["tuning"][name]["effective_df"]) < 1e-8
                        checks["capacity_checks"] += 1
                        if league not in probes:
                            changed = copy.deepcopy(targets)
                            for r in changed:
                                r.update(label=2, goals=[90, 80], xg=[50., 60.],
                                         process_statistics=[[99.]*8]*2, season="1900")
                            cp = prepare(past, changed)
                            other, tuning, _ = fit_predict(past, changed, df, cp)
                            np.testing.assert_allclose(results[name], other, atol=1e-12, rtol=0)
                            assert tuning == fold["tuning"][name]
                            checks["target_pollution"] += 1
                            changed_past = copy.deepcopy(past)
                            for r in changed_past:
                                r.update(label=2, goals=[90, 80], xg=[50., 60.])
                            pp = prepare(changed_past, targets)
                            for left, right in ((prep[0], pp[0]), (prep[1], pp[1]),
                                                (prep[-1][-1], pp[-1][-1])):
                                np.testing.assert_array_equal(left, right)
                            checks["prior_label_independent_preprocessing"] += 1
                            q = np.random.default_rng(731).normal(0, .005, len(flat))
                            val, grad = objective(q, *args)
                            phi, offset, y, w, penalty = args
                            z = offset+BOUND*np.tanh(phi@q.reshape(-1, 3)/BOUND)
                            ll = np.array([float(np.log(sum(np.exp(v-max(v))))+max(v)-v[yi])
                                           for v, yi in zip(z, y)])
                            independent = w@ll/w.sum()+.5*np.sum(q.reshape(-1, 3)**2*penalty[:, None])
                            np.testing.assert_allclose(val, independent, atol=1e-12, rtol=0)
                            checks["independent_likelihood"] += 1
                            for k in sorted({0, len(q)//4, len(q)//2, 3*len(q)//4, len(q)-1}):
                                hi, lo = q.copy(), q.copy()
                                hi[k] += 1e-5
                                lo[k] -= 1e-5
                                err = abs((objective(hi, *args)[0]-objective(lo, *args)[0])/2e-5-grad[k])
                                assert err < 1e-6
                                max_error = max(max_error, err)
                                checks["gradient_coordinates"] += 1
                probes.add(league)
            else:
                results.update({name: results["market"] for name in SPECS})
            if verify:
                sf = saved_folds[len(folds)]
                assert set(sf) == set(fold)
                for k in ("date", "league", "eligible", "training_ids", "target_ids"):
                    assert fold[k] == sf[k]
                if eligible:
                    assert abs(fold["squared_distance_width"]-sf["squared_distance_width"]) < 1e-12
                    for name in SPECS:
                        for k, v in fold["tuning"][name].items():
                            assert abs(v-sf["tuning"][name][k]) < 1e-12
                else:
                    assert sf["tuning"] == {}
            folds.append(fold)
            for j, r in enumerate(targets):
                row = {**{k: r[k] for k in ("id", "date", "league", "season", "label", "goals")},
                       "eligible": eligible, "arms": {name: p[j] for name, p in results.items()}}
                if r["id"] in reference_rows:
                    assert eligible
                    for name in results:
                        np.testing.assert_allclose(row["arms"][name],
                            reference_rows[r["id"]]["arms"][name], atol=1e-10, rtol=0)
                        checks["reference_probabilities"] += 1
                if verify:
                    sr = saved_rows[r["id"]]
                    assert all(row[k] == sr[k] for k in row if k != "arms")
                    for name in results:
                        np.testing.assert_allclose(row["arms"][name], sr["arms"][name], atol=1e-10, rtol=0)
                rows.append(row)
        print(day, len(rows), checks["refits"], "verified" if verify else "OOF trained", flush=True)
    assert len(rows) == 1433 and checks["reference_probabilities"] == 774
    summary = {"policy": POLICY, "all_historical": summarize(rows, ["market", *SPECS]),
               "eligible_historical": summarize([r for r in rows if r["eligible"]], ["market", *SPECS]),
               "cold_start_rows": sum(not r["eligible"] for r in rows),
               "current_targets": summarize([r for r in rows if r["id"] in reference_rows], ["market", *SPECS])}
    if verify:
        assert len(folds) == len(saved_folds) and summary == load(output/"summary.json")
        metric_checks = 0
        for scope, selected in (
            ("all_historical", rows), ("eligible_historical", [r for r in rows if r["eligible"]]),
            ("current_targets", [r for r in rows if r["id"] in reference_rows])):
            groups = {"overall": {"all": selected},
                "by_league": {l: [r for r in selected if r["league"] == l] for l in summary[scope]["by_league"]},
                "by_month": {m: [r for r in selected if r["date"][:7] == m] for m in summary[scope]["by_month"]}}
            for group_scope, grouped in groups.items():
                for g, selected_group in grouped.items():
                    for name in ("market", *SPECS):
                        expected = (summary[scope][group_scope][name] if group_scope == "overall"
                                    else summary[scope][group_scope][g][name])
                        assert metrics(selected_group, name) == expected
                        metric_checks += 1
        assert all(hashlib.sha256(Path(p).read_bytes()).hexdigest() == d for p, d in hashes.items())
        save(receipt, {"status": "PASS", "historical_denominator": 1433, "current_target_denominator": 258,
            "folds": len(folds), "eligible_rows": 1433-summary["cold_start_rows"],
            "cold_start_rows": summary["cold_start_rows"], "checks": checks,
            "independent_metric_groups": metric_checks, "max_gradient_error": max_error,
            "source_hash_count": len(hashes), "production_activation": False})
    else:
        for name, value in (("predictions", rows), ("folds", folds), ("summary", summary)):
            save(output/(name+".json"), value)
    print("PASS" if verify else summary["all_historical"]["overall"], flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--verify", action="store_true")
    for name in ("source", "priced", "incumbent", "reference", "output"):
        p.add_argument("--"+name, required=True, type=Path)
    p.add_argument("--receipt", type=Path)
    a = p.parse_args()
    execute(*[v.resolve() for v in (a.source, a.priced, a.incumbent, a.reference, a.output)],
            a.verify, a.receipt.resolve() if a.receipt else None)
