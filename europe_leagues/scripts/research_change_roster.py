"""研究历史出场连续性、机会创造集中度及近期变化，不读取目标阵容。"""
import argparse
from collections import defaultdict
from datetime import date
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scripts.research_change_shots import normalize, build_features as build_shot_features
from scripts.research_change_opponent_style import fit_predict
from scripts.research_change_direction import summarize
from scripts.research_change_shot_draw import fit_predict as draw_fit_predict, SPECS as DRAW_SPECS

NAMES = ["minutes_concentration", "minutes_retention", "shot_concentration",
         "xg_concentration", "creator_concentration", "key_passes", "xa",
         "chain", "buildup", "sub_minutes_share", "red_cards",
         "forward_minutes_share", "defender_minutes_share", "event_quality",
         "roster_conflict_free"]
DEFAULTS = np.array([.09, .5, .2, .25, .2, 8., .8, 6., 4., .1, 0., .2, .4, 0., 0.])
SPECS = {"roster_linear003": ("linear", .003, .25),
         "roster_linear03": ("linear", .03, .25),
         "roster_rbf1": ("rbf", 1., .25),
         "roster_boost": ("boost", 15., .25)}
POLICY = {"league_independent": True, "same_beijing_day_exclusive": True,
          "old_gap_days": 2, "new_gap_days": 1, "previously_inspected_cohort": True,
          "untouched_holdout": False, "production_activation": False,
          "scope": "postmatch_refetched_history_posthoc_research",
          "target_roster_consumed": False, "old_weight": .25}


def load_roster_doc(path):
    doc = json.loads(path.read_bytes())
    fields = ("time", "shots", "xG", "key_passes", "xA", "xGChain", "xGBuildup",
              "position", "red_card", "player_id", "team_id", "h_a")
    conflicts = {}
    for key in ("h", "a"):
        seen = defaultdict(list)
        for p in doc["rosters"][key].values():
            seen[str(p["player_id"])].append(p)
        conflicts[key] = []
        for pid, players in seen.items():
            for field in fields:
                original = [p[field] for p in players]
                if len(set(original)) > 1:
                    assert field in ("key_passes", "xA", "xGChain", "xGBuildup")
                    conflicts[key].append({"player_id": pid, "field": field, "values": original})
                    for p in players:
                        p[field] = None
    doc["_roster_conflicts"] = conflicts
    return normalize(doc)[0]


def concentration(v):
    total = sum(v)
    return sum((x/total)**2 for x in v) if total else 0.


def leaves(doc, side, previous, available=True):
    players = list(doc["rosters"][("h", "a")[side]].values())
    minutes = {str(p["player_id"]): float(p["time"]) for p in players}
    total = sum(minutes.values())
    assert total > 0 and all(0 <= v <= 130 for v in minutes.values())
    denominator = sum(max(minutes.get(pid, 0), previous.get(pid, 0))
                      for pid in set(minutes) | set(previous))
    retention = sum(min(minutes.get(pid, 0), previous.get(pid, 0))
                    for pid in set(minutes) | set(previous))/denominator if previous else .5
    def values(name):
        v = [float(p[name]) if p[name] is not None else float("nan") for p in players]
        assert all(np.isnan(x) or np.isfinite(x) and x >= 0 for x in v), "invalid_roster_"+name
        return v
    event = sum(values("xG"))
    vector = [concentration(minutes.values()), retention,
              concentration(values("shots")), concentration(values("xG")),
              concentration(values("key_passes")), sum(values("key_passes")),
              sum(values("xA")), sum(values("xGChain")), sum(values("xGBuildup")),
              sum(float(p["time"]) for p in players if p["position"] == "Sub")/total,
              sum(values("red_card")),
              sum(float(p["time"]) for p in players if "F" in p["position"])/total,
              sum(float(p["time"]) for p in players if "D" in p["position"])/total,
              float(available), float(not doc["_roster_conflicts"][("h", "a")[side]])]
    if not available:
        for i in (3, 4, 5, 6, 7, 8):
            vector[i] = float("nan")
    return np.array(vector), minutes


def build_features(raw, source, capture):
    history = defaultdict(list)
    for q in sorted(raw, key=lambda r: (r["date"], r["id"])):
        for s, team in enumerate((q["home_id"], q["away_id"])):
            history[q["league"], team].append((q, s))
    docs = {q["id"]: load_roster_doc(
        capture/(q["id"].split(":")[-1]+".raw")) for q in raw}
    out = []
    for r in source:
        gap = 2 if r["season"] == "2025" else 1
        states, deps = [], set()
        for side, team in enumerate((r["home_id"], r["away_id"])):
            eligible = [(q, s) for q, s in history[r["league"], team]
                        if (date.fromisoformat(r["date"])-date.fromisoformat(q["date"])).days >= gap]
            # Include one extra appearance to measure continuity in the oldest leaf.
            tail = eligible[-17:]
            previous, vectors = {}, []
            for q, s in tail:
                v, previous = leaves(docs[q["id"]], s, previous,
                                     bool(q["shot_statistics"][s][-1]))
                vectors.append(v)
                deps.add(q["id"])
            v = np.array(vectors[-16:])
            counts = np.isfinite(v).sum(axis=0)
            base = np.divide(np.nansum(v, axis=0), counts,
                             out=DEFAULTS.copy(), where=counts > 0)
            recent = (np.nansum(v[-3:], axis=0)+3*base)/(
                np.isfinite(v[-3:]).sum(axis=0)+3)
            selected = np.array([vector for vector, (_, s) in
                                 zip(vectors[-16:], tail[-16:]) if s == side])
            venue = (np.nansum(selected, axis=0)+3*base)/(
                np.isfinite(selected).sum(axis=0)+3) if len(selected) else base
            states.append(np.r_[base, recent-base, venue-base])
        h, a = states
        extra = np.r_[h-a, (h[:len(NAMES)]+a[:len(NAMES)])/2]
        assert np.isfinite(extra).all()
        out.append({**r, "roster_features": extra.tolist(),
                    "roster_dependency_ids": sorted(deps)})
    return out


