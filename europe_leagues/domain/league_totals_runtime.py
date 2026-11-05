"""Frozen league totals candidates, independent of direction and score routes."""
from datetime import datetime
import json
from pathlib import Path

from domain.actuarial_calibration import quoted_totals, totals_distribution
from domain.league_score_runtime import reference, sha
from domain.market_quality import assess_full_real_market
from domain.prediction_evidence import BEIJING, parse_time
from scripts.research import research_league_totals_water as research
from storage.revisions import RevisionRepository, digest

SCHEMA = "league_totals_trial_v1"
ARMS = {"la_liga": "same_line_water", "bundesliga": "calibration"}


def selected_route(base_dir, league):
    rows = RevisionRepository(base_dir).history("league_totals_model_route", league)
    return reference(rows[-1]) if rows else None


def resolve_route(base_dir, linked, league, as_of):
    row = RevisionRepository(base_dir).get_record((linked or {}).get("record_id"))
    body = (row or {}).get("payload") or {}
    if (not row or row["kind"] != "league_totals_model_route" or row["entity"] != league
            or row["payload_hash"] != (linked or {}).get("payload_hash")
            or digest(body) != row["payload_hash"] or body.get("schema") != SCHEMA
            or body.get("execution_selected") is not True
            or body.get("production_qualified") is not False
            or parse_time(body["effective_at"]) > parse_time(as_of)
            or selected_route(base_dir, league) != linked):
        raise ValueError("totals_route_invalid_or_superseded")
    for path, expected in body["dependencies"].items():
        if sha(path) != expected:
            raise ValueError("totals_execution_dependency_changed:" + path)
    import scipy
    import numpy
    if body["numerical_versions"] != [scipy.__version__, numpy.__version__]:
        raise ValueError("totals_numerical_dependency_changed")
    return body


def calculate(package, calculated, snapshot):
    target = calculated["target"]
    if not assess_full_real_market(snapshot)["passed"]:
        raise ValueError("totals_real_three_markets_required")
    line = research.valid_line(calculated["features"]["direction_features"][19])
    market = snapshot["大小球"]
    quote = quoted_totals(market, line)
    if not quote["available"]:
        raise ValueError(quote["reason"])
    companies = [r for r in market["companies"] if r.get("company") == quote["company"]]
    if len(companies) != 1:
        raise ValueError("totals_quote_company_ambiguous")
    prices = {"over_decimal": quote["over"], "under_decimal": quote["under"]}
    base_mean = research.implied_mean(line, prices)
    values, evidence = research.water_features(market, line)
    if target["date"] < package["activation_cutoff"]:
        raise ValueError("totals_activation_cutoff_conflict")
    mean = research.predict({"league": target["league"], "date": target["date"],
                             "base_mean": base_mean, "values": values}, package["model"])
    distributions = totals_distribution(mean, line)
    side = "over" if distributions["over"]["nonpush_stake_share"] > .5 else "under"
    for key, distribution in distributions.items():
        distribution["expected_net_return"] = (
            distribution["win_stake"] * (quote[key] - 1) - distribution["loss_stake"])
    return {"line": line, "total_lambda": mean, "baseline_lambda": base_mean,
            "side": side, "arm": package["model"]["arm"], "quote": quote,
            "distributions": distributions, "water_values": values, "water_evidence": evidence,
            "production_qualified": False}


def attach(base_dir, result):
    league = result.get("league_code")
    linked = selected_route(base_dir, league)
    if not linked or result.get("candidate_execution_status") != "complete":
        return result
    repository = RevisionRepository(base_dir)
    clock = datetime.now(BEIJING).isoformat()
    try:
        package = resolve_route(base_dir, linked, league, clock)
        original = result["candidate_receipt"]
        row = repository.get_record(original["record_id"])
        if (row["kind"] != "league_market_inference_receipt"
                or row["payload_hash"] != original["payload_hash"]
                or digest(row["payload"]) != row["payload_hash"]
                or row["payload"]["calculated"] != result["candidate_result"]):
            raise ValueError("totals_direction_receipt_conflict")
        if parse_time(clock) >= parse_time(row["payload"]["calculated"]["target"]["kickoff"]):
            raise ValueError("totals_freeze_after_kickoff")
        projected = calculate(package, row["payload"]["calculated"], row["payload"]["inputs"]["snapshot"])
        receipt = repository.append("league_totals_inference_receipt", row["entity"], {
            "schema": SCHEMA, "route": linked, "direction_receipt": original,
            "as_of": clock, "totals_projection": projected, "production_qualified": False})
        result.update(candidate_totals_status="complete", candidate_totals_projection=projected,
                      candidate_totals_receipt=reference(receipt))
    except (ValueError, KeyError, TypeError, OSError, ImportError) as exc:
        result.update(candidate_totals_status="blocked", candidate_totals_error=str(exc))
        repository.append("league_totals_execution_failure", str(result.get("match_id") or league),
                          {"route": linked, "as_of": clock, "error": str(exc)})
    return result


def enable(base_dir, *, cutoff):
    from domain import league_trial_delivery as trial
    base = Path(base_dir)
    work = base.parent / "league_totals_water_2026-11-03"
    verification = json.loads((work / "verification.json").read_text())
    candidates = json.loads((work / "candidate_models.json").read_text())
    if verification["status"] != "PASS" or verification["targets"] != 250:
        raise ValueError("totals_research_unverified")
    for path, expected in verification["source_hashes"].items():
        if sha(path) != expected:
            raise ValueError("totals_research_source_changed:" + path)
    clock = datetime.now(BEIJING).isoformat()
    if cutoff < parse_time(clock).date().isoformat():
        raise ValueError("totals_enable_cutoff_in_past")
    import scipy
    import numpy
    dependencies = {str(p): sha(p) for p in (
        Path(__file__), Path(research.__file__), base / "domain/actuarial_calibration.py",
        base / "domain/totals_settlement.py", base / "domain/market_water.py",
        work / "candidate_models.json", work / "verification.json")}
    repository = RevisionRepository(base)
    routes = {}
    for league, arm in ARMS.items():
        candidate = candidates[league]
        model = candidate["model"]
        if (not candidate["research_gate_passed"] or candidate["arm"] != arm
                or not model["trained"] or model["maximum_training_date"] >= cutoff):
            raise ValueError("totals_model_unqualified")
        body = {"schema": SCHEMA, "league": league, "model": model,
                "effective_at": clock, "activation_cutoff": cutoff, "dependencies": dependencies,
                "numerical_versions": [scipy.__version__, numpy.__version__],
                "execution_selected": True, "production_qualified": False,
                "authorization": "user_2026_11_03_enable_automatic_predictions"}
        routes[league] = reference(repository.append(
            "league_totals_model_route", league, body, idempotency_key=digest(body)))
    return {"routes": routes, "trial_delivery": trial.enable(base_dir),
            "execution_selected": True, "production_qualified": False}


def status(base_dir):
    clock = datetime.now(BEIJING).isoformat()
    leagues = {}
    for league in ARMS:
        linked = selected_route(base_dir, league)
        try:
            body = resolve_route(base_dir, linked, league, clock)
            leagues[league] = {"execution_selected": True, "route": linked,
                              "arm": body["model"]["arm"], "cutoff": body["activation_cutoff"],
                              "maximum_training_date": body["model"]["maximum_training_date"]}
        except (ValueError, KeyError, TypeError, OSError, ImportError) as exc:
            leagues[league] = {"execution_selected": False, "error": str(exc)}
    return {"leagues": leagues, "production_qualified": False}
