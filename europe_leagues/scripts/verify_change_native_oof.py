"""复核原生OOF的依赖时间、特征隔离、全部折重拟合与方向指标。"""
import argparse
from datetime import date
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scripts.research_change_native_oof import (
    read, native_predict, meta_predict, native_vector, BASES, SPECS)
from scripts.verify_change_tactical_state import rebuild


def verify(output, tactical, receipt):
    assert receipt.parent.is_dir() and not receipt.exists()
    for path, digest in read(output/"source_hashes.json").items():
        assert hashlib.sha256(Path(path).read_bytes()).hexdigest() == digest
    features, oof = read(output/"features.json"), read(output/"oof.json")
    fi, oi = {r["id"]: r for r in features}, {r["id"]: r for r in oof}
    observations = read(tactical/"observations.json")
    obs = {(q["native_id"], q["native_team_id"]): q for q in observations}
    assert len(features) == len(oof) == len(fi) == len(oi) == 1867
    dependency_count = 0
    for r in features:
        independent_tactical, independent_ids = rebuild(r, observations)
        np.testing.assert_allclose(independent_tactical, r["native_tactical_features"],
                                   atol=1e-12, rtol=0, equal_nan=True)
        assert independent_ids == r["native_tactical_dependency_ids"]
        cutoff = date.fromisoformat(r["date"])
        gap = 2 if r["season"] == "2025" else 1
        for side, deps in zip(("home", "away"), r["native_tactical_dependency_ids"]):
            expected = [q for q in observations if q["league"] == r["league"] and
                        q["native_team_id"] == str(r[side+"_id"]) and
                        (cutoff-date.fromisoformat(q["date"])).days >= gap]
            expected.sort(key=lambda q: (q["date"], q["native_id"]))
            assert deps == [q["native_id"] for q in expected[-10:]]
            for dep in deps:
                q = obs[dep, str(r[side+"_id"])]
                assert q["league"] == r["league"] and (cutoff-date.fromisoformat(q["date"])).days >= gap
                dependency_count += 1
        for field in ("adjusted_dependency_ids", "process_dependency_ids", "style_dependency_ids"):
            leaves = r[field]
            if field == "process_dependency_ids":
                leaves = [dep for side in leaves for dep in side]
            for dep in leaves:
                q = fi.get(dep)
                # Some raw window leaves predate the feature cohort; earlier
                # dedicated feature receipts cover their source dependencies.
                if q:
                    assert q["league"] == r["league"] and (cutoff-date.fromisoformat(q["date"])).days >= gap
        x = r["change_features"]
        scalar = [x[j] for j in range(32, 60)]+[x[j] for j in range(108, 132)]
        scalar += [(x[60]+x[85])/2, (x[84]+x[61])/2, (x[64]+x[89])/2,
                   (x[88]+x[65])/2, x[68]+x[92], x[69]+x[93]]
        np.testing.assert_equal(native_vector(r, "native"), scalar+r["style_features"])
        polluted = {**r, "label": 2, "goals": [99, 88], "xg": [90, 80],
                    "market_features": [999]*200, "arms": {"market": [0, 0, 1]},
                    "process_statistics": [[999]*100]*2, "target_roster": ["fake"]}
        for scope in ("native", "tactical"):
            np.testing.assert_equal(native_vector(r, scope), native_vector(polluted, scope))
    base_refits, base_probes = 0, 0
    base_probed = set()
    for f in read(output/"base_folds.json"):
        past = [r for r in features if r["league"] == f["league"] and r["date"] < f["date"]]
        targets = [r for r in features if r["league"] == f["league"] and r["date"] == f["date"]]
        assert f["training_ids"] == [r["id"] for r in past]
        assert f["target_ids"] == [r["id"] for r in targets]
        ready = len(past) >= 60 and len({r["label"] for r in past}) == 3
        assert ready == f["learned"]
        for r in targets:
            assert oi[r["id"]]["oof_eligible"] == ready
            for k, v in r.items():
                np.testing.assert_equal(oi[r["id"]][k], v)
            assert set(oi[r["id"]]["probs"]) == (set(BASES) if ready else set())
        if ready:
            for n, spec in BASES.items():
                p = native_predict(past, targets, spec)
                np.testing.assert_allclose(p, [oi[r["id"]]["probs"][n] for r in targets], atol=1e-11, rtol=0)
                if f["league"] not in base_probed:
                    changed = [{**r, "label": 0, "goals": [99, 88], "xg": [999, 888],
                                "market_features": [999]*200, "arms": {"market": [0, 0, 1]},
                                "process_statistics": [[999]*100]*2, "target_roster": ["fake"]}
                               for r in targets]
                    np.testing.assert_allclose(native_predict(past, changed, spec), p,
                                               atol=1e-11, rtol=0)
                    base_probes += 1
                base_refits += 1
            base_probed.add(f["league"])
        if base_refits and base_refits % 200 == 0:
            print(f["date"], base_refits, "base refits checked", flush=True)
    joined, rows, folds = [read(output/(n+".json")) for n in ("joined_oof", "predictions", "folds")]
    ji = {r["id"]: r for r in joined}
    assert len(rows) == len({r["id"] for r in rows}) == 258 and len(folds) == 88
    meta_refits, meta_probes = 0, 0
    probed = set()
    for f in folds:
        past = [r for r in joined if r["league"] == f["league"] and r["date"] < f["date"]]
        assert f["training_ids"] == [r["id"] for r in past]
        targets = [r for r in rows if r["league"] == f["league"] and r["date"] == f["date"]]
        inputs = [ji[r["id"]] for r in targets]
        assert all(oi[r["id"]]["oof_eligible"] for r in past+inputs)
        for n, spec in SPECS.items():
            ps = meta_predict(past, inputs, spec)
            np.testing.assert_allclose(ps, [r["arms"][n] for r in targets], atol=1e-11, rtol=0)
            for r, p in zip(targets, ps):
                np.testing.assert_allclose(.5*np.array(p)+.5*np.array(r["arms"]["round22_best"]),
                                           r["arms"][n+"_incumbent50"], atol=1e-12, rtol=0)
            if f["league"] not in probed:
                changed = [{**r, "label": 0, "goals": [99, 88], "xg": [999, 888],
                            "process_statistics": [[999]*100]*2,
                            "market_features": [999]*200, "target_roster": ["fake"]}
                           for r in inputs]
                np.testing.assert_allclose(meta_predict(past, changed, spec), ps, atol=1e-11, rtol=0)
                meta_probes += 1
            meta_refits += 1
        probed.add(f["league"])
        print(f["date"], meta_refits, "meta refits checked", flush=True)
    summary = read(output/"summary.json")
    y = np.array([r["label"] for r in rows])
    for n, m in summary["overall"].items():
        p = np.array([r["arms"][n] for r in rows])
        assert np.isfinite(p).all() and (p > 0).all()
        np.testing.assert_allclose(p.sum(axis=1), 1, atol=1e-12)
        pred = p.argmax(axis=1)
        assert int((pred == y).sum()) == m["hits"]
        assert round(100*float((pred == y).mean()), 4) == m["accuracy"]
        assert [[int(((y == a)&(pred == b)).sum()) for b in range(3)] for a in range(3)] == m["confusion_actual_rows"]
        assert round(float(-np.log(p[np.arange(258), y]).mean()), 6) == m["nll"]
        assert round(float(((p-np.eye(3)[y])**2).sum(axis=1).mean()), 6) == m["brier"]
    result = {"status": "PASS", "feature_rows": len(features), "base_refits": base_refits,
              "meta_refits": meta_refits, "tactical_dependencies_checked": dependency_count,
              "meta_target_pollution_probes": meta_probes,
              "base_target_outcome_and_market_pollution_probes": base_probes,
              "native_vector_independent_scalar_checks": 1867, "target_pollution_vector_checks": 3734,
              "tactical_window_independent_scalar_checks": 1867,
              "model_refit_is_not_independent_algorithm": True,
              "tactical_window_formula_receipt": str(tactical.parent/"change_direction_round49_verification_2026-10-31.json"),
              "full_market_rows": 258, "production_activation": False}
    receipt.write_text(json.dumps(result, ensure_ascii=False, indent=2))
    print(json.dumps(result, indent=2), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for n in ("output", "tactical", "receipt"):
        p.add_argument("--"+n, required=True)
    a = p.parse_args()
    verify(Path(a.output).resolve(), Path(a.tactical).resolve(), Path(a.receipt).resolve())