def run(capture, source, output):
    capture, source, output = map(lambda p: Path(p).resolve(), (capture, source, output))
    assert output.parent.is_dir() and not output.exists()
    paths = [capture/"enriched_raw.json", source/"features.json", source/"predictions.json",
             capture/"capture_audit.json", Path(__file__),
             ROOT/"scripts/research_change_shots.py",
             ROOT/"scripts/research_change_opponent_style.py",
             ROOT/"scripts/research_change_compact.py",
             ROOT/"scripts/research_change_shot_draw.py"]
    raw, before_features, before, audit = [json.loads(p.read_text()) for p in paths[:4]]
    assert len(raw) == audit["complete"] == 2156 and not audit["failed"]
    if "shot_features" not in before_features[0]:
        before_features = build_shot_features(raw, before_features)
    features = build_features(raw, before_features, capture)
    fi = {r["id"]: r for r in features}
    assert len(features) == 1867 and len(before) == 258
    output.mkdir()
    (output/"roster_quality_audit.json").write_text(json.dumps({
        q["id"]: load_roster_doc(capture/(q["id"].split(":")[-1]+".raw"))["_roster_conflicts"]
        for q in raw if any(load_roster_doc(capture/(q["id"].split(":")[-1]+".raw"))[
            "_roster_conflicts"].values())}, ensure_ascii=False, indent=2)+"\n")
    rows, folds = [], []
    for day in sorted({r["date"] for r in before}):
        for league in sorted({r["league"] for r in before if r["date"] == day}):
            past = [r for r in features if r["league"] == league and r["date"] < day]
            targets = [r for r in before if r["league"] == league and r["date"] == day]
            def adapt(r):
                return {**r, "style_features": r["style_features"]+r["roster_features"]}
            probs = {n: fit_predict([adapt(r) for r in past],
                                    [adapt(fi[r["id"]]) for r in targets], spec)
                     for n, spec in SPECS.items()}
            def draw_adapt(r):
                return {**r, "shot_features": r["shot_features"]+
                        np.abs(r["roster_features"]).tolist()}
            draw_probs = {n: draw_fit_predict([draw_adapt(r) for r in past],
                [draw_adapt(fi[r["id"]]) for r in targets], DRAW_SPECS[base])
                for n, base in (("roster_draw_linear03", "shot_draw_linear03"),
                                ("roster_draw_rbf1", "shot_draw_rbf1"))}
            folds.append({"date": day, "league": league,
                          "training_ids": [r["id"] for r in past],
                          "maximum_training_date": max(r["date"] for r in past)})
            for j, r in enumerate(targets):
                arms = {"market": r["arms"]["market"],
                        "round13_best": r["arms"].get(
                            "round13_best", r["arms"].get("style_linear03_blend50_draw"))}
                for n, p in probs.items():
                    arms[n] = p[j]
                    for weight in (.25, .5):
                        q = (1-weight)*np.array(arms["market"])+weight*np.array(p[j])
                        key = n+"_blend"+str(int(weight*100))
                        arms[key] = q.tolist()
                        pd = arms["round13_best"][1]
                        cond = q[[0, 2]]/q[[0, 2]].sum()
                        arms[key+"_draw"] = [(1-pd)*cond[0], pd, (1-pd)*cond[1]]
                for n, values in draw_probs.items():
                    for mode in ("native", "blend"):
                        pd = float(values[j])
                        if mode == "blend":
                            pd = .5*pd+.5*arms["market"][1]
                        cond = np.array(arms["round13_best"])[[0, 2]]
                        cond /= cond.sum()
                        arms[n+"_"+mode] = [(1-pd)*cond[0], pd, (1-pd)*cond[1]]
                rows.append({**{k: r[k] for k in (
                    "id", "league", "date", "label", "home", "away", "goals")}, "arms": arms})
        print(day, len(rows), "historical roster folds complete", flush=True)
    summary = {**summarize(rows, list(rows[0]["arms"])), "policy": POLICY}
    for n, data in (("features", features), ("predictions", rows), ("folds", folds),
                    ("summary", summary), ("policy", {"policy": POLICY, "specs": SPECS})):
        (output/(n+".json")).write_text(json.dumps(data, ensure_ascii=False, indent=2)+"\n")
    (output/"source_hashes.json").write_text(json.dumps({
        str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}, indent=2)+"\n")
    print(json.dumps(sorted(summary["overall"].items(), key=lambda x: x[1]["hits"],
                            reverse=True)[:5], ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for n in ("capture", "source", "output"):
        p.add_argument("--"+n, required=True)
    a = p.parse_args()
    run(a.capture, a.source, a.output)
