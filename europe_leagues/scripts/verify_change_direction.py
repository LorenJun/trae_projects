"""独立复核变化研究：完整分母、原始依赖、同日污染测试和概率指标。"""
import argparse
from copy import deepcopy
from datetime import date
import hashlib
import json
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.research_change_direction import build_features, FEATURE_NAMES


def check_metrics(rows, arm, expected):
    confusion = [[0]*3 for _ in range(3)]
    logloss, brier = 0., 0.
    for r in rows:
        p = r["arms"][arm]
        if len(p) != 3 or any(not math.isfinite(v) or v <= 0 for v in p) or abs(sum(p)-1) > 1e-9:
            raise AssertionError("invalid_probabilities")
        label = r["label"]
        guess = max(range(3), key=lambda i: p[i])
        confusion[label][guess] += 1
        logloss -= math.log(p[label])
        brier += sum((v-int(k == label))**2 for k, v in enumerate(p))
    hits = sum(confusion[k][k] for k in range(3))
    assert expected["samples"] == len(rows)
    assert expected["hits"] == hits
    assert expected["confusion_actual_rows"] == confusion
    assert abs(expected["accuracy"]-100*hits/len(rows)) < 5.1e-5
    assert abs(expected["nll"]-logloss/len(rows)) < 5.1e-7
    assert abs(expected["brier"]-brier/len(rows)) < 5.1e-7


def run(round1, rounds, source, opponent, output):
    round1, source, opponent, output = map(Path, (round1, source, opponent, output))
    raw = json.loads((source/"training/raw_rows.json").read_text())
    ready = json.loads((source/"training/training_rows.json").read_text())
    features = json.loads((round1/"features.json").read_text())
    opp = json.loads((opponent/"features.json").read_text())
    raw_index, feature_index = {r["id"]: r for r in raw}, {r["id"]: r for r in features}
    recomputed = build_features(raw, ready, opp)
    assert len(features) == 1390
    for r in recomputed:
        actual = feature_index[r["id"]]
        assert r["change_features"] == actual["change_features"]
        assert len(r["change_features"]) == len(FEATURE_NAMES)
        for team, dependencies in zip((r["home_id"], r["away_id"]), r["change_dependency_ids"]):
            gap = 2 if r["season"] == "2025" else 1
            eligible = [q for q in raw if q["league"] == r["league"] and q["season"] == r["season"]
                        and team in (q["home_id"], q["away_id"])
                        and (date.fromisoformat(r["date"])-date.fromisoformat(q["date"])).days >= gap]
            assert set(dependencies) == {q["id"] for q in eligible}
            assert len(dependencies) >= 3
    mutation_tests = []
    for league in sorted({r["league"] for r in features}):
        day = max(r["date"] for r in features if r["league"] == league)
        targets = [r for r in ready if r["league"] == league and r["date"] == day]
        modified = deepcopy(raw)
        for r in modified:
            if r["date"] >= day:
                r["goals"], r["xg"], r["label"] = [90, 91], [80., 85.], 2
        mutated = build_features(modified, targets, opp)
        assert all(r["change_features"] == feature_index[r["id"]]["change_features"] for r in mutated)
        mutation_tests.append({"league": league, "day": day, "targets": len(targets), "passed": True})
    expected_market = {r["id"] for r in json.loads(
        (source/"verified/predictions.json").read_text()) if r["market_passed"]}
    audited = {}
    for directory in [round1, *map(Path, rounds)]:
        rows = json.loads((directory/"predictions.json").read_text())
        summary = json.loads((directory/"summary.json").read_text())
        assert len(rows) == 258 and {r["id"] for r in rows} == expected_market
        row_index = {r["id"]: r for r in rows}
        for r in rows:
            assert r["label"] == raw_index[r["id"]]["label"]
            assert r["goals"] == raw_index[r["id"]]["goals"]
        for arm, expected in summary["overall"].items():
            check_metrics(rows, arm, expected)
            for league, values in summary["by_league"].items():
                check_metrics([r for r in rows if r["league"] == league], arm, values[arm])
            for month, values in summary["by_month"].items():
                check_metrics([r for r in rows if r["date"][:7] == month], arm, values[arm])
        for f in json.loads((directory/"folds.json").read_text()):
            ids = f["training_ids"]
            training = (rows if summary["policy"]["schema"] == "change_nonlinear_residual_research_v1"
                        else features)
            assert set(ids) == {r["id"] for r in training
                                if r["league"] == f["league"] and r["date"] < f["date"]}
            for key in ("market_training_ids", "selection_ids", "threshold_training_ids"):
                if key in f:
                    assert all(row_index[mid]["league"] == f["league"]
                               and row_index[mid]["date"] < f["date"] for mid in f[key])
        for path, digest in json.loads((directory/"source_hashes.json").read_text()).items():
            assert hashlib.sha256(Path(path).read_bytes()).hexdigest() == digest, path
        audited[str(directory)] = {"samples": len(rows), "arms": len(summary["overall"]),
                                   "folds": len(json.loads((directory/"folds.json").read_text()))}
    report = {"status": "PASS", "feature_rows_recomputed": 1390, "feature_count": len(FEATURE_NAMES),
              "same_day_outcome_mutations": mutation_tests, "rounds": audited,
              "online_acceptance": False, "time_violations_detected": 0}
    if output.exists():
        raise ValueError("verification_output_exists")
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2)+"\n")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--round1", required=True)
    p.add_argument("--rounds", nargs="*", default=[])
    p.add_argument("--source", required=True)
    p.add_argument("--opponent", required=True)
    p.add_argument("--output", required=True)
    a = p.parse_args()
    run(a.round1, a.rounds, a.source, a.opponent, a.output)
