"""独立复算三季固定时间窗口、过程标量状态及完整预测折。"""
import argparse
import copy
from datetime import date, timedelta
import hashlib
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scripts.research_change_uniform_history import load, save, build, fit_predict, SPECS
from scripts.research_change_direction import summarize
from scripts.research_change_three_seasons import design, LEAGUES


def verify_recovered_support(source):
    raw, features = load(source/"raw.json"), load(source/"features.json")
    fi = {r["id"]: r for r in features}
    recovery = load(source/"recovery.json")
    paths = load(source/"source_hashes.json")
    original_paths = [Path(p) for p in paths if p.endswith("/features.json")]
    assert len(original_paths) == 1
    original = load(original_paths[0])
    assert len(original) == 3474 and len(fi) == len(features) == 3686
    assert all(fi[r["id"]] == r for r in original)
    original_ids = {r["id"] for r in original}
    added = set(fi)-original_ids
    assert added == set(recovery["added_ids"]) and len(added) == recovery["added_rows"] == 212
    excluded = {r["id"]: r for r in recovery["exclusions"]}
    checks = 0
    for r in raw:
        if r["id"] in original_ids:
            continue
        gap = 1 if r["season"] == "2026" else 2
        day = date.fromisoformat(r["date"])
        lower = (day-timedelta(days=365)).isoformat()
        past = [q for q in raw if q["league"] == r["league"] and lower <= q["date"]
                and (day-date.fromisoformat(q["date"])).days >= gap]
        support = [sum(t in (q["home_id"], q["away_id"]) for q in past)
                   for t in (r["home_id"], r["away_id"])]
        if min(support) >= 3:
            assert r["id"] in added
        else:
            assert r["id"] in excluded and support == excluded[r["id"]]["team_support"]
        checks += 1
    assert len(excluded) == len(raw)-len(features) == 222
    return checks


