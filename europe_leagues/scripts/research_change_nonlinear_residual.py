"""非线性三盘变化残差与过去日期学习决策阈值。"""
import argparse
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.research_change_direction import np, StandardScaler, summarize
from scipy.special import softmax
from sklearn.tree import DecisionTreeRegressor

POLICY = {
    "schema": "change_nonlinear_residual_research_v1", "seed": 731,
    "same_beijing_day_exclusive": True, "league_independent": True,
    "minimum_training_rows": 20, "maximum_logit_correction": .7,
    "tree_learning_rate": .4, "minimum_leaf_rows": 8,
    "thresholds": [-.3, 0., .3, .6, .9], "threshold_change_penalty": .05,
    "production_activation": False, "untouched_holdout": False,
    "previously_inspected_cohort": True, "scope": "posthoc_research",
}
SPECS = {"tree_stump20": (1, 20), "tree_stump60": (1, 60),
         "tree_depth2_20": (2, 20), "tree_depth2_60": (2, 60)}


def design(past, target):
    X = np.array([r["residual_features"] for r in past])
    T = np.array([r["residual_features"] for r in target])
    mx, mt = np.isnan(X), np.isnan(T)
    median = []
    for j in range(X.shape[1]):
        v = X[:, j][~mx[:, j]]
        median.append(float(np.median(v)) if len(v) else 0.)
    X, T = np.where(mx, median, X), np.where(mt, median, T)
    scaler = StandardScaler().fit(X)
    return (np.column_stack([scaler.transform(X), mx]),
            np.column_stack([scaler.transform(T), mt]))


def fit_tree(past, target, spec):
    X, T = design(past, target)
    offset = np.log([r["arms"]["market"] for r in past])
    target_offset = np.log([r["arms"]["market"] for r in target])
    y = np.eye(3)[[r["label"] for r in past]]
    correction = np.zeros_like(offset)
    target_correction = np.zeros_like(target_offset)
    depth, steps = spec
    for step in range(steps):
        p = softmax(offset+correction, axis=1)
        residual = y-p
        model = DecisionTreeRegressor(max_depth=depth, min_samples_leaf=8, random_state=731+step)
        model.fit(X, residual)
        correction += .4*model.predict(X)
        target_correction += .4*model.predict(T)
    target_correction -= target_correction.mean(axis=1, keepdims=True)
    return softmax(target_offset+np.clip(target_correction, -.7, .7), axis=1).tolist()


def neighbors(past, target, k):
    X, T = design(past, target)
    residual = np.eye(3)[[r["label"] for r in past]]-np.array(
        [r["arms"]["market"] for r in past])
    output = []
    for row, x in zip(target, T):
        distances = np.sum((X-x)**2, axis=1)
        selected = np.argsort(distances)[:k]
        weight = 1/(1+distances[selected])
        correction = np.sum(residual[selected]*weight[:, None], axis=0)/weight.sum()
        p = np.array(row["arms"]["market"])+.5*len(selected)/(len(selected)+12)*correction
        p = np.maximum(.015, p)
        output.append((p/p.sum()).tolist())
    return output


def shift(p, value):
    logits = np.log(p)
    logits[1] += value
    return softmax(logits).tolist()


def past_threshold(past, arm):
    if len(past) < 20:
        return 0.
    def objective(value):
        hits, changes, logloss = 0., 0., 0.
        for r in past:
            p, base = shift(r["arms"][arm], value), r["arms"][arm]
            hits += np.argmax(p) == r["label"]
            changes += np.argmax(p) != np.argmax(base)
            logloss -= np.log(p[r["label"]])
        return hits-.05*changes, -logloss, -abs(value)
    return max(POLICY["thresholds"], key=objective)


def run(round1, round2, output):
    r1, r2, output = map(Path, (round1, round2, output))
    if output.exists() or not output.parent.is_dir():
        raise ValueError("output_must_be_new")
    first = json.loads((r1/"predictions.json").read_text())
    second = json.loads((r2/"predictions.json").read_text())
    idx = {r["id"]: r for r in first}
    if len(second) != 258 or {r["id"] for r in second} != set(idx):
        raise ValueError("denominator_changed")
    output.mkdir()
    predictions, folds = [], []
    base_names = ["market", "direction_draw_composite", *SPECS, "neighbors12", "neighbors24"]
    names = base_names+["threshold_"+n for n in base_names]
    for day in sorted({r["date"] for r in second}):
        today = []
        for league in sorted({r["league"] for r in second if r["date"] == day}):
            past = [r for r in second if r["date"] < day and r["league"] == league]
            targets = [r for r in second if r["date"] == day and r["league"] == league]
            scores = {}
            for name, spec in SPECS.items():
                scores[name] = (fit_tree(past, targets, spec) if len(past) >= 20
                                else [r["arms"]["market"] for r in targets])
            for k in (12, 24):
                scores["neighbors"+str(k)] = (neighbors(past, targets, k) if len(past) >= 20
                                              else [r["arms"]["market"] for r in targets])
            prior = [r for r in predictions if r["date"] < day and r["league"] == league]
            thresholds = {name: past_threshold(prior, name) for name in base_names}
            folds.append({"date": day, "league": league,
                          "training_ids": [r["id"] for r in past],
                          "threshold_training_ids": [r["id"] for r in prior],
                          "thresholds": thresholds})
            for j, row in enumerate(targets):
                direction = idx[row["id"]]["arms"]["change_boost_blend25"]
                draw = row["arms"]["draw_residual_1.0"][1]
                ph = direction[0]/(direction[0]+direction[2])
                arms = {"market": row["arms"]["market"],
                        "direction_draw_composite": [(1-draw)*ph, draw, (1-draw)*(1-ph)],
                        **{n: v[j] for n, v in scores.items()}}
                for n in base_names:
                    arms["threshold_"+n] = shift(arms[n], thresholds[n])
                today.append({**{k: row[k] for k in (
                    "id", "date", "league", "label", "home", "away", "goals")},
                    "arms": arms})
        predictions.extend(today)
        current = summarize(predictions, names)["overall"]
        print(day, len(predictions), {n: r["hits"] for n, r in current.items()}, flush=True)
    summary = {**summarize(predictions, names), "policy": POLICY}
    paths = [r1/"predictions.json", r2/"predictions.json", Path(__file__),
             ROOT/"scripts/research_change_direction.py"]
    for name, data in (("predictions", predictions), ("folds", folds), ("summary", summary),
                       ("source_hashes", {str(p.resolve()): hashlib.sha256(p.read_bytes()).hexdigest()
                                          for p in paths})):
        (output/(name+".json")).write_text(json.dumps(data, ensure_ascii=False, indent=2)+"\n")
    print(json.dumps(summary["overall"], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--round1", required=True)
    p.add_argument("--round2", required=True)
    p.add_argument("--output", required=True)
    a = p.parse_args()
    run(a.round1, a.round2, a.output)
