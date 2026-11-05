"""Scalar readback and latest-tree replay for ordered full-chain residuals."""
import argparse
import copy
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import numpy as np
from catboost import CatBoostClassifier
from scripts.research.research_joint_top1_utility import design, read, save, digest


def scalar_stats(rows, name):
    hits = 0
    nll = brier = 0.
    for r in rows:
        p, y = r["arms"][name], r["label"]
        hits += int(max(range(3), key=lambda k: p[k]) == y)
        nll -= math.log(p[y])
        brier += math.fsum((p[k]-int(k == y))**2 for k in range(3))
    return {"hits": hits, "nll": nll/len(rows), "brier": brier/len(rows)}


def run(work):
    out = work/"joint_ordered_residual_2026-11-02"
    source = work/"complete_chain_oof_2026-11-01"
    raw = {r["id"]: r for r in read(source/"oof.json")}
    native = {r["id"]: r for r in read(source/"native_features.json")}
    assert read(out/"verification.json")["status"] == "PASS_ORDERED_RESIDUAL"
    rows = read(out/"predictions.json")
    assert len(rows) == len({r["id"] for r in rows}) == 1433
    index = {r["id"]: r for r in rows}
    latest = {}
    checks = edges = selections = 0
    names = [n+s for n in read(out/"policy.json")["specs"] for s in ("", "_half")]
    preceding = []
    for f in read(out/"folds.json"):
        prior = [r for r in preceding if r["date"] < f["date"] and
                 r["league"] == f["league"] and r["fitted"]][-120:]
        assert [r["id"] for r in prior] == f["selection"]["ids"]
        choice = "complete_chain"
        if len(prior) >= 60:
            base = scalar_stats(prior, "complete_chain")
            measured = {n: scalar_stats(prior, n) for n in names}
            qualified = [n for n in names if measured[n]["hits"] >= base["hits"]+3 and
                         measured[n]["nll"] <= base["nll"] and
                         measured[n]["brier"] <= base["brier"]]
            assert qualified == f["selection"]["qualified"]
            if qualified:
                choice = max(qualified, key=lambda n: (measured[n]["hits"], -measured[n]["nll"]))
        assert choice == f["choice"]
        selections += 1
        for rid in f["training_ids"]+f["selection"]["ids"]:
            assert raw[rid]["date"] < f["date"] and raw[rid]["league"] == f["league"]
            edges += 1
        expected = sorted(r["id"] for r in raw.values() if r["date"] < f["date"] and
                          r["league"] == f["league"] and r["eligible"])
        assert sorted(f["training_ids"]) == expected
        expected_targets = sorted(r["id"] for r in raw.values() if
                                  r["date"] == f["date"] and r["league"] == f["league"])
        assert sorted(f["target_ids"]) == expected_targets
        for rid in f["target_ids"]:
            r = index[rid]
            assert r["label"] == raw[rid]["label"] and r["choice"] == choice
            for k in ("date", "league", "season", "reference_target", "market_fields_complete"):
                assert r[k] == raw[rid][k]
            assert r["arms"]["complete_chain"] == raw[rid]["arms"]["complete_chain"]
            assert r["arms"]["selected"] == r["arms"][choice]
        for name, m in f["models"].items():
            latest[f["league"], name] = f
            for rid, delta in zip(f["target_ids"], m["correction"]):
                for scale, suffix in ((1., ""), (.5, "_half")):
                    z = [math.log(raw[rid]["arms"]["complete_chain"][k])+scale*delta[k]
                         for k in range(3)]
                    ex = [math.exp(v-max(z)) for v in z]
                    p = [v/math.fsum(ex) for v in ex]
                    assert max(abs(a-b) for a, b in zip(
                        p, index[rid]["arms"][name+suffix])) < 1e-12
                    checks += 1
        preceding.extend(index[rid] for rid in f["target_ids"])
    assert len(preceding) == len({r["id"] for r in preceding}) == 1433
    tree_checks = 0
    for (league, name), f in latest.items():
        model = CatBoostClassifier()
        model.load_model(str(out/f["models"][name]["latest_model_path"]))
        targets = [raw[rid] for rid in f["target_ids"]]
        X = [design(r, native) for r in targets]
        actual = model.predict(X, prediction_type="RawFormulaVal")
        np.testing.assert_allclose(actual, f["models"][name]["correction"], atol=1e-12, rtol=0)
        dirty = copy.deepcopy(targets)
        for r in dirty:
            r.update(label=(r["label"]+1)%3, goals=[77, 88], xg=[77., 88.])
        np.testing.assert_array_equal(actual, model.predict(
            [design(r, native) for r in dirty], prediction_type="RawFormulaVal"))
        tree_checks += len(targets)
    targets = [r for r in rows if r["reference_target"]]
    assert len(targets) == 258
    result = {}
    for name, existing in read(out/"summary.json")["current"].items():
        cm = [[0]*3 for _ in range(3)]
        nll = brier = 0.
        for r in targets:
            p, y = r["arms"][name], r["label"]
            assert min(p) > 0 and abs(sum(p)-1) < 1e-10
            top = max(range(3), key=lambda k: p[k])
            cm[y][top] += 1
            nll -= math.log(p[y])
            brier += math.fsum((p[k]-int(y == k))**2 for k in range(3))
        hits = sum(cm[k][k] for k in range(3))
        assert hits == existing["hits"]
        assert abs(nll/258-existing["nll"]) < 1e-12
        assert abs(brier/258-existing["brier"]) < 1e-12
        result[name] = {"hits": hits, "nll": nll/258, "brier": brier/258, "confusion": cm}
    hashes = read(out/"source_hashes.json")
    assert all(digest(Path(p)) == h for p, h in hashes.items())
    save(out/"independent_verification.json", {
        "status": "PASS_ORDERED_SCALAR_TREE_METRICS", "rows": 1433, "targets": 258,
        "scalar_probabilities": checks, "latest_tree_replay_rows": tree_checks,
        "prior_day_edges": edges, "independent_selector_folds": selections, "metrics": result,
        "output_hashes": {n: digest(out/n) for n in ("predictions.json", "folds.json",
                                                    "summary.json", "report.md")}})
    print("PASS_ORDERED_SCALAR_TREE_METRICS", checks, tree_checks, result, flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--work", type=Path, default=ROOT.parent)
    run(p.parse_args().work.resolve())
