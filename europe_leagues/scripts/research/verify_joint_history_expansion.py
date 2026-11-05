"""Independent scalar metrics, blending and chronological model refits."""
import argparse
import copy
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import numpy as np
from scripts.research.research_joint_top1_utility import read, save, digest
from scripts.research.research_joint_history_expansion import vector


def scalar_stats(rows, name):
    hits = 0
    nll = brier = 0.
    for r in rows:
        p, y = r["arms"][name], r["label"]
        hits += int(max(range(3), key=lambda k: p[k]) == y)
        nll -= math.log(p[y])
        brier += math.fsum((p[k]-int(k == y))**2 for k in range(3))
    return {"hits": hits, "nll": nll/len(rows), "brier": brier/len(rows)}


def input_alignment(work):
    source = work/"complete_chain_oof_2026-11-01"
    spectral = read(source/"spectral_features.json")
    native = read(source/"native_features.json")
    raw = {r["id"]: r for r in read(source/"raw.json")}
    oof = read(source/"oof.json")
    sf = {r["id"]: r for r in spectral}
    oof_objects = {id(r) for r in oof}
    fields = ("league", "season", "date", "kickoff", "home_id", "away_id",
              "goals", "xg", "label")
    alignment_checks = dependencies = 0
    for r in spectral+native+oof:
        for k in fields:
            assert r[k] == raw[r["id"]][k], (r["id"], k)
            alignment_checks += 1
        if id(r) in oof_objects:
            for k in fields:
                assert r[k] == sf[r["id"]][k], (r["id"], k, "oof_spectral")
                alignment_checks += 1
        for k in ("adjusted_dependency_ids", "style_dependency_ids",
                  "process_dependency_ids", "shot_dependency_ids", "roster_dependency_ids"):
            pending = list(r.get(k, []))
            while pending:
                rid = pending.pop()
                if isinstance(rid, list):
                    pending.extend(rid)
                    continue
                assert raw[rid]["date"] < r["date"] and raw[rid]["league"] == r["league"]
                dependencies += 1
    return {"status": "PASS_NATIVE_SPECTRAL_OOF_IDENTITY_PRIOR_DAY",
        "spectral_rows": len(spectral), "native_rows": len(native), "oof_rows": len(oof),
        "alignment_fields": alignment_checks, "dependency_edges": dependencies,
        "hashes": {n: digest(source/n) for n in
                   ("spectral_features.json", "native_features.json", "raw.json", "oof.json")}}


def preflight(work, family):
    if family == "hierarchical":
        from scripts.research import research_joint_hierarchical_history as training
    else:
        from scripts.research import research_joint_history_expansion as training
    history = sorted(read(work/"complete_chain_oof_2026-11-01/spectral_features.json"),
                     key=lambda r: (r["date"], r["id"]))
    probes = []
    for league in sorted({r["league"] for r in history}):
        rs = [r for r in history if r["league"] == league]
        day = rs[200]["date"]
        past, today = [r for r in rs if r["date"] < day], [r for r in rs if r["date"] == day]
        dirty = copy.deepcopy(today)
        for r in dirty:
            r.update(label=(r["label"]+1)%3, goals=[80, 90], xg=[80., 90.],
                     process_statistics=[[99.]*8]*2)
        for name in training.SPECS:
            p = training.fit(past, today, name)
            np.testing.assert_allclose(p, training.fit(past, dirty, name), atol=1e-12, rtol=0)
            assert all(min(v) > 0 and abs(sum(v)-1) < 1e-12 for v in p)
            probes.append({"league": league, "day": day, "model": name,
                           "training": len(past), "targets": len(today)})
    result = {"status": "PASS_REAL_HISTORY_FIT_TARGET_CONTAMINATION", "family": family,
              "probes": probes}
    save(work/training.OUTPUT/"preflight_verification.json", result)
    print(result, flush=True)


