"""历史赛事负荷的非线性响应，校准只使用更早日期块。"""
import argparse
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scripts.research_change_joint_kernel import fit_predict, POLICY as KERNEL_POLICY
from scripts.research_change_direction import summarize

SPECS = {f"fatigue_kernel_{scope}_c{c}": ("rbf", scope, c, .25)
         for scope in ("market", "joint") for c in (.3, 3.)}
POLICY = {**KERNEL_POLICY, "new_signal": "cross_competition_past_workload",
          "prior_season_weight": .25, "future_fixtures_consumed": False}


def run(source, output):
    assert output.parent.is_dir() and not output.exists()
    features = json.loads((source/"features.json").read_text())
    before = json.loads((source/"predictions.json").read_text())
    fi = {r["id"]: r for r in features}
    assert len(features) == 1433 and len(before) == 258
    output.mkdir()
    rows, folds = [], []
    for day in sorted({r["date"] for r in before}):
        for league in sorted({r["league"] for r in before if r["date"] == day}):
            past = [r for r in features if r["league"] == league and r["date"] < day]
            targets = [r for r in before if r["league"] == league and r["date"] == day]
            results = {n: fit_predict(past, [fi[r["id"]] for r in targets], s)
                       for n, s in SPECS.items()}
            folds.append({"date": day, "league": league, "training_ids": [r["id"] for r in past],
                          "calibration": {n: info for n, (_, info) in results.items()}})
            for j, r in enumerate(targets):
                arms = {n: r["arms"][n] for n in ("market", "round13_best", "round22_best")}
                for n, (p, _) in results.items():
                    arms[n] = p[j]
                    for weight in (.25, .5):
                        q = (1-weight)*np.array(arms["market"])+weight*np.array(p[j])
                        name = n+"_blend"+str(int(weight*100))
                        arms[name] = q.tolist()
                        cond = q[[0, 2]]/q[[0, 2]].sum()
                        for baseline, suffix in (("round13_best", "_draw"),
                                                 ("round22_best", "_incumbent_draw")):
                            pd = arms[baseline][1]
                            arms[name+suffix] = [(1-pd)*cond[0], pd, (1-pd)*cond[1]]
                        incumbent = np.array(arms["round22_best"])
                        arms[name+"_incumbent_blend"] = ((1-weight)*incumbent+
                                                          weight*np.array(p[j])).tolist()
                rows.append({**{k: r[k] for k in
                    ("id", "league", "date", "label", "home", "away", "goals")}, "arms": arms})
        print(day, len(rows), "fatigue kernel temporal folds complete", flush=True)
    summary = {**summarize(rows, list(rows[0]["arms"])), "policy": POLICY}
    for n, data in (("predictions", rows), ("folds", folds), ("summary", summary),
                    ("policy", {"policy": POLICY, "specs": SPECS})):
        (output/(n+".json")).write_text(json.dumps(data, ensure_ascii=False, indent=2))
    paths = [source/"features.json", source/"predictions.json", Path(__file__),
             ROOT/"scripts/research_change_joint_kernel.py",
             ROOT/"scripts/research_change_joint_markets.py",
             ROOT/"scripts/research_change_compact.py"]
    (output/"source_hashes.json").write_text(json.dumps(
        {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}, indent=2))
    print(json.dumps(sorted(summary["overall"].items(),
                           key=lambda x: x[1]["hits"], reverse=True)[:5], indent=2), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source", required=True)
    p.add_argument("--output", required=True)
    a = p.parse_args()
    run(Path(a.source).resolve(), Path(a.output).resolve())
