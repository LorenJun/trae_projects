"""完整复算精简机会模型的队列、指标及88个训练折。"""
import argparse
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scripts.research_change_opportunity_compact import SPECS, fit_predict, design
from scripts.research_change_shots import build_features
from scripts.verify_change_direction import check_metrics


def run(capture, source, current, output):
    capture, source, current, output = map(
        lambda p: Path(p).resolve(), (capture, source, current, output))
    raw = json.loads((capture/"enriched_raw.json").read_text())
    old = json.loads((source/"features.json").read_text())
    features = json.loads((current/"features.json").read_text())
    rebuilt = build_features(raw, old)
    assert len(features) == len(rebuilt) == 1867
    for expected, actual in zip(rebuilt, features):
        assert expected["id"] == actual["id"]
        np.testing.assert_allclose(expected["shot_features"], actual["shot_features"],
                                   rtol=0, atol=1e-12)
        assert expected["shot_dependency_ids"] == actual["shot_dependency_ids"]
    fi = {r["id"]: r for r in features}
    rows = json.loads((current/"predictions.json").read_text())
    before = json.loads((source/"predictions.json").read_text())
    oi = {r["id"]: r for r in before}
    assert len(rows) == len({r["id"] for r in rows}) == len(oi) == 258
    assert {r["id"] for r in rows} == set(oi)
    for r in rows:
        assert all(r[k] == oi[r["id"]][k] for k in ("date", "league", "goals", "label"))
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
        assert set(f["training_ids"]) == {r["id"] for r in past}
        assert f["maximum_training_date"] < f["date"]
        targets = [r for r in rows if r["league"] == f["league"] and r["date"] == f["date"]]
        for name, spec in SPECS.items():
            p = fit_predict(past, [fi[r["id"]] for r in targets], spec)
            np.testing.assert_allclose(p, [r["arms"][name] for r in targets], rtol=0, atol=1e-12)
        print(f["date"], f["league"], "compact opportunity refits PASS", flush=True)
    for p, digest in json.loads((current/"source_hashes.json").read_text()).items():
        assert hashlib.sha256(Path(p).read_bytes()).hexdigest() == digest
    result = {"status": "PASS", "feature_rows": len(features), "samples": len(rows),
              "folds": len(folds), "refits": len(folds)*len(SPECS),
              "design_width": len(design(features[0])),
              "arms": len(summary["overall"]), "scope": "posthoc_research_not_online_acceptance"}
    assert output.parent.is_dir() and not output.exists()
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2)+"\n")
    print(json.dumps(result, ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for n in ("capture", "source", "current", "output"):
        p.add_argument("--"+n, required=True)
    a = p.parse_args()
    run(a.capture, a.source, a.current, a.output)
