"""复核对位盘口残差全部逐日训练折及概率结果。"""
import argparse
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scripts.research_change_style_residual import make_rows, POLICY
from scripts.research_change_market_residual import offset_fit_predict
from scripts.verify_change_direction import check_metrics


def run(round2, round13, round14, output):
    round2, round13, round14, output = [
        Path(p).resolve() for p in (round2, round13, round14, output)]
    features = json.loads((round13/"features.json").read_text())
    previous = json.loads((round13/"predictions.json").read_text())
    market = json.loads((round2/"predictions.json").read_text())
    inputs = make_rows(features, previous, market)
    ii = {r["id"]: r for r in inputs}
    rows = json.loads((round14/"predictions.json").read_text())
    summary = json.loads((round14/"summary.json").read_text())
    assert len(rows) == len(ii) == 258 and {r["id"] for r in rows} == set(ii)
    for r in rows:
        for k in ("date", "league", "label", "goals"):
            assert r[k] == ii[r["id"]][k]
        np.testing.assert_allclose(r["residual_features"], ii[r["id"]]["residual_features"],
                                   rtol=0, atol=1e-12, equal_nan=True)
    for arm, metric in summary["overall"].items():
        check_metrics(rows, arm, metric)
        for league, arms in summary["by_league"].items():
            check_metrics([r for r in rows if r["league"] == league], arm, arms[arm])
        for month, arms in summary["by_month"].items():
            check_metrics([r for r in rows if r["date"][:7] == month], arm, arms[arm])
    folds = json.loads((round14/"folds.json").read_text())
    assert len(folds) == 88
    for f in folds:
        past = [r for r in inputs if r["league"] == f["league"] and r["date"] < f["date"]]
        assert f["training_ids"] == [r["id"] for r in past]
        assert f["maximum_training_date"] == max((r["date"] for r in past), default=None)
        targets = [r for r in rows if r["league"] == f["league"] and r["date"] == f["date"]]
        for mode in ("draw", "multiclass"):
            for ridge in POLICY["ridges"]:
                ps = (offset_fit_predict(past, [ii[r["id"]] for r in targets], ridge, mode)
                      if len(past) >= POLICY["minimum_market_rows"]
                      else [r["arms"]["market"] for r in targets])
                np.testing.assert_allclose(ps, [r["arms"][mode+"_"+str(ridge)] for r in targets],
                                           rtol=0, atol=1e-12)
    for p, digest in json.loads((round14/"source_hashes.json").read_text()).items():
        assert hashlib.sha256(Path(p).read_bytes()).hexdigest() == digest
    report = {"status": "PASS", "samples": 258, "arms": len(summary["overall"]),
              "folds_recomputed": 88, "residual_fits_recomputed": 528,
              "scope": "posthoc_research_not_online_acceptance"}
    assert not output.exists() and output.parent.is_dir()
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2)+"\n")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for n in ("round2", "round13", "round14", "output"):
        p.add_argument("--"+n, required=True)
    a = p.parse_args()
    run(a.round2, a.round13, a.round14, a.output)
