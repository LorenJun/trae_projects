"""独立原生变化概率的两季逐日OOF及历史互补学习。"""
import argparse
from datetime import date
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scipy.optimize import minimize
from scipy.special import softmax, logsumexp
from sklearn.impute import SimpleImputer
from sklearn.preprocessing import StandardScaler
from sklearn.linear_model import LogisticRegression
from sklearn.ensemble import HistGradientBoostingClassifier
from scripts.research_change_compact import compact
from scripts.research_change_direction import summarize
from scripts.research_change_tactical_state import historical_state

BASES = {"native_linear003": ("native", "linear", .03),
         "native_linear03": ("native", "linear", .3),
         "tactical_linear003": ("tactical", "linear", .03),
         "tactical_boost": ("tactical", "boost", 15.)}
SPECS = {f"{kind}_{scope}_{strength}": (kind, scope, strength)
         for kind, strengths in (("offset", (.3, 3.)), ("linear", (.03, .3)))
         for scope in ("probability", "state") for strength in strengths}
POLICY = {"league_independent": True, "same_beijing_day_exclusive": True,
          "old_season_weight": .25, "minimum_base_rows": 60,
          "minimum_meta_rows": 30, "full_market_denominator": 258,
          "scope": "postmatch_refetch_research", "production_activation": False,
          "untouched_holdout": False, "previously_inspected_cohort": True,
          "base_has_market_inputs": False, "base_has_market_initial_probability": False,
          "missing_tactical_history": "past_only_median_with_indicator"}


def read(path):
    return json.loads(path.read_text())


def native_vector(r, scope):
    v = compact(r["change_features"])+r["style_features"]
    return v+r["native_tactical_features"] if scope == "tactical" else v


def prepare(past, targets, vector):
    X, T = np.array([vector(r) for r in past]), np.array([vector(r) for r in targets])
    w = np.array([.25 if r["season"] == "2025" else 1. for r in past])
    imputer = SimpleImputer(strategy="median", add_indicator=True, keep_empty_features=True)
    X, T = imputer.fit_transform(X), imputer.transform(T)
    scaler = StandardScaler().fit(X, sample_weight=w)
    return scaler.transform(X), scaler.transform(T), w


def native_predict(past, targets, spec):
    scope, kind, strength = spec
    X, T, w = prepare(past, targets, lambda r: native_vector(r, scope))
    y = np.array([r["label"] for r in past])
    if kind == "linear":
        model = LogisticRegression(C=strength, max_iter=600, random_state=731)
    else:
        model = HistGradientBoostingClassifier(max_iter=100, max_leaf_nodes=4,
            min_samples_leaf=25, l2_regularization=strength, learning_rate=.04,
            early_stopping=False, random_state=731)
    model.fit(X, y, sample_weight=w)
    p = np.full((len(T), 3), 1e-12)
    p[:, model.classes_] = model.predict_proba(T)
    return (p/p.sum(axis=1, keepdims=True)).tolist()


def meta_vector(r, scope):
    market = np.array(r["probs"]["market"])
    v = market.tolist()
    for name in sorted(r["probs"]):
        if name == "market":
            continue
        p = np.array(r["probs"][name])
        v += np.log(p/market).tolist()
        v += [float(p.argmax() != market.argmax())]
    if scope == "state":
        v += compact(r["change_features"])+r["style_features"]+r["native_tactical_features"]
    return v


def meta_predict(past, targets, spec):
    kind, scope, strength = spec
    X, T, w = prepare(past, targets, lambda r: meta_vector(r, scope))
    y = np.array([r["label"] for r in past])
    if kind == "linear":
        model = LogisticRegression(C=strength, max_iter=600, random_state=731)
        model.fit(X, y, sample_weight=w)
        return model.predict_proba(T).tolist()
    X, T = np.c_[np.ones(len(X)), X], np.c_[np.ones(len(T)), T]
    w /= w.sum()
    offsets = np.log([r["probs"]["market"] for r in past])
    target_offsets = np.log([r["probs"]["market"] for r in targets])
    truth = np.eye(3)[y]
    def loss(flat):
        b = flat.reshape(3, X.shape[1])
        logits = offsets+X@b.T
        residual = (softmax(logits, axis=1)-truth)*w[:, None]
        value = w@(logsumexp(logits, axis=1)-logits[np.arange(len(y)), y])
        return value+.5*strength*np.sum(b*b), (residual.T@X+strength*b).ravel()
    result = minimize(loss, np.zeros(3*X.shape[1]), jac=True, method="L-BFGS-B")
    assert result.success, result.message
    delta = T@result.x.reshape(3, X.shape[1]).T
    delta -= delta.mean(axis=1, keepdims=True)
    return softmax(target_offsets+np.clip(delta, -.75, .75), axis=1).tolist()


