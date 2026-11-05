"""User-selected score recipes, with separate immutable routes and receipts."""
from datetime import datetime
import hashlib
import json
import math
from pathlib import Path

from domain.market_score_projection import project_market_scores
from domain.prediction_evidence import BEIJING, parse_time
from storage.input_objects import store_input_object
from storage.revisions import RevisionRepository, digest

SCHEMA = "league_score_market_shape_v1"
ROUTES = {
    "bundesliga": "market_total",
    "la_liga": "market_total_learned",
    "serie_a": "market_total_learned",
    "ligue_1": "rate",
    "premier_league": "baseline",
}


def reference(row):
    return {key: row[key] for key in ("record_id", "payload_hash")}


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def goal_rates(features):
    h = features[1] / (1 + math.exp(-features[0]))
    return h, features[1] - h


def fit(league, cutoff, history, markets):
    """Same recipes as the verified research; strictly earlier league dates."""
    old = [r for r in history if r["league"] == league and r["date"] < cutoff]
    past = [r for r in markets if r["league"] == league and r["date"] < cutoff]
    for row in old + past:
        if row["maximum_dependency_date"] >= row["date"]:
            raise ValueError("score_training_feature_time_conflict")
    weights = [.25 if r["season"] != "2026" else 1. for r in old]
    ratio = max(.7, min(1.4,
        (math.fsum(w * sum(r["goals"]) for r, w in zip(old, weights)) + 80 * 2.7) /
        (math.fsum(w * sum(goal_rates(r["direction_features"])) for r, w in zip(old, weights))
         + 80 * 2.7)))
    offset = max(-.25, min(.75,
        (math.fsum(sum(r["goals"]) - r["direction_features"][19] for r in past) + 80 * .25) /
        (len(past) + 80)))
    return {
        "league": league, "recipe": ROUTES[league], "cutoff": cutoff,
        "rate_ratio": ratio, "total_offset": offset,
        "maximum_training_date": max((r["date"] for r in old + past), default=None),
        "training_ids": {"history": [r["id"] for r in old], "market": [r["id"] for r in past]},
    }


def project(model, features, probabilities):
    """Exact 1X2 marginals; global top three and directional views are distinct."""
    h, a = goal_rates(features)
    recipe = model["recipe"]
    if recipe == "rate":
        h, a = h * model["rate_ratio"], a * model["rate_ratio"]
    elif recipe in ("market_total", "market_total_learned"):
        from scipy.optimize import brentq
        from scipy.stats import skellam
        line = features[19]
        offset = model["total_offset"] if recipe == "market_total_learned" else 0.
        total = line + offset
        if not math.isfinite(total) or not .5 < total < 10:
            raise ValueError("score_real_total_line_invalid")
        if not (len(probabilities) == 3 and all(math.isfinite(p) and p > 0 for p in probabilities)
                and abs(math.fsum(probabilities) - 1) < 1e-9):
            raise ValueError("score_market_probabilities_invalid")
        desired = probabilities[0] / (probabilities[0] + probabilities[2])
        def objective(share):
            home = skellam.sf(0, total * share, total * (1 - share))
            away = skellam.cdf(-1, total * share, total * (1 - share))
            return home / (home + away) - desired
        share = brentq(objective, 1e-6, 1 - 1e-6, xtol=1e-12)
        h, a = total * share, total * (1 - share)
    elif recipe != "baseline":
        raise ValueError("score_recipe_unknown")
    result = project_market_scores(h, a, probabilities)
    result.update(method=SCHEMA, recipe=recipe, goal_intensities={"home": h, "away": a},
                  display_policy="global_top3_with_outcome_labels_and_separate_directional_views",
                  qualification="user_selected_research_candidate_live_acceptance_pending")
    labels = ("主胜", "平局", "客胜")
    result["global_top3_outcomes"] = [
        labels[0 if int(score.split("-")[0]) > int(score.split("-")[1])
               else 1 if score.split("-")[0] == score.split("-")[1] else 2]
        for score, _ in result["global_top3"]]
    result["display_text"] = " / ".join(
        f"{score} {probability:.1%}（{label}）"
        for (score, probability), label in zip(result["global_top3"], result["global_top3_outcomes"]))
    return result


