"""复核射门平局研究的完整队列、时间隔离与全部训练折。"""
import argparse
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scripts.research_change_shot_draw import fit_predict, SPECS
from scripts.verify_change_direction import check_metrics
from scripts.research_change_shots import build_features


def run(source, current, output):
    source, current, output = map(lambda p: Path(p).resolve(), (source, current, output))
    features = json.loads((current/"features.json").read_text())
    source_features = json.loads((source/"features.json").read_text())
    hashes = json.loads((current/"source_hashes.json").read_text())
    enriched_paths = [Path(p) for p in hashes if p.endswith("/enriched_raw.json")]
    if "shot_features" not in source_features[0]:
        assert len(enriched_paths) == 1
        rebuilt = build_features(json.loads(enriched_paths[0].read_text()), source_features)
        assert len(rebuilt) == len(features) == 1867
        for expected, actual in zip(rebuilt, features):
            assert expected["id"] == actual["id"]
            np.testing.assert_allclose(expected["shot_features"], actual["shot_features"],
                                       rtol=0, atol=1e-12)
            assert expected["shot_dependency_ids"] == actual["shot_dependency_ids"]
    fi = {r["id"]: r for r in features}
    previous = json.loads((source/"predictions.json").read_text())
    rows = json.loads((current/"predictions.json").read_text())
    ri, pi = ({r["id"]: r for r in records} for records in (rows, previous))
    assert len(rows) == len(ri) == len(pi) == 258 and set(ri) == set(pi)
    for r in rows:
        assert all(r[k] == pi[r["id"]][k] for k in ("date", "league", "label", "goals"))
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
        for n, spec in SPECS.items():
            values = fit_predict(past, [fi[r["id"]] for r in targets], spec)
            np.testing.assert_allclose(values, [
                r["arms"][n+"_native_market"][1] for r in targets], rtol=0, atol=1e-12)
        print(f["date"], f["league"], "all shot draw refits PASS", flush=True)
    for p, digest in json.loads((current/"source_hashes.json").read_text()).items():
        assert hashlib.sha256(Path(p).read_bytes()).hexdigest() == digest
    report = {"status": "PASS", "samples": len(rows), "folds": len(folds),
              "refits": len(folds)*len(SPECS), "arms": len(summary["overall"]),
              "scope": "posthoc_research_not_online_acceptance"}
    assert not output.exists() and output.parent.is_dir()
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2)+"\n")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for n in ("source", "current", "output"):
        p.add_argument("--"+n, required=True)
    a = p.parse_args()
    run(a.source, a.current, a.output)
