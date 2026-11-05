"""复核校正状态与原生过程研究的依赖、同日隔离及逐场概率。"""
import argparse
from copy import deepcopy
from datetime import date
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.research_change_adjusted_state import build_features, elo_history
from scripts.research_change_process import build_features as process_features, bind_statistics
from scripts.research_native_walkforward import LEAGUES
from scripts.verify_change_direction import check_metrics
import numpy as np


def verify_features(raw, actual, recomputed, dependency_key, team_only):
    index = {r["id"]: r for r in actual}
    assert len(index) == len(actual) == len(recomputed) == 1390
    for row in recomputed:
        np.testing.assert_allclose(row["change_features"], index[row["id"]]["change_features"],
                                   rtol=0, atol=1e-12)
        gap = 2 if row["season"] == "2025" else 1
        eligible = [r for r in raw if r["league"] == row["league"] and r["season"] == row["season"]
                    and (date.fromisoformat(row["date"])-date.fromisoformat(r["date"])).days >= gap]
        groups = row[dependency_key] if team_only else [row[dependency_key]]
        for side, ids in enumerate(groups):
            team = row[("home_id", "away_id")[side]]
            expected = {r["id"] for r in eligible if not team_only or team in (r["home_id"], r["away_id"])}
            assert set(ids) == expected
    return index


def run(source, round4, round5, output, extra=()):
    source, round4, output = map(Path, (source, round4, output))
    raw = json.loads((source/"training/raw_rows.json").read_text())
    ready = json.loads((source/"training/training_rows.json").read_text())
    adjusted = json.loads((round4/"features.json").read_text())
    indexed = verify_features(raw, adjusted, build_features(raw, ready), "adjusted_dependency_ids", False)
    mutation_checks = []
    for league in sorted({r["league"] for r in ready}):
        day = max(r["date"] for r in ready if r["league"] == league)
        targets = [r for r in ready if r["league"] == league and r["date"] == day]
        polluted = deepcopy(raw)
        for row in polluted:
            if row["date"] >= day:
                row.update(xg=[90., 95.], goals=[80, 82], label=2)
        recomputed = build_features(polluted, targets)
        for row in recomputed:
            np.testing.assert_allclose(row["change_features"], indexed[row["id"]]["change_features"],
                                       rtol=0, atol=1e-12)
        # Reversing source ordering must not change simultaneous same-day ratings.
        past = [r for r in raw if r["league"] == league and r["date"] < day]
        one, _ = elo_history(past)
        two, _ = elo_history(list(reversed(past)))
        for k in (0, 1):
            for team in one[k]:
                assert abs(one[k][team]-two[k][team]) < 1e-10
        mutation_checks.append({"league": league, "date": day, "targets": len(targets),
                                "same_day_future_mutation": "PASS", "elo_order_invariance": "PASS"})
    directories = [round4]
    if round5:
        round5 = Path(round5)
        payloads = {}
        for code, league in LEAGUES.items():
            payloads[league, "2025"] = json.loads((round5/(code+"_2025.raw")).read_text())
            payloads[league, "2026"] = json.loads((ROOT.parent/
                "admission_source_completion_2026-10-31/native_features"/(code+".raw")).read_text())
        enriched, evidence, errors = bind_statistics(raw, payloads)
        assert not errors and len(enriched) == len(raw)
        process = json.loads((round5/"features.json").read_text())
        pi = verify_features(enriched, process, process_features(enriched, adjusted),
                             "process_dependency_ids", True)
        capture = json.loads((round5/"capture_audit.json").read_text())
        assert capture["bindings"] == evidence
        for check in mutation_checks:
            polluted = deepcopy(enriched)
            day, league = check["date"], check["league"]
            for row in polluted:
                if row["date"] >= day:
                    row["process_statistics"] = [[99.]*8, [88.]*8]
            targets = [r for r in adjusted if r["league"] == league and r["date"] == day]
            for row in process_features(polluted, targets):
                np.testing.assert_allclose(row["change_features"], pi[row["id"]]["change_features"],
                                           rtol=0, atol=1e-12)
            check["process_mutation"] = "PASS"
        directories.append(round5)
    directories.extend(map(Path, extra))
    expected = {r["id"] for r in json.loads((source/"verified/predictions.json").read_text())
                if r["market_passed"]}
    raw_index = {r["id"]: r for r in raw}
    rounds = {}
    for directory in directories:
        rows = json.loads((directory/"predictions.json").read_text())
        summary = json.loads((directory/"summary.json").read_text())
        assert len(rows) == 258 and {r["id"] for r in rows} == expected
        for row in rows:
            assert row["label"] == raw_index[row["id"]]["label"]
            assert row["goals"] == raw_index[row["id"]]["goals"]
        for arm, metric in summary["overall"].items():
            check_metrics(rows, arm, metric)
            for league, metrics in summary["by_league"].items():
                check_metrics([r for r in rows if r["league"] == league], arm, metrics[arm])
            for month, metrics in summary["by_month"].items():
                check_metrics([r for r in rows if r["date"][:7] == month], arm, metrics[arm])
        folds = json.loads((directory/"folds.json").read_text())
        for fold in folds:
            training = rows if fold.get("training_scope") == "prior_market_rows" else adjusted
            assert set(fold["training_ids"]) == {r["id"] for r in training
                if r["league"] == fold["league"] and r["date"] < fold["date"]}
            if fold["maximum_training_date"] is not None:
                assert fold["maximum_training_date"] < fold["date"]
        for path, digest in json.loads((directory/"source_hashes.json").read_text()).items():
            assert hashlib.sha256(Path(path).read_bytes()).hexdigest() == digest
        rounds[str(directory)] = {"samples": 258, "arms": len(summary["overall"]), "folds": len(folds)}
    report = {"status": "PASS", "feature_rows_recomputed": 1390, "rounds": rounds,
              "mutations": mutation_checks, "time_violations_detected": 0,
              "scope": "research_not_online_acceptance"}
    if output.exists():
        raise ValueError("output_exists")
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2)+"\n")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source", required=True)
    p.add_argument("--round4", required=True)
    p.add_argument("--round5")
    p.add_argument("--extra", nargs="*", default=[])
    p.add_argument("--output", required=True)
    a = p.parse_args()
    run(a.source, a.round4, a.round5, a.output, a.extra)
