"""完整复核扩样基础OOF、历史互补折与推理目标污染。"""
import argparse
import copy
import hashlib
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scripts.research_change_three_seasons import load, save, fit_predict
from scripts.research_change_three_season_oof import BASES, META_SPECS, meta_predict
from scripts.research_change_native_oof import meta_vector
from scripts.research_change_direction import summarize


def verify(source, output, market, incumbent, source_receipt, receipt):
    assert receipt.parent.is_dir() and not receipt.exists()
    assert load(source_receipt)["status"] == "PASS"
    for path, digest in load(output/"source_hashes.json").items():
        assert hashlib.sha256(Path(path).read_bytes()).hexdigest() == digest
    features, oof = load(source/"features.json"), load(output/"oof.json")
    fi, oi = {r["id"]: r for r in features}, {r["id"]: r for r in oof}
    assert len(oi) == len(oof) == 1867
    base_refits, base_probes = 0, 0
    probed = set()
    for fold in load(output/"base_folds.json"):
        ids = [r["id"] for r in features if r["league"] == fold["league"] and r["date"] < fold["date"]]
        assert ids == fold["training_ids"]
        past = [fi[id_] for id_ in ids]
        targets = [fi[id_] for id_ in fold["target_ids"]]
        assert all(r["date"] == fold["date"] and r["league"] == fold["league"] for r in targets)
        ready = len(past) >= 60 and len({r["label"] for r in past}) == 3
        assert ready == fold["learned"]
        assert all(oi[r["id"]]["oof_eligible"] == ready for r in targets)
        if not ready:
            assert all(not oi[r["id"]]["probs"] for r in targets)
            continue
        for n, spec in BASES.items():
            ps = fit_predict(past, targets, spec)
            base_refits += 1
            for r, p in zip(targets, ps):
                np.testing.assert_allclose(oi[r["id"]]["probs"][n], p, atol=1e-10, rtol=0)
            if fold["league"] not in probed:
                changed = copy.deepcopy(targets)
                for r in changed:
                    r.update(label=2, goals=[90, 80], xg=[30., 20.],
                             process_statistics=[[99.]*8]*2, market_features=[99.]*15)
                np.testing.assert_allclose(fit_predict(past, changed, spec), ps, atol=1e-10, rtol=0)
                base_probes += 1
        probed.add(fold["league"])
        print(fold["date"], fold["league"], base_refits, "expanded OOF refits complete", flush=True)
    market_rows = load(market/"oof.json")
    expected = []
    for r in market_rows:
        n = oi[r["id"]]
        assert all(n[k] == r[k] for k in ("id", "league", "date", "season", "label"))
        if r["oof_eligible"] and n["oof_eligible"]:
            expected.append({**n, "probs": {**r["probs"], **n["probs"]}})
    joined = load(output/"joined_oof.json")
    assert joined == expected
    ji = {r["id"]: r for r in joined}
    predictions = load(output/"predictions.json")
    pi = {r["id"]: r for r in predictions}
    before = {r["id"]: r for r in load(incumbent/"predictions.json")}
    assert len(pi) == len(predictions) == 258 and set(pi) == set(before)
    meta_refits, meta_probes, blends, vectors = 0, 0, 0, 0
    probed = set()
    for r in joined:
        for scope in ("probability", "state"):
            market_p = np.array(r["probs"]["market"])
            independent = market_p.tolist()
            for n in sorted(r["probs"]):
                if n != "market":
                    p = np.array(r["probs"][n])
                    independent += [float(np.log(p[k]/market_p[k])) for k in range(3)]
                    independent.append(float(np.argmax(p) != np.argmax(market_p)))
            if scope == "state":
                x = r["change_features"]
                independent += x[32:60]+x[108:132]+[
                    (x[60]+x[85])/2, (x[84]+x[61])/2, (x[64]+x[89])/2,
                    (x[88]+x[65])/2, x[68]+x[92], x[69]+x[93]]+r["style_features"]
            np.testing.assert_allclose(meta_vector(r, scope), independent, atol=1e-12, rtol=0)
            vectors += 1
    for fold in load(output/"folds.json"):
        ids = [r["id"] for r in joined if r["league"] == fold["league"] and r["date"] < fold["date"]]
        assert ids == fold["training_ids"]
        past, targets = [ji[id_] for id_ in ids], [ji[id_] for id_ in fold["target_ids"]]
        assert len(past) >= 30
        for n, spec in META_SPECS.items():
            ps = meta_predict(past, targets, spec)
            meta_refits += 1
            for r, p in zip(targets, ps):
                saved = pi[r["id"]]
                np.testing.assert_allclose(saved["arms"][n], p, atol=1e-10, rtol=0)
                best = before[r["id"]]["arms"]["gate_ridge3.0"]
                np.testing.assert_allclose(saved["arms"]["round22_best"], best, atol=1e-12, rtol=0)
                np.testing.assert_allclose(saved["arms"]["market"], r["probs"]["market"], atol=1e-12, rtol=0)
                np.testing.assert_allclose(saved["arms"][n+"_incumbent50"],
                                          (np.array(p)+best)/2, atol=1e-12, rtol=0)
                blends += 1
            if fold["league"] not in probed:
                changed = copy.deepcopy(targets)
                for r in changed:
                    r.update(label=2, goals=[50, 80], xg=[20., 30.],
                             process_statistics=[[70.]*8]*2)
                np.testing.assert_allclose(meta_predict(past, changed, spec), ps, atol=1e-10, rtol=0)
                meta_probes += 1
        probed.add(fold["league"])
        print(fold["date"], fold["league"], meta_refits, "meta refits complete", flush=True)
    summary = load(output/"summary.json")
    for key, value in summarize(predictions, list(predictions[0]["arms"])).items():
        assert value == summary[key]
    save(receipt, {"status": "PASS", "complete_base_refits": base_refits,
        "complete_meta_refits": meta_refits, "base_target_pollution_probes": base_probes,
        "meta_target_pollution_probes": meta_probes, "independent_meta_vectors": vectors,
        "independent_blend_checks": blends, "joined_oof_rows": len(joined),
        "complete_market_denominator": 258, "production_activation": False,
        "source_verification": str(source_receipt), "untouched_holdout": False})
    print("PASS", receipt, flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for n in ("source", "output", "market", "incumbent", "source-receipt", "receipt"):
        p.add_argument("--"+n, required=True)
    a = p.parse_args()
    verify(*[Path(x).resolve() for x in (a.source, a.output, a.market,
           a.incumbent, a.source_receipt, a.receipt)])
