#!/usr/bin/env python3
"""Audit compatibility, then append unchanged frozen model packages on --apply."""
import argparse
from copy import deepcopy
from datetime import datetime
import json
from pathlib import Path
import sys

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE))
from domain import league_market_runtime as market
from domain import league_clean_shot_runtime as clean
from domain import league_trial_activation as activation
from domain.prediction_evidence import BEIJING
from storage.revisions import RevisionRepository, digest


def revalidate(*, apply=False, repair_company_lines=False, verify_frozen=False):
    repository = RevisionRepository(BASE)
    allowed = {str(BASE / "domain" / name) for name in (
        "market_quality.py", "league_market_runtime.py", "fotmob_runtime.py")}
    health = activation.status(BASE)
    if not all(item["authorized"] for item in health["leagues"].values()):
        raise ValueError("existing_user_authorization_required")
    packages = []
    directions = {}
    for league in activation.trial.score.ROUTES:
        direction_changed = False
        for runtime, kind in ((market, "league_market_model_route"),
                              (clean, "league_clean_shot_model_route")):
            linked = runtime.selected_route(BASE, league)
            if not linked:
                continue
            row = repository.get_record(linked["record_id"])
            body = deepcopy(row["payload"])
            changed = {p: {"old": h, "new": market.sha(p)}
                       for p, h in body["dependencies"].items() if market.sha(p) != h}
            if set(changed) - allowed:
                raise ValueError("unreviewed_dependency_change:" + str(set(changed) - allowed))
            if kind == "league_market_model_route":
                directions[league] = (linked, body)
                direction_changed = bool(changed)
            if (repair_company_lines and kind == "league_market_model_route"
                    and body.get("company_line_adapter") != "native_company_line_v1"):
                direction_changed = True
            if changed or direction_changed:
                packages.append((kind, league, row, body, changed))
    if not packages and not verify_frozen:
        return {"status": health["status"], "changed_routes": [], "models_retrained": False}
    historical = market.verify_historical(BASE, market.source_rows(BASE.parent))
    checks = []
    # Replay genuine frozen inputs with the original parameters and original as-of.
    for league in activation.trial.score.ROUTES:
        _, package = directions[league]
        candidates = []
        for row in repository.list_records("league_market_inference_receipt"):
            payload = row["payload"]
            if payload["calculated"]["target"]["league"] != league:
                continue
            old = repository.get_record(payload["inputs"]["route"]["record_id"])["payload"]
            if digest(old["models"]) == digest(package["models"]):
                candidates.append(row)
        if not candidates:
            raise ValueError("frozen_compatibility_sample_missing:" + league)
        for row in sorted(candidates, key=lambda r: r["recorded_at"])[-3:]:
            inputs = row["payload"]["inputs"]
            original = deepcopy(repository.get_record(inputs["route"]["record_id"])["payload"])
            changed = {p for p, h in original["dependencies"].items() if market.sha(p) != h}
            if changed - allowed:
                raise ValueError("unreviewed_frozen_dependency_change:" + str(changed - allowed))
            for path in changed:
                original["dependencies"][path] = market.sha(path)
            calculated = market.calculate(BASE, original, inputs["identity"], inputs["source"],
                                          inputs["snapshot"], inputs["as_of"])
            if digest(calculated) != digest(row["payload"]["calculated"]):
                raise ValueError("frozen_compatibility_recomputation_conflict:" + row["record_id"])
            checks.append({"league": league, "receipt": market.reference(row),
                           "calculated_hash": digest(calculated)})
    feature_checks = []
    if repair_company_lines:
        for league, (_, package) in directions.items():
            updated = {**package, "company_line_adapter": "native_company_line_v1"}
            for check in (c for c in checks if c["league"] == league):
                old = repository.get_record(check["receipt"]["record_id"])["payload"]
                inputs = old["inputs"]
                repaired = market.calculate(BASE, updated, inputs["identity"], inputs["source"],
                                            inputs["snapshot"], inputs["as_of"])
                feature_checks.append({
                    "league": league, "receipt": check["receipt"],
                    "old_paired_ah_n": len(old["calculated"]["market_review_snapshot"]["paired_ah"]),
                    "new_paired_ah_n": len(repaired["market_review_snapshot"]["paired_ah"]),
                    "probability_delta": [a-b for a, b in zip(
                        repaired["probabilities"], old["calculated"]["probabilities"])],
                    "repaired_calculated_hash": digest(repaired)})
    report = {"status": "VERIFIED", "historical_recipe": historical, "frozen_checks": checks,
              "company_line_feature_checks": feature_checks,
              "models_retrained": False, "old_records_unchanged": True,
              "production_qualified": False,
              "changed_routes": [{"kind": kind, "league": league, "changes": changed}
                                 for kind, league, _, _, changed in packages]}
    if not packages:
        return {**report, "status": health["status"], "compatibility_status": "VERIFIED"}
    if not apply:
        return report
    clock = datetime.now(BEIJING).isoformat()
    refs = {}
    with repository.transaction() as connection:
        for kind, league, row, body, changed in packages:
            latest = connection.execute(
                "SELECT record_id FROM revisions WHERE kind=? AND entity=? "
                "ORDER BY revision DESC LIMIT 1", (kind, league)).fetchone()
            if latest[0] != row["record_id"]:
                raise ValueError("route_changed_during_revalidation")
            for path, expected in body["dependencies"].items():
                if market.sha(path) != changed.get(path, {}).get("new", expected):
                    raise ValueError("source_changed_during_revalidation:" + path)
            protected = {k: v for k, v in body.items()
                         if k not in ("dependencies", "effective_at", "compatibility_repair",
                                      "direction_route", "company_line_adapter")}
            for path, change in changed.items():
                body["dependencies"][path] = change["new"]
            body["effective_at"] = clock
            if repair_company_lines and kind == "league_market_model_route":
                body["company_line_adapter"] = "native_company_line_v1"
            body["compatibility_repair"] = {
                "authorization": "user_20261108_repair_critical_prediction_failures",
                "predecessor": market.reference(row), "changes": changed,
                "models_retrained": False, "protected_package_hash": digest(protected),
                "company_line_feature_checks": feature_checks,
                "frozen_checks": checks, "historical_recipe": historical}
            if kind == "league_clean_shot_model_route":
                body["direction_route"] = refs.get(("league_market_model_route", league),
                                                   directions[league][0])
            if digest(protected) != digest({k: v for k, v in body.items()
                    if k not in ("dependencies", "effective_at", "compatibility_repair",
                                 "direction_route", "company_line_adapter")}):
                raise ValueError("frozen_package_changed")
            saved = repository.append_in_transaction(connection, kind, league, body,
                                                       idempotency_key=digest(body))
            refs[(kind, league)] = market.reference(saved)
    report["activation"] = activation.enable(BASE)
    report["status"] = report["activation"]["status"]
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--repair-company-lines", action="store_true",
                        help="Append prospective native-company-line adapter; preserve legacy replay.")
    parser.add_argument("--verify-frozen", action="store_true",
                        help="Verify historical and bound receipts even when dependencies are unchanged.")
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    result = revalidate(apply=args.apply, repair_company_lines=args.repair_company_lines,
                        verify_frozen=args.verify_frozen)
    args.report.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps({"status": result["status"], "models_retrained": False,
                      "frozen_checks": len(result.get("frozen_checks", []))}))
