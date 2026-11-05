"""复核跨季连续状态的原生ID、严格日期依赖与完整概率指标。"""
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
from scripts.research_change_continuous_state import build_features
from scripts.verify_change_direction import check_metrics


def run(round10, round12, output):
    round10, round12, output = [Path(p).resolve() for p in (round10, round12, output)]
    raw = json.loads((round10/"raw.json").read_text())
    existing = json.loads((round10/"features.json").read_text())
    features = json.loads((round12/"features.json").read_text())
    ri, fi = {r["id"]: r for r in raw}, {r["id"]: r for r in features}
    assert len(fi) == len(features) == len(existing) == 1867
    assert all(r["home_id"].isdigit() and r["away_id"].isdigit() for r in raw)
    for r in build_features(raw, existing):
        np.testing.assert_allclose(r["change_features"], fi[r["id"]]["change_features"],
                                   rtol=0, atol=1e-12)
        gap = 2 if r["season"] == "2025" else 1
        expected = {q["id"] for q in raw if q["league"] == r["league"]
                    and (r["season"] == "2026" or q["season"] == r["season"])
                    and (date.fromisoformat(r["date"])-date.fromisoformat(q["date"])).days >= gap}
        assert set(r["adjusted_dependency_ids"]) == expected
        for side, ids in enumerate(r["process_dependency_ids"]):
            team = r[("home_id", "away_id")[side]]
            assert set(ids) == {qid for qid in expected
                                if team in (ri[qid]["home_id"], ri[qid]["away_id"])}
    rows = json.loads((round12/"predictions.json").read_text())
    original = json.loads((ROOT.parent/"change_direction_round9_2026-10-31/predictions.json").read_text())
    oi = {r["id"]: r for r in original}
    assert len(rows) == len({r["id"] for r in rows}) == 258
    assert {r["id"] for r in rows} == set(oi)
    for r in rows:
        for field in ("label", "goals", "date", "league"):
            assert r[field] == oi[r["id"]][field]
        for p in r["arms"].values():
            assert np.isfinite(p).all() and min(p) >= 0 and abs(sum(p)-1) < 1e-10
    summary = json.loads((round12/"summary.json").read_text())
    for arm, metric in summary["overall"].items():
        check_metrics(rows, arm, metric)
        for league, arms in summary["by_league"].items():
            check_metrics([r for r in rows if r["league"] == league], arm, arms[arm])
        for month, arms in summary["by_month"].items():
            check_metrics([r for r in rows if r["date"][:7] == month], arm, arms[arm])
    folds = json.loads((round12/"folds.json").read_text())
    assert len(folds) == 88
    for f in folds:
        assert set(f["training_ids"]) == {r["id"] for r in features
                                          if r["league"] == f["league"] and r["date"] < f["date"]}
        assert f["maximum_training_date"] < f["date"]
    mutations = []
    for league in sorted({r["league"] for r in rows}):
        day = max(r["date"] for r in rows if r["league"] == league)
        targets = [r for r in existing if r["league"] == league and r["date"] == day]
        polluted = deepcopy(raw)
        for r in polluted:
            if r["date"] >= day:
                r.update(xg=[99., 88.], goals=[80, 90], label=2,
                         process_statistics=[[99.]*8, [88.]*8])
        for r in build_features(polluted, targets):
            np.testing.assert_allclose(r["change_features"], fi[r["id"]]["change_features"],
                                       rtol=0, atol=1e-12)
        mutations.append({"league": league, "date": day, "status": "PASS"})
    for p, digest in json.loads((round12/"source_hashes.json").read_text()).items():
        assert hashlib.sha256(Path(p).read_bytes()).hexdigest() == digest
    report = {"status": "PASS", "scope": "posthoc_research_not_online_acceptance",
              "samples": 258, "arms": len(summary["overall"]), "folds": len(folds),
              "recomputed_features": len(features), "raw_native_rows": len(raw),
              "mutations": mutations, "time_violations_detected": 0}
    assert not output.exists() and output.parent.is_dir()
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2)+"\n")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for n in ("round10", "round12", "output"):
        p.add_argument("--"+n, required=True)
    a = p.parse_args()
    run(a.round10, a.round12, a.output)
