"""第136轮：全历史统一光谱基准及匹配六/九候选门控。"""
import argparse
import copy
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import numpy as np
from scipy.special import expit
from scripts.research_change_three_seasons import load, save
from scripts.research_change_direction import summarize
from scripts.research_change_causal_pressure_conversion import digest
from scripts.research_change_group_information import weights
from scripts.research_change_spectral_advantage_gate import (
    fit_predict as spectral_fit, vector as spectral_vector, NAMES as SPECTRAL, objective)
from scripts.research.research_latent_gain_gate import (
    assemble, SPECS as PARENT_SPECS, fit_predict, independent_checks)

SPECS = {f"uniform_{kind}_ridge{ridge}": copy.deepcopy(PARENT_SPECS[f"gain_{kind}_ridge{ridge}"])
    for kind in ("matched6", "expanded9") for ridge in (.3, 3.)}
BASE = "uniform_spectral_baseline"
POLICY = {"round": 136, "full_target_denominator": 258, "historical_oof_denominator": 1433,
    "league_independent": True, "same_beijing_day_exclusive": True,
    "baseline": "actual_market_plus_prior_eligible_spectral_gain_ridge3_at_every_date",
    "baseline_candidates": SPECTRAL, "baseline_cold_start": "market_if_gain_not_learned",
    "specs": SPECS, "replacement_threshold": .55,
    "training_baseline_switch_by_target_id": False, "new_arms": 5, "inherited_arms": 117,
    "untouched_holdout": False, "production_activation": False}


def hashes_readback(hashes):
    for path, sha in hashes.items():
        assert digest(path) == sha, path


def sources():
    w = ROOT.parent
    final_path = w/"change_direction_round135_final_audit_2026-11-01.json"
    final = load(final_path)
    assert final["status"] == "PASS_FINAL_READBACK" and final["full_target_denominator"] == 258
    hashes = {**final["source_hashes"], str(final_path): digest(final_path)}
    paths = [Path(__file__).resolve(), ROOT/"scripts/research/research_uniform_gain_pipeline.py",
        ROOT/"scripts/research/verify_uniform_gain_synthetic.py",
        ROOT/"scripts/research/diagnose_scheme_gain_results.py",
        w/"change_direction_round136_preflight_v1_2026-11-01/manifest.json",
        w/"change_direction_round136_preregistration_2026-11-01.md",
        w/"change_direction_round136_synthetic_2026-11-01.json"]
    synthetic = load(paths[-1])
    assert synthetic["status"] == "PASS_SYNTHETIC_ONLY" and synthetic["no_real_model_fit"]
    hashes.update(synthetic["source_hashes"])
    preserved = load(w/"change_direction_round136_preflight_v1_2026-11-01/manifest.json")
    for info in preserved["files"].values():
        assert digest(info["copy"]) == info["sha256"]
        hashes[info["copy"]] = info["sha256"]
    hashes.update({str(p): digest(p) for p in paths})
    hashes_readback(hashes)
    return hashes


def base_fit(past, targets):
    """模型定义在所有历史/目标行相同，不以目标队列成员身份切换。"""
    ps, meta, info = spectral_fit(past, targets, 3.)
    if info is not None:
        scaler, beta, args = info
        meta.update(beta=beta.tolist(), scaler_mean=scaler.mean_.tolist(),
            scaler_scale=scaler.scale_.tolist(), objective=objective(beta, *args)[0])
    return ps, meta, info


