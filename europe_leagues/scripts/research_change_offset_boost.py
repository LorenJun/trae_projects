"""以真实市场概率为初值的浅层树残差，联赛独立逐日训练。"""
import argparse
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from sklearn.base import BaseEstimator, ClassifierMixin
from sklearn.ensemble import GradientBoostingClassifier
from sklearn.impute import SimpleImputer
from scripts.research_change_joint_markets import design, POLICY
from scripts.research_change_direction import summarize

SPECS = {f"offset_boost_{scope}_d{depth}_lr{lr}": (scope, depth, lr)
         for scope in ("market", "joint") for depth in (1, 2) for lr in (.015, .04)}


class MarketPrior(ClassifierMixin, BaseEstimator):
    def fit(self, X, y, sample_weight=None):
        self.classes_ = np.unique(y)
        assert self.classes_.tolist() == [0, 1, 2]
        return self

    def predict_proba(self, X):
        p = np.asarray(X)[:, :3]
        assert (p > 0).all()
        np.testing.assert_allclose(p.sum(axis=1), 1., atol=1e-10)
        return p


def fit_predict(past, targets, spec):
    scope, depth, lr = spec
    X, T = [np.array([design(r, scope) for r in rows]) for rows in (past, targets)]
    y = np.array([r["label"] for r in past])
    w = np.array([.25 if r["season"] == "2025" else 1. for r in past])
    imputer = SimpleImputer(strategy="median", add_indicator=True, keep_empty_features=True)
    X, T = imputer.fit_transform(X), imputer.transform(T)
    model = GradientBoostingClassifier(n_estimators=100, learning_rate=lr, max_depth=depth,
                  min_samples_leaf=25, max_features=.7, init=MarketPrior(), random_state=731)
    model.fit(X, y, sample_weight=w)
    assert model.classes_.tolist() == [0, 1, 2]
    return model.predict_proba(T)


def run(source, incumbent, output):
    assert output.parent.is_dir() and not output.exists()
    features = json.loads((source/"features.json").read_text())
    before = json.loads((source/"predictions.json").read_text())
    prior = {r["id"]: r for r in json.loads((incumbent/"predictions.json").read_text())}
    fi = {r["id"]: r for r in features}
    assert len(features) == 1433 and len(before) == 258 and set(prior) == {r["id"] for r in before}
    output.mkdir()
    rows, folds = [], []
    for day in sorted({r["date"] for r in before}):
        for league in sorted({r["league"] for r in before if r["date"] == day}):
            past = [r for r in features if r["league"] == league and r["date"] < day]
            targets = [r for r in before if r["league"] == league and r["date"] == day]
            predictions = {n: fit_predict(past, [fi[r["id"]] for r in targets], spec)
                           for n, spec in SPECS.items()}
            folds.append({"date": day, "league": league, "training_ids": [r["id"] for r in past]})
            for j, r in enumerate(targets):
                base = np.array(prior[r["id"]]["arms"]["gate_ridge3.0"])
                arms = {"market": r["arms"]["market"], "round22_best": base.tolist()}
                for n, ps in predictions.items():
                    p = ps[j]
                    arms[n] = p.tolist()
                    arms[n+"_incumbent50"] = ((p+base)/2).tolist()
                    arms[n+"_market50"] = ((p+np.array(arms["market"]))/2).tolist()
                    cond = p[[0, 2]]/sum(p[[0, 2]])
                    arms[n+"_incumbent_draw"] = [(1-base[1])*cond[0], base[1], (1-base[1])*cond[1]]
                rows.append({**{k: r[k] for k in ("id", "date", "league", "label", "goals", "home", "away")},
                             "arms": arms})
        print(day, len(rows), "market-initialized tree residual complete", flush=True)
    summary = {**summarize(rows, list(rows[0]["arms"])), "policy": {**POLICY,
               "initial_probability": "current_observed_market",
               "maximum_logit_correction": None, "early_stopping": False}}
    for n, value in (("predictions", rows), ("folds", folds), ("summary", summary), ("specs", SPECS)):
        (output/(n+".json")).write_text(json.dumps(value, ensure_ascii=False, indent=2))
    paths = [source/"features.json", source/"predictions.json", incumbent/"predictions.json",
             Path(__file__), ROOT/"scripts/research_change_joint_markets.py",
             ROOT/"scripts/research_change_compact.py"]
    (output/"source_hashes.json").write_text(json.dumps(
        {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}, indent=2))
    print(json.dumps(sorted(summary["overall"].items(), key=lambda x: x[1]["hits"],
                           reverse=True)[:6], indent=2), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for n in ("source", "incumbent", "output"):
        p.add_argument("--"+n, required=True)
    a = p.parse_args()
    run(Path(a.source).resolve(), Path(a.incumbent).resolve(), Path(a.output).resolve())
