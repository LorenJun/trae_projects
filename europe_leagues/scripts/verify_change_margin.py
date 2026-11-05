"""复核历史校准块、间隔排序、全量分母及全部折重拟合。"""
import argparse
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scipy.special import softmax
from scripts.research_change_margin import SPECS, TEMPERATURES, fit_predict
from scripts.verify_change_direction import check_metrics


def run(source, current, output):
    source, current, output = map(lambda p: Path(p).resolve(), (source, current, output))
    features = json.loads((current/"features.json").read_text())
    assert features == json.loads((source/"features.json").read_text())
    fi = {r["id"]: r for r in features}
    before = json.loads((source/"predictions.json").read_text())
    oi = {r["id"]: r for r in before}
    rows = json.loads((current/"predictions.json").read_text())
    assert len(rows) == len({r["id"] for r in rows}) == len(oi) == 258
    assert {r["id"] for r in rows} == set(oi)
    for r in rows:
        assert all(r[k] == oi[r["id"]][k] for k in ("date", "league", "label", "goals"))
        for name in SPECS:
            assert np.argmax(r["margin_scores"][name]) == np.argmax(r["arms"][name])
            for weight in (.25, .5):
                key = name+"_blend"+str(int(weight*100))
                p = [(1-weight)*m+weight*q for m, q in zip(r["arms"]["market"], r["arms"][name])]
                np.testing.assert_allclose(p, r["arms"][key], rtol=0, atol=1e-12)
                pd = r["arms"]["round13_best"][1]
                q = [(1-pd)*p[0]/(p[0]+p[2]), pd, (1-pd)*p[2]/(p[0]+p[2])]
                np.testing.assert_allclose(q, r["arms"][key+"_draw"], rtol=0, atol=1e-12)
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
        for name, spec in SPECS.items():
            info = f["calibration"][name]
            split = sorted({r["date"] for r in past})[-8]
            assert info["split_date"] == split < f["date"]
            assert set(info["training_ids"]) == {r["id"] for r in past if r["date"] < split}
            assert set(info["validation_ids"]) == {r["id"] for r in past if r["date"] >= split}
            temp = min(TEMPERATURES, key=lambda t: (info["validation_nll"][str(t)], abs(t-1)))
            assert info["temperature"] == temp
            np.testing.assert_allclose(softmax(np.array(
                [r["margin_scores"][name] for r in targets])/temp, axis=1),
                [r["arms"][name] for r in targets], rtol=0, atol=1e-12)
            p, scores, refit = fit_predict(past, [fi[r["id"]] for r in targets], spec)
            assert refit == info
            np.testing.assert_allclose(p, [r["arms"][name] for r in targets], rtol=0, atol=1e-12)
            np.testing.assert_allclose(scores, [r["margin_scores"][name] for r in targets],
                                       rtol=0, atol=1e-12)
        print(f["date"], f["league"], "temporal margin refits PASS", flush=True)
    probes = []
    for league in sorted({r["league"] for r in rows}):
        day = max(r["date"] for r in rows if r["league"] == league)
        original = [r for r in rows if r["league"] == league and r["date"] == day]
        past = [r for r in features if r["league"] == league and r["date"] < day]
        targets = deepcopy([fi[r["id"]] for r in original])
        for r in targets:
            r["label"], r["goals"] = 2, [99, 88]
        for name, spec in SPECS.items():
            p, _, _ = fit_predict(past, targets, spec)
            np.testing.assert_allclose(p, [r["arms"][name] for r in original], rtol=0, atol=1e-12)
        probes.append({"league": league, "date": day, "target_score_pollution": "PASS"})
    for p, digest in json.loads((current/"source_hashes.json").read_text()).items():
        assert hashlib.sha256(Path(p).read_bytes()).hexdigest() == digest
    report = {"status": "PASS", "samples": 258, "folds": 88, "refits": 704,
              "arms": len(summary["overall"]), "probes": probes,
              "scope": "posthoc_research_not_online_acceptance"}
    assert output.parent.is_dir() and not output.exists()
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2)+"\n")
    print(json.dumps(report, ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for n in ("source", "current", "output"):
        p.add_argument("--"+n, required=True)
    a = p.parse_args()
    run(a.source, a.current, a.output)