def run(work, family="history"):
    if family == "hierarchical":
        from scripts.research import research_joint_hierarchical_history as training
    else:
        from scripts.research import research_joint_history_expansion as training
    fit, SPECS, OUTPUT = training.fit, training.SPECS, training.OUTPUT
    out = work/OUTPUT
    alignment = input_alignment(work)
    save(out/"input_alignment_verification.json", alignment)
    source = work/"complete_chain_oof_2026-11-01"
    native = {r["id"]: r for r in read(source/"spectral_features.json")}
    raw = {r["id"]: r for r in read(source/"oof.json")}
    rows, folds = read(out/"predictions.json"), read(out/"folds.json")
    assert len(rows) == len({r["id"] for r in rows}) == 1433
    index = {r["id"]: r for r in rows}
    edges = blend_checks = selection_checks = 0
    names = [n+s for n in SPECS for s in ("", "_blend25", "_blend50")]
    preceding = []
    for f in folds:
        prior = [r for r in preceding if r["date"] < f["date"] and
                 r["league"] == f["league"] and r["fitted"]][-120:]
        assert [r["id"] for r in prior] == f["selection"]["ids"]
        choice = "complete_chain"
        if len(prior) >= 60:
            b = scalar_stats(prior, "complete_chain")
            m = {n: scalar_stats(prior, n) for n in names}
            q = [n for n in names if m[n]["hits"] >= b["hits"]+3 and
                 m[n]["nll"] <= b["nll"] and m[n]["brier"] <= b["brier"]]
            assert q == f["selection"]["qualified"]
            if q:
                choice = max(q, key=lambda n: (m[n]["hits"], -m[n]["nll"]))
        assert choice == f["choice"]
        selection_checks += 1
        expected = sorted(r["id"] for r in native.values() if r["date"] < f["date"] and
                          r["league"] == f["league"])
        assert sorted(f["training_ids"]) == expected
        expected_targets = sorted(r["id"] for r in raw.values() if
                                  r["date"] == f["date"] and r["league"] == f["league"])
        assert sorted(f["target_ids"]) == expected_targets
        for rid in f["training_ids"]:
            assert native[rid]["date"] < f["date"] and native[rid]["league"] == f["league"]
            edges += 1
        for rid in f["selection"]["ids"]:
            assert raw[rid]["date"] < f["date"] and raw[rid]["league"] == f["league"]
            edges += 1
        for rid in f["target_ids"]:
            r = index[rid]
            assert r["label"] == raw[rid]["label"] and r["choice"] == f["choice"]
            for k in ("date", "league", "season", "reference_target", "market_fields_complete"):
                assert r[k] == raw[rid][k]
            assert r["arms"]["complete_chain"] == raw[rid]["arms"]["complete_chain"]
            assert r["arms"]["selected"] == r["arms"][f["choice"]]
            for name in SPECS:
                for w, suffix in ((.25, "_blend25"), (.5, "_blend50")):
                    z = [(1-w)*math.log(r["arms"]["complete_chain"][k])+
                         w*math.log(r["arms"][name][k]) for k in range(3)]
                    ex = [math.exp(v-max(z)) for v in z]
                    p = [v/math.fsum(ex) for v in ex]
                    assert max(abs(a-b) for a, b in zip(p, r["arms"][name+suffix])) < 1e-12
                    blend_checks += 1
        preceding.extend(index[rid] for rid in f["target_ids"])
    assert len(preceding) == len({r["id"] for r in preceding}) == 1433
    probes = []
    for league in sorted({f["league"] for f in folds}):
        eligible = [f for f in folds if f["league"] == league and
                    all(index[rid]["fitted"] for rid in f["target_ids"])]
        for f in (eligible[0], eligible[-1]):
            past = sorted([native[rid] for rid in f["training_ids"]],
                          key=lambda r: (r["date"], r["id"]))
            today = [native[rid] for rid in f["target_ids"]]
            dirty = copy.deepcopy(today)
            for r in dirty:
                r.update(label=(r["label"]+1)%3, goals=[80, 90], xg=[80., 90.],
                         process_statistics=[[99.]*8]*2)
            assert [vector(r) for r in today] == [vector(r) for r in dirty]
            for name in SPECS:
                p = fit(past, today, name)
                np.testing.assert_allclose(p, [index[r["id"]]["arms"][name] for r in today],
                                           atol=1e-12, rtol=0)
                np.testing.assert_allclose(p, fit(past, dirty, name), atol=1e-12, rtol=0)
                probes.append({"league": league, "date": f["date"], "model": name,
                               "training_rows": len(past), "targets": len(today)})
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
            top = max(range(3), key=lambda k: p[k])
            good = top == y
            base = max(range(3), key=lambda k: r["arms"]["complete_chain"][k]) == y
            cm[y][top] += 1
            nll -= math.log(p[y])
            brier += math.fsum((v-int(k == y))**2 for k, v in enumerate(p))
            gain += int(good and not base)
            loss += int(base and not good)
        hits = sum(cm[k][k] for k in range(3))
        assert hits == old["hits"] and gain == old["gain"] and loss == old["loss"]
        assert abs(nll/258-old["nll"]) < 1e-12
        assert abs(brier/258-old["brier"]) < 1e-12
        measured[name] = {"hits": hits, "nll": nll/258, "brier": brier/258,
                          "confusion": cm, "gain": gain, "loss": loss}
    assert all(digest(Path(p)) == h for p, h in read(out/"source_hashes.json").items())
    save(out/"independent_verification.json", {
        "status": "PASS_HISTORY_EXPANSION_REFIT_SCALAR_METRICS", "rows": 1433,
        "family": family,
        "input_alignment": alignment,
        "targets": 258, "prior_day_edges": edges, "scalar_blends": blend_checks,
        "independent_selector_folds": selection_checks,
        "real_refit_probes": probes, "metrics": measured, "production_activation": False,
        "output_hashes": {n: digest(out/n) for n in ("predictions.json", "folds.json",
                                                    "summary.json", "report.md")}})
    print("PASS_HISTORY_EXPANSION_REFIT_SCALAR_METRICS", len(probes), measured, flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--work", type=Path, default=ROOT.parent)
    p.add_argument("--family", choices=("history", "hierarchical"), default="history")
    p.add_argument("--inputs-only", action="store_true")
    p.add_argument("--preflight-only", action="store_true")
    a = p.parse_args()
    if a.inputs_only:
        print(input_alignment(a.work.resolve()), flush=True)
    elif a.preflight_only:
        preflight(a.work.resolve(), a.family)
    else:
        run(a.work.resolve(), a.family)
