"""英超清洗射门固定组合：独立冻结路由、严格前日窗口及三轴同矩阵回执。"""
from datetime import datetime
import json
from pathlib import Path

import numpy as np
import scipy

from domain import league_market_runtime as market
from domain import league_score_runtime as score
from domain.actuarial_calibration import quoted_totals
from domain.fotmob_runtime import resolve_batch
from domain.prediction_evidence import BEIJING, parse_time
from scripts.research import research_clean_shot_history as clean
from scripts.research import research_joint_data_ablation as research
from scripts.research import research_joint_score_totals as joint
from storage.input_objects import load_input_object, store_input_object
from storage.revisions import RevisionRepository, digest

SCHEMA = "league_clean_shot_joint_trial_v1"
LEAGUE = "premier_league"
ARM = "clean_joint"


def selected_route(base_dir, league):
    rows = RevisionRepository(base_dir).history("league_clean_shot_model_route", league)
    return score.reference(rows[-1]) if rows else None


def resolve_route(base_dir, linked, league, as_of):
    row = RevisionRepository(base_dir).get_record((linked or {}).get("record_id"))
    body = (row or {}).get("payload") or {}
    if (not row or row["kind"] != "league_clean_shot_model_route" or row["entity"] != LEAGUE
            or league != LEAGUE or body.get("league") != league or body.get("schema") != SCHEMA
            or row["payload_hash"] != (linked or {}).get("payload_hash")
            or digest(body) != row["payload_hash"]
            or selected_route(base_dir, league) != linked
            or body.get("execution_selected") is not True
            or body.get("production_qualified") is not False
            or parse_time(body["effective_at"]) > parse_time(as_of)):
        raise ValueError("clean_shot_route_invalid_or_superseded")
    for path, expected in body["dependencies"].items():
        if score.sha(path) != expected:
            raise ValueError("clean_shot_execution_dependency_changed:" + path)
    if body["numerical_versions"] != [scipy.__version__, np.__version__]:
        raise ValueError("clean_shot_numerical_dependency_changed")
    if (market.selected_route(base_dir, league) != body["direction_route"]
            or score.selected_route(base_dir, league) != body["score_route"]):
        raise ValueError("clean_shot_base_route_superseded")
    return body


def window(target, facts):
    # Research windows copy labels only for evaluation; the live adapter supplies no labels.
    row = clean.windows([target | {"goals": None, "label": None}], facts)[0]
    if not row["clean_admitted"]:
        raise ValueError("clean_shot_previous_history_coldstart")
    if any(d["maximum_date"] >= target["date"] for d in row["dependencies"]):
        raise ValueError("clean_shot_window_time_conflict")
    return {key: row[key] for key in ("values", "dependencies")}


def live_window(base_dir, package, calculated, inputs):
    target = calculated["target"]
    repository = RevisionRepository(base_dir)
    body, _, facts = resolve_batch(repository, inputs["source"], league=LEAGUE,
                                   season=target["season"], as_of=inputs["as_of"])
    old = json.loads(load_input_object(repository, package["objects"]["clean_facts"]))
    history = [r for r in old if r["league"] == LEAGUE and r["season"] != target["season"]]
    # Current-season facts come exclusively from this direction receipt's refreshed batch.
    for fact in facts:
        day = parse_time(fact["kickoff"]).astimezone(BEIJING).date().isoformat()
        if day >= target["date"]:
            continue
        entry = body["documents"][fact["native_event_id"]]
        raw = load_input_object(repository, entry["body_object"]).encode("utf-8")
        history.append(clean.extract(fact | {"source": entry["source"]}, raw))
    if len({r["id"] for r in history}) != len(history):
        raise ValueError("clean_shot_duplicate_history")
    return window(target, history)


