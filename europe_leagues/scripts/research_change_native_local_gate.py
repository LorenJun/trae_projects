"""新季更早OOF学习独立原生候选对既有组合的残差。"""
import argparse
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scripts.research_change_native_oof import read, meta_predict, BASES, POLICY
from scripts.research_change_direction import summarize

SPECS = {f"native_local_{scope}_r{ridge}": ("offset", scope, ridge)
         for scope in ("probability", "state") for ridge in (.3, 3.)}
LOCAL_POLICY = {**POLICY, "minimum_meta_rows": 20,
                "old_season_oof_used_for_local_gate": False,
                "offset_is_incumbent_not_actual_market": True,
                "cold_start": "unchanged_round22_baseline"}


def fit_predict(past, targets, spec):
    if len(past) < 20:
        return [r["probs"]["market"] for r in targets]
    return meta_predict(past, targets, spec)


def run(source, incumbent, output):
    assert output.parent.is_dir() and not output.exists()
    oof = {r["id"]: r for r in read(source/"oof.json")}
    before = read(incumbent/"predictions.json")
    assert len(before) == 258
    # The reused fitting API names its offset slot "market"; local policy
    # explicitly records that this slot contains the incumbent probability.
    features = []
    for r in before:
        n = oof[r["id"]]
        assert all(r[k] == n[k] for k in ("date", "league", "label", "goals"))
        features.append({**n, "probs": {"market": r["arms"]["gate_ridge3.0"],
            **{k: n["probs"][k] for k in BASES}}, "actual_market": r["arms"]["market"]})
    output.mkdir()
    rows, folds = [], []
    for day in sorted({r["date"] for r in features}):
        for league in sorted({r["league"] for r in features if r["date"] == day}):
            past = [r for r in features if r["league"] == league and r["date"] < day]
            targets = [r for r in features if r["league"] == league and r["date"] == day]
            ps = {n: fit_predict(past, targets, spec) for n, spec in SPECS.items()}
            folds.append({"date": day, "league": league, "learned": len(past) >= 20,
                          "training_ids": [r["id"] for r in past]})
            for j, r in enumerate(targets):
                base = np.array(r["probs"]["market"])
                arms = {"market": r["actual_market"], "round22_best": base.tolist()}
                for n, p in ps.items():
                    arms[n] = p[j]
                    arms[n+"_incumbent50"] = (.5*np.array(p[j])+.5*base).tolist()
                rows.append({**{k: r[k] for k in ("id", "date", "league", "label", "goals", "home", "away")},
                             "arms": arms})
        print(day, len(rows), "native local gate complete", flush=True)
    summary = {**summarize(rows, list(rows[0]["arms"])), "policy": LOCAL_POLICY}
    for n, v in (("features", features), ("predictions", rows), ("folds", folds),
                 ("summary", summary), ("specs", SPECS)):
        (output/(n+".json")).write_text(json.dumps(v, ensure_ascii=False, indent=2))
    paths = [source/"oof.json", incumbent/"predictions.json", Path(__file__),
             ROOT/"scripts/research_change_native_oof.py"]
    (output/"source_hashes.json").write_text(json.dumps({
        str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}, indent=2))
    print(json.dumps(sorted(summary["overall"].items(), key=lambda x: x[1]["hits"], reverse=True)[:6],
                     indent=2), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for n in ("source", "incumbent", "output"):
        p.add_argument("--"+n, required=True)
    a = p.parse_args()
    run(Path(a.source).resolve(), Path(a.incumbent).resolve(), Path(a.output).resolve())