def base_independent(past, targets, ps, meta, info):
    top = lambda p: max(range(3), key=lambda k: p[k])
    pairs = [(q, n) for q in past for n in SPECTRAL
        if top(q["baseline"]) != top(q["arms"][n])]
    decisive = [(q, n) for q, n in pairs
        if (top(q["baseline"]) == q["label"]) != (top(q["arms"][n]) == q["label"])]
    assert [[q["id"], n] for q, n in pairs] == meta["all_disagreement_pairs"]
    assert [[q["id"], n] for q, n in decisive] == meta["decisive_pairs"]
    learned = len(decisive) >= 20 and {int(top(q["arms"][n]) == q["label"]) for q, n in decisive} == {0, 1}
    assert learned == meta["learned"] == (info is not None)
    error, coordinates = 0., 0
    if info is not None:
        scaler, beta, args = info
        values = np.asarray([spectral_vector(q, n) for q, n in pairs])
        ww = weights([q for q, n in pairs])/2
        mean = np.average(values, axis=0, weights=ww)
        variance = np.average((values-mean)**2, axis=0, weights=ww)
        np.testing.assert_allclose(mean, scaler.mean_, atol=1e-12, rtol=0)
        np.testing.assert_allclose(variance, scaler.var_, atol=1e-12, rtol=0)
        assert np.isfinite(scaler.scale_).all() and np.isfinite(beta).all()
        scalar = []
        for q in targets:
            score = []
            for n in SPECTRAL:
                x = [1.] + [(a-b)/s for a, b, s in zip(
                    spectral_vector(q, n), scaler.mean_, scaler.scale_)]
                score.append(float(expit(math.fsum(a*b for a, b in zip(x, beta)))))
            scalar.append(score)
        np.testing.assert_allclose(scalar, meta["conditional_gain_probability"], atol=1e-12, rtol=0)
        x, y, w, penalty = args
        probe = np.linspace(-.006, .007, len(beta))
        value, gradient = objective(probe, *args)
        logits = [math.fsum(a*b for a, b in zip(row, probe)) for row in x]
        losses = [float(np.logaddexp(0., z))-label*z for z, label in zip(logits, y)]
        other = math.fsum(float(a)*b for a, b in zip(w, losses))/math.fsum(w)
        other += .5*math.fsum(float(p)*float(b)**2 for p, b in zip(penalty, probe))
        assert abs(value-other) < 1e-12
        for k in range(len(probe)):
            hi, lo = probe.copy(), probe.copy()
            hi[k] += 1e-5
            lo[k] -= 1e-5
            delta = abs((objective(hi, *args)[0]-objective(lo, *args)[0])/2e-5-gradient[k])
            assert delta < 1e-6
            error, coordinates = max(error, delta), coordinates+1
    for j, q in enumerate(targets):
        choices = [(meta["conditional_gain_probability"][j][k], k, n)
            for k, n in enumerate(SPECTRAL)
            if top(q["baseline"]) != top(q["arms"][n])
            and meta["conditional_gain_probability"][j][k] > .55]
        chosen = min(choices, key=lambda v: (-v[0], v[1]))[2] if choices else "round22_best"
        assert chosen == meta["selected"][j]
        assert ps[j] == (q["baseline"] if chosen == "round22_best" else q["arms"][chosen])
    changed = copy.deepcopy(targets)
    for q in changed:
        q.update(label=-999, goals=[999, 888], xg=[777., 666.], season="1900",
            process_statistics=[[999.]*8]*2, future_results=[999])
    p, m, _ = base_fit(past, changed)
    assert ps == p and meta == m
    return {"choices": len(targets), "pairs": len(pairs),
        "gradient_coordinates": coordinates, "max_gradient_error": error}


def baseline(verify=False):
    w = ROOT.parent
    output = w/"change_direction_round136_baseline_oof_2026-11-01"
    hashes = sources()
    data, before = assemble(w)
    # Use immutable market probability at EVERY date, including all 258 evaluation rows.
    data = [{**q, "baseline": q["arms"]["market"]} for q in data]
    assert len(data) == 1433 and len(before) == 258
    if verify:
        assert load(output/"source_hashes.json") == hashes and load(output/"policy.json") == POLICY
        saved = {q["id"]: q for q in load(output/"oof.json")}
        saved_folds = load(output/"folds.json")
    else:
        assert output.parent.is_dir() and not output.exists()
        output.mkdir()
        save(output/"source_hashes.json", hashes)
        save(output/"policy.json", POLICY)
    rows, folds = [], []
    counts = {"choices": 0, "pairs": 0, "gradient_coordinates": 0}
    error, learned = 0., 0
    for day, league in sorted({(q["date"], q["league"]) for q in data}):
        past = [q for q in data if q["date"] < day and q["league"] == league and q["eligible"]]
        targets = [q for q in data if q["date"] == day and q["league"] == league]
        ps, meta, info = base_fit(past, targets)
        learned += info is not None
        fold = {"date": day, "league": league, "training_ids": [q["id"] for q in past],
            "target_ids": [q["id"] for q in targets], "selection": meta}
        if verify:
            stats = base_independent(past, targets, ps, meta, info)
            error = max(error, stats.pop("max_gradient_error"))
            for k, v in stats.items():
                counts[k] += v
            assert fold == saved_folds[len(folds)]
        folds.append(fold)
        for j, q in enumerate(targets):
            r = {**{k: q[k] for k in ("id", "date", "league", "season", "label", "goals")},
                "baseline": ps[j], "learned": meta["learned"]}
            if verify:
                assert r == saved[q["id"]]
            rows.append(r)
        print("BASE136", day, league, len(rows), "verified" if verify else "generated", flush=True)
    assert len(rows) == len({q["id"] for q in rows}) == 1433 and len(folds) == 583
    hashes_readback(hashes)
    if verify:
        assert len(saved_folds) == len(folds)
        receipt = w/"change_direction_round136_baseline_verification_2026-11-01.json"
        assert not receipt.exists()
        save(receipt, {"status": "PASS", "historical_oof_denominator": 1433,
            "full_target_denominator": 258, "complete_folds": 583,
            "target_pollution_checks": 583, "learned_folds": learned,
            "max_gradient_error": error, **counts, "source_hashes": hashes})
    else:
        save(output/"oof.json", rows)
        save(output/"folds.json", folds)


