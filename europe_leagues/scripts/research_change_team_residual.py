"""学习各队主客状态残差及时间衰减，避免只有共享队力均值。"""
import argparse
from datetime import date
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from sklearn.preprocessing import StandardScaler
from sklearn.linear_model import LogisticRegression
from scripts.research_change_direction import summarize
from scripts.research_change_opportunity_compact import design

SPECS = {"team_residual_c003": (.003, 90., 2.),
         "team_residual_c03": (.03, 90., 2.),
         "team_residual_c03_fast": (.03, 30., 2.),
         "team_residual_c03_strong": (.03, 90., 5.)}
POLICY = {"league_independent": True, "same_beijing_day_exclusive": True,
          "old_weight": .25, "previously_inspected_cohort": True, "untouched_holdout": False,
          "production_activation": False, "scope": "posthoc_research",
          "team_ids": "native_numeric_not_name", "unknown_team_effect": 0.}


def fit_predict(past, targets, day, spec):
    C, half_life, effect_scale = spec
    X, T = np.array([design(r) for r in past]), np.array([design(r) for r in targets])
    w = np.array([(.25 if r["season"] == "2025" else 1.)*np.exp(
        -np.log(2)*(date.fromisoformat(day)-date.fromisoformat(r["date"])).days/half_life)
                  for r in past])
    scaler = StandardScaler().fit(X, sample_weight=w)
    X, T = scaler.transform(X), scaler.transform(T)
    teams = sorted({team for r in past for team in (r["home_id"], r["away_id"])})
    index = {team: j for j, team in enumerate(teams)}
    def effects(records):
        matrix = np.zeros((len(records), 2*len(teams)))
        for i, r in enumerate(records):
            for side in (0, 1):
                team = r[("home_id", "away_id")[side]]
                if team in index:
                    matrix[i, side*len(teams)+index[team]] = effect_scale
        return matrix
    X, T = np.c_[X, effects(past)], np.c_[T, effects(targets)]
    model = LogisticRegression(C=C, max_iter=800, random_state=731)
    model.fit(X, [r["label"] for r in past], sample_weight=w)
    return model.predict_proba(T).tolist()


def run(source, base, output):
    source, base, output = map(lambda p: Path(p).resolve(), (source, base, output))
    assert output.parent.is_dir() and not output.exists()
    paths = [source/"features.json", base/"predictions.json", Path(__file__),
             ROOT/"scripts/research_change_opportunity_compact.py"]
    features, before = [json.loads(p.read_text()) for p in paths[:2]]
    fi = {r["id"]: r for r in features}
    assert len(features) == 1867 and len(before) == 258
    output.mkdir()
    rows, folds = [], []
    for day in sorted({r["date"] for r in before}):
        for league in sorted({r["league"] for r in before if r["date"] == day}):
            past = [r for r in features if r["league"] == league and r["date"] < day]
            targets = [r for r in before if r["league"] == league and r["date"] == day]
            probs = {n: fit_predict(past, [fi[r["id"]] for r in targets], day, spec)
                     for n, spec in SPECS.items()}
            folds.append({"date": day, "league": league,
                          "training_ids": [r["id"] for r in past],
                          "maximum_training_date": max(r["date"] for r in past)})
            for j, r in enumerate(targets):
                arms = {"market": r["arms"]["market"], "round22_best": r["arms"]["gate_ridge3.0"]}
                for n, values in probs.items():
                    arms[n] = values[j]
                    for weight in (.25, .5):
                        p = (1-weight)*np.array(arms["market"])+weight*np.array(values[j])
                        name = n+"_blend"+str(int(weight*100))
                        arms[name] = p.tolist()
                        pd = arms["round22_best"][1]
                        cond = p[[0, 2]]/p[[0, 2]].sum()
                        arms[name+"_draw"] = [(1-pd)*cond[0], pd, (1-pd)*cond[1]]
                        arms[name+"_bestmix"] = (
                            .5*np.array(arms["round22_best"])+.5*p).tolist()
                rows.append({**{k: r[k] for k in (
                    "id", "league", "date", "label", "home", "away", "goals")}, "arms": arms})
        print(day, len(rows), "team state residual folds complete", flush=True)
    summary = {**summarize(rows, list(rows[0]["arms"])), "policy": POLICY}
    for n, data in (("predictions", rows), ("folds", folds), ("summary", summary),
                    ("policy", {"policy": POLICY, "specs": SPECS})):
        (output/(n+".json")).write_text(json.dumps(data, ensure_ascii=False, indent=2)+"\n")
    (output/"source_hashes.json").write_text(json.dumps({
        str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}, indent=2)+"\n")
    print(json.dumps(sorted(summary["overall"].items(), key=lambda x: x[1]["hits"],
                            reverse=True)[:5], ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for n in ("source", "base", "output"):
        p.add_argument("--"+n, required=True)
    a = p.parse_args()
    run(a.source, a.base, a.output)
