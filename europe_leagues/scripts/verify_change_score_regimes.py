"""复核九类比分状态边际概率及仅过去日期训练，重算完整队列。"""
import argparse
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scripts.research_change_score_regimes import SPECS, fit_predict, joint_label
from scripts.verify_change_direction import check_metrics


def run(source, current, output):
    source, current, output = map(lambda p: Path(p).resolve(), (source, current, output))
    features = json.loads((current/"features.json").read_text())
    fi = {r["id"]: r for r in features}
    before = json.loads((source/"predictions.json").read_text())
    oi = {r["id"]: r for r in before}
    rows = json.loads((current/"predictions.json").read_text())
    assert len(rows) == len({r["id"] for r in rows}) == len(oi) == 258
    assert {r["id"] for r in rows} == set(oi)
    for r in rows:
        assert all(r[k] == oi[r["id"]][k] for k in ("date", "league", "label", "goals"))
        for name, joint in r["joint_probabilities"].items():
            assert min(joint) >= 0 and np.isfinite(joint).all()
            np.testing.assert_allclose(sum(joint), 1., rtol=0, atol=1e-12)
            expected = [sum(joint[c] for c in range(outcome, 9, 3)) for outcome in range(3)]
            np.testing.assert_allclose(expected, r["arms"][name], rtol=0, atol=1e-12)
    summary = json.loads((current/"summary.json").read_text())
    for arm, metric in summary["overall"].items():
        check_metrics(rows, arm, metric)
        for league, arms in summary["by_league"].items():
            check_metrics([r for r in rows if r["league"] == league], arm, arms[arm])
        for month, arms in summary["by_month"].items():
            check_metrics([r for r in rows if r["date"][:7] == month], arm, arms[arm])
    folds = json.loads((current/"folds.json").read_text())
    assert len(folds) == 88
    for f in folds:
        past = [r for r in features if r["league"] == f["league"] and r["date"] < f["date"]]
        targets = [r for r in rows if r["league"] == f["league"] and r["date"] == f["date"]]
        assert set(f["training_ids"]) == {r["id"] for r in past}
        assert f["maximum_training_date"] < f["date"]
        assert f["joint_class_counts"] == {
            str(c): sum(joint_label(r) == c for r in past) for c in range(9)}
        for n, spec in SPECS.items():
            p, joint = fit_predict(past, [fi[r["id"]] for r in targets], spec)
            np.testing.assert_allclose(p, [r["arms"][n] for r in targets], rtol=0, atol=1e-12)
            np.testing.assert_allclose(joint, [r["joint_probabilities"][n] for r in targets],
                                       rtol=0, atol=1e-12)
        print(f["date"], f["league"], "joint goal regimes refits PASS", flush=True)
    probes = []
    for league in sorted({r["league"] for r in rows}):
        day = max(r["date"] for r in rows if r["league"] == league)
        past = [r for r in features if r["league"] == league and r["date"] < day]
        targets = [r for r in rows if r["league"] == league and r["date"] == day]
        poisoned = deepcopy([fi[r["id"]] for r in targets])
        for r in poisoned:
            r["goals"], r["label"] = [99, 88], 2
        for n, spec in SPECS.items():
            p, _ = fit_predict(past, poisoned, spec)
            np.testing.assert_allclose(p, [r["arms"][n] for r in targets], rtol=0, atol=1e-12)
        probes.append({"league": league, "date": day, "target_score_pollution": "PASS"})
    for p, digest in json.loads((current/"source_hashes.json").read_text()).items():
        assert hashlib.sha256(Path(p).read_bytes()).hexdigest() == digest
    result = {"status": "PASS", "samples": 258, "folds": 88, "refits": 352,
              "probes": probes, "arms": len(summary["overall"]),
              "scope": "posthoc_research_not_online_acceptance"}
    assert output.parent.is_dir() and not output.exists()
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2)+"\n")
    print(json.dumps(result, ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for n in ("source", "current", "output"):
        p.add_argument("--"+n, required=True)
    a = p.parse_args()
    run(a.source, a.current, a.output)