def build(native, tactical, output):
    assert output.parent.is_dir() and not output.exists()
    features, observations = read(native/"features.json"), read(tactical/"observations.json")
    assert len(features) == 1867 and len(observations) == 2866
    for r in features:
        states, ids = [], []
        for side in ("home", "away"):
            history = [q for q in observations if q["league"] == r["league"] and
                q["native_team_id"] == str(r[side+"_id"]) and
                (date.fromisoformat(r["date"])-date.fromisoformat(q["date"])).days >=
                (2 if r["season"] == "2025" else 1)]
            history.sort(key=lambda q: (q["date"], q["native_id"]))
            vector, deps = historical_state(history[-10:])
            states.append(np.array(vector))
            ids.append(deps)
        r["native_tactical_features"] = np.r_[states[0]-states[1], (states[0]+states[1])/2].tolist()
        r["native_tactical_dependency_ids"] = ids
    output.mkdir()
    rows, folds = [], []
    for day in sorted({r["date"] for r in features}):
        for league in sorted({r["league"] for r in features if r["date"] == day}):
            past = [r for r in features if r["league"] == league and r["date"] < day]
            targets = [r for r in features if r["league"] == league and r["date"] == day]
            ready = len(past) >= 60 and len({r["label"] for r in past}) == 3
            ps = {n: native_predict(past, targets, spec) for n, spec in BASES.items()} if ready else {}
            folds.append({"date": day, "league": league, "learned": ready,
                          "training_ids": [r["id"] for r in past],
                          "target_ids": [r["id"] for r in targets]})
            rows += [{**r, "probs": {n: p[j] for n, p in ps.items()}, "oof_eligible": ready}
                     for j, r in enumerate(targets)]
        print(day, len(rows), "native OOF complete", flush=True)
    for n, v in (("features", features), ("oof", rows), ("base_folds", folds), ("policy", POLICY)):
        (output/(n+".json")).write_text(json.dumps(v, ensure_ascii=False, indent=2))
    paths = [native/"features.json", tactical/"observations.json", Path(__file__),
             ROOT/"scripts/research_change_compact.py", ROOT/"scripts/research_change_tactical_state.py"]
    (output/"source_hashes.json").write_text(json.dumps({
        str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}, indent=2))


def evaluate(output, market, incumbent):
    native = {r["id"]: r for r in read(output/"oof.json")}
    market_rows = read(market/"oof.json")
    prior = {r["id"]: r for r in read(incumbent/"predictions.json")}
    joined = []
    for r in market_rows:
        n = native[r["id"]]
        assert all(n[k] == r[k] for k in ("id", "date", "league", "label", "season"))
        if n["oof_eligible"] and r["oof_eligible"]:
            joined.append({**n, "probs": {**r["probs"], **n["probs"]}})
    targets_all = [r for r in joined if r["id"] in prior]
    assert len(targets_all) == 258
    rows, folds = [], []
    for day in sorted({r["date"] for r in targets_all}):
        for league in sorted({r["league"] for r in targets_all if r["date"] == day}):
            past = [r for r in joined if r["league"] == league and r["date"] < day]
            targets = [r for r in targets_all if r["league"] == league and r["date"] == day]
            assert len(past) >= 30 and len({r["label"] for r in past}) == 3
            ps = {n: meta_predict(past, targets, spec) for n, spec in SPECS.items()}
            folds.append({"date": day, "league": league, "training_ids": [r["id"] for r in past]})
            for j, r in enumerate(targets):
                best = np.array(prior[r["id"]]["arms"]["gate_ridge3.0"])
                arms = {"market": r["probs"]["market"], "round22_best": best.tolist()}
                arms.update({n: r["probs"][n] for n in BASES})
                for n, p in ps.items():
                    arms[n] = p[j]
                    arms[n+"_incumbent50"] = (.5*np.array(p[j])+.5*best).tolist()
                rows.append({**{k: r[k] for k in ("id", "date", "league", "label", "goals", "home", "away")},
                             "arms": arms})
        print(day, len(rows), "native complement complete", flush=True)
    summary = {**summarize(rows, list(rows[0]["arms"])), "policy": POLICY,
               "native_feature_rows": len(native), "market_rows": len(market_rows),
               "meta_oof_rows": len(joined), "base_cold_start": sum(not r["oof_eligible"] for r in native.values())}
    for n, v in (("joined_oof", joined), ("predictions", rows), ("folds", folds),
                 ("summary", summary), ("specs", SPECS)):
        (output/(n+".json")).write_text(json.dumps(v, ensure_ascii=False, indent=2))
    hashes = read(output/"source_hashes.json")
    for p in (market/"oof.json", incumbent/"predictions.json"):
        hashes[str(p)] = hashlib.sha256(p.read_bytes()).hexdigest()
    (output/"source_hashes.json").write_text(json.dumps(hashes, indent=2))
    print(json.dumps(sorted(summary["overall"].items(), key=lambda x: x[1]["hits"], reverse=True)[:8],
                     indent=2), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--phase", choices=("build", "evaluate"), required=True)
    for n in ("native", "tactical", "market", "incumbent"):
        p.add_argument("--"+n)
    p.add_argument("--output", required=True)
    a = p.parse_args()
    if a.phase == "build":
        build(Path(a.native).resolve(), Path(a.tactical).resolve(), Path(a.output).resolve())
    else:
        evaluate(Path(a.output).resolve(), Path(a.market).resolve(), Path(a.incumbent).resolve())
