"""独立验证对手风格研究的依赖、污染不变性和训练重拟合。"""
import argparse
from copy import deepcopy
from datetime import date
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scripts.research_change_opponent_style import build_features, fit_predict, SPECS
from scripts.verify_change_direction import check_metrics


def run(round10, round12, round13, output):
    round10, round12, round13, output = [
        Path(p).resolve() for p in (round10, round12, round13, output)]
    raw = json.loads((round10/"raw.json").read_text())
    existing = json.loads((round12/"features.json").read_text())
    features = json.loads((round13/"features.json").read_text())
    ri, fi = {r["id"]: r for r in raw}, {r["id"]: r for r in features}
    assert len(fi) == len(features) == len(existing) == 1867
    for r in build_features(raw, existing):
        np.testing.assert_allclose(r["style_features"], fi[r["id"]]["style_features"],
                                   rtol=0, atol=1e-12)
        assert r["style_dependency_ids"] == fi[r["id"]]["style_dependency_ids"]
        gap = 2 if r["season"] == "2025" else 1
        for mid in r["style_dependency_ids"]:
            q = ri[mid]
            assert q["league"] == r["league"]
            assert (date.fromisoformat(r["date"])-date.fromisoformat(q["date"])).days >= gap
    rows = json.loads((round13/"predictions.json").read_text())
    previous = json.loads((round12/"predictions.json").read_text())
    oi = {r["id"]: r for r in previous}
    assert len(rows) == len({r["id"] for r in rows}) == 258
    assert {r["id"] for r in rows} == set(oi)
    for r in rows:
        for field in ("label", "goals", "date", "league"):
            assert r[field] == oi[r["id"]][field]
    summary = json.loads((round13/"summary.json").read_text())
    for arm, metric in summary["overall"].items():
        check_metrics(rows, arm, metric)
        for league, arms in summary["by_league"].items():
            check_metrics([r for r in rows if r["league"] == league], arm, arms[arm])
        for month, arms in summary["by_month"].items():
            check_metrics([r for r in rows if r["date"][:7] == month], arm, arms[arm])
    folds = json.loads((round13/"folds.json").read_text())
    assert len(folds) == 88
    for f in folds:
        assert set(f["training_ids"]) == {r["id"] for r in features
                                          if r["league"] == f["league"] and r["date"] < f["date"]}
        assert f["maximum_training_date"] < f["date"]
    mutations, probes = [], []
    for league in sorted({r["league"] for r in rows}):
        day = max(r["date"] for r in rows if r["league"] == league)
        targets = [r for r in existing if r["league"] == league and r["date"] == day]
        polluted = deepcopy(raw)
        for q in polluted:
            if q["date"] >= day:
                q.update(xg=[99., 88.], goals=[80, 90], label=2,
                         process_statistics=[[99.]*8, [88.]*8])
        for r in build_features(polluted, targets):
            np.testing.assert_allclose(r["style_features"], fi[r["id"]]["style_features"],
                                       rtol=0, atol=1e-12)
        mutations.append({"league": league, "date": day, "status": "PASS"})
        targets = [r for r in rows if r["league"] == league and r["date"] == day]
        past = [r for r in features if r["league"] == league and r["date"] < day]
        for name in ("style_rbf1", "style_boost"):
            actual = fit_predict(past, [fi[r["id"]] for r in targets], SPECS[name])
            np.testing.assert_allclose(actual, [r["arms"][name] for r in targets],
                                       rtol=0, atol=1e-12)
        probes.append({"league": league, "date": day, "models": 2, "status": "PASS"})
    for p, digest in json.loads((round13/"source_hashes.json").read_text()).items():
        assert hashlib.sha256(Path(p).read_bytes()).hexdigest() == digest
    report = {"status": "PASS", "samples": 258, "arms": len(summary["overall"]),
              "folds": len(folds), "recomputed_features": len(features),
              "mutations": mutations, "refit_probes": probes,
              "scope": "posthoc_research_not_online_acceptance"}
    assert not output.exists() and output.parent.is_dir()
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2)+"\n")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for n in ("round10", "round12", "round13", "output"):
        p.add_argument("--"+n, required=True)
    a = p.parse_args()
    run(a.round10, a.round12, a.round13, a.output)
