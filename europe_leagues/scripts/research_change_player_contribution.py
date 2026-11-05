"""历史球员分钟与机会贡献分解，不消费目标首发或目标赛后表现。"""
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
from scripts.research_change_roster import load_roster_doc
from scripts.research_change_opponent_style import fit_predict
from scripts.research_change_direction import summarize

SPECS = {"contribution_linear003": ("linear", .003, .25),
         "contribution_linear03": ("linear", .03, .25),
         "contribution_boost": ("boost", 15., .25)}
FIELDS = ("shots", "xG", "key_passes", "xA")
POLICY = {"league_independent": True, "same_beijing_day_exclusive": True,
          "old_gap_days": 2, "new_gap_days": 1, "old_weight": .25,
          "target_roster_consumed": False, "production_activation": False,
          "scope": "posthoc_research_not_online_acceptance",
          "previously_inspected_cohort": True, "untouched_holdout": False,
          "reference_appearances": 13, "recent_appearances": 3,
          "cold_start_recent_cap": "retain_at_least_one_reference_appearance",
          "rate_prior_minutes": 180, "recent_prior_appearances": 3}


def player_map(doc, side, available):
    result = {}
    for p in doc["rosters"][("h", "a")[side]].values():
        pid = str(p["player_id"])
        v = [float(p["time"])] + [
            float(p[n]) if p[n] is not None and (available or n == "shots")
            else float("nan") for n in FIELDS]
        assert all(np.isnan(x) or np.isfinite(x) and x >= 0 for x in v)
        if pid in result:
            np.testing.assert_allclose(result[pid], v, equal_nan=True)
        result[pid] = np.array(v)
    return result


def team_vector(observations):
    recent_count = min(3, len(observations)-1)
    old, recent = observations[:-recent_count], observations[-recent_count:]
    assert len(old) > 0 and len(recent) > 0
    old_ids = set().union(*(p.keys() for p in old))
    new_ids = set().union(*(p.keys() for p in recent))
    ids = old_ids | new_ids
    old_n, new_n = len(old), len(recent)
    zeros = np.zeros(5)
    aggregate = {}
    for pid in ids:
        ov = np.array([p.get(pid, zeros) for p in old])
        nv = np.array([p.get(pid, zeros) for p in recent])
        aggregate[pid] = ov, nv
    # Global per-minute priors use only known player-field observations.
    priors = []
    for c in range(1, 5):
        values = [(v[0], v[c]) for p in old for v in p.values() if np.isfinite(v[c])]
        den = sum(m for m, _ in values)
        priors.append(sum(x for _, x in values)/den if den else 0.)
    output = []
    for c, prior in enumerate(priors, 1):
        baseline, minute_expected, actual, lost = 0., 0., 0., 0.
        known_old = sum(np.isfinite(v[c]) for p in old for v in p.values())
        known_new = sum(np.isfinite(v[c]) for p in recent for v in p.values())
        for pid, (ov, nv) in aggregate.items():
            valid_o, valid_n = np.isfinite(ov[:, c]), np.isfinite(nv[:, c])
            om = float(ov[valid_o, 0].sum())
            rate = (float(ov[valid_o, c].sum())+180*prior)/(om+180)
            b = float(ov[:, 0].sum())/old_n*rate
            e = (float(nv[:, 0].sum())+3*float(ov[:, 0].sum())/old_n)/(new_n+3)*rate
            a = (float(nv[valid_n, c].sum())+3*b)/(new_n+3)
            # Unknown field values do not masquerade as observed zero output.
            if not valid_n.all():
                a += float(nv[~valid_n, 0].sum())*rate/(new_n+3)
            baseline += b
            minute_expected += e
            actual += a
            if pid not in new_ids:
                lost += b
        output.extend([minute_expected-baseline, actual-minute_expected,
                       lost/(baseline+1e-8),
                       (known_old+known_new)/sum(len(p) for p in observations)])
    old_minutes = sum(v[0] for p in old for v in p.values())/old_n
    newcomer_minutes = sum(v[0] for p in recent for pid, v in p.items() if pid not in old_ids)
    recent_minutes = sum(v[0] for p in recent for v in p.values())
    output.extend([newcomer_minutes/max(recent_minutes, 1.),
                   (recent_minutes/new_n-old_minutes)/max(old_minutes, 1.)])
    assert np.isfinite(output).all()
    return np.array(output)


