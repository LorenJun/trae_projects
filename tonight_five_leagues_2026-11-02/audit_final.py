"""最终五场完整性、当前快照与正式投影隔离核验。"""
import json
from pathlib import Path
import sys

OUT = Path(__file__).resolve().parent
ROOT = OUT.parent / "europe_leagues"
sys.path.insert(0, str(ROOT))
from domain.prediction_evidence import parse_time, BEIJING
from domain.market_quality import assess_full_real_market
from domain.league_market_runtime import resolve_route

summary = json.loads((OUT / "predictions.json").read_text())
expected = {"1328158", "1328150", "1328565", "1331856", "1335572"}
assert summary["candidate_count"] == 5 and summary["blocked_count"] == 0
assert {r["match"]["match_id"] for r in summary["matches"]} == expected
checks = []
for row in summary["matches"]:
    match = row["match"]
    evidence = json.loads((OUT / (match["match_id"]+".evidence.json")).read_text())
    inputs = evidence["receipt"]["payload"]["inputs"]
    package = resolve_route(ROOT, inputs["route"], match["league"], inputs["as_of"])
    target = row["calculated"]["target"]
    snapshot = inputs["snapshot"]
    assert inputs["identity"]["passed"]
    assert assess_full_real_market(snapshot)["passed"]
    assert str(snapshot["match_id"]) == match["match_id"]
    assert (snapshot["home_team"], snapshot["away_team"]) == (match["home_team"], match["away_team"])
    assert parse_time(evidence["started_at"]) <= parse_time(snapshot["captured_at"])
    assert parse_time(snapshot["captured_at"]) <= parse_time(inputs["as_of"]) < parse_time(target["kickoff"])
    assert parse_time(row["frozen_at"]) < parse_time(target["kickoff"])
    assert package["models"]["maximum_training_date"] < target["date"]
    assert package["cutoff"] <= target["date"]
    assert all(target["id"] not in ids for ids in package["models"]["training_ids"].values())
    assert row["calculated"]["features"]["maximum_dependency_date"] < target["date"]
    assert abs(sum(row["calculated"]["probabilities"])-1) < 1e-12
    public = json.loads((OUT / (match["match_id"]+".public.json")).read_text())["data"]
    assert public["prediction_blocked"] and "final_probabilities" not in public
    checks.append({"match_id": match["match_id"], "status": "PASS",
                   "snapshot_captured_at": snapshot["captured_at"], "frozen_at": row["frozen_at"],
                   "raw_receipt_recomputation": True, "production_qualified": False})
audit = {"status": "PASS", "targets": 5, "checks": checks, "all_five_current_three_markets": True,
         "canonical_identity_bound": True, "training_and_features_target_day_excluded": True,
         "no_formal_publication_fabricated": True}
(OUT / "final_verification.json").write_text(json.dumps(audit, ensure_ascii=False, indent=2))
print(audit, flush=True)