def enable(base_dir, *, cutoff):
    base = Path(base_dir)
    work = base.parent
    clock = datetime.now(BEIJING).isoformat()
    if cutoff < parse_time(clock).date().isoformat():
        raise ValueError("score_enable_cutoff_in_past")
    paths = {
        "history": work / "fotmob_direction_training_2026-11-02/training_rows.json",
        "market": work / "fotmob_market_score_verified_2026-11-02/training_rows.json",
        "verification": work / "score_optimized_league_candidate_2026-11-03.json",
    }
    texts = {name: path.read_text() for name, path in paths.items()}
    data = {name: json.loads(text) for name, text in texts.items()}
    verified = data["verification"]
    if (verified["verification"]["status"] != "PASS" or verified["routes"] != ROUTES
            or verified["verification"]["targets"] != 257):
        raise ValueError("score_candidate_research_unverified")
    repository = RevisionRepository(base)
    models = {league: fit(league, cutoff, data["history"], data["market"]) for league in ROUTES}
    import scipy
    dependencies = {str(path): sha(path) for path in (
        Path(__file__), base / "domain/market_score_projection.py")}
    with repository.transaction() as connection:
        objects = {name: store_input_object(repository, text, connection=connection)
                   for name, text in texts.items()}
        routes = {}
        for league, model in models.items():
            payload = {
                "schema": SCHEMA, "model": model, "league": league, "effective_at": clock,
                "execution_selected": True, "production_qualified": False,
                "authorization": "user_2026_11_03_direct_score_switch",
                "objects": objects, "dependencies": dependencies, "scipy_version": scipy.__version__,
                "research_reference": verified["summary"]["overall"]["result"],
            }
            row = repository.append_in_transaction(connection, "league_score_model_route",
                league, payload, idempotency_key=digest(payload))
            routes[league] = reference(row)
    return {"execution_selected": True, "production_qualified": False, "routes": routes,
            "research_reference": verified["summary"]["overall"]["result"]}


def selected_route(base_dir, league):
    rows = RevisionRepository(base_dir).history("league_score_model_route", league)
    return reference(rows[-1]) if rows else None


def resolve_route(base_dir, linked, league, as_of):
    row = RevisionRepository(base_dir).get_record((linked or {}).get("record_id"))
    body = (row or {}).get("payload") or {}
    if (not row or row["kind"] != "league_score_model_route" or row["entity"] != league
            or row["payload_hash"] != linked.get("payload_hash") or digest(body) != row["payload_hash"]
            or body.get("schema") != SCHEMA or body.get("league") != league
            or body.get("execution_selected") is not True or body.get("production_qualified") is not False
            or parse_time(body["effective_at"]) > parse_time(as_of)):
        raise ValueError("score_route_invalid")
    for path, expected in body["dependencies"].items():
        if sha(path) != expected:
            raise ValueError("score_execution_dependency_changed:" + path)
    import scipy
    if scipy.__version__ != body["scipy_version"]:
        raise ValueError("score_numerical_dependency_changed")
    return body


def calculate(base_dir, package, calculated):
    target = calculated["target"]
    model = package["model"]
    day = target["date"]
    if (target["league"] != package["league"] or day < model["cutoff"]
            or (model["maximum_training_date"] and day <= model["maximum_training_date"])):
        raise ValueError("score_model_cutoff_conflict")
    return project(model, calculated["features"]["direction_features"], calculated["probabilities"])


def attach(base_dir, result):
    """Consume the sealed direction receipt; never modify its calculated payload."""
    if result.get("candidate_execution_status") != "complete":
        return result
    league = result["league_code"]
    linked = selected_route(base_dir, league)
    if not linked:
        return result
    repository = RevisionRepository(base_dir)
    clock = datetime.now(BEIJING).isoformat()
    try:
        package = resolve_route(base_dir, linked, league, clock)
        original = result["candidate_receipt"]
        row = repository.get_record(original["record_id"])
        if (row["kind"] != "league_market_inference_receipt"
                or row["payload_hash"] != original["payload_hash"]
                or row["payload"]["calculated"] != result["candidate_result"]):
            raise ValueError("score_direction_receipt_conflict")
        calculated = row["payload"]["calculated"]
        if parse_time(clock) >= parse_time(calculated["target"]["kickoff"]):
            raise ValueError("score_freeze_after_kickoff")
        projected = calculate(base_dir, package, calculated)
        receipt = repository.append("league_score_inference_receipt", row["entity"], {
            "schema": SCHEMA, "route": linked, "direction_receipt": original, "as_of": clock,
            "score_projection": projected, "production_qualified": False})
        if projected != calculate(base_dir, package, calculated):
            raise ValueError("score_recomputation_conflict")
        if datetime.now(BEIJING) >= parse_time(calculated["target"]["kickoff"]):
            raise ValueError("score_freeze_after_kickoff")
        result.update(candidate_score_status="complete", candidate_score_projection=projected,
                      candidate_score_receipt=reference(receipt), candidate_score_route=linked)
    except (ValueError, KeyError, TypeError, OSError, ImportError) as exc:
        result.update(candidate_score_status="blocked", candidate_score_error=str(exc))
        repository.append("league_score_execution_failure", str(result.get("match_id") or league), {
            "route": linked, "direction_receipt": result.get("candidate_receipt"),
            "as_of": clock, "error": str(exc), "production_qualified": False})
    return result


def status(base_dir):
    clock = datetime.now(BEIJING).isoformat()
    leagues = {}
    for league in ROUTES:
        linked = selected_route(base_dir, league)
        try:
            body = resolve_route(base_dir, linked or {}, league, clock)
            leagues[league] = {"execution_selected": True, "route": linked,
                "recipe": body["model"]["recipe"], "cutoff": body["model"]["cutoff"],
                "training_counts": {k: len(v) for k, v in body["model"]["training_ids"].items()},
                "production_qualified": False}
        except (ValueError, KeyError, TypeError, OSError, ImportError) as exc:
            leagues[league] = {"execution_selected": False, "error": str(exc)}
    return {"checked_at": clock, "leagues": leagues, "production_qualified": False}