def build_features(raw, source, capture):
    history = defaultdict(list)
    maps = {}
    for q in sorted(raw, key=lambda r: (r["date"], r["id"])):
        doc = load_roster_doc(capture/(q["id"].split(":")[-1]+".raw"))
        for s, team in enumerate((q["home_id"], q["away_id"])):
            maps[q["id"], s] = player_map(doc, s, bool(q["shot_statistics"][s][-1]))
            history[q["league"], team].append((q, s))
    out = []
    for r in source:
        gap = 2 if r["season"] == "2025" else 1
        parts, deps = [], set()
        for team in (r["home_id"], r["away_id"]):
            tail = [(q, s) for q, s in history[r["league"], team]
                    if (date.fromisoformat(r["date"])-date.fromisoformat(q["date"])).days >= gap][-16:]
            assert len(tail) >= 3
            parts.append(team_vector([maps[q["id"], s] for q, s in tail]))
            deps.update(q["id"] for q, _ in tail)
        h, a = parts
        out.append({**r, "contribution_features": np.r_[h-a, (h+a)/2].tolist(),
                    "contribution_dependency_ids": sorted(deps)})
    return out


def adapt(r):
    return {**r, "style_features": r["style_features"]+r["contribution_features"]}


def run(capture, source, output):
    capture, source, output = map(lambda p: Path(p).resolve(), (capture, source, output))
    assert output.parent.is_dir() and not output.exists()
    paths = [capture/"enriched_raw.json", source/"features.json", source/"predictions.json",
             capture/"capture_audit.json", Path(__file__),
             ROOT/"scripts/research_change_roster.py", ROOT/"scripts/research_change_shots.py",
             ROOT/"scripts/research_change_opponent_style.py",
             ROOT/"scripts/research_change_compact.py", ROOT/"scripts/research_change_direction.py"]
    raw, old, before, audit = [json.loads(p.read_text()) for p in paths[:4]]
    assert len(raw) == audit["complete"] == 2156 and not audit["failed"]
    features = build_features(raw, old, capture)
    fi = {r["id"]: r for r in features}
    assert len(features) == 1867 and len(before) == 258
    output.mkdir()
    rows, folds = [], []
    for day in sorted({r["date"] for r in before}):
        for league in sorted({r["league"] for r in before if r["date"] == day}):
            past = [r for r in features if r["league"] == league and r["date"] < day]
            targets = [r for r in before if r["league"] == league and r["date"] == day]
            probs = {n: fit_predict([adapt(r) for r in past],
                     [adapt(fi[r["id"]]) for r in targets], spec) for n, spec in SPECS.items()}
            folds.append({"date": day, "league": league, "training_ids": [r["id"] for r in past],
                          "maximum_training_date": max(r["date"] for r in past)})
            for j, r in enumerate(targets):
                best = r["arms"]["style_linear03_blend50_draw"]
                arms = {"market": r["arms"]["market"], "round13_best": best}
                for n, p in probs.items():
                    arms[n] = p[j]
                    for w in (.25, .5):
                        q = (1-w)*np.array(arms["market"])+w*np.array(p[j])
                        name = n+"_blend"+str(int(w*100))
                        arms[name] = q.tolist()
                        cond = q[[0, 2]]/q[[0, 2]].sum()
                        arms[name+"_draw"] = [(1-best[1])*cond[0], best[1], (1-best[1])*cond[1]]
                rows.append({**{k: r[k] for k in (
                    "id", "league", "date", "label", "home", "away", "goals")}, "arms": arms})
        print(day, len(rows), "player contribution folds complete", flush=True)
    summary = {**summarize(rows, list(rows[0]["arms"])), "policy": POLICY}
    for n, data in (("features", features), ("predictions", rows), ("folds", folds),
                    ("summary", summary), ("policy", {"policy": POLICY, "specs": SPECS})):
        (output/(n+".json")).write_text(json.dumps(data, ensure_ascii=False, indent=2)+"\n")
    (output/"source_hashes.json").write_text(json.dumps({
        str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}, indent=2)+"\n")
    print(json.dumps(sorted(summary["overall"].items(), key=lambda x: x[1]["hits"],
                           reverse=True)[:5], indent=2), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for n in ("capture", "source", "output"):
        p.add_argument("--"+n, required=True)
    a = p.parse_args()
    run(a.capture, a.source, a.output)
