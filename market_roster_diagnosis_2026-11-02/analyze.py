"""固定两场诊断：真实源字段审计、残差分解及去截距重拟合；不切生产。"""
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path

import numpy as np
from scipy.optimize import minimize
from scipy.special import logsumexp, softmax

WORK = Path(__file__).resolve().parent.parent
OUT = Path(__file__).resolve().parent
PROJECT = WORK / "europe_leagues"
sys.path.insert(0, str(PROJECT))
from domain.prediction_evidence import parse_time
from scripts.research.research_market_advantage_fusion import independent_metrics


def read(path):
    return json.loads(path.read_text())


def save(name, data):
    (OUT / name).write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n")


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def refit(train, model, method, direction=False):
    raw = np.array([r["roster"]["values"]["injuries"] for r in train])
    X = (raw - model["means"]) / model["scales"]
    offset = np.log([r["arms"]["base"] for r in train])
    y = np.array([r["label"] for r in train])
    truth = np.eye(3)[y]
    shape = (2,) if direction else (2, 3)
    def objective(flat):
        beta = np.outer(flat, [1., 0., -1.]) if direction else flat.reshape(shape)
        z = offset + X @ beta
        loss = (logsumexp(z, axis=1) - z[np.arange(len(y)), y]).mean()
        # Same L2 penalty on the actual three-class coefficient matrix.
        loss += .5 * np.sum(beta ** 2)
        grad = X.T @ (softmax(z, axis=1) - truth) / len(y) + beta
        if direction:
            grad = grad @ np.array([1., 0., -1.])
        return float(loss), grad.ravel()
    opt = {"gtol": 1e-9, "maxiter": 600}
    if method == "L-BFGS-B":
        opt["ftol"] = 1e-15
    fitted = minimize(objective, np.zeros(int(np.prod(shape))), jac=True,
                      method=method, options=opt)
    assert max(abs(objective(fitted.x)[1])) < 1e-6
    return np.outer(fitted.x, [1., 0., -1.]) if direction else fitted.x.reshape(shape)


