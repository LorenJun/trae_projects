"""两季逐日样本外概率；组合残差只学习更早联赛预测误差。"""
import argparse
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scipy.optimize import minimize
from scipy.special import softmax, logsumexp
from sklearn.preprocessing import StandardScaler
from scripts.research_change_joint_markets import fit_predict as base_predict
from scripts.research_change_direction import summarize

BASES = {f"{scope}_r{ridge}": ("offset", scope, ridge, .25)
         for scope in ("market", "joint") for ridge in (.3, 3.)}
POLICY = {"league_independent": True, "same_beijing_day_exclusive": True,
          "minimum_base_rows": 30, "minimum_meta_rows": 30,
          "old_season_weight": .25, "scope": "postmatch_refetch_research",
          "production_activation": False, "untouched_holdout": False,
          "previously_inspected_cohort": True, "cold_start_is_not_learned": True,
          "complete_new_market_denominator": 258}


def vector(r, scope):
    market = np.array(r["probs"]["market"])
    values = market.tolist()+[float(max(market)), float(abs(market[0]-market[2]))]
    for name in BASES:
        p = np.array(r["probs"][name])
        values += (np.log(p)-np.log(market)).tolist()
        values += [float(p.argmax() != market.argmax())]
    if scope == "state":
        m = r["market_features"]
        values += list(m[3:15])
        # Fixed data changes, not match outcome or future features.
        values += list(r["workload_features"][26:39])
    return values


def stack_predict(past, targets, ridge, scope, objective="nll"):
    X, T = np.array([vector(r, scope) for r in past]), np.array([vector(r, scope) for r in targets])
    weights = np.array([.25 if r["season"] == "2025" else 1. for r in past])
    # Unknown workload: impute only with earlier observations.
    from sklearn.impute import SimpleImputer
    imputer = SimpleImputer(strategy="median", add_indicator=True, keep_empty_features=True)
    X, T = imputer.fit_transform(X), imputer.transform(T)
    scaler = StandardScaler().fit(X, sample_weight=weights)
    X, T = np.c_[np.ones(len(X)), scaler.transform(X)], np.c_[np.ones(len(T)), scaler.transform(T)]
    weights /= weights.sum()
    y = np.array([r["label"] for r in past])
    offsets = np.log([r["probs"]["market"] for r in past])
    target_offsets = np.log([r["probs"]["market"] for r in targets])
    truth = np.eye(3)[y]

    def loss(flat):
        b = flat.reshape(3, X.shape[1])
        logits = offsets+X@b.T
        if objective == "nll":
            value = weights@(logsumexp(logits, axis=1)-logits[np.arange(len(y)), y])
            residual = (softmax(logits, axis=1)-truth)*weights[:, None]
        else:
            # Smooth multiclass margin loss; competitors exclude true class.
            diffs = logits-logits[np.arange(len(y)), y, None]+.2
            diffs[np.arange(len(y)), y] = -np.inf
            terms = np.c_[np.zeros(len(y)), diffs]
            value = weights@logsumexp(terms, axis=1)
            residual = softmax(terms, axis=1)[:, 1:]
            residual[np.arange(len(y)), y] = -residual.sum(axis=1)
            residual *= weights[:, None]
        grad = residual.T@X+ridge*b
        return value+.5*ridge*np.sum(b*b), grad.ravel()

    result = minimize(loss, np.zeros(3*X.shape[1]), jac=True, method="L-BFGS-B")
    assert result.success, result.message
    correction = T@result.x.reshape(3, X.shape[1]).T
    correction -= correction.mean(axis=1, keepdims=True)
    return softmax(target_offsets+np.clip(correction, -.75, .75), axis=1).tolist()


