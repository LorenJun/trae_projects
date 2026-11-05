"""扩大原生趋势候选池：全历史同联赛逐日拟合，真实三盘OOF完整保留。"""
import argparse
import copy
import hashlib
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scripts.research_change_three_seasons import load, save, fit_predict, design, SPECS
from scripts.research_change_direction import summarize
from scripts.research_change_group_information import prepare_inputs

BASES = {n: SPECS[n] for n in
         ("native_linear003", "native_linear03", "native_rbf1", "native_boost")}
POLICY = {
    "league_independent": True, "same_beijing_day_exclusive": True,
    "native_training_pool": 3686, "priced_oof_pool": 1433,
    "full_target_denominator": 258, "minimum_prior_rows": 60,
    "prior_required_classes": [0, 1, 2], "old_weight": .25,
    "current_weight": 1., "base_specs": {k: list(v) for k, v in BASES.items()},
    "features": "98_native_strength_process_style_no_market_input",
    "cold_start": "market_retained_with_ineligible_flag",
    "fixed_probability_mixtures": [.25, .5],
    "historical_incumbent_substitution": False,
    "scope": "previously_inspected_historical_research",
    "untouched_holdout": False, "production_activation": False,
}


def execute(source, priced, incumbent, spectral, spectral_receipt, output, verify, receipt):
    native = load(source/"features.json")
    priced_rows, before = prepare_inputs(source, priced, incumbent)
    fi = {r["id"]: r for r in native}
    bi = {r["id"]: r for r in before}
    sr = {r["id"]: r for r in load(spectral/"predictions.json")}
    assert len(fi) == len(native) == 3686 and len(priced_rows) == len(sr) == 1433
    assert len(bi) == 258 and set(bi) <= set(sr)
    assert load(spectral_receipt)["status"] == "PASS"
    for r in priced_rows:
        assert all(r[k] == fi[r["id"]][k] == sr[r["id"]][k]
                   for k in ("id", "league", "date", "season", "label", "goals"))
        assert len(design(fi[r["id"]])) == 98
    paths = list(load(spectral/"source_hashes.json")) + [
        str(source/"features.json"), str(spectral/"predictions.json"),
        str(spectral_receipt), str(Path(__file__))]
    hashes = {p: hashlib.sha256(Path(p).read_bytes()).hexdigest() for p in paths}
    for p, digest in load(spectral/"source_hashes.json").items():
        assert hashes[p] == digest
    if verify:
        assert receipt.parent.is_dir() and not receipt.exists()
        assert hashes == load(output/"source_hashes.json")
        assert POLICY == load(output/"policy.json")
        saved = {r["id"]: r for r in load(output/"oof.json")}
        saved_targets = {r["id"]: r for r in load(output/"predictions.json")}
        saved_folds = load(output/"folds.json")
        assert len(saved) == 1433 and set(saved) == set(sr)
        assert len(saved_targets) == 258 and set(saved_targets) == set(bi)
    else:
        assert output.parent.is_dir() and not output.exists()
        output.mkdir()
        save(output/"policy.json", POLICY)
        save(output/"source_hashes.json", hashes)
    rows, targets_all, folds, probed = [], [], [], set()
    refits = pollution = scalar = equivalence = 0
    for day in sorted({r["date"] for r in priced_rows}):
        for league in sorted({r["league"] for r in priced_rows if r["date"] == day}):
            past = [r for r in native if r["league"] == league and r["date"] < day]
            originals = [r for r in priced_rows if r["league"] == league and r["date"] == day]
            targets = [fi[r["id"]] for r in originals]
            ready = len(past) >= 60 and {r["label"] for r in past} == {0, 1, 2}
            fold = {"date": day, "league": league, "eligible": ready,
                    "training_ids": [r["id"] for r in past],
                    "target_ids": [r["id"] for r in targets]}
            assert not set(fold["training_ids"]) & set(fold["target_ids"])
            ps = {}
            if ready:
                for name, spec in BASES.items():
                    ps[name] = fit_predict(past, targets, spec)
                    refits += 1
                    if verify and league not in probed:
                        changed = copy.deepcopy(targets)
                        for r in changed:
                            r.update(label=2, goals=[90, 80], xg=[50., 60.],
                                     process_statistics=[[99.]*8]*2, season="1900",
                                     market_probability=[.99, .005, .005])
                        np.testing.assert_allclose(fit_predict(past, changed, spec),
                                                   ps[name], atol=1e-12, rtol=0)
                        pollution += 1
                        # Batch-vs-single prediction parity tests transform and inference.
                        single = [fit_predict(past, [r], spec)[0] for r in targets]
                        np.testing.assert_allclose(single, ps[name], atol=1e-12, rtol=0)
                        scalar += len(targets)
            else:
                ps = {n: [r["market_probability"] for r in originals] for n in BASES}
            if ready:
                probed.add(league)
            if verify:
                assert fold == saved_folds[len(folds)]
            folds.append(fold)
            for j, r in enumerate(originals):
                market = r["market_probability"]
                arms = {"market": market, **{n: p[j] for n, p in ps.items()}}
                arms.update({n: sr[r["id"]]["arms"][n] for n in ("spectral_df10", "spectral_df30")})
                for n in BASES:
                    for w in POLICY["fixed_probability_mixtures"]:
                        arms[n+"_market"+str(int(100*w))] = (
                            w*np.array(arms[n])+(1-w)*np.array(market)).tolist()
                row = {**{k: r[k] for k in ("id", "date", "league", "season", "label", "goals")},
                       "eligible": ready and sr[r["id"]]["eligible"], "arms": arms}
                if verify:
                    expected = saved[r["id"]]
                    assert all(row[k] == expected[k] for k in row if k != "arms")
                    for n in arms:
                        np.testing.assert_allclose(arms[n], expected["arms"][n], atol=1e-12, rtol=0)
                        equivalence += 1
                rows.append(row)
                if r["id"] in bi:
                    old = bi[r["id"]]
                    assert row["eligible"]
                    target = {**{k: old[k] for k in
                              ("id", "date", "league", "label", "goals", "home", "away")},
                              "arms": {**arms, "round22_best": old["arms"]["gate_ridge3.0"]}}
                    if verify:
                        expected = saved_targets[r["id"]]
                        assert all(target[k] == expected[k] for k in target if k != "arms")
                        for n in target["arms"]:
                            np.testing.assert_allclose(target["arms"][n], expected["arms"][n],
                                                       atol=1e-12, rtol=0)
                    targets_all.append(target)
        print(day, len(rows), refits, "verified" if verify else "trained", flush=True)
    assert len(rows) == 1433 and len(targets_all) == 258
    summary = {**summarize(targets_all, list(targets_all[0]["arms"])), "policy": POLICY,
               "oof_rows": len(rows), "eligible_rows": sum(r["eligible"] for r in rows),
               "cold_rows": sum(not r["eligible"] for r in rows)}
    if verify:
        assert summary == load(output/"summary.json")
        save(receipt, {"status": "PASS", "full_target_denominator": 258,
            "oof_rows": 1433, "full_prior_refits": refits, "complete_folds": len(folds),
            "target_pollution_checks": pollution, "single_batch_parity": scalar,
            "full_probability_equivalence": equivalence,
            "spectral_receipt": str(spectral_receipt), "production_activation": False})
    else:
        for n, value in (("oof", rows), ("predictions", targets_all),
                         ("folds", folds), ("summary", summary)):
            save(output/(n+".json"), value)
    print("PASS" if verify else sorted((n, v["hits"]) for n, v in summary["overall"].items()),
          flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--verify", action="store_true")
    for n in ("source", "priced", "incumbent", "spectral", "spectral-receipt", "output", "receipt"):
        p.add_argument("--"+n)
    a = p.parse_args()
    execute(*[Path(v).resolve() for v in
              (a.source, a.priced, a.incumbent, a.spectral, a.spectral_receipt, a.output)],
            a.verify, Path(a.receipt).resolve() if a.receipt else None)
