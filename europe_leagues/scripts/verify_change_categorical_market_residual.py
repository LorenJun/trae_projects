"""保留原训练散列，按实际盘口维数核验类别树残差与完整预测折。"""
import argparse
import copy
import hashlib
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scripts.research_change_three_seasons import load, save, design
from scripts.research_change_categorical_market_residual import data, fit_predict, SPECS
from scripts.research_change_direction import summarize


def verify(source, market, incumbent, output, window_receipt, receipt):
    assert receipt.parent.is_dir() and not receipt.exists()
    assert load(window_receipt)["status"] == "PASS"
    for path, digest in load(output/"source_hashes.json").items():
        assert hashlib.sha256(Path(path).read_bytes()).hexdigest() == digest
    native = {r["id"]: r for r in load(source/"features.json")}
    original_market = {r["id"]: r for r in load(market/"features.json")}
    features = load(output/"features.json")
    predictions = load(output/"predictions.json")
    fi, pi = {r["id"]: r for r in features}, {r["id"]: r for r in predictions}
    before = {r["id"]: r for r in load(incumbent/"predictions.json")}
    assert len(native) == 3686 and len(fi) == len(features) == 1433
    assert len(pi) == len(predictions) == 258 and set(pi) == set(before)
    vectors, refits, probes, blends = 0, 0, 0, 0
    widths = set()
    for r in features:
        n, m = native[r["id"]], original_market[r["id"]]
        assert all(r[k] == n[k] == m[k]
                   for k in ("id", "league", "date", "label", "season", "home_id", "away_id"))
        assert r["change_features"] == n["change_features"] and r["style_features"] == n["style_features"]
        assert r["market_features"] == m["market_features"]
        assert r["arms"]["market"] == m["arms"]["market"]
        width = len(r["market_features"])+len(design(r))
        widths.add((len(r["market_features"]), len(design(r))))
        for scope in ("numeric", "native_ids"):
            X, cat = data([r], scope)
            expected = r["market_features"]+design(r)
            if scope == "native_ids":
                expected += [r["home_id"], r["away_id"]]
            assert len(X[0]) == len(expected)
            for a, b in zip(X[0], expected):
                assert a == b or (isinstance(a, float) and isinstance(b, float)
                                  and np.isnan(a) and np.isnan(b))
            assert cat == ([width, width+1] if scope == "native_ids" else [])
            vectors += 1
    probed = set()
    for fold in load(output/"folds.json"):
        ids = [r["id"] for r in features
               if r["league"] == fold["league"] and r["date"] < fold["date"]]
        assert ids == fold["training_ids"]
        past, targets = [fi[k] for k in ids], [fi[k] for k in fold["target_ids"]]
        assert all(r["league"] == fold["league"] and r["date"] == fold["date"] for r in targets)
        for name, spec in SPECS.items():
            ps = fit_predict(past, targets, spec)
            refits += 1
            for r, p in zip(targets, ps):
                saved, original = pi[r["id"]], before[r["id"]]
                assert all(saved[k] == original[k] == r[k]
                           for k in ("label", "date", "league", "goals"))
                np.testing.assert_allclose(saved["arms"][name], p, atol=1e-10, rtol=0)
                best = np.array(original["arms"]["gate_ridge3.0"])
                np.testing.assert_allclose(saved["arms"]["round22_best"], best, atol=1e-12, rtol=0)
                np.testing.assert_allclose(saved["arms"]["market"], r["arms"]["market"], atol=1e-12, rtol=0)
                np.testing.assert_allclose(saved["arms"][name+"_incumbent50"],
                                          (np.array(p)+best)/2, atol=1e-12, rtol=0)
                blends += 1
            if fold["league"] not in probed:
                changed = copy.deepcopy(targets)
                for r in changed:
                    r.update(label=2, goals=[80, 90], xg=[30., 40.],
                             process_statistics=[[99.]*8]*2, season="1900")
                np.testing.assert_allclose(fit_predict(past, changed, spec), ps, atol=1e-10, rtol=0)
                probes += 1
        probed.add(fold["league"])
        print(fold["date"], fold["league"], refits, "market residual refits verified", flush=True)
    summary = load(output/"summary.json")
    for key, value in summarize(predictions, list(predictions[0]["arms"])).items():
        assert value == summary[key]
    save(receipt, {"status": "PASS", "complete_model_refits": refits,
                  "target_inference_probes": probes, "independent_joint_vector_checks": vectors,
                  "independent_blend_checks": blends, "observed_market_native_widths": sorted(widths),
                  "original_training_hashes_preserved": True,
                  "supersedes_failed_hardcoded_category_index_assertion": True,
                  "source_window_verification": str(window_receipt),
                  "full_market_denominator": 258,
                  "untouched_holdout": False, "production_activation": False,
                  "verifier_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest()})
    print("PASS", receipt, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("source", "market", "incumbent", "output", "window-receipt", "receipt"):
        parser.add_argument("--"+name, required=True)
    args = parser.parse_args()
    verify(*[Path(value).resolve() for value in (
        args.source, args.market, args.incumbent, args.output, args.window_receipt, args.receipt)])
