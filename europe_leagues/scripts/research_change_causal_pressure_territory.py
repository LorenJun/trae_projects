"""第121轮完整压迫与推进创新三分类；严格逐日核验258场。"""
import argparse
import copy
import hashlib
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scripts.research_change_pressure_territory_history import PressureTerritoryHistory, POLICY as HISTORY
from scripts.research_change_causal_opponent_changepoint import audit_inputs, age_days
from scripts.research_change_team_changepoint import fit, verify_fit, vector
from scripts.research_change_group_information import prepare_inputs
from scripts.research_change_three_seasons import load, save
from scripts.research_change_direction import summarize

SPECS = {"pressure_territory_native": ["cp", False, .03],
         "pressure_territory_offset": ["cp", True, .3],
         "pressure_territory_joint_offset": ["joint", True, .3]}
POLICY = {**HISTORY, "schema": "causal_pressure_territory_classifier_v1", "specs": SPECS,
          "full_target_denominator": 258, "raw_pool": 3908, "native_pool": 3686,
          "priced_pool": 1433, "old_weight": .25, "current_weight": 1.,
          "feature_dimension": 24, "joint_dimension": 122,
          "offset_bound": .6, "intercept_l2": .1, "fixed_blends": [.25],
          "no_label_consumption": "feature_history_only_training_uses_prior_labels"}


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def dependency_audit(history, features):
    """枚举历史窗；验证每层依赖后再展开，避免拿最终日期掩盖历史污染。"""
    state_rows = []
    for key, (base, deps) in sorted(history.states.items()):
        league, day, season = key
        gap = 1 if season == "2026" else 2
        expected = sorted([q for q in history.raw if q["league"] == league and
                           gap <= age_days(day, q["date"]) <= 365],
                          key=lambda q: (q["date"], q["id"]))
        assert deps == [q["id"] for q in expected]
        state_rows.append({"league": league, "date": day, "season": season,
                           "base": base.tolist(), "dependency_ids": deps})
    ri = {r["id"]: r for r in history.raw}
    observation_rows = []
    for (ident, side), (residual, deps) in sorted(history.observations.items()):
        q = ri[ident]
        gap = 1 if q["season"] == "2026" else 2
        opponent = q[("away_id", "home_id")[side]]
        past = sorted([p for p in history.raw if p["league"] == q["league"] and
                       gap <= age_days(q["date"], p["date"]) <= 365],
                      key=lambda p: (p["date"], p["id"]))
        opponent_rows = [p for p in past if opponent in (p["home_id"], p["away_id"])][-8:]
        assert deps == sorted({p["id"] for p in past+opponent_rows})
        assert all(ri[p]["date"] < q["date"] for p in deps)
        observation_rows.append({"id": ident, "side": side, "residual": residual.tolist(),
                                 "dependency_ids": deps,
                                 "opponent_dependency_ids": [p["id"] for p in opponent_rows]})
    leaves = 0
    for q in features:
        gap = 1 if q["season"] == "2026" else 2
        for side, team in enumerate((q["home_id"], q["away_id"])):
            tail = sorted([p for p in history.raw if p["league"] == q["league"] and
                           team in (p["home_id"], p["away_id"]) and
                           gap <= age_days(q["date"], p["date"]) <= 365],
                          key=lambda p: (p["date"], p["id"]))[-24:]
            assert q["cp_dependency_ids"][side] == [p["id"] for p in tail]
            deps = {p["id"] for p in tail}
            for p in tail:
                deps.update(history.observations[p["id"], int(p["away_id"] == team)][1])
            assert q["pressure_nested_dependency_ids"][side] == sorted(deps)
            assert all(ri[ident]["league"] == q["league"] and ri[ident]["date"] < q["date"]
                       for ident in deps)
            leaves += len(deps)
    return {"states": state_rows, "observations": observation_rows}, leaves


