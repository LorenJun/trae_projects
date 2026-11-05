"""保留更早六场攻防与过程变化顺序，验证三季逐日独立模型。"""
import argparse
from collections import defaultdict
import copy
from datetime import date
import hashlib
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from sklearn.preprocessing import StandardScaler
from sklearn.linear_model import LogisticRegression
from sklearn.ensemble import ExtraTreesClassifier
from scripts.research_change_three_seasons import load, save, design
from scripts.research_change_direction import summarize

SPECS = {"trajectory_linear0003": ("linear", .003),
         "trajectory_linear003": ("linear", .03),
         "trajectory_forest": ("forest", 25)}


def leaf(row, side):
    return [row["goals"][side], row["goals"][1-side],
            row["xg"][side], row["xg"][1-side]]+row["process_statistics"][side]


def build(raw, features):
    histories = defaultdict(list)
    for r in sorted(raw, key=lambda q: (q["date"], q["id"])):
        for side, team in enumerate((r["home_id"], r["away_id"])):
            histories[r["league"], team].append((r, side))
    out = []
    for target in features:
        target_day = date.fromisoformat(target["date"])
        gap = 1 if target["season"] == "2026" else 2
        sequences, dependencies = [], []
        for team in (target["home_id"], target["away_id"]):
            history = [(r, s) for r, s in histories[target["league"], team]
                       if gap <= (target_day-date.fromisoformat(r["date"])).days <= 365][-16:]
            assert len(history) >= 3, target["id"]
            # Center each past observation using a past reference window.
            reference = history[:-6] if len(history) > 6 else history
            center = np.mean([leaf(r, s) for r, s in reference], axis=0)
            sequence = np.zeros((6, 15))
            for lag, (r, side) in enumerate(reversed(history[-6:])):
                age = (target_day-date.fromisoformat(r["date"])).days
                sequence[lag, :12] = (np.array(leaf(r, side))-center)*.5
                sequence[lag, 12:] = [float(side == 0), np.log1p(age)/np.log(366), 1.]
            sequences.append(sequence)
            dependencies.append([r["id"] for r, _ in history])
        h, a = sequences
        vector = np.concatenate([(h-a).ravel(), ((h+a)/2).ravel()])
        assert vector.shape == (180,) and np.isfinite(vector).all()
        out.append({**target, "trajectory_features": vector.tolist(),
                    "trajectory_dependency_ids": dependencies})
    return out


def vector(row):
    return design(row)+row["trajectory_features"]


def fit_predict(past, targets, spec):
    kind, strength = spec
    X = np.array([vector(r) for r in past])
    T = np.array([vector(r) for r in targets])
    y = np.array([r["label"] for r in past])
    weights = np.array([.25 if r["season"] != "2026" else 1. for r in past])
    scaler = StandardScaler().fit(X, sample_weight=weights)
    X, T = scaler.transform(X), scaler.transform(T)
    model = (LogisticRegression(C=strength, max_iter=600, random_state=731)
             if kind == "linear" else ExtraTreesClassifier(n_estimators=150,
                 max_depth=5, min_samples_leaf=strength, random_state=731, n_jobs=1))
    model.fit(X, y, sample_weight=weights)
    probabilities = np.full((len(targets), 3), 1e-12)
    probabilities[:, model.classes_] = model.predict_proba(T)
    return (probabilities/probabilities.sum(axis=1, keepdims=True)).tolist()