def verify(source, incumbent, output, receipt, expected_rows=3474):
    assert receipt.parent.is_dir() and not receipt.exists()
    for directory in (source, output):
        for p, digest in load(directory/"source_hashes.json").items():
            assert hashlib.sha256(Path(p).read_bytes()).hexdigest() == digest
    raw, features = load(source/"raw.json"), load(source/"features.json")
    fi, ri = {r["id"]: r for r in features}, {r["id"]: r for r in raw}
    assert len(features) == expected_rows and len(fi) == expected_rows
    recovery_checks = 0
    if expected_rows != 3474:
        recovery_checks = verify_recovered_support(source)
    checks, scalar_checks = 0, 0
    for r in features:
        gap = 1 if r["season"] == "2026" else 2
        day = date.fromisoformat(r["date"])
        lower = (day-timedelta(days=365)).isoformat()
        past = [q for q in raw if q["league"] == r["league"] and lower <= q["date"]
                and (day-date.fromisoformat(q["date"])).days >= gap]
        assert r["adjusted_dependency_ids"] == [q["id"] for q in past]
        states = []
        for side, team in enumerate((r["home_id"], r["away_id"])):
            history = sorted([(q, int(q["away_id"] == team)) for q in past
                              if team in (q["home_id"], q["away_id"])],
                             key=lambda item: (item[0]["date"], item[0]["id"]))
            assert len(history) >= 3
            assert r["process_dependency_ids"][side] == [q["id"] for q, _ in history]
            n = len(history)
            state = [[], [], []]
            for k in range(8):
                values = [q["process_statistics"][s][k] for q, s in history]
                level = sum(values)/n
                recent = values[-3:]
                before = sum(values[:-3])/len(values[:-3]) if n > 3 else level
                change = (sum(recent)+3*before)/(len(recent)+3)-before
                venue = [q["process_statistics"][s][k] for q, s in history if s == side]
                venue_delta = ((sum(venue)+3*level)/(len(venue)+3)-level) if venue else 0.
                for i, v in enumerate((level, change, venue_delta)):
                    state[i].append(v)
            states.append(sum(state, []))
            checks += n
        np.testing.assert_allclose(r["change_features"][60:132],
            states[0]+states[1]+[h-a for h, a in zip(*states)], atol=1e-11, rtol=0)
        scalar_checks += 1
        for id_ in r["style_dependency_ids"]:
            assert ri[id_]["league"] == r["league"]
            assert (day-date.fromisoformat(ri[id_]["date"])).days >= gap
            checks += 1
    predictions = load(output/"predictions.json")
    pi = {r["id"]: r for r in predictions}
    before = {r["id"]: r for r in load(incumbent/"predictions.json")}
    assert len(pi) == len(predictions) == 258 and set(pi) == set(before)
    probes = [min((r for r in predictions if r["league"] == l), key=lambda r: (r["date"], r["id"]))
              for l in LEAGUES.values()]
    days = {r["league"]: r["date"] for r in probes}
    changed = copy.deepcopy(raw)
    for r in changed:
        if r["date"] >= days[r["league"]]:
            r.update(label=2, goals=[90, 80], xg=[30., 20.], process_statistics=[[99.]*8]*2)
    rebuilt = {r["id"]: r for r in build(changed, [fi[r["id"]] for r in probes])}
    for r in probes:
        np.testing.assert_allclose(design(fi[r["id"]]), design(rebuilt[r["id"]]), atol=1e-11, rtol=0)
    refits, inference_probes, blends = 0, 0, 0
    probed = set()
    for fold in load(output/"folds.json"):
        ids = [r["id"] for r in features if r["league"] == fold["league"] and r["date"] < fold["date"]]
        assert ids == fold["training_ids"]
        past, targets = [fi[id_] for id_ in ids], [fi[id_] for id_ in fold["target_ids"]]
        for n, spec in SPECS.items():
            ps = fit_predict(past, targets, spec)
            refits += 1
            for r, p in zip(targets, ps):
                saved = pi[r["id"]]
                assert all(saved[k] == before[r["id"]][k] for k in ("label", "date", "league", "goals"))
                np.testing.assert_allclose(saved["arms"][n], p, atol=1e-10, rtol=0)
                best = np.array(before[r["id"]]["arms"]["gate_ridge3.0"])
                np.testing.assert_allclose(saved["arms"]["round22_best"], best, atol=1e-12, rtol=0)
                for w in (.25, .5):
                    q = w*np.array(p)+(1-w)*best
                    name = n+"_incumbent"+str(int(100*w))
                    np.testing.assert_allclose(saved["arms"][name], q, atol=1e-12, rtol=0)
                    cond = q[[0, 2]]/q[[0, 2]].sum()
                    np.testing.assert_allclose(saved["arms"][name+"_draw"],
                        [(1-best[1])*cond[0], best[1], (1-best[1])*cond[1]], atol=1e-12, rtol=0)
                    blends += 2
            if fold["league"] not in probed:
                changed_targets = copy.deepcopy(targets)
                for r in changed_targets:
                    r.update(label=2, goals=[80, 90], xg=[40., 50.])
                np.testing.assert_allclose(fit_predict(past, changed_targets, spec), ps, atol=1e-10, rtol=0)
                inference_probes += 1
        probed.add(fold["league"])
        print(fold["date"], fold["league"], refits, "uniform model refits verified", flush=True)
    summary = load(output/"summary.json")
    for k, v in summarize(predictions, list(predictions[0]["arms"])).items():
        assert v == summary[k]
    save(receipt, {"status": "PASS", "window_and_style_dependency_checks": checks,
        "recovered_and_excluded_support_checks": recovery_checks,
        "independent_scalar_process_states": scalar_checks, "future_raw_rebuild_probes": len(probes),
        "complete_model_refits": refits, "target_inference_probes": inference_probes,
        "independent_blend_checks": blends, "full_market_denominator": 258,
        "untouched_holdout": False, "production_activation": False})
    print("PASS", receipt, flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for n in ("source", "incumbent", "output", "receipt"):
        p.add_argument("--"+n, required=True)
    p.add_argument("--expected-rows", type=int, default=3474)
    a = p.parse_args()
    verify(*[Path(x).resolve() for x in (a.source, a.incumbent, a.output, a.receipt)],
           expected_rows=a.expected_rows)