def gate(verify=False):
    w = ROOT.parent
    hashes = sources()
    basepath = w/"change_direction_round136_baseline_oof_2026-11-01"
    receipt = w/"change_direction_round136_baseline_verification_2026-11-01.json"
    assert load(receipt)["status"] == "PASS"
    for p in [receipt, *[basepath/(n+".json") for n in ("oof", "folds", "policy", "source_hashes")]]:
        hashes[str(p)] = digest(p)
    hashes_readback(hashes)
    bi = {q["id"]: q for q in load(basepath/"oof.json")}
    data, before = assemble(w)
    for q in data:
        assert all(q[k] == bi[q["id"]][k] for k in ("id", "date", "league", "season", "label", "goals"))
    data = [{**q, "baseline": bi[q["id"]]["baseline"]} for q in data]
    di = {q["id"]: q for q in data}
    inherited = {q["id"]: q for q in load(w/"change_direction_round135_2026-10-31/predictions.json")}
    output = w/"change_direction_round136_2026-10-31"
    if verify:
        assert load(output/"source_hashes.json") == hashes and load(output/"policy.json") == POLICY
        saved = {q["id"]: q for q in load(output/"predictions.json")}
        saved_folds = load(output/"folds.json")
    else:
        assert output.parent.is_dir() and not output.exists()
        output.mkdir()
        save(output/"source_hashes.json", hashes)
        save(output/"policy.json", POLICY)
    rows, folds = [], []
    counts = {"pairs": 0, "choices": 0, "scalar_scores": 0, "gradient_coordinates": 0}
    error = 0.
    for day, league in sorted({(q["date"], q["league"]) for q in before}):
        originals = [q for q in before if q["date"] == day and q["league"] == league]
        targets = [di[q["id"]] for q in originals]
        assert all(q["eligible"] and q["latent_eligible"] for q in targets)
        past = [q for q in data if q["date"] < day and q["league"] == league
            and q["eligible"] and q["latent_eligible"]]
        fold = {"date": day, "league": league, "target_ids": [q["id"] for q in targets], "schemes": {}}
        results = {}
        for n, spec in SPECS.items():
            ps, meta, info = fit_predict(past, targets, spec)
            results[n] = ps
            fold["schemes"][n] = {"training_ids": [q["id"] for q in past], **meta}
            if verify:
                stats = independent_checks(past, targets, spec, ps, meta, info)
                error = max(error, stats.pop("max_gradient_error"))
                for k, v in stats.items():
                    counts[k] += v
        if verify:
            assert fold == saved_folds[len(folds)]
        folds.append(fold)
        for j, q in enumerate(originals):
            row = copy.deepcopy(inherited[q["id"]])
            row["arms"].update({BASE: targets[j]["baseline"], **{n: p[j] for n, p in results.items()}})
            assert len(row["arms"]) == 122
            if verify:
                assert row == saved[q["id"]]
            rows.append(row)
        print("GATE136", day, league, len(rows), "verified" if verify else "trained", flush=True)
    assert len(rows) == len({q["id"] for q in rows}) == 258 and len(folds) == 88
    summary = summarize(rows, list(rows[0]["arms"]))
    hashes_readback(hashes)
    if verify:
        assert summary == load(output/"summary.json") and len(saved_folds) == 88
        path = w/"change_direction_round136_verification_2026-10-31.json"
        assert not path.exists()
        save(path, {"status": "PASS", "full_target_denominator": 258, "complete_folds": 88,
            "gate_fit_attempts": 352, "all_fold_target_pollution_checks": 352,
            "max_gradient_error": error, **counts, "source_hashes": hashes})
    else:
        for n, obj in (("predictions", rows), ("folds", folds), ("summary", summary)):
            save(output/(n+".json"), obj)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--phase", required=True, choices=("baseline", "gate"))
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    (baseline if args.phase == "baseline" else gate)(args.verify)
