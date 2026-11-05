"""独立复算射门原文、依赖截止、完整分母及模型预测。"""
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
from scripts.research_change_shots import build_features, bind
from scripts.research_change_opponent_style import fit_predict
from scripts.research_change_shot_models import SPECS
from scripts.verify_change_direction import check_metrics


def run(capture, previous, current, output):
    capture, previous, current, output = map(
        lambda p: Path(p).resolve(), (capture, previous, current, output))
    raw = json.loads((capture/"enriched_raw.json").read_text())
    audit = json.loads((capture/"capture_audit.json").read_text())
    old = json.loads((previous/"features.json").read_text())
    features = json.loads((current/"features.json").read_text())
    fi, ri = ({r["id"]: r for r in records} for records in (features, raw))
    for r in raw:
        record = audit["records"][r["id"]]
        p = Path(record["path"])
        assert hashlib.sha256(p.read_bytes()).hexdigest() == record["sha256"]
        np.testing.assert_allclose(np.array(bind(r, json.loads(p.read_bytes())), dtype=float),
                                   np.array(r["shot_statistics"], dtype=float),
                                   rtol=0, atol=1e-12, equal_nan=True)
    for r in build_features(raw, old):
        np.testing.assert_allclose(r["shot_features"], fi[r["id"]]["shot_features"],
                                   rtol=0, atol=1e-12)
        assert r["shot_dependency_ids"] == fi[r["id"]]["shot_dependency_ids"]
        for mid in r["shot_dependency_ids"]:
            q = ri[mid]
            assert q["league"] == r["league"]
            assert (date.fromisoformat(r["date"])-date.fromisoformat(q["date"])).days >= (
                2 if r["season"] == "2025" else 1)
    # Reconstruct all state leaves without the feature builder. Enumerate the
    # original chronological raw records and marginal finite observations.
    from scripts.research_change_shots import DEFAULTS, NAMES
    ordered = sorted(raw, key=lambda r: (r["date"], r["id"]))
    for r in features:
        gap = 2 if r["season"] == "2025" else 1
        sides = []
        direct_dependencies = set()
        for side, team in enumerate((r["home_id"], r["away_id"])):
            past = [q for q in ordered if q["league"] == r["league"] and
                    team in (q["home_id"], q["away_id"]) and
                    (date.fromisoformat(r["date"])-date.fromisoformat(q["date"])).days >= gap][-16:]
            direct_dependencies.update(q["id"] for q in past)
            columns = [[] for _ in range(2*len(NAMES))]
            venue_columns = [[] for _ in columns]
            for q in past:
                s = int(q["away_id"] == team)
                values = q["shot_statistics"][s]+q["shot_statistics"][1-s]
                for i, value in enumerate(values):
                    columns[i].append(value)
                    if s == side:
                        venue_columns[i].append(value)
            states = []
            for i, column in enumerate(columns):
                known = [v for v in column if v is not None]
                level = sum(known)/len(known) if known else DEFAULTS[i % len(NAMES)]
                recent = [v for v in column[-3:] if v is not None]
                venue = [v for v in venue_columns[i] if v is not None]
                states.append((level, (sum(recent)+3*level)/(len(recent)+3)-level,
                               (sum(venue)+3*level)/(len(venue)+3)-level))
            sides.append(np.array(states).T.reshape(-1))
        h, a = sides
        expected = np.r_[h-a, (h[:2*len(NAMES)]+a[:2*len(NAMES)])/2]
        np.testing.assert_allclose(expected, r["shot_features"], rtol=0, atol=1e-12)
        assert direct_dependencies == set(r["shot_dependency_ids"])
    print(len(features), "independent marginal opportunity feature reconstruction PASS", flush=True)
    rows = json.loads((current/"predictions.json").read_text())
    before = json.loads((previous/"predictions.json").read_text())
    oi = {r["id"]: r for r in before}
    assert len(rows) == len(set(r["id"] for r in rows)) == 258
    assert set(r["id"] for r in rows) == set(oi)
    for r in rows:
        assert all(r[k] == oi[r["id"]][k] for k in ("label", "date", "league", "goals"))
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
        polluted = deepcopy(raw)
        for r in polluted:
            if r["date"] >= day:
                r["shot_statistics"] = [[99.]*12, [88.]*12]
                r["goals"], r["label"] = [99, 88], 2
        targets = [r for r in old if r["league"] == league and r["date"] == day]
        for r in build_features(polluted, targets):
            np.testing.assert_allclose(r["shot_features"], fi[r["id"]]["shot_features"],
                                       rtol=0, atol=1e-12)
        targets = [r for r in rows if r["league"] == league and r["date"] == day]
        past = [r for r in features if r["league"] == league and r["date"] < day]
        for mode in ("only", "style"):
            def adapt(r):
                return {**r, "style_features": r["shot_features"]+(
                    r["style_features"] if mode == "style" else [])}
            for n in ("shots_linear03", "shots_rbf1", "shots_boost"):
                p = fit_predict([adapt(r) for r in past],
                                [adapt(fi[r["id"]]) for r in targets], SPECS[n])
                np.testing.assert_allclose(p, [r["arms"][n+"_"+mode] for r in targets],
                                           rtol=0, atol=1e-12)
        probes.append({"league": league, "date": day, "refits": 6, "pollution": "PASS"})
    for p, digest in json.loads((current/"source_hashes.json").read_text()).items():
        assert hashlib.sha256(Path(p).read_bytes()).hexdigest() == digest
    report = {"status": "PASS", "captured_raw": len(raw),
              "event_quality_partial": audit["event_quality_partial"],
              "recomputed_features": len(fi),
              "independent_scalar_feature_rows": len(fi),
              "samples": len(rows), "arms": len(summary["overall"]), "folds": len(folds),
              "probes": probes, "scope": "posthoc_research_not_online_acceptance"}
    assert not output.exists() and output.parent.is_dir()
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2)+"\n")
    print(json.dumps(report, ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for n in ("capture", "previous", "current", "output"):
        p.add_argument("--"+n, required=True)
    a = p.parse_args()
    run(a.capture, a.previous, a.current, a.output)
