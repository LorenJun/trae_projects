"""统一三季365天攻防过程窗口，避免训练季内/目标跨季口径偏移。"""
import argparse
from datetime import date, timedelta
import hashlib
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scripts.research_change_three_seasons import (
    load, save, adjusted, process, style, alias_old, fit_predict, POLICY)
from scripts.research_change_direction import summarize

SPECS = {"uniform_linear003": ("linear", .03), "uniform_linear03": ("linear", .3),
         "uniform_rbf1": ("rbf", 1.), "uniform_boost": ("boost", 15.)}


def build(raw, ready):
    result = []
    for day in sorted({r["date"] for r in ready}):
        targets = [r for r in ready if r["date"] == day]
        lower = (date.fromisoformat(day)-timedelta(days=365)).isoformat()
        season_by_id = {r["id"]: r["season"] for r in targets}
        flag = "2026" if all(r["season"] == "2026" for r in targets) else "2025"
        assert all((r["season"] == "2026") == (flag == "2026") for r in targets)
        window = [{**q, "season": flag} for q in raw if lower <= q["date"] < day]
        tagged_targets = [{**r, "season": flag} for r in targets]
        rows = process(window, adjusted(window, tagged_targets))
        result.extend({**r, "season": season_by_id[r["id"]]} for r in rows)
        print(day, len(result), "uniform 365-day states built", flush=True)
    by_id = {r["id"]: r["season"] for r in result}
    result = style(alias_old(raw), alias_old(result))
    return [{**r, "season": by_id[r["id"]]} for r in result]


def prepare(source, output):
    assert output.parent.is_dir() and not output.exists()
    raw, ready = load(source/"raw.json"), load(source/"features.json")
    assert len(raw) == 3908 and len(ready) == 3474
    output.mkdir()
    features = build(raw, ready)
    assert len(features) == 3474 and len({r["id"] for r in features}) == 3474
    for r in features:
        assert np.isfinite(r["change_features"]).all()
    save(output/"features.json", features)
    save(output/"raw.json", raw)
    save(output/"policy.json", {**POLICY, "maximum_attack_process_history_days": 365,
        "same_window_definition_all_seasons": True, "minimum_team_history": 3,
        "style_maximum_team_matches": 20, "style_opponent_window": 8})
    paths = [source/"raw.json", source/"features.json", Path(__file__),
             ROOT/"scripts/research_change_adjusted_state.py",
             ROOT/"scripts/research_change_process.py",
             ROOT/"scripts/research_change_opponent_style.py"]
    save(output/"source_hashes.json", {
        str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths})


def evaluate(source, incumbent, output):
    assert output.parent.is_dir() and not output.exists()
    features = load(source/"features.json")
    fi = {r["id"]: r for r in features}
    before = load(incumbent/"predictions.json")
    assert len(features) == 3474 and len(before) == 258
    output.mkdir()
    rows, folds = [], []
    for day in sorted({r["date"] for r in before}):
        for league in sorted({r["league"] for r in before if r["date"] == day}):
            past = [r for r in features if r["league"] == league and r["date"] < day]
            targets = [r for r in before if r["league"] == league and r["date"] == day]
            ps = {n: fit_predict(past, [fi[r["id"]] for r in targets], spec)
                  for n, spec in SPECS.items()}
            folds.append({"league": league, "date": day, "training_ids": [r["id"] for r in past],
                          "target_ids": [r["id"] for r in targets]})
            for j, r in enumerate(targets):
                best = np.array(r["arms"]["gate_ridge3.0"])
                arms = {"market": r["arms"]["market"], "round22_best": best.tolist()}
                for n, p in ps.items():
                    arms[n] = p[j]
                    for w in (.25, .5):
                        q = w*np.array(p[j])+(1-w)*best
                        name = n+"_incumbent"+str(int(100*w))
                        arms[name] = q.tolist()
                        cond = q[[0, 2]]/q[[0, 2]].sum()
                        arms[name+"_draw"] = [(1-best[1])*cond[0], best[1], (1-best[1])*cond[1]]
                rows.append({**{k: r[k] for k in (
                    "id", "date", "league", "label", "goals", "home", "away")}, "arms": arms})
        print(day, len(rows), "uniform history predictions complete", flush=True)
    assert len(rows) == 258
    summary = {**summarize(rows, list(rows[0]["arms"])), "policy": load(source/"policy.json")}
    for n, value in (("predictions", rows), ("folds", folds), ("summary", summary), ("specs", SPECS)):
        save(output/(n+".json"), value)
    paths = [source/"features.json", source/"source_hashes.json", incumbent/"predictions.json",
             Path(__file__), ROOT/"scripts/research_change_three_seasons.py"]
    save(output/"source_hashes.json", {
        str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths})
    print(sorted((n, m["hits"]) for n, m in summary["overall"].items()), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--phase", choices=("prepare", "evaluate"), required=True)
    for n in ("source", "incumbent", "output"):
        p.add_argument("--"+n)
    a = p.parse_args()
    if a.phase == "prepare":
        prepare(Path(a.source).resolve(), Path(a.output).resolve())
    else:
        evaluate(Path(a.source).resolve(), Path(a.incumbent).resolve(), Path(a.output).resolve())