def run(source, incumbent, output):
    assert output.parent.is_dir() and not output.exists()
    raw, original = load(source/"raw.json"), load(source/"features.json")
    assert len(raw) == 3908 and len(original) == 3686
    features = build(raw, original)
    fi = {r["id"]: r for r in features}
    before = load(incumbent/"predictions.json")
    assert len(fi) == len(features) == 3686 and len(before) == 258
    output.mkdir()
    save(output/"features.json", features)
    rows, folds = [], []
    for day in sorted({r["date"] for r in before}):
        for league in sorted({r["league"] for r in before if r["date"] == day}):
            past = [r for r in features if r["league"] == league and r["date"] < day]
            targets = [r for r in before if r["league"] == league and r["date"] == day]
            native = [fi[r["id"]] for r in targets]
            assert all(all(r[k] == n[k] for k in ("date", "league", "label", "goals"))
                       for r, n in zip(targets, native))
            results = {name: fit_predict(past, native, spec) for name, spec in SPECS.items()}
            folds.append({"date": day, "league": league,
                          "training_ids": [r["id"] for r in past],
                          "target_ids": [r["id"] for r in targets]})
            for j, r in enumerate(targets):
                best = np.array(r["arms"]["gate_ridge3.0"])
                arms = {"market": r["arms"]["market"], "round22_best": best.tolist()}
                for name, p in results.items():
                    arms[name] = p[j]
                    for weight in (.25, .5):
                        q = weight*np.array(p[j])+(1-weight)*best
                        blended = name+"_incumbent"+str(int(100*weight))
                        arms[blended] = q.tolist()
                        conditional = q[[0, 2]]/q[[0, 2]].sum()
                        arms[blended+"_draw"] = [
                            (1-best[1])*conditional[0], best[1], (1-best[1])*conditional[1]]
                rows.append({**{k: r[k] for k in (
                    "id", "date", "league", "label", "goals", "home", "away")}, "arms": arms})
        print(day, len(rows), "lagged trajectory folds complete", flush=True)
    policy = {**load(source/"policy.json"), "native_training_rows": 3686,
              "raw_observations": 3908, "lagged_games": 6, "maximum_reference_games": 16,
              "sequence_features": 180, "total_model_features": 278,
              "centering": "prior_reference_excluding_last_six_when_available",
              "deviation_shrinkage": .5, "missing_lags": "zero_with_explicit_mask",
              "target_result_consumed": False, "target_market_in_native_model": False,
              "untouched_holdout": False, "production_activation": False}
    summary = {**summarize(rows, list(rows[0]["arms"])), "policy": policy}
    for name, value in (("predictions", rows), ("folds", folds), ("summary", summary),
                        ("specs", SPECS)):
        save(output/(name+".json"), value)
    paths = [source/"raw.json", source/"features.json", source/"source_hashes.json",
             incumbent/"predictions.json", Path(__file__),
             ROOT/"scripts/research_change_three_seasons.py",
             ROOT/"scripts/research_change_compact.py",
             ROOT/"scripts/research_change_direction.py"]
    save(output/"source_hashes.json", {
        str(path): hashlib.sha256(path.read_bytes()).hexdigest() for path in paths})
    print(sorted((n, m["hits"]) for n, m in summary["overall"].items()), flush=True)


