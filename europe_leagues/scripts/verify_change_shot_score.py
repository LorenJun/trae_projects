"""独立验证有限射门分布的矩、队列和同日污染隔离。"""
import argparse
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scripts.research_change_shot_score import finite_pmf, fit_predict, SPECS, score_probs
from scripts.verify_change_direction import check_metrics
from scripts.research_change_shots import build_features


def run(capture, source, current, output):
    capture, source, current, output = map(
        lambda p: Path(p).resolve(), (capture, source, current, output))
    moment_cases = 0
    for mean in (.15, .5, 1., 2., 3., 5.):
        for shots in (2., 3.5, 8., 12.5, 20., 40.):
            p = finite_pmf(mean, shots)
            np.testing.assert_allclose(p.sum(), 1., rtol=0, atol=1e-12)
            np.testing.assert_allclose(p@np.arange(len(p)), mean, rtol=0, atol=1e-12)
            assert (p >= 0).all()
            for rho in (-.15, 0., .15):
                q = score_probs((mean, .5), (shots, 9.), "finite", rho)
                assert np.isfinite(q).all() and min(q) >= 0
                np.testing.assert_allclose(sum(q), 1., rtol=0, atol=1e-12)
            moment_cases += 1
    raw = json.loads((capture/"enriched_raw.json").read_text())
    features = json.loads((current/"features.json").read_text())
    source_features = json.loads((source/"features.json").read_text())
    if "shot_features" not in source_features[0]:
        rebuilt = build_features(raw, source_features)
        assert len(rebuilt) == len(features) == 1867
        for expected, actual in zip(rebuilt, features):
            assert expected["id"] == actual["id"]
            np.testing.assert_allclose(expected["shot_features"], actual["shot_features"],
                                       rtol=0, atol=1e-12)
            assert expected["shot_dependency_ids"] == actual["shot_dependency_ids"]
    ri, fi = ({r["id"]: r for r in records} for records in (raw, features))
    before = json.loads((source/"predictions.json").read_text())
    rows = json.loads((current/"predictions.json").read_text())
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
        assert set(f["training_ids"]) == {r["id"] for r in features
            if r["league"] == f["league"] and r["date"] < f["date"]}
        assert f["maximum_training_date"] < f["date"]
    probes = []
    for league in sorted(set(r["league"] for r in rows)):
        day = max(r["date"] for r in rows if r["league"] == league)
        past = [r for r in features if r["league"] == league and r["date"] < day]
        targets = [r for r in rows if r["league"] == league and r["date"] == day]
        poisoned = deepcopy(ri)
        for r in poisoned.values():
            if r["date"] >= day:
                r["shot_statistics"] = [[999.]*12, [888.]*12]
                r["goals"], r["label"] = [99, 88], 2
        for n, kind in SPECS.items():
            ps, rho = fit_predict(past, [fi[r["id"]] for r in targets], poisoned, kind)
            for family, p in ps.items():
                np.testing.assert_allclose(p, [r["arms"][n+"_"+family] for r in targets],
                                           rtol=0, atol=1e-12)
        probes.append({"league": league, "date": day, "refits": 8, "pollution": "PASS"})
    for p, digest in json.loads((current/"source_hashes.json").read_text()).items():
        assert hashlib.sha256(Path(p).read_bytes()).hexdigest() == digest
    report = {"status": "PASS", "samples": len(rows), "folds": len(folds),
              "moment_cases": moment_cases, "arms": len(summary["overall"]), "probes": probes,
              "scope": "posthoc_research_not_online_acceptance"}
    assert not output.exists() and output.parent.is_dir()
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2)+"\n")
    print(json.dumps(report, ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for n in ("capture", "source", "current", "output"):
        p.add_argument("--"+n, required=True)
    a = p.parse_args()
    run(a.capture, a.source, a.current, a.output)
