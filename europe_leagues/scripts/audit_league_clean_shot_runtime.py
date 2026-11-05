"""独立复算英超49场固定清洗组合，在隔离账本冻结最新训练包；不切生产路由。"""
import argparse
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from domain import league_clean_shot_runtime as runtime
from domain import league_trial_delivery as trial
from storage.revisions import RevisionRepository


def run(output, cutoff):
    work = ROOT.parent
    folder = work / "joint_clean_shot_ablation_2026-11-03"
    rows = [r for r in json.loads((folder / "input_rows.json").read_text()) if r["league"] == runtime.LEAGUE]
    expected = {r["id"]: r["arms"][runtime.ARM] for r in
                json.loads((folder / "predictions.json").read_text()) if r["league"] == runtime.LEAGUE}
    markets = json.loads((work / "fotmob_market_score_verified_2026-11-02/training_rows.json").read_text())
    market = {r["id"]: r for r in markets}
    history = json.loads((work / "fotmob_direction_training_2026-11-02/training_rows.json").read_text())
    maximum, evaluated = 0., []
    for day in sorted({r["date"] for r in rows}):
        past = [r for r in rows if r["date"] < day and r["eligible"]]
        models = runtime.research.fit(past, runtime.research.CLEAN[runtime.ARM], runtime.ARM)
        poisoned = [r | {"total": 99, "label": (r["label"]+1) % 3}
                    if r["date"] >= day else r for r in rows]
        if runtime.research.fit([r for r in poisoned if r["date"] < day and r["eligible"]],
                                runtime.research.CLEAN[runtime.ARM], runtime.ARM) != models:
            raise ValueError("audit_clean_same_day_future_label_conflict")
        for row in [r for r in rows if r["date"] == day]:
            m = market[row["id"]]
            q = runtime.joint.base_matrix(runtime.score.fit(runtime.LEAGUE, day, history, markets),
                                          m["direction_features"], row["base"])
            p, mean = runtime.research.predict(row, models)
            matrix = runtime.joint.project(q, p, mean, independent=True)
            result = runtime.project_matrix(matrix, p, row["line"], row["quote"], {})
            exp = expected[row["id"]]
            projection = result["score_projection"]
            maximum = max(maximum, abs(projection["matrix_mean"]-exp["matrix_mean"]),
                          max(abs(a-b) for a, b in zip(p, exp["probabilities"])))
            if ([s for s, _ in projection["global_top3"]] != [s for s, _ in exp["scores"]]
                    or result["totals_projection"]["side"] != exp["side"]):
                raise ValueError("audit_clean_runtime_historical_ranking_conflict")
            for label, probability in exp["distribution"].items():
                actual = result["totals_projection"]["distributions"][exp["side"]][label]
                maximum = max(maximum, abs(actual-probability))
            value = runtime.joint.evaluate(matrix, row, p)
            evaluated.append({"id": row["id"], "arms": {runtime.ARM: value}})
    if len(evaluated) != 49 or maximum > 2e-6:
        raise ValueError("audit_clean_runtime_denominator_or_numerics_conflict")
    with TemporaryDirectory() as directory:
        isolated = RevisionRepository(directory)
        # Only ledger writes are redirected; all existing base routes are genuinely validated.
        with patch.object(runtime, "RevisionRepository", return_value=isolated), \
             patch.object(trial, "enable", return_value={"isolated_authorization_not_activated": True}):
            prepared = runtime.enable(ROOT, cutoff=cutoff)
            body = isolated.get_record(prepared["route"]["record_id"])["payload"]
            runtime.resolve_route(ROOT, prepared["route"], runtime.LEAGUE,
                                  runtime.datetime.now(runtime.BEIJING).isoformat())
    report = {"status": "PASS", "historical_rows": 49, "same_day_future_label_poison": True,
              "runtime_independent_projection_max_error": maximum,
              "runtime_metrics": runtime.joint.metrics(evaluated, runtime.ARM),
              "training_count": len(body["training_ids"]),
              "maximum_training_date": body["maximum_training_date"],
              "independent_optimizer_max_error": body["independent_optimizer_max_error"],
              "isolated_freeze_verified": True, "automatic_route_activated": False,
              "production_qualified": False}
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2)+"\n")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--cutoff", required=True)
    args = parser.parse_args()
    print(json.dumps(run(args.output.resolve(), args.cutoff), ensure_ascii=False))
