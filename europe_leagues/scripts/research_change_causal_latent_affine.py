"""第130轮局部仿射偏移的全历史、三盘和逐日隔离核验。"""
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
from scripts.research_change_latent_affine import SPECS, POLICY as AFFINE, PARENTS, mass_fit
from scripts.research_change_causal_latent_context import scalar_context
from scripts.research_change_group_information import prepare_inputs
from scripts.research_change_three_seasons import load, save
from scripts.research_change_direction import summarize

POLICY = {**HISTORY, **AFFINE, "schema": "causal_latent_affine_v1", "specs": SPECS,
    "full_target_denominator": 258, "raw_pool": 3908, "native_pool": 3686, "priced_pool": 1433,
    "old_weight": .25, "current_weight": 1., "fixed_blends": [.25],
    "control": "round123_through129_all_nine", "no_target_label_consumption": True}


def execute(workspace, output, verify, receipt, preflight=False):
    source = workspace/"change_direction_recovered_history_2026-10-31"
    priced = workspace/"change_direction_round39_2026-10-31"
    incumbent = workspace/"change_direction_round94_2026-10-31"
    parents = {n: workspace/f"change_direction_round{n}_2026-10-31" for n in range(123, 130)}
    native, raw = load(source/"features.json"), load(source/"raw.json")
    before = load(incumbent/"predictions.json")
    prices, _ = prepare_inputs(source, priced, workspace/"change_direction_round22_2026-10-31")
    pri = {q["id"]: q for q in prices}
    controls = {n: {q["id"]: q for q in load(p/"predictions.json")} for n, p in parents.items()}
    parent_folds = {(f["date"], f["league"]): f for f in load(parents[129]/"folds.json")}
    assert (len(native), len(raw), len(pri), len(before)) == (3686, 3908, 1433, 258)
    assert all(set(c) == {q["id"] for q in before} for c in controls.values())
    paths = {str(Path(__file__).resolve()), str(ROOT/"scripts/research_change_latent_affine.py"),
        str(ROOT/"scripts/research_change_latent_affine_pipeline.py"),
        str(ROOT/"scripts/diagnose_change_latent_affine_comparison.py"),
        str(ROOT/"scripts/audit_change_latent_affine_final.py"),
        str(ROOT/"scripts/research/build_affine_verified_method.py"),
        str(ROOT/"scripts/research/round130_independent_affine.py"),
        str(workspace/"change_direction_round130_preregistration_2026-11-01.md"), str(source/"raw.json")}
    for parent in (source, priced, incumbent, *parents.values()):
        for name in ("features.json", "predictions.json", "folds.json", "source_hashes.json"):
            p = parent/name
            if p.exists():
                paths.add(str(p))
        for p, sha in load(parent/"source_hashes.json").items():
            assert digest(p) == sha, p
            paths.add(p)
    for n, comparison in zip(range(123, 130), ("latent", "quadratic", "local", "mass", "residual", "tilt", "context")):
        for suffix in ("verification_2026-10-31", "metrics_2026-10-31", "day_risk_audit_2026-10-31",
                       "pipeline_2026-11-01", f"{comparison}_comparison_2026-11-01"):
            p = workspace/f"change_direction_round{n}_{suffix}.json"
            assert load(p)["status"].startswith("PASS")
            paths.add(str(p))
        c = load(workspace/f"change_direction_round{n}_{comparison}_comparison_2026-11-01.json")
        assert c["report_sha256"] == digest(workspace/f"change_direction_round{n}_{comparison}_comparison_2026-11-01.md")
        for p, sha in c["source_hashes"].items():
            assert digest(p) == sha, p
            paths.add(p)
    final_path = workspace/"change_direction_round129_final_audit_2026-11-01.json"
    final = load(final_path)
    assert final["status"] == "PASS_FINAL_READBACK"
    paths.add(str(final_path))
    for p, sha in final["source_hashes"].items():
        assert digest(p) == sha, p
        paths.add(p)
    hashes = {p: digest(p) for p in paths}
    if not preflight:
        if verify:
            assert receipt is not None and not receipt.exists()
            assert hashes == load(output/"source_hashes.json") and POLICY == load(output/"policy.json")
        else:
            gate = load(workspace/"change_direction_round130_preflight_2026-10-31.json")
            assert gate["status"] == "PASS_PREFLIGHT" and gate["source_hashes"] == hashes
            assert output.parent.is_dir() and not output.exists()
            output.mkdir()
            save(output/"source_hashes.json", hashes)
            save(output/"policy.json", POLICY)
    history = PressureConversionHistory(raw, verify or preflight)
    features = history.build(native)
    assert all(features == load(p/"features.json") for p in parents.values())
    audit, leaves = dependency_audit(history, features)
    stats = {**history.checks, "independent_opponent_states": history.checks["independent_venue_states"],
        "independent_residual_vectors": history.checks["independent_residual_coordinates"],
        "independent_segment_posteriors": 2*len(features), "complete_refits": 0,
        "all_fold_target_pollution": 0, "feature_future_pollution": 0, "independent_scalers": 0,
        "scalar_probabilities": 0, "gradient_coordinates": 0, "independent_projection_subspaces": 0,
        "auxiliary_date_identity_checks": 0, "independent_latent_scalers": 0,
        "scalar_distance_coordinates": 0, "scalar_root_solves": 0,
        "supervision_date_identity_checks": 0, "local_optimizer_fits": 0,
        "parent_constant_optimizer_fits": 0, "independent_market_context_coordinates": 0,
        "exact_parent_records": 0}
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
        print("PREFLIGHT_PASS_130", flush=True)
        return
    if verify:
        assert features == load(output/"features.json") and audit == load(output/"causal_history.json")
    else:
        save(output/"features.json", features)
        save(output/"causal_history.json", audit)
    rawindex = {q["id"]: q for q in raw}
    fi = {}
    for q in features:
        r = rawindex[q["id"]]
        assert all(q[k] == r[k] for k in ("id", "date", "league", "home_id", "away_id", "label"))
        fi[q["id"]] = {**q, "training_auxiliary": auxiliary(r).tolist()}
        if q["id"] in pri:
            assert all(q[k] == pri[q["id"]][k] for k in ("id", "date", "league", "label"))
            fi[q["id"]]["market_probability"] = pri[q["id"]]["market_probability"]
    rows, folds = [], []
    for day in sorted({q["date"] for q in before}):
        for league in sorted({q["league"] for q in before if q["date"] == day}):
            originals = [q for q in before if q["date"] == day and q["league"] == league]
            targets = [fi[q["id"]] for q in originals]
            past = [q for q in fi.values() if q["date"] < day and q["league"] == league]
            training = [q for q in past if q["id"] in pri]
            pf = parent_folds[day, league]
            assert pf["target_ids"] == [q["id"] for q in targets]
            assert pf["priced_training_ids"] == [q["id"] for q in training]
            results, projections = {}, {}
            for name in SPECS:
                for q in training:
                    r = rawindex[q["id"]]
                    assert r["date"] < day and r["league"] == league and r["label"] == q["label"]
                    np.testing.assert_array_equal(q["training_auxiliary"], auxiliary(r))
                    stats["supervision_date_identity_checks"] += 1
                    stats["auxiliary_date_identity_checks"] += int("joint" in name)
                ps, record, grad = mass_fit(training, targets, name, verify)
                assert grad == (POLICY["coefficient_dimensions"][name] if verify else 0)
                parent_record = {k: v for k, v in record.items()
                                 if k not in ("target_affine_diagnostics", "affine_optimizer_fits")}
                assert parent_record == pf["projections"][PARENTS[name]]
                stats["exact_parent_records"] += 1
                stats["gradient_coordinates"] += grad
                stats["local_optimizer_fits"] += record["affine_optimizer_fits"]
                stats["parent_constant_optimizer_fits"] += record["local_optimizer_fits"]
                results[name], projections[name] = ps, record
                stats["complete_refits"] += 1
                if verify:
                    for qs, key in ((training, "training_market_context"), (targets, "target_market_context")):
                        independent = [scalar_context(pri[q["id"]]["market_probability"]) for q in qs]
                        np.testing.assert_allclose(independent, record[key], atol=1e-14, rtol=0)
                        stats["independent_market_context_coordinates"] += 3*len(qs)
                    for key in ("independent_scalers", "independent_latent_scalers", "independent_projection_subspaces"):
                        stats[key] += 1
                    for key in ("scalar_distance_coordinates", "scalar_root_solves"):
                        stats[key] += record[key]
                    stats["scalar_probabilities"] += len(targets)
                    changed = copy.deepcopy(targets)
                    for q in changed:
                        for field in ("label", "goals", "xg", "process_statistics", "training_auxiliary"):
                            q.pop(field, None)
                    assert mass_fit(training, changed, name)[0] == ps
                    for q in changed:
                        q.update(label=2, goals=[99, 88], xg=[77., 66.],
                            process_statistics=[[999.]*8]*2, training_auxiliary=[999.]*6)
                    assert mass_fit(training, changed, name)[0] == ps
                    stats["all_fold_target_pollution"] += 1
            if verify:
                changed_raw = copy.deepcopy(history.leagues[league])
                for q in changed_raw:
                    if q["date"] >= day:
                        q.update(label=2, goals=[99, 88], xg=[77., 66.], process_statistics=[[999.]*8]*2)
                changed_features = PressureConversionHistory(changed_raw).build(targets)
                for q, r in zip(targets, changed_features):
                    assert all(q[k] == r[k] for k in FEATURE_FIELDS)
                    r["market_probability"] = pri[r["id"]]["market_probability"]
                ci = {q["id"]: q for q in changed_raw}
                rebuilt = [{**q, "training_auxiliary": auxiliary(ci[q["id"]]).tolist()} for q in training]
                for name in SPECS:
                    assert mass_fit(rebuilt, changed_features, name)[0] == results[name]
                stats["feature_future_pollution"] += 1
            folds.append({"date": day, "league": league, "training_ids": [q["id"] for q in past],
                "native_training_ids": [q["id"] for q in past], "priced_training_ids": [q["id"] for q in training],
                "target_ids": [q["id"] for q in targets], "training_max_date": max(q["date"] for q in past),
                "projections": projections})
            for j, q in enumerate(originals):
                base = q["arms"]["advantage_ridge3"]
                arms = {"market": pri[q["id"]]["market_probability"],
                    "round22_best": q["arms"]["round22_best"], "round94_best": base}
                for n, control in controls.items():
                    arms.update({f"round{n}_"+a: p for a, p in control[q["id"]]["arms"].items()
                                 if a.startswith("latent_")})
                assert len(arms) == 66
                for name, ps in results.items():
                    arms[name] = ps[j]
                    arms[name+"_market25"] = (.25*np.array(ps[j])+.75*np.array(arms["market"])).tolist()
                    arms[name+"_round94_25"] = (.25*np.array(ps[j])+.75*np.array(base)).tolist()
                rows.append({**{k: q[k] for k in ("id", "date", "league", "label", "goals", "home", "away")},
                    "arms": arms})
        print("ROUND130", day, len(rows), stats["complete_refits"], "verified" if verify else "trained", flush=True)
    summary = summarize(rows, list(rows[0]["arms"]))
    assert len(rows) == len({q["id"] for q in rows}) == 258 and len(folds) == 88
    assert stats["complete_refits"] == stats["exact_parent_records"] == 264
    assert stats["local_optimizer_fits"] == stats["parent_constant_optimizer_fits"] == 774
    assert len(rows[0]["arms"]) == 75
    if verify:
        assert stats["all_fold_target_pollution"] == stats["independent_projection_subspaces"] == 264
        assert stats["independent_latent_scalers"] == 264 and stats["feature_future_pollution"] == 88
        assert stats["scalar_root_solves"] == 774 and stats["gradient_coordinates"] == 1936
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
