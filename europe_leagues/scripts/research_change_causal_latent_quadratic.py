"""第124轮完整二次共享趋势的训练、逐日隔离与独立数学核验。"""
import argparse
import copy
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scripts.research_change_causal_pressure_conversion import digest, FEATURE_FIELDS, all_history_pollution
from scripts.research_change_pressure_conversion_history import PressureConversionHistory, POLICY as HISTORY
from scripts.research_change_causal_pressure_territory import dependency_audit
from scripts.research_change_causal_opponent_changepoint import audit_inputs
from scripts.research_change_shared_latent import auxiliary
from scripts.research_change_latent_quadratic import SPECS, POLICY as QUADRATIC, quadratic_fit
from scripts.research_change_group_information import prepare_inputs
from scripts.research_change_three_seasons import load, save
from scripts.research_change_direction import summarize

POLICY = {
    **HISTORY, **QUADRATIC, "schema": "causal_latent_quadratic_v1", "specs": SPECS,
    "full_target_denominator": 258, "raw_pool": 3908, "native_pool": 3686, "priced_pool": 1433,
    "feature_dimension": 36, "old_weight": .25, "current_weight": 1.,
    "intercept_l2": .1, "offset_bound": .6, "fixed_blends": [.25],
    "control": "round123_all_nine_fixed_linear_arms",
    "no_label_consumption": "features_prior_process_only_projection_prior_training_targets",
}