def execute(workspace, output, verify, receipt, preflight=False):
    source = workspace/"change_direction_recovered_history_2026-10-31"
    priced = workspace/"change_direction_round39_2026-10-31"
    incumbent = workspace/"change_direction_round94_2026-10-31"
    control = workspace/"change_direction_round120_2026-10-31"
    diagnostic = workspace/"change_direction_pressure_territory_diagnostic_2026-11-01"
    native, raw, before = load(source/"features.json"), load(source/"raw.json"), load(incumbent/"predictions.json")
    prices, _ = prepare_inputs(source, priced, workspace/"change_direction_round22_2026-10-31")
    pri = {r["id"]: r for r in prices}
    controls = {r["id"]: r for r in load(control/"predictions.json")}
    paths = {str(Path(__file__).resolve()), str(source/"raw.json"), str(source/"features.json"),
             str(priced/"features.json"), str(incumbent/"predictions.json"),
             str(control/"predictions.json"), str(diagnostic/"receipt.json"),
             str(ROOT/"scripts/research_change_pressure_territory_history.py"),
             str(ROOT/"scripts/research_change_pressure_territory_pipeline.py"),
             str(ROOT/"scripts/research_change_team_changepoint.py"),
             str(ROOT/"scripts/research_change_causal_opponent_changepoint.py"),
             str(workspace/"change_direction_round121_preregistration_2026-11-01.md")}
    d = load(diagnostic/"receipt.json")
    assert d["status"] == "PASS_DIAGNOSTIC_ONLY"
    assert (d["target_rows"], d["folds"], d["future_pollution_folds"]) == (258, 88, 88)
    for hashes in (d["source_hashes"], d["artifact_hashes"]):
        for p, sha in hashes.items():
            assert digest(p) == sha, p
            paths.add(p)
    assert digest(diagnostic/"report.md") == d["report_sha256"]
    paths.add(str(diagnostic/"report.md"))
    for parent in (source, priced, incumbent, control):
        paths.add(str(parent/"source_hashes.json"))
        for p, sha in load(parent/"source_hashes.json").items():
            assert digest(p) == sha, p
            paths.add(p)
    for suffix in ("verification_2026-10-31", "metrics_2026-10-31", "day_risk_audit_2026-10-31",
                   "pipeline_2026-11-01"):
        p = workspace/f"change_direction_round120_{suffix}.json"
        assert load(p)["status"].startswith("PASS")
        paths.add(str(p))
    hashes = {p: digest(p) for p in paths}
    assert (len(native), len(raw), len(pri), len(before)) == (3686, 3908, 1433, 258)
    assert set(controls) == {r["id"] for r in before}
    if not preflight:
        if verify:
            assert receipt is not None and not receipt.exists()
            assert hashes == load(output/"source_hashes.json") and POLICY == load(output/"policy.json")
        else:
            gate = load(workspace/"change_direction_round121_preflight_2026-10-31.json")
            assert gate["status"] == "PASS_PREFLIGHT" and gate["source_hashes"] == hashes
            assert output.parent.is_dir() and not output.exists()
            output.mkdir()
            save(output/"source_hashes.json", hashes)
            save(output/"policy.json", POLICY)
    history = PressureTerritoryHistory(raw, verify or preflight)
    features = history.build(native)
    assert features == load(diagnostic/"features.json")
    assert all(len(vector(r, "cp")) == 24 and len(vector(r, "joint")) == 122 for r in features)
    # Audits must exist identically in training and verification.
    audit, leaves = dependency_audit(history, features)
    stats = {**history.checks, "independent_opponent_states": history.checks["independent_venue_states"],
             "independent_residual_vectors": history.checks["independent_residual_coordinates"],
             "independent_segment_posteriors": 2*len(features),
             "frozen_base_feature_rows": len(features), "complete_refits": 0,
             "all_fold_target_pollution": 0, "feature_future_pollution": 0,
             "independent_scalers": 0, "scalar_probabilities": 0, "gradient_coordinates": 0}
    if verify or preflight:
        stats.update(audit_inputs(raw, features, audit, priced, before, hashes))
        stats["independent_nested_dependency_leaves"] = leaves
    if preflight:
        assert not output.exists() and receipt is not None and not receipt.exists()
        for p, sha in hashes.items():
            assert digest(p) == sha
        save(receipt, {"status": "PASS_PREFLIGHT", **stats, "source_hashes": hashes})
        print("PREFLIGHT_PASS_121", {k: v for k, v in stats.items() if k != "target_gates"}, flush=True)
        return
    if verify:
        assert features == load(output/"features.json") and audit == load(output/"causal_history.json")
    else:
        save(output/"features.json", features)
        save(output/"causal_history.json", audit)
    fi = {r["id"]: r for r in features}
    for ident in pri:
        fi[ident] = {**fi[ident], "market_probability": pri[ident]["market_probability"]}
    rows, folds, probed = [], [], set()
    for day in sorted({r["date"] for r in before}):
        for league in sorted({r["league"] for r in before if r["date"] == day}):
            originals = [r for r in before if r["date"] == day and r["league"] == league]
            targets = [fi[r["id"]] for r in originals]
            for r, q in zip(originals, targets):
                assert all(r[k] == q[k] for k in ("id", "date", "league", "label", "goals"))
            past = [r for r in fi.values() if r["date"] < day and r["league"] == league]
            priced_past = [r for r in past if r["id"] in pri]
            results = {}
            for name, spec in SPECS.items():
                training = priced_past if spec[1] else past
                ps, info = fit(training, targets, spec)
                results[name] = ps
                stats["complete_refits"] += 1
                if verify:
                    stats["gradient_coordinates"] += verify_fit(training, targets, ps, spec, info, league not in probed)
                    stats["independent_scalers"] += 1
                    stats["scalar_probabilities"] += len(targets)
                    changed = copy.deepcopy(targets)
                    for q in changed:
                        q.update(label=2, goals=[99, 88], xg=[77., 66.], process_statistics=[[999.]*8]*2)
                    assert fit(training, changed, spec)[0] == ps
                    stats["all_fold_target_pollution"] += 1
            if verify:
                changed_raw = copy.deepcopy(history.leagues[league])
                for q in changed_raw:
                    if q["date"] >= day:
                        q.update(label=2, goals=[99, 88], xg=[77., 66.], process_statistics=[[999.]*8]*2)
                changed = PressureTerritoryHistory(changed_raw).build(targets)
                for q, r in zip(targets, changed):
                    for field in ("cp_features", "cp_dependency_ids", "pressure_nested_dependency_ids"):
                        assert q[field] == r[field]
                stats["feature_future_pollution"] += 1
            probed.add(league)
            folds.append({"date": day, "league": league, "native_training_ids": [r["id"] for r in past],
                          "priced_training_ids": [r["id"] for r in priced_past],
                          "training_ids": [r["id"] for r in past], "target_ids": [r["id"] for r in targets],
                          "training_max_date": max(r["date"] for r in past)})
            for j, r in enumerate(originals):
                base = r["arms"]["advantage_ridge3"]
                arms = {"market": pri[r["id"]]["market_probability"],
                        "round22_best": r["arms"]["round22_best"], "round94_best": base}
                arms.update({"round120_"+n: p for n, p in controls[r["id"]]["arms"].items()
                             if n.startswith("quadratic_fixture")})
                for n, ps in results.items():
                    arms[n] = ps[j]
                    arms[n+"_market25"] = (.25*np.array(ps[j])+.75*np.array(arms["market"])).tolist()
                    arms[n+"_round94_25"] = (.25*np.array(ps[j])+.75*np.array(base)).tolist()
                rows.append({**{k: r[k] for k in ("id", "date", "league", "label", "goals", "home", "away")},
                             "arms": arms})
        print(day, len(rows), stats["complete_refits"], "verified" if verify else "trained", flush=True)
    summary = summarize(rows, list(rows[0]["arms"]))
    assert len(rows) == len({r["id"] for r in rows}) == 258 and len(folds) == 88
    assert stats["complete_refits"] == 264
    if verify:
        assert stats["all_fold_target_pollution"] == 264 and stats["feature_future_pollution"] == 88
    for p, sha in hashes.items():
        assert digest(p) == sha, p
    if verify:
        assert rows == load(output/"predictions.json") and folds == load(output/"folds.json")
        assert summary == load(output/"summary.json")
        save(receipt, {"status": "PASS", "full_target_denominator": 258, **stats,
                       "untouched_holdout": False, "production_activation": False})
    else:
        for n, value in (("predictions", rows), ("folds", folds), ("summary", summary)):
            save(output/(n+".json"), value)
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