def build(source, output):
    assert output.parent.is_dir() and not output.exists()
    features = json.loads((source/"features.json").read_text())
    assert len(features) == 1433 and len({r["id"] for r in features}) == 1433
    output.mkdir()
    rows, folds = [], []
    for day in sorted({r["date"] for r in features}):
        for league in sorted({r["league"] for r in features if r["date"] == day}):
            past = [r for r in features if r["league"] == league and r["date"] < day]
            targets = [r for r in features if r["league"] == league and r["date"] == day]
            ready = len(past) >= 30 and len({r["label"] for r in past}) == 3
            predictions = {name: base_predict(past, targets, spec) for name, spec in BASES.items()} if ready else {}
            folds.append({"date": day, "league": league, "training_ids": [r["id"] for r in past],
                          "learned": ready, "target_ids": [r["id"] for r in targets]})
            for j, r in enumerate(targets):
                probs = {"market": r["arms"]["market"]}
                probs.update({name: ps[j] for name, ps in predictions.items()})
                rows.append({**r, "probs": probs, "oof_eligible": ready})
        print(day, len(rows), "two-season OOF rows", flush=True)
    for n, data in (("oof", rows), ("base_folds", folds), ("policy", POLICY)):
        (output/(n+".json")).write_text(json.dumps(data, ensure_ascii=False, indent=2))
    hashes = {str(p): hashlib.sha256(p.read_bytes()).hexdigest()
              for p in (source/"features.json", Path(__file__),
                        ROOT/"scripts/research_change_joint_markets.py",
                        ROOT/"scripts/research_change_compact.py")}
    (output/"source_hashes.json").write_text(json.dumps(hashes, indent=2))
    print("OOF eligible", sum(r["oof_eligible"] for r in rows), flush=True)


def evaluate(output, incumbent):
    data = json.loads((output/"oof.json").read_text())
    prior = {r["id"]: r for r in json.loads((incumbent/"predictions.json").read_text())}
    new = [r for r in data if r["season"] != "2025"]
    assert len(new) == 258 and {r["id"] for r in new} == set(prior)
    specs = {f"stack_{scope}_{obj}_r{ridge}": (ridge, scope, obj)
             for scope in ("probability", "state") for obj in ("nll", "margin")
             for ridge in (.3, 3.)}
    rows, folds = [], []
    for day in sorted({r["date"] for r in new}):
        for league in sorted({r["league"] for r in new if r["date"] == day}):
            past = [r for r in data if r["league"] == league and r["date"] < day and r["oof_eligible"]]
            targets = [r for r in new if r["league"] == league and r["date"] == day]
            assert len(past) >= 30 and all(r["oof_eligible"] for r in targets)
            predictions = {n: stack_predict(past, targets, *spec) for n, spec in specs.items()}
            folds.append({"date": day, "league": league, "training_ids": [r["id"] for r in past]})
            for j, r in enumerate(targets):
                incumbent_p = np.array(prior[r["id"]]["arms"]["gate_ridge3.0"])
                arms = {"market": r["probs"]["market"], "round22_best": incumbent_p.tolist()}
                for name, ps in predictions.items():
                    p = np.array(ps[j])
                    arms[name] = p.tolist()
                    arms[name+"_incumbent50"] = (.5*p+.5*incumbent_p).tolist()
                    cond = p[[0, 2]]/sum(p[[0, 2]])
                    arms[name+"_incumbent_draw"] = [(1-incumbent_p[1])*cond[0],
                                                   incumbent_p[1], (1-incumbent_p[1])*cond[1]]
                rows.append({**{k: r[k] for k in ("id", "date", "league", "label", "goals", "home", "away")},
                             "arms": arms})
        print(day, len(rows), "historical error stack complete", flush=True)
    summary = {**summarize(rows, list(rows[0]["arms"])), "policy": POLICY,
               "base_oof_eligible": sum(r["oof_eligible"] for r in data),
               "cold_start_rows": sum(not r["oof_eligible"] for r in data)}
    for n, value in (("predictions", rows), ("folds", folds), ("summary", summary),
                     ("specs", specs)):
        (output/(n+".json")).write_text(json.dumps(value, ensure_ascii=False, indent=2))
    hashes_path = output/"source_hashes.json"
    hashes = json.loads(hashes_path.read_text())
    hashes[str(incumbent/"predictions.json")] = hashlib.sha256((incumbent/"predictions.json").read_bytes()).hexdigest()
    hashes_path.write_text(json.dumps(hashes, indent=2))
    print(json.dumps(sorted(summary["overall"].items(), key=lambda x: x[1]["hits"],
                           reverse=True)[:6], indent=2), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--phase", choices=("build", "evaluate"), required=True)
    p.add_argument("--source")
    p.add_argument("--output", required=True)
    p.add_argument("--incumbent")
    a = p.parse_args()
    if a.phase == "build":
        build(Path(a.source).resolve(), Path(a.output).resolve())
    else:
        evaluate(Path(a.output).resolve(), Path(a.incumbent).resolve())
