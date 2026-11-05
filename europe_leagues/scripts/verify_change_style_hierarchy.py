"""复核分层对位模型的分母、非平局训练集合和逐日重拟合。"""
import argparse
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scripts.research_change_style_hierarchy import fit_predict, SPECS
from scripts.verify_change_direction import check_metrics


def run(round13, round15, output):
    round13, round15, output = [Path(p).resolve() for p in (round13, round15, output)]
    features = json.loads((round13/"features.json").read_text())
    original = json.loads((round13/"predictions.json").read_text())
    rows = json.loads((round15/"predictions.json").read_text())
    fi, oi = {r["id"]: r for r in features}, {r["id"]: r for r in original}
    assert len(rows) == len({r["id"] for r in rows}) == 258
    assert {r["id"] for r in rows} == set(oi)
    for r in rows:
        for k in ("date", "league", "label", "goals"):
            assert r[k] == oi[r["id"]][k]
    summary = json.loads((round15/"summary.json").read_text())
    for arm, metric in summary["overall"].items():
        check_metrics(rows, arm, metric)
        for league, arms in summary["by_league"].items():
            check_metrics([r for r in rows if r["league"] == league], arm, arms[arm])
        for month, arms in summary["by_month"].items():
            check_metrics([r for r in rows if r["date"][:7] == month], arm, arms[arm])
    folds = json.loads((round15/"folds.json").read_text())
    assert len(folds) == 88
    refits = 0
    for f in folds:
        past = [r for r in features if r["league"] == f["league"] and r["date"] < f["date"]]
        assert f["training_ids"] == [r["id"] for r in past]
        assert f["non_draw_training_ids"] == [r["id"] for r in past if r["label"] != 1]
        assert f["maximum_training_date"] == max(r["date"] for r in past) < f["date"]
        targets = [r for r in rows if r["league"] == f["league"] and r["date"] == f["date"]]
        for name in ("conditional_linear03", "conditional_rbf1_fullold", "conditional_boost"):
            ps = fit_predict(past, [fi[r["id"]] for r in targets], SPECS[name])
            np.testing.assert_allclose(ps, [r["arms"][name] for r in targets],
                                       rtol=0, atol=1e-12)
            refits += 1
    for p, digest in json.loads((round15/"source_hashes.json").read_text()).items():
        assert hashlib.sha256(Path(p).read_bytes()).hexdigest() == digest
    report = {"status": "PASS", "samples": 258, "arms": len(summary["overall"]),
              "folds": 88, "refit_model_pairs": refits,
              "scope": "posthoc_research_not_online_acceptance"}
    assert not output.exists() and output.parent.is_dir()
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2)+"\n")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for n in ("round13", "round15", "output"):
        p.add_argument("--"+n, required=True)
    a = p.parse_args()
    run(a.round13, a.round15, a.output)
