"""Native expansion refit probes, target contamination and independent metrics."""
import argparse
import copy
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import numpy as np
from scripts.research.research_joint_top1_utility import read, save, digest
from scripts.research.research_joint_native_expansion import fit, SPECS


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
    out = work/"joint_native_expansion_2026-11-02"
    source = work/"complete_chain_oof_2026-11-01"
    native = read(source/"native_features.json")
    nf = {r["id"]: r for r in native}
    raw = {r["id"]: r for r in read(source/"oof.json")}
    rows = read(out/"predictions.json")
    folds = read(out/"folds.json")
    assert len(rows) == len({r["id"] for r in rows}) == 1433
    index = {r["id"]: r for r in rows}
    probes = []
    edges = blends = selections = 0
    preceding = []
    names = [n+s for n in SPECS for s in ("", "_blend25", "_blend50")]
    for f in folds:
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
        selections += 1
        for rid in f["training_ids"]:
            assert nf[rid]["date"] < f["date"] and nf[rid]["league"] == f["league"]
            edges += 1
        for rid in f["selection"]["ids"]:
            assert raw[rid]["date"] < f["date"] and raw[rid]["league"] == f["league"]
            edges += 1
        expected = sorted(r["id"] for r in native if r["date"] < f["date"] and
                          r["league"] == f["league"])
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
            for name in SPECS:
                for w, suffix in ((.25, "_blend25"), (.5, "_blend50")):
                    z = [(1-w)*math.log(r["arms"]["complete_chain"][k])+
                         w*math.log(r["arms"][name][k]) for k in range(3)]
                    ex = [math.exp(v-max(z)) for v in z]
                    p = [v/math.fsum(ex) for v in ex]
                    assert max(abs(a-b) for a, b in zip(
                        p, r["arms"][name+suffix])) < 1e-12
                    blends += 1
        preceding.extend(index[rid] for rid in f["target_ids"])
    assert len(preceding) == len({r["id"] for r in preceding}) == 1433
    for league in sorted({f["league"] for f in folds}):
        eligible = [f for f in folds if f["league"] == league and
                    all(index[rid]["fitted"] for rid in f["target_ids"])]
        for f in (eligible[0], eligible[-1]):
            past = sorted([nf[rid] for rid in f["training_ids"]],
                          key=lambda r: (r["date"], r["id"]))
            today = [nf[rid] for rid in f["target_ids"]]
            for name in SPECS:
                p = fit(past, today, name)
                np.testing.assert_allclose(p, [index[r["id"]]["arms"][name] for r in today],
                                           atol=1e-12, rtol=0)
                dirty = copy.deepcopy(today)
                for r in dirty:
                    r.update(label=(r["label"]+1)%3, goals=[80, 90], xg=[80., 90.],
                             process_statistics=[[99.]*8]*2)
                np.testing.assert_allclose(p, fit(past, dirty, name), atol=1e-12, rtol=0)
                probes.append({"league": league, "date": f["date"], "model": name,
                               "training_rows": len(past), "target_rows": len(today)})
    targets = [r for r in rows if r["reference_target"]]
    assert len(targets) == 258
    measured = {}
    for name, old in read(out/"summary.json")["current"].items():
        cm = [[0]*3 for _ in range(3)]
        nll = brier = 0.
        gain = loss = 0
        for r in targets:
            p, y = r["arms"][name], r["label"]
            assert min(p) > 0 and abs(sum(p)-1) < 1e-10
            good = max(range(3), key=lambda k: p[k]) == y
            base = max(range(3), key=lambda k: r["arms"]["complete_chain"][k]) == y
            cm[y][max(range(3), key=lambda k: p[k])] += 1
            nll -= math.log(p[y])
            brier += math.fsum((v-int(k == y))**2 for k, v in enumerate(p))
            gain += int(good and not base)
            loss += int(base and not good)
        hits = sum(cm[k][k] for k in range(3))
        assert hits == old["hits"] and abs(nll/258-old["nll"]) < 1e-12
        assert abs(brier/258-old["brier"]) < 1e-12
        measured[name] = {"hits": hits, "nll": nll/258, "brier": brier/258,
                          "confusion": cm, "gain": gain, "loss": loss}
    assert all(digest(Path(p)) == h for p, h in read(out/"source_hashes.json").items())
    save(out/"independent_verification.json", {
        "status": "PASS_NATIVE_EXPANSION_REFIT_METRICS", "rows": 1433, "targets": 258,
        "prior_day_edges": edges, "real_refit_probes": probes, "metrics": measured,
        "scalar_blends": blends, "independent_selector_folds": selections,
        "source_hashes": read(out/"source_hashes.json"), "production_activation": False})
    print("PASS_NATIVE_EXPANSION_REFIT_METRICS", len(probes), measured, flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--work", type=Path, default=ROOT.parent)
    run(p.parse_args().work.resolve())