def project_matrix(q, p, line, quote, evidence):
    labels = ("主胜", "平局", "客胜")
    groups = []
    for i in range(3):
        cells = [(f"{k//(joint.GRID+1)}-{k%(joint.GRID+1)}", float(q[k]))
                 for k in np.flatnonzero(joint.O == i)]
        groups.append(sorted(cells, key=lambda item: (-item[1], item[0])))
    top = sorted([cell for group in groups for cell in group],
                 key=lambda item: (-item[1], item[0]))[:3]
    outcomes = [labels[0 if int(s.split("-")[0]) > int(s.split("-")[1])
                       else 1 if s.split("-")[0] == s.split("-")[1] else 2] for s, _ in top]
    selected = int(np.argmax(p))
    marginals = [float(q[joint.O == i].sum()) for i in range(3)]
    mean = float(q @ joint.T)
    scores = {
        "method": SCHEMA, "recipe": ARM, "qualification": "candidate_live_acceptance_pending",
        "score_order": "home-away", "probability_kind": "unconditional",
        "target_marginals": list(p), "projected_marginals": marginals,
        "maximum_marginal_error": max(abs(x-y) for x, y in zip(p, marginals)),
        "raw_grid_mass": float(q.sum()), "primary_direction": labels[selected],
        "primary_scores": groups[selected][:3],
        "cover_scores": {labels[i]: groups[i][:2] for i in range(3) if i != selected},
        "global_top3": top, "global_top3_outcomes": outcomes,
        "display_text": " / ".join(f"{s} {v:.1%}（{o}）" for (s, v), o in zip(top, outcomes)),
        "goal_intensities": {"home": float(q @ joint.H.ravel()), "away": float(q @ joint.A.ravel())},
        "goal_intensity_kind": "joint_matrix_expectation",
        "matrix_mean": mean, "clean_shot_evidence": evidence,
    }
    parts = [line-.25, line+.25] if round(line*4) % 2 else [line]
    units = np.mean([np.sign(joint.T-part) for part in parts], axis=0)
    distributions = {}
    for side, signed in (("over", units), ("under", -units)):
        dist = {k: float(q[signed == v].sum()) for k, v in zip(
            ("win", "half_win", "push", "half_loss", "loss"), (1, .5, 0, -.5, -1))}
        win = float(q @ np.maximum(signed, 0))
        loss = float(q @ np.maximum(-signed, 0))
        dist.update(win_stake=win, loss_stake=loss, nonpush_stake_share=win/(win+loss),
                    expected_net_return=win*(quote[side]-1)-loss)
        distributions[side] = dist
    return {"probabilities": list(p), "score_projection": scores, "totals_projection": {
        "line": line, "total_lambda": mean, "arm": ARM, "quote": quote,
        "distributions": distributions,
        "side": "over" if distributions["over"]["nonpush_stake_share"] > .5 else "under",
        "distribution_source": "same_joint_score_matrix", "production_qualified": False}}


def calculate(base_dir, package, calculated, inputs, score_package):
    target = calculated["target"]
    if (target["league"] != LEAGUE or target["date"] < package["cutoff"]
            or target["date"] <= package["maximum_training_date"]
            or parse_time(inputs["as_of"]) >= parse_time(target["kickoff"])):
        raise ValueError("clean_shot_model_time_or_league_conflict")
    # The direction executor revalidates real three markets, identity and capture at delivery.
    from domain.market_quality import assess_full_real_market
    snapshot = inputs["snapshot"]
    if not assess_full_real_market(snapshot)["passed"]:
        raise ValueError("clean_shot_real_three_markets_required")
    feature = live_window(base_dir, package, calculated, inputs)
    q = joint.base_matrix(score_package["model"], calculated["features"]["direction_features"],
                          calculated["probabilities"])
    row = {"base": calculated["probabilities"], "base_mean": float(q @ joint.T),
           "eligible": True, "values": feature["values"]}
    p, mean = research.predict(row, package["models"])
    matrix = joint.project(q, p, mean)
    line = research.water.valid_line(calculated["features"]["direction_features"][19])
    quote = quoted_totals(snapshot["大小球"], line)
    if not quote["available"]:
        raise ValueError("clean_shot_totals_quote_missing")
    return project_matrix(matrix, p, line, quote, feature)