def execute(workspace, output, verify, receipt, preflight=False):
    source = workspace/"change_direction_recovered_history_2026-10-31"
    priced = workspace/"change_direction_round39_2026-10-31"
    incumbent = workspace/"change_direction_round94_2026-10-31"
    control = workspace/"change_direction_round123_2026-10-31"
    native, raw = load(source/"features.json"), load(source/"raw.json")
    before = load(incumbent/"predictions.json")
    prices, _ = prepare_inputs(source, priced, workspace/"change_direction_round22_2026-10-31")
    pri = {q["id"]: q for q in prices}
    controls = {q["id"]: q for q in load(control/"predictions.json")}
    assert (len(native), len(raw), len(pri), len(before)) == (3686, 3908, 1433, 258)
    assert set(controls) == {q["id"] for q in before}
    paths = {str(Path(__file__).resolve()), str(ROOT/"scripts/research_change_latent_quadratic.py"),
             str(ROOT/"scripts/research_change_latent_quadratic_pipeline.py"),
             str(workspace/"change_direction_round124_preregistration_2026-11-01.md"),
             str(source/"raw.json")}
    for parent in (source, priced, incumbent, control):
        for name in ("features.json", "predictions.json", "source_hashes.json"):
            p = parent/name
            if p.exists():
                paths.add(str(p))
        for p, sha in load(parent/"source_hashes.json").items():
            assert digest(p) == sha, p
            paths.add(p)
    for suffix in ("verification_2026-10-31", "metrics_2026-10-31", "day_risk_audit_2026-10-31",
                   "pipeline_2026-11-01", "latent_comparison_2026-11-01"):
        p = workspace/f"change_direction_round123_{suffix}.json"
        assert load(p)["status"].startswith("PASS")
        paths.add(str(p))
    comparison = load(workspace/"change_direction_round123_latent_comparison_2026-11-01.json")
    for p, sha in comparison["source_hashes"].items():
        assert digest(p) == sha, p
        paths.add(p)
    hashes = {p: digest(p) for p in paths}
    if not preflight:
        if verify:
            assert receipt is not None and not receipt.exists()
            assert hashes == load(output/"source_hashes.json") and POLICY == load(output/"policy.json")
        else:
            gate = load(workspace/"change_direction_round124_preflight_2026-10-31.json")
            assert gate["status"] == "PASS_PREFLIGHT" and gate["source_hashes"] == hashes
            assert output.parent.is_dir() and not output.exists()
            output.mkdir()
            save(output/"source_hashes.json", hashes)
            save(output/"policy.json", POLICY)
    history = PressureConversionHistory(raw, verify or preflight)
    features = history.build(native)
    assert features == load(control/"features.json")
    audit, leaves = dependency_audit(history, features)
    stats = {**history.checks, "independent_opponent_states": history.checks["independent_venue_states"],
             "independent_residual_vectors": history.checks["independent_residual_coordinates"],
             "independent_segment_posteriors": 2*len(features), "complete_refits": 0,
             "all_fold_target_pollution": 0, "feature_future_pollution": 0,
             "independent_scalers": 0, "scalar_probabilities": 0, "gradient_coordinates": 0,
             "independent_projection_subspaces": 0, "auxiliary_date_identity_checks": 0,
             "independent_latent_scalers": 0, "independent_polynomial_coordinates": 0}
    if verify or preflight:
        stats.update(audit_inputs(raw, features, audit, priced, before, hashes))
        stats["independent_nested_dependency_leaves"] = leaves
        assert stats["independent_conversion_qr_fits"] == 7372
        assert stats["independent_team_coordinates"] == 235904
    if preflight:
        assert not output.exists() and receipt is not None and not receipt.exists()
        stats["all_history_label_score_xg_pollution_rows"] = all_history_pollution(raw, features)
        for p, sha in hashes.items():
            assert digest(p) == sha, p
        save(receipt, {"status": "PASS_PREFLIGHT", **stats, "source_hashes": hashes})
        print("PREFLIGHT_PASS_124", flush=True)
        return
    if verify:
        assert features == load(output/"features.json") and audit == load(output/"causal_history.json")
    else:
        save(output/"features.json", features)
        save(output/"causal_history.json", audit)
    rawindex = {q["id"]: q for q in raw}
    fi = {q["id"]: q for q in features}
    for ident, q in list(fi.items()):
        r = rawindex[ident]
        assert all(q[k] == r[k] for k in ("id", "date", "league", "home_id", "away_id"))
        fi[ident] = {**q, "training_auxiliary": auxiliary(r).tolist()}
        if ident in pri:
            fi[ident]["market_probability"] = pri[ident]["market_probability"]
    rows, folds, probed = [], [], set()
    for day in sorted({q["date"] for q in before}):
        for league in sorted({q["league"] for q in before if q["date"] == day}):
            originals = [q for q in before if q["date"] == day and q["league"] == league]
            targets = [fi[q["id"]] for q in originals]
            past = [q for q in fi.values() if q["date"] < day and q["league"] == league]
            priced_past = [q for q in past if q["id"] in pri]
            results, projections = {}, {}
            for name, spec in SPECS.items():
                training = priced_past if spec[1] else past
                for q in training:
                    r = rawindex[q["id"]]
                    assert r["date"] < day and r["league"] == league
                    np.testing.assert_array_equal(q["training_auxiliary"], auxiliary(r))
                    stats["auxiliary_date_identity_checks"] += int("outcome" not in name)
                ps, record, grad = quadratic_fit(training, targets, name, verify, league not in probed)
                results[name], projections[name] = ps, record
                stats["complete_refits"] += 1
                if verify:
                    stats["gradient_coordinates"] += grad
                    stats["independent_scalers"] += 1
                    stats["independent_latent_scalers"] += 1
                    stats["independent_projection_subspaces"] += 1
                    stats["independent_polynomial_coordinates"] += (
                        len(training)+len(targets))*record["quadratic_dimension"]
                    stats["scalar_probabilities"] += len(targets)
                    changed = copy.deepcopy(targets)
                    for q in changed:
                        for field in ("label", "goals", "xg", "process_statistics", "training_auxiliary"):
                            q.pop(field, None)
                    assert quadratic_fit(training, changed, name)[0] == ps
                    for q in changed:
                        q.update(label=2, goals=[99, 88], xg=[77., 66.],
                                 process_statistics=[[999.]*8]*2, training_auxiliary=[999.]*6)
                    assert quadratic_fit(training, changed, name)[0] == ps
                    stats["all_fold_target_pollution"] += 1
            if verify:
                changed_raw = copy.deepcopy(history.leagues[league])
                for q in changed_raw:
                    if q["date"] >= day:
                        q.update(label=2, goals=[99, 88], xg=[77., 66.], process_statistics=[[999.]*8]*2)
                other = PressureConversionHistory(changed_raw)
                changed_features = other.build(targets)
                for q, r in zip(targets, changed_features):
                    assert all(q[k] == r[k] for k in FEATURE_FIELDS)
                ci = {q["id"]: q for q in changed_raw}
                for name, spec in SPECS.items():
                    training = priced_past if spec[1] else past
                    rebuilt = [{**q, "training_auxiliary": auxiliary(ci[q["id"]]).tolist()} for q in training]
                    assert quadratic_fit(rebuilt, changed_features, name)[0] == results[name]
                stats["feature_future_pollution"] += 1
            probed.add(league)
            folds.append({"date": day, "league": league, "training_ids": [q["id"] for q in past],
                          "native_training_ids": [q["id"] for q in past],
                          "priced_training_ids": [q["id"] for q in priced_past],
                          "target_ids": [q["id"] for q in targets],
                          "training_max_date": max(q["date"] for q in past), "projections": projections})
            for j, q in enumerate(originals):
                base = q["arms"]["advantage_ridge3"]
                arms = {"market": pri[q["id"]]["market_probability"],
                        "round22_best": q["arms"]["round22_best"], "round94_best": base}
                arms.update({"round123_"+n: p for n, p in controls[q["id"]]["arms"].items()
                             if n.startswith("latent_")})
                assert len(arms) == 12
                for name, ps in results.items():
                    arms[name] = ps[j]
                    arms[name+"_market25"] = (.25*np.array(ps[j])+.75*np.array(arms["market"])).tolist()
                    arms[name+"_round94_25"] = (.25*np.array(ps[j])+.75*np.array(base)).tolist()
                rows.append({**{k: q[k] for k in ("id", "date", "league", "label", "goals", "home", "away")},
                             "arms": arms})
        print("ROUND124", day, len(rows), stats["complete_refits"],
              "verified" if verify else "trained", flush=True)
    summary = summarize(rows, list(rows[0]["arms"]))
    assert len(rows) == len({q["id"] for q in rows}) == 258 and len(folds) == 88
    assert stats["complete_refits"] == 264
    if verify:
        assert stats["all_fold_target_pollution"] == stats["independent_projection_subspaces"] == 264
        assert stats["independent_latent_scalers"] == 264 and stats["feature_future_pollution"] == 88
    for p, sha in hashes.items():
        assert digest(p) == sha, p
    if verify:
        assert rows == load(output/"predictions.json") and folds == load(output/"folds.json")
        assert summary == load(output/"summary.json")
        save(receipt, {"status": "PASS", "full_target_denominator": 258, **stats,
                       "untouched_holdout": False, "production_activation": False})
    else:
        for name, value in (("predictions", rows), ("folds", folds), ("summary", summary)):
            save(output/(name+".json"), value)
    print("PASS" if verify else [(n, v["hits"]) for n, v in summary["overall"].items()], flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, default=ROOT.parent)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--receipt", type=Path)
    parser.add_argument("--verify", action="store_true")
    parser.add_argument("--preflight", action="store_true")
    args = parser.parse_args()
    execute(args.workspace.resolve(), args.output.resolve(), args.verify,
            args.receipt.resolve() if args.receipt else None, args.preflight)