def verify(source, incumbent, output, window_receipt, receipt):
    assert receipt.parent.is_dir() and not receipt.exists()
    assert load(window_receipt)["status"] == "PASS"
    for path, digest in load(output/"source_hashes.json").items():
        assert hashlib.sha256(Path(path).read_bytes()).hexdigest() == digest
    raw = load(source/"raw.json")
    raw_by_id = {r["id"]: r for r in raw}
    features = load(output/"features.json")
    fi = {r["id"]: r for r in features}
    predictions = load(output/"predictions.json")
    pi = {r["id"]: r for r in predictions}
    before = {r["id"]: r for r in load(incumbent/"predictions.json")}
    assert len(fi) == len(features) == 3686
    assert len(pi) == len(predictions) == 258 and set(pi) == set(before)
    leaf_checks = 0
    # Independent scalar reconstruction of every lag, center, mask and pairing.
    for target in features:
        day = date.fromisoformat(target["date"])
        gap = 1 if target["season"] == "2026" else 2
        sides = []
        for j, team in enumerate((target["home_id"], target["away_id"])):
            records = sorted((r for r in raw if r["league"] == target["league"]
                              and team in (r["home_id"], r["away_id"])
                              and gap <= (day-date.fromisoformat(r["date"])).days <= 365),
                             key=lambda r: (r["date"], r["id"]))[-16:]
            assert [r["id"] for r in records] == target["trajectory_dependency_ids"][j]
            assert all(r["id"] != target["id"] and r["id"] in raw_by_id for r in records)
            values = []
            for r in records:
                s = 0 if r["home_id"] == team else 1
                values.append([r["goals"][s], r["goals"][1-s],
                               r["xg"][s], r["xg"][1-s]]+r["process_statistics"][s])
            reference = values[:-6] if len(values) > 6 else values
            center = [sum(v[c] for v in reference)/len(reference) for c in range(12)]
            flattened = []
            for lag in range(6):
                if lag >= len(records):
                    flattened.extend([0.]*15)
                    continue
                r, value = records[-1-lag], values[-1-lag]
                flattened.extend([(value[c]-center[c])*.5 for c in range(12)])
                flattened.extend([float(r["home_id"] == team),
                    np.log(1+(day-date.fromisoformat(r["date"])).days)/np.log(366), 1.])
            sides.append(flattened)
        expected = [h-a for h, a in zip(*sides)]+[(h+a)/2 for h, a in zip(*sides)]
        np.testing.assert_allclose(expected, target["trajectory_features"], atol=1e-12, rtol=0)
        leaf_checks += 1
    rebuilt = build(raw, load(source/"features.json"))
    assert [r["trajectory_features"] for r in rebuilt] == [r["trajectory_features"] for r in features]
    future_probes = 0
    for league in sorted({r["league"] for r in predictions}):
        target = min((fi[r["id"]] for r in predictions if r["league"] == league),
                     key=lambda r: (r["date"], r["id"]))
        changed = copy.deepcopy(raw)
        for r in changed:
            if r["league"] == league and r["date"] >= target["date"]:
                r.update(goals=[80, 90], xg=[30., 40.], process_statistics=[[99.]*8]*2)
        assert build(changed, [target])[0]["trajectory_features"] == target["trajectory_features"]
        future_probes += 1
    refits, probes, blends, probed = 0, 0, 0, set()
    for fold in load(output/"folds.json"):
        ids = [r["id"] for r in features
               if r["league"] == fold["league"] and r["date"] < fold["date"]]
        assert ids == fold["training_ids"]
        past = [fi[k] for k in ids]
        targets = [fi[k] for k in fold["target_ids"]]
        assert all(r["league"] == fold["league"] and r["date"] == fold["date"] for r in targets)
        for name, spec in SPECS.items():
            ps = fit_predict(past, targets, spec)
            refits += 1
            for r, p in zip(targets, ps):
                saved, original = pi[r["id"]], before[r["id"]]
                assert all(saved[k] == original[k] == r[k] for k in ("date", "league", "label", "goals"))
                np.testing.assert_allclose(saved["arms"][name], p, atol=1e-12, rtol=0)
                best = np.array(original["arms"]["gate_ridge3.0"])
                np.testing.assert_allclose(saved["arms"]["round22_best"], best, atol=1e-12, rtol=0)
                np.testing.assert_allclose(saved["arms"]["market"], original["arms"]["market"], atol=1e-12, rtol=0)
                for weight in (.25, .5):
                    q = weight*np.array(p)+(1-weight)*best
                    blended = name+"_incumbent"+str(int(100*weight))
                    np.testing.assert_allclose(saved["arms"][blended], q, atol=1e-12, rtol=0)
                    conditional = q[[0, 2]]/q[[0, 2]].sum()
                    np.testing.assert_allclose(saved["arms"][blended+"_draw"],
                        [(1-best[1])*conditional[0], best[1], (1-best[1])*conditional[1]],
                        atol=1e-12, rtol=0)
                    blends += 2
            if fold["league"] not in probed:
                altered = copy.deepcopy(targets)
                for r in altered:
                    r.update(label=2, goals=[80, 90], xg=[30., 40.],
                             process_statistics=[[99.]*8]*2, season="1900")
                np.testing.assert_allclose(fit_predict(past, altered, spec), ps, atol=1e-12, rtol=0)
                probes += 1
        probed.add(fold["league"])
        print(fold["date"], fold["league"], refits, "lagged trajectory refits verified", flush=True)
    summary = load(output/"summary.json")
    for name, value in summarize(predictions, list(predictions[0]["arms"])).items():
        assert value == summary[name]
    save(receipt, {"status": "PASS", "scalar_sequence_checks": leaf_checks,
                  "future_raw_rebuild_probes": future_probes, "complete_model_refits": refits,
                  "target_inference_probes": probes, "independent_blend_checks": blends,
                  "source_window_verification": str(window_receipt),
                  "full_market_denominator": 258,
                  "production_activation": False, "untouched_holdout": False})
    print("PASS", receipt, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", action="store_true")
    for name in ("source", "incumbent", "output", "window-receipt", "receipt"):
        parser.add_argument("--"+name)
    args = parser.parse_args()
    paths = [Path(value).resolve() for value in (args.source, args.incumbent, args.output)]
    if args.verify:
        verify(*paths, Path(args.window_receipt).resolve(), Path(args.receipt).resolve())
    else:
        run(*paths)