def attach(base_dir, result):
    league = result.get("league_code")
    linked = selected_route(base_dir, league)
    if not linked or result.get("candidate_execution_status") != "complete":
        return result
    repository = RevisionRepository(base_dir)
    clock = datetime.now(BEIJING).isoformat()
    try:
        from domain.league_trial_delivery import receipt
        package = resolve_route(base_dir, linked, league, clock)
        original = result["candidate_receipt"]
        direction = receipt(repository, original, "league_market_inference_receipt")
        scores = receipt(repository, result["candidate_score_receipt"], "league_score_inference_receipt")
        if (scores["entity"] != direction["entity"]
                or scores["payload"]["direction_receipt"] != original
                or scores["payload"]["route"] != package["score_route"]
                or direction["payload"]["inputs"]["route"] != package["direction_route"]):
            raise ValueError("clean_shot_base_receipt_binding_conflict")
        score_package = score.resolve_route(base_dir, package["score_route"], league, clock)
        calculated = direction["payload"]["calculated"]
        projected = calculate(base_dir, package, calculated, direction["payload"]["inputs"], score_package)
        if datetime.now(BEIJING) >= parse_time(calculated["target"]["kickoff"]):
            raise ValueError("clean_shot_freeze_after_kickoff")
        row = repository.append("league_clean_shot_inference_receipt", direction["entity"], {
            "schema": SCHEMA, "route": linked, "direction_receipt": original,
            "score_receipt": result["candidate_score_receipt"], "as_of": clock,
            "joint_projection": projected, "production_qualified": False})
        result.update(candidate_clean_shot_status="complete", candidate_clean_shot_receipt=score.reference(row),
                      candidate_clean_shot_projection=projected)
    except (ValueError, KeyError, TypeError, OSError, ImportError) as exc:
        result.update(candidate_clean_shot_status="blocked", candidate_clean_shot_error=str(exc))
        repository.append("league_clean_shot_execution_failure", str(result.get("match_id") or league),
                          {"route": linked, "as_of": clock, "error": str(exc), "production_qualified": False})
    return result


