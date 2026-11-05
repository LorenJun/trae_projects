"""Retrain league draw research candidates; never install production configuration."""

import argparse
from collections import Counter
import csv
from datetime import datetime, timezone
import gzip
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from domain.draw_history import (DrawHistoryProvider, VERSION as HISTORY_VERSION,
                                ADAPTIVE_PACE_VERSION)
from domain.draw_joint_model import (PROFILES, RANK_PROFILES, VERSION, projected,
                                    qualification, history_ready,
                                    version_for_league)
from domain.draw_market_model import candidate
from domain.draw_classifier import fit, predict, outcome_probabilities
from domain.draw_validation_state import restore
from domain.prospective_validation import fingerprint
from domain.prediction_evidence import metrics
from domain.training_candidates import TrainingCandidateRegistry


def measure(rows, arm):
    picks = [r for r in rows if max(range(3), key=r[arm].__getitem__) == 1]
    actual = sum(r["y"] == 1 for r in rows)
    hit = sum(r["y"] == 1 for r in picks)
    return {**metrics([(r[arm], r["y"]) for r in rows]), "n": len(rows),
            "draw_picks": len(picks), "draw_hits": hit, "actual_draws": actual,
            "draw_precision": hit/len(picks) if picks else None,
            "draw_recall": hit/actual if actual else None}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--install", action="store_true")
    parser.add_argument("--register-candidate", action="store_true",
                        help="Register immutable research candidates; does not activate models")
    parser.add_argument("--leagues", nargs="+", choices=list(PROFILES), default=list(PROFILES))
    parser.add_argument("--state-evidence", type=Path, required=True,
                        help="Latest frozen CLI directory, with exact draw entrance states")
    args = parser.parse_args()
    if args.install:
        parser.error("--install retired: activation requires ManifestRegistry; use --register-candidate for research")
    args.output.mkdir(parents=True, exist_ok=False)
    training_path = ROOT/"config/draw_market_training_2026-27.json"
    policy_path = ROOT/"config/draw_market_model.json"
    source_inputs = {"training_input.json": training_path.read_bytes(),
                     "policy_input.json": policy_path.read_bytes(),
                     "producer.py": Path(__file__).read_bytes()}
    data = json.loads(source_inputs["training_input.json"])
    policy = json.loads(source_inputs["policy_input.json"])
    if fingerprint(data["rows"]) != data["rows_sha256"]:
        raise RuntimeError("bootstrap_integrity_mismatch")
    original_sha = data["rows_sha256"]
    provider = DrawHistoryProvider(ROOT)
    coverage = Counter()
    for row in data["rows"]:
        if row["league"] not in args.leagues:
            continue
        # Stable internal identity includes league/date followed by the canonical names.
        prefix = f'{row["league"]}_{row["date"].replace("-", "")}_'
        if not row["id"].startswith(prefix):
            raise RuntimeError("invalid_training_identity")
        home, away = row["id"][len(prefix):].split("_")
        values, audit = provider.features(league=row["league"], home=home,
                                          away=away, cutoff=row["date"])
        row["features"].update(values)
        row.update(home=home, away=away, history_audit=audit)
        for source, available in audit["availability"].items():
            coverage[f'{row["league"]}:{source}:{available}'] += 1
        for key in RANK_PROFILES[row["league"]]:
            coverage[f'{row["league"]}:{key}:{row["features"].get(key) is not None}'] += 1
    data.update(history_version=HISTORY_VERSION,
                feature_profiles={k: list(v) for k, v in PROFILES.items()},
                rank_feature_profiles={k: list(v) for k, v in RANK_PROFILES.items()},
                adaptive_pace_version=ADAPTIVE_PACE_VERSION,
                rows_sha256=fingerprint(data["rows"]),
                history_note="Retrospective dated real history; discovery and retrieval occurred on 2026-10-28. Not prospective evidence.")
    summary, evaluated, artifacts, folds = {}, [], {}, []
    queries, entrance_exclusions = [], []
    for file in sorted(args.state_evidence.glob("latest_*.json.gz")):
        raw = file.read_bytes()
        state_text = gzip.decompress(raw)
        source_inputs["state:" + file.name] = state_text
        source = json.loads(state_text)
        if source["failures"]:
            raise RuntimeError("source_execution_failures")
        for match in source["matches"]:
            fact, arm = match["record"], match["arms"]["after"]
            if not fact["after_gate"]["passed"] or fact["league"] not in args.leagues:
                continue
            diag = arm["context_audit"]["draw_market_model"]
            if not isinstance(diag.get("validation_state"), dict):
                entrance_exclusions.append({"id": fact["match_id"], "league": fact["league"],
                                            "reason": "exact_validation_state_missing"})
                continue
            hg, ag = map(int, fact["actual"].split("-"))
            query = {"id": fact["match_id"], "external_id": fact["external_match_id"],
                     "league": fact["league"], "date": fact["date"],
                     "home": fact["home"], "away": fact["away"],
                     "baseline": diag["baseline"], "market": diag["market"],
                     "final": list(arm["core"]["final_probabilities"][k]
                                   for k in ("home_win", "draw", "away_win")),
                     "validation_state": diag["validation_state"],
                     "y": 0 if hg > ag else 1 if hg == ag else 2}
            restore(query, evidence_mode="research")
            history, audit = provider.features(league=query["league"], home=query["home"],
                                               away=query["away"], cutoff=query["date"])
            query["features"] = {**diag.get("features", {}), **history}
            # Early unavailable diagnostics lack market features; such queries cannot fit yet.
            query["history_audit"] = audit
            queries.append(query)
    if not queries:
        (args.output / "input_validation.json").write_text(json.dumps({
            "status": "BLOCKED", "reason": "missing_exact_state_queries",
            "exclusions": entrance_exclusions, "production_activation_performed": False,
            "input_sha256": {name: hashlib.sha256(raw).hexdigest()
                             for name, raw in source_inputs.items()}}, ensure_ascii=False, indent=2))
        raise RuntimeError("missing_exact_state_queries")
    for league in args.leagues:
        rows, cache = [], {}
        for query in (q for q in queries if q["league"] == league):
            day = query["date"]
            if day not in cache:
                keys = RANK_PROFILES[league]
                new = fit(data["rows"], league=league, cutoff=day,
                          arm="league_draw_residual", feature_keys=keys, market_offset=True)
                old_keys = tuple(k.replace("pace_adaptive", "pace_change") for k in keys)
                old = fit(data["rows"], league=league, cutoff=day,
                          arm="league_draw_residual", feature_keys=old_keys, market_offset=True)
                cache[day] = new, old
            new, old = cache[day]
            if new is None or not history_ready(league, query["history_audit"]):
                continue
            assert new["training_max_date"] < day
            raw = outcome_probabilities(predict(query["features"], new, league=league, cutoff=day),
                                        query["baseline"])
            old_raw = outcome_probabilities(predict(query["features"], old, league=league, cutoff=day),
                                            query["baseline"])
            _, diag = candidate(data["rows"], league=league, cutoff=day,
                                values=query["features"], baseline=query["baseline"])
            eligibility = diag["adjustment_eligible"]
            def project(p):
                return projected(query["baseline"], p, {
                    "adjustment_eligible": eligibility,
                    "allow_flip": eligibility and max(range(3), key=p.__getitem__) == 1},
                    validation_row=query, evidence_mode="research")
            rows.append({**query, "reference": query["baseline"], "raw_joint": raw,
                         "joint": project(raw), "old_raw": old_raw, "old_joint": project(old_raw)})
            folds.append({"league": league, "query_date": day,
                          "training_n": new["training_n"],
                          "training_max_date": new["training_max_date"]})
        gate = qualification(rows)
        gate.update(evidence_mode="research", deployment_authorized=False)
        summary[league] = {"version": version_for_league(league), "qualification": gate,
                          **{arm: measure(rows, arm) for arm in (
                              "reference", "final", "market", "old_raw", "old_joint",
                              "raw_joint", "joint")}}
        evaluated.extend(rows)
        artifacts[league] = fit(data["rows"], league=league, cutoff="2026-10-28",
                               arm="league_draw_residual", feature_keys=RANK_PROFILES[league],
                               market_offset=True)
        print(json.dumps({"league": league, **summary[league]}, ensure_ascii=False), flush=True)
    policy.update(enabled=False, joint_model_enabled=False, mode="research_candidate",
                  deployment_authorized=False, adjustment_leagues=list(args.leagues),
                  adaptive_pace_version=ADAPTIVE_PACE_VERSION,
                  training_sha256=data["rows_sha256"],
                  application_note="仅为历史研究候选；独立LIVE验收与整包登记完成前不可启用。",
                  authorization="research_only")
    payload = {"version": VERSION, "generated_at": datetime.now(timezone.utc).isoformat(),
               "evaluation_mode": "retrospective_expanding_walk_forward",
               "training_n": len(data["rows"]), "coverage": dict(coverage),
               "by_league": summary, "folds": folds,
               "original_training_sha256": original_sha,
               "entrance_exclusions": entrance_exclusions,
               "evaluation_entrance": str(args.state_evidence),
               "note": "Current-season real dated data only. All discovery precedes future validation, not these reconstructed fixtures."}
    for name, obj in (("training.json", data), ("policy.json", policy), ("metrics.json", payload),
                      ("fitted_models.json", artifacts), ("predictions.json", evaluated)):
        (args.output/name).write_text(json.dumps(obj, ensure_ascii=False, indent=2))
    with (args.output/"predictions.csv").open("w") as stream:
        fields = ("id", "league", "date", "y", "reference_draw", "joint_draw",
                  "raw_joint_draw", "training_goal_available", "training_xg_available")
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for r in evaluated:
            writer.writerow(dict(zip(fields, (r["id"], r["league"], r["date"], r["y"],
                r["reference"][1], r["joint"][1], r["raw_joint"][1],
                r["history_audit"]["availability"]["goal"], r["history_audit"]["availability"]["xg"]))))
    if args.register_candidate:
        registry = TrainingCandidateRegistry(ROOT)
        documents = {name: (args.output / name).read_bytes() for name in (
            "training.json", "policy.json", "metrics.json", "fitted_models.json",
            "predictions.json", "predictions.csv")}
        references = {league: registry.register_research(
            league=league, producer="train_joint_draw_models", artifacts=documents,
            inputs=source_inputs, metadata={
                "version": version_for_league(league), "qualification": summary[league]["qualification"],
                "input_scope": "explicit_training_policy_state_only",
                "unbound_inputs": ["history_provider_files_and_transform_package"]})
            for league in args.leagues}
        (args.output / "candidate_registration.json").write_text(
            json.dumps(references, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
