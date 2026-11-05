"""复核球队状态残差的完整训练分母、时间范围及重拟合输出。"""
import argparse
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scripts.research_change_team_residual import SPECS, fit_predict
from scripts.verify_change_direction import check_metrics


def run(source, base, current, output):
    source, base, current, output = map(lambda p: Path(p).resolve(), (source, base, current, output))
    features = json.loads((source/"features.json").read_text())
    fi = {r["id"]: r for r in features}
    before = json.loads((base/"predictions.json").read_text())
    oi = {r["id"]: r for r in before}
    rows = json.loads((current/"predictions.json").read_text())
    assert len(rows) == len({r["id"] for r in rows}) == len(oi) == 258
    assert {r["id"] for r in rows} == set(oi)
    for r in rows:
        assert all(r[k] == oi[r["id"]][k] for k in ("date", "league", "label", "goals"))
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
        for n, spec in SPECS.items():
            p = fit_predict(past, [fi[r["id"]] for r in targets], f["date"], spec)
            np.testing.assert_allclose(p, [r["arms"][n] for r in targets], rtol=0, atol=1e-12)
        print(f["date"], f["league"], "team residual refits PASS", flush=True)
    for p, digest in json.loads((current/"source_hashes.json").read_text()).items():
        assert hashlib.sha256(Path(p).read_bytes()).hexdigest() == digest
    result = {"status": "PASS", "feature_rows": len(features), "samples": len(rows),
              "folds": len(folds), "refits": len(folds)*len(SPECS),
              "arms": len(summary["overall"]), "scope": "posthoc_research_not_online_acceptance"}
    assert output.parent.is_dir() and not output.exists()
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2)+"\n")
    print(json.dumps(result, ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for n in ("source", "base", "current", "output"):
        p.add_argument("--"+n, required=True)
    a = p.parse_args()
    run(a.source, a.base, a.current, a.output)
