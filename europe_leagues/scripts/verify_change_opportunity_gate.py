"""核验分歧残差只读取更早日期的逐日预测，复算全部指标。"""
import argparse
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scripts.research_change_opportunity_gate import POLICY, CANDIDATES, fit_predict
from scripts.verify_change_direction import check_metrics


def run(root, current, output):
    root, current, output = map(lambda p: Path(p).resolve(), (root, current, output))
    originals = {n: {r["id"]: r for r in json.loads(
        (root/("change_direction_round"+n+"_2026-10-31")/"predictions.json").read_text())}
                 for _, n, _ in CANDIDATES}
    rows = json.loads((current/"predictions.json").read_text())
    assert len(rows) == len({r["id"] for r in rows}) == 258
    assert {r["id"] for r in rows} == set(originals["16"])
    for r in rows:
        for name, n, arm in CANDIDATES:
            before = originals[n][r["id"]]
            assert all(r[k] == before[k] for k in ("date", "league", "label", "goals"))
            np.testing.assert_allclose(r["probs"][name], before["arms"][arm], rtol=0, atol=0)
    summary = json.loads((current/"summary.json").read_text())
    for arm, metric in summary["overall"].items():
        check_metrics(rows, arm, metric)
        for league, arms in summary["by_league"].items():
            check_metrics([r for r in rows if r["league"] == league], arm, arms[arm])
        for month, arms in summary["by_month"].items():
            check_metrics([r for r in rows if r["date"][:7] == month], arm, arms[arm])
    folds = json.loads((current/"folds.json").read_text())
    assert len(folds) == 88
    refits = 0
    for f in folds:
        past = [r for r in rows if r["league"] == f["league"] and r["date"] < f["date"]]
        targets = [r for r in rows if r["league"] == f["league"] and r["date"] == f["date"]]
        assert set(f["training_ids"]) == {r["id"] for r in past}
        assert f["fit"] == (len(past) >= POLICY["minimum_prior_oof_rows"])
        for ridge in POLICY["ridge"]:
            values = fit_predict(past, targets, ridge) if f["fit"] else [
                r["probs"]["round13_best"] for r in targets]
            np.testing.assert_allclose(values, [
                r["arms"]["gate_ridge"+str(ridge)] for r in targets], rtol=0, atol=1e-12)
            refits += int(f["fit"])
    for p, digest in json.loads((current/"source_hashes.json").read_text()).items():
        assert hashlib.sha256(Path(p).read_bytes()).hexdigest() == digest
    result = {"status": "PASS", "samples": len(rows), "folds": len(folds),
              "refits": refits, "arms": len(summary["overall"]),
              "scope": "posthoc_selected_candidates_not_untouched_acceptance"}
    assert output.parent.is_dir() and not output.exists()
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2)+"\n")
    print(json.dumps(result, ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for n in ("root", "current", "output"):
        p.add_argument("--"+n, required=True)
    a = p.parse_args()
    run(a.root, a.current, a.output)