def enable(base_dir, *, cutoff):
    from domain import league_trial_delivery as trial
    base, clock = Path(base_dir), datetime.now(BEIJING).isoformat()
    if cutoff < parse_time(clock).date().isoformat():
        raise ValueError("clean_shot_enable_cutoff_in_past")
    work = base.parent
    folder = work / "joint_clean_shot_ablation_2026-11-03"
    paths = {name: folder / (name+".json") for name in
             ("input_rows", "predictions", "folds", "policy", "summary", "verification")}
    paths.update(clean_facts=work / "clean_shot_history_2026-11-03/clean_facts.json",
                 audit=work / "joint_data_validation_2026-11-03.json")
    texts = {name: path.read_text() for name, path in paths.items()}
    data = {name: json.loads(text) for name, text in texts.items()}
    if (data["audit"]["status"] != "PASS" or data["verification"]["status"] != "PASS"
            or data["verification"]["targets"] != 250
            or not data["verification"]["same_day_future_label_poison"]
            or not data["verification"]["full_denominator_checked"]):
        raise ValueError("clean_shot_research_unverified")
    for relative, expected in data["audit"]["artifact_sha256"].items():
        if score.sha(work / relative) != expected:
            raise ValueError("clean_shot_research_artifact_changed:" + relative)
    for path, expected in data["policy"]["sources"].items():
        if score.sha(path) != expected:
            raise ValueError("clean_shot_research_source_changed:" + path)
    rows = [r for r in data["input_rows"] if r["league"] == LEAGUE and r["date"] < cutoff and r["eligible"]]
    if len(rows) != 49 or len({r["id"] for r in rows}) != len(rows):
        raise ValueError("clean_shot_training_denominator_conflict")
    targets = {r["id"]: r for r in json.loads(
        (work / "fotmob_market_score_verified_2026-11-02/training_rows.json").read_text())}
    features = {r["id"]: r for r in json.loads(
        (work / "clean_shot_history_2026-11-03/input_rows.json").read_text())}
    direction_rows = {r["id"]: r for r in json.loads(
        (work / "league_data_routes_verified_2026-11-02/predictions.json").read_text())}
    history_rows = json.loads((work / "fotmob_direction_training_2026-11-02/training_rows.json").read_text())
    for row in rows:
        target = targets[row["id"]]
        recomputed = window(target, data["clean_facts"])
        probabilities = direction_rows[row["id"]]["arms"]["recommended"]
        baseline = joint.base_matrix(score.fit(LEAGUE, row["date"], history_rows, list(targets.values())),
                                     target["direction_features"], probabilities)
        if (digest(recomputed["values"]) != digest(row["values"])
                or recomputed["dependencies"] != features[row["id"]]["dependencies"]
                or row["date"] != target["date"] or row["label"] != target["label"]
                or row["goals"] != target["goals"] or row["total"] != sum(target["goals"])
                or row["base"] != probabilities or abs(row["base_mean"]-float(baseline @ joint.T)) > 1e-10):
            raise ValueError("clean_shot_training_feature_recomputation_conflict")
    models = research.fit(rows, research.CLEAN[ARM], ARM)
    alternate = research.fit(rows, research.CLEAN[ARM], ARM, True)
    error = max(max(abs(a-b) for a, b in zip(research.predict(r, models)[0],
                                            research.predict(r, alternate)[0])) for r in rows)
    error = max(error, max(abs(research.predict(r, models)[1]-research.predict(r, alternate)[1])
                           for r in rows))
    if error > 2e-6 or any(not m["trained"] for m in models.values()):
        raise ValueError("clean_shot_model_independent_refit_conflict")
    direction, scores = market.selected_route(base, LEAGUE), score.selected_route(base, LEAGUE)
    market.resolve_route(base, direction, LEAGUE, clock)
    score.resolve_route(base, scores, LEAGUE, clock)
    dependencies = {str(p): score.sha(p) for p in (
        Path(__file__), Path(clean.__file__), Path(research.__file__), Path(joint.__file__),
        Path(research.state.__file__), Path(research.water.__file__),
        base / "domain/fotmob_history.py", base / "domain/fotmob_runtime.py",
        base / "domain/actuarial_calibration.py", base / "domain/totals_settlement.py",
        base / "domain/market_water.py")}
    repository = RevisionRepository(base)
    with repository.transaction() as connection:
        objects = {name: store_input_object(repository, text, connection=connection)
                   for name, text in texts.items()}
        body = {"schema": SCHEMA, "league": LEAGUE, "arm": ARM, "models": models,
                "cutoff": cutoff, "maximum_training_date": max(r["date"] for r in rows),
                "training_ids": [r["id"] for r in rows], "objects": objects,
                "dependencies": dependencies, "direction_route": direction, "score_route": scores,
                "numerical_versions": [scipy.__version__, np.__version__], "effective_at": clock,
                "execution_selected": True, "production_qualified": False,
                "authorization": "user_2026_11_03_switch_EPL_clean_joint_automatic",
                "independent_optimizer_max_error": error,
                "research_reference": data["summary"]["groups"][LEAGUE][ARM]}
        linked = score.reference(repository.append_in_transaction(connection,
            "league_clean_shot_model_route", LEAGUE, body, idempotency_key=digest(body)))
    return {"route": linked, "trial_delivery": trial.enable(base), **status(base)}


def status(base_dir):
    clock = datetime.now(BEIJING).isoformat()
    linked = selected_route(base_dir, LEAGUE)
    try:
        body = resolve_route(base_dir, linked, LEAGUE, clock)
        return {"execution_selected": True, "league": LEAGUE, "route": linked, "arm": ARM,
                "cutoff": body["cutoff"], "maximum_training_date": body["maximum_training_date"],
                "training_count": len(body["training_ids"]), "production_qualified": False}
    except (ValueError, KeyError, TypeError, OSError, ImportError) as exc:
        return {"execution_selected": False, "league": LEAGUE, "error": str(exc),
                "production_qualified": False}