def main():
    paths = [
        WORK / "fotmob_market_score_verified_2026-11-02/training_rows.json",
        WORK / "market_roster_verified_2026-11-02/predictions.json",
        WORK / "market_roster_verified_2026-11-02/folds.json",
        PROJECT / "okooo_save_snapshot.py", PROJECT / "domain/lineup_quality.py",
        PROJECT / "domain/market_roster_features.py",
        PROJECT / "scripts/research/research_market_roster_ablation.py",
        PROJECT / ".okooo-scraper/runtime/data_model_completion_20261030/lineup_observation.json",
        Path(__file__),
    ]
    hashes = {str(p): digest(p) for p in paths}
    save("registration.json", {
        "purpose": "posthoc_mechanism_diagnosis_not_model_selection",
        "arms": ["base", "injuries", "remove_fitted_intercept",
                 "refit_no_intercept", "refit_direction_only"],
        "ridge": 1, "minimum_training": 12, "standardization": "same_prior_fold",
        "parameter_search": False, "production_activation": False,
        "same_league_strict_prior_beijing_date": True, "source_hashes": hashes,
    })
    source = read(paths[0])
    rows, folds = read(paths[1]), read(paths[2])
    by = {r["id"]: r for r in rows}
    counts = Counter()
    field_audit, issues, conflicts = [], [], []
    for row in source:
        a = row["market_snapshot"].get("阵容") or {}
        if not a.get("found"):
            counts["missing_roster"] += 1
            continue
        cap = parse_time(a.get("captured_at"))
        start = parse_time(row["kickoff"])
        group = "untimed" if cap is None else "prematch" if cap < start else "postmatch"
        counts[group] += 1
        teams = a.get("source_teams") or []
        players = [a.get(s + "_starting_xi") or [] for s in ("home", "away")]
        ids = [p.get("player_id") for team in players for p in team]
        record = {
            "id": row["id"], "match_id": row["market_snapshot"].get("match_id"),
            "group": group, "captured_at": a.get("captured_at"), "kickoff": row["kickoff"],
            "source": a.get("source"), "xi_counts": list(map(len, players)),
            "player_ids_present": sum(bool(i) for i in ids),
            "source_teams": teams, "declared_match_id": a.get("match_id"),
            "confirmation_basis": a.get("confirmation_basis"),
        }
        field_audit.append(record)
        if group == "prematch":
            counts["prematch_with_player_ids"] += int(any(ids))
            counts["prematch_with_source_teams"] += int(bool(teams))
            counts["prematch_complete_XI_names"] += int(all(len(p) == 11 for p in players))
            counts["prematch_T60"] += int((start - cap).total_seconds() <= 3600)
            for side in ("home", "away"):
                ps = a.get(side + "_injuries") or []
                n, v = a.get(side + "_injury_count"), a.get(side + "_injury_value_wan")
                summed = sum(float(p["value_wan"]) for p in ps)
                starters = {p["name"] for p in a.get(side + "_starting_xi", [])}
                overlap = [p["name"] for p in ps
                           if p["name"] in starters and p["status"] in ("injured", "suspended")]
                if overlap or n is not None and n != len(ps) or v is not None and v != summed:
                    issues.append(record | {
                        "side": side, "page_injury_count": n, "parsed_count": len(ps),
                        "page_injury_value_wan": v, "parsed_value_wan": summed,
                        "starter_absence_name_overlap": overlap,
                        "player_identity_proven": False,
                        "cause": "count_parser_or_source_semantics_unconfirmed",
                    })
        for side in ("home", "away"):
            sv, tv = a.get(side + "_starting_value_wan"), a.get(side + "_squad_value_wan")
            if sv is not None and tv is not None and sv > tv:
                ps = a.get(side + "_starting_xi") or []
                conflicts.append(record | {"side": side, "starting": sv, "squad": tv,
                    "player_sum": sum(float(p["value_wan"]) for p in ps),
                    "player_count": len(ps), "own_time_proven": cap is not None})
    # Only the four already reported source issues are used for the sum cross-check.
    original_issues = read(WORK / "market_roster_verified_2026-11-02/roster_source_issues.json")
    conflict_ids = {r["id"] for r in original_issues}
    conflicts = [r for r in conflicts if r["id"] in conflict_ids]
    counts["injury_count_mismatch_sides"] = sum(
        i["page_injury_count"] is not None and i["page_injury_count"] != i["parsed_count"]
        for i in issues)
    counts["injury_count_mismatch_matches"] = len({i["id"] for i in issues
        if i["page_injury_count"] is not None and i["page_injury_count"] != i["parsed_count"]})
    counts["starter_absence_overlap_matches"] = len({i["id"] for i in issues
                                                  if i["starter_absence_name_overlap"]})
    counts["starter_absence_overlap_sides"] = sum(bool(i["starter_absence_name_overlap"]) for i in issues)
    # Check current exact-match snapshots for independent roster timestamps.
    source_by_id = {str(r["market_snapshot"].get("match_id")): r for r in source}
    current, recovered = [], []
    for p in sorted((PROJECT / ".okooo-scraper/snapshots").rglob("*.json")):
        try:
            data = read(p)
        except (OSError, ValueError):
            continue
        bound = source_by_id.get(str(data.get("match_id")))
        if bound is None:
            continue
        a = data.get("阵容") or {}
        current.append({"path": str(p), "sha256": digest(p),
                        "match_id": data.get("match_id"),
                        "captured_at": a.get("captured_at"), "confirmed": a.get("confirmed")})
        if a.get("captured_at") and not (bound["market_snapshot"].get("阵容") or {}).get("captured_at"):
            recovered.append(current[-1])
    diagnostics, maxerror = [], 0.
    output_rows = []
    for r in rows:
        output_rows.append(r | {"arms": {k: r["arms"]["base"] for k in
            ("base", "remove_fitted_intercept", "refit_no_intercept", "refit_direction_only")}
            | {"injuries": r["arms"]["injuries"]}})
    outputs_by = {r["id"]: r for r in output_rows}
    for f in folds:
        m = f["models"]["injuries"]
        targets = [by[i] for i in f["target_ids"]
                   if by[i]["modes"]["injuries"] == "roster_residual_executed"]
        if not targets:
            continue
        train = [by[i] for i in m["training_ids"]]
        assert len(train) >= 12 and all(t["league"] == f["league"] and t["date"] < f["date"] for t in train)
        raw = np.array([t["roster"]["values"]["injuries"] for t in train])
        assert np.allclose(raw.mean(0), m["means"], atol=1e-14)
        assert np.allclose(raw.std(0), m["scales"], atol=1e-14)
        beta = np.array(m["beta"])
        no_int = refit(train, m, "L-BFGS-B")
        direction = refit(train, m, "L-BFGS-B", True)
        independent = [refit(train, m, "BFGS"), refit(train, m, "BFGS", True)]
        for t in targets:
            values = np.array(t["roster"]["values"]["injuries"])
            x = (values - m["means"]) / m["scales"]
            contribution = np.r_[1., x][:, None] * beta
            base = np.array(t["arms"]["base"])
            full = softmax(np.log(base) + contribution.sum(0))
            assert np.max(abs(full - t["arms"]["injuries"])) < 1e-12
            candidates = {
                "remove_fitted_intercept": softmax(np.log(base) + x @ beta[1:]),
                "refit_no_intercept": softmax(np.log(base) + x @ no_int),
                "refit_direction_only": softmax(np.log(base) + x @ direction),
            }
            for name, p in candidates.items():
                outputs_by[t["id"]]["arms"][name] = p.tolist()
            for b, name in zip(independent, ("refit_no_intercept", "refit_direction_only")):
                maxerror = max(maxerror, float(np.max(abs(softmax(np.log(base) + x @ b) - candidates[name]))))
            y = t["label"]
            diagnostics.append({
                "id": t["id"], "league": f["league"], "date": f["date"],
                "training_ids": m["training_ids"], "training_label_counts": dict(Counter(i["label"] for i in train)),
                "training_min": raw.min(0).tolist(), "training_max": raw.max(0).tolist(),
                "target_features": values.tolist(), "standardized_features": x.tolist(),
                "outside_training_range": ((values < raw.min(0)) | (values > raw.max(0))).tolist(),
                "coefficient_rows": beta.tolist(),
                "logit_contributions_intercept_value_count": contribution.tolist(),
                "draw_vs_home_logodds_contributions": (contribution[:, 1] - contribution[:, 0]).tolist(),
                "draw_vs_away_logodds_contributions": (contribution[:, 1] - contribution[:, 2]).tolist(),
                "probabilities": outputs_by[t["id"]]["arms"],
                "true_label": y,
                "individual_nll": {name: float(-np.log(p[y])) for name, p in outputs_by[t["id"]]["arms"].items()},
                "no_intercept_beta": no_int.tolist(), "direction_beta": direction.tolist(),
            })
    assert maxerror < 2e-6
    assert [r["id"] for r in rows] == [r["id"] for r in output_rows]
    assert len({r["id"] for r in rows}) == 257
    summary = {"source_counts": dict(counts), "current_snapshot_records": len(current),
        "recovered_own_timestamp_candidates": recovered,
        "diagnostic_targets": len(diagnostics),
        "independent_refit_max_probability_difference": maxerror,
        "all_metrics": {n: independent_metrics(output_rows, n) for n in output_rows[0]["arms"]},
        "posthoc_diagnostic_not_holdout": True, "production_activation": False}
    assert hashes == {str(p): digest(p) for p in paths}
    save("source_fields.json", field_audit)
    save("source_consistency_issues.json", issues)
    save("value_conflicts.json", conflicts)
    save("current_snapshot_audit.json", current)
    save("residual_decomposition.json", diagnostics)
    save("diagnostic_predictions.json", output_rows)
    save("summary.json", summary)
    save("verification.json", {"status": "PASS", "source_hashes": hashes,
        "unique_denominator": 257, "strict_prior_league_training_checked": True,
        "actual_saved_residual_recomputed": True, "independent_optimizer_error": maxerror,
        "source_time_inherited": False, "production_activation": False,
        "scope": "existing_frozen_training_and_two_actual_targets_not_online_acceptance"})
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    print(json.dumps(diagnostics, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
