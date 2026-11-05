"""独立原文标量复算射手门将历史窗口和逐日概率。"""
import argparse
from collections import defaultdict
from copy import deepcopy
from datetime import date
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scripts.research_change_player_finishing import SPECS, adapt, build_features
from scripts.research_change_shots import normalize
from scripts.research_change_opponent_style import fit_predict
from scripts.verify_change_direction import check_metrics


def scalar_side(tail, attack, keeper):
    v = []
    for q, s, leaf in tail:
        total = sum(x[0] for x in leaf["shooters"].values())
        adjusted, uncertainty = 0., 0.
        for pid, values in leaf["shooters"].items():
            xg, goals = attack.get(pid, [0., 0.])
            adjusted += values[0]*(goals+20)/(xg+20)
            uncertainty += values[0]**2/(xg+20)
        known = leaf["keeper"] is not None and bool(q["shot_statistics"][1-s][-1])
        xg, goals = keeper.get(leaf["keeper"], [0., 0.]) if known else [0., 0.]
        v.append([total, adjusted, adjusted-total, uncertainty, (goals+20)/(xg+20)-1.,
                  float(known), float(leaf["available"])])
    base, recent = [], []
    for c in range(7):
        known = [r[c] for r in v if r[6]] if c < 4 else [
            r[c] for r in v if r[5]] if c == 4 else [r[c] for r in v]
        b = sum(known)/len(known) if known else 0.
        base.append(b)
        rv = [r[c] for r in v[-3:] if r[6]] if c < 4 else [
            r[c] for r in v[-3:] if r[5]] if c == 4 else [r[c] for r in v[-3:]]
        recent.append((sum(rv)+3*b)/(len(rv)+3)-b)
    return base+recent


def run(capture, source, current, output):
    capture, source, current, output = map(lambda p: Path(p).resolve(),
                                         (capture, source, current, output))
    raw = json.loads((capture/"enriched_raw.json").read_text())
    audit = json.loads((capture/"capture_audit.json").read_text())
    features = json.loads((current/"features.json").read_text())
    history = defaultdict(list)
    for q in sorted(raw, key=lambda r: (r["date"], r["id"])):
        path = capture/(q["id"].split(":")[-1]+".raw")
        assert hashlib.sha256(path.read_bytes()).hexdigest() == audit["records"][q["id"]]["sha256"]
        doc = normalize(json.loads(path.read_bytes()))[0]
        for s, team in enumerate((q["home_id"], q["away_id"])):
            shooters = defaultdict(lambda: [0., 0.])
            if q["shot_statistics"][s][-1]:
                for shot in doc["shots"][("h", "a")[s]]:
                    if shot["situation"] != "Penalty" and shot["result"] != "OwnGoal":
                        shooters[str(shot["player_id"])][0] += float(shot["xG"])
                        shooters[str(shot["player_id"])][1] += float(shot["result"] == "Goal")
            opposing = [shot for shot in doc["shots"][("a", "h")[s]]
                        if shot["situation"] != "Penalty" and shot["result"] != "OwnGoal"]
            keepers = [p for p in doc["rosters"][("h", "a")[s]].values() if p["position"] == "GK"]
            goalkeeper = str(keepers[0]["player_id"]) if len(keepers) == 1 and float(
                keepers[0]["time"]) >= 90 else None
            leaf = {"shooters": dict(shooters), "keeper": goalkeeper,
                    "against": [sum(float(x["xG"]) for x in opposing),
                                sum(float(x["result"] == "Goal") for x in opposing)],
                    "available": bool(q["shot_statistics"][s][-1])}
            history[q["league"], team].append((q, s, leaf))
    for r in features:
        gap = 2 if r["season"] == "2025" else 1
        eligible = [(q, s, leaf) for (league, _), obs in history.items()
                    if league == r["league"] for q, s, leaf in obs
                    if (date.fromisoformat(r["date"])-date.fromisoformat(q["date"])).days >= gap]
        attack, keepers = defaultdict(lambda: [0., 0.]), defaultdict(lambda: [0., 0.])
        deps = set()
        for q, s, leaf in eligible:
            deps.add(q["id"])
            for pid, pair in leaf["shooters"].items():
                for c in (0, 1):
                    attack[pid][c] += pair[c]
            if leaf["keeper"] is not None and q["shot_statistics"][1-s][-1]:
                for c in (0, 1):
                    keepers[leaf["keeper"]][c] += leaf["against"][c]
        parts = []
        for team in (r["home_id"], r["away_id"]):
            tail = [v for v in history[r["league"], team] if v[0]["id"] in deps][-16:]
            parts.append(scalar_side(tail, attack, keepers))
        h, a = parts
        expected = [x-y for x, y in zip(h, a)]+[(x+y)/2 for x, y in zip(h[:7], a[:7])]+[
            h[1]*(1+a[4]), a[1]*(1+h[4]), (h[1]+h[8])*(1+a[4]+a[11]),
            (a[1]+a[8])*(1+h[4]+h[11])]
        np.testing.assert_allclose(expected, r["finishing_features"], rtol=0, atol=1e-10)
        assert deps == set(r["finishing_dependency_ids"])
    print(len(features), "independent player finishing scalar reconstruction PASS", flush=True)
    before = json.loads((source/"predictions.json").read_text())
    rows = json.loads((current/"predictions.json").read_text())
    fi, oi = ({r["id"]: r for r in records} for records in (features, before))
    assert len(rows) == len({r["id"] for r in rows}) == len(oi) == 258
    assert {r["id"] for r in rows} == set(oi)
    for r in rows:
        assert all(r[k] == oi[r["id"]][k] for k in ("date", "league", "label", "goals"))
        assert r["arms"]["market"] == oi[r["id"]]["arms"]["market"]
        assert r["arms"]["round13_best"] == oi[r["id"]]["arms"]["style_linear03_blend50_draw"]
        for name in SPECS:
            for w in (.25, .5):
                key = name+"_blend"+str(int(w*100))
                p = [(1-w)*m+w*x for m, x in zip(r["arms"]["market"], r["arms"][name])]
                np.testing.assert_allclose(p, r["arms"][key], rtol=0, atol=1e-12)
                pd = r["arms"]["round13_best"][1]
                q = [(1-pd)*p[0]/(p[0]+p[2]), pd, (1-pd)*p[2]/(p[0]+p[2])]
                np.testing.assert_allclose(q, r["arms"][key+"_draw"], rtol=0, atol=1e-12)
    summary = json.loads((current/"summary.json").read_text())
    for arm, metric in summary["overall"].items():
        check_metrics(rows, arm, metric)
        for league, arms in summary["by_league"].items():
            check_metrics([r for r in rows if r["league"] == league], arm, arms[arm])
        for month, arms in summary["by_month"].items():
            check_metrics([r for r in rows if r["date"][:7] == month], arm, arms[arm])
    folds = json.loads((current/"folds.json").read_text())
    assert len(folds) == 88
    for f in folds:
        past = [r for r in features if r["league"] == f["league"] and r["date"] < f["date"]]
        targets = [r for r in rows if r["league"] == f["league"] and r["date"] == f["date"]]
        assert set(f["training_ids"]) == {r["id"] for r in past}
        assert f["maximum_training_date"] < f["date"]
        for name, spec in SPECS.items():
            p = fit_predict([adapt(r) for r in past], [adapt(fi[r["id"]]) for r in targets], spec)
            np.testing.assert_allclose(p, [r["arms"][name] for r in targets], rtol=0, atol=1e-12)
        print(f["date"], f["league"], "player finishing refits PASS", flush=True)
    probes = []
    for league in sorted({r["league"] for r in rows}):
        day = max(r["date"] for r in rows if r["league"] == league)
        targets = [fi[r["id"]] for r in rows if r["league"] == league and r["date"] == day]
        poisoned = deepcopy(raw)
        for q in poisoned:
            if q["date"] >= day:
                q["goals"], q["label"] = [99, 88], 2
                for s in (0, 1):
                    q["shot_statistics"][s][-1] = 0
        rebuilt = build_features(poisoned, targets, capture)
        for r, t in zip(rebuilt, targets):
            assert r["finishing_dependency_ids"] == t["finishing_dependency_ids"]
            np.testing.assert_allclose(r["finishing_features"], t["finishing_features"], atol=1e-12, rtol=0)
        past = [r for r in features if r["league"] == league and r["date"] < day]
        poison_targets = deepcopy(targets)
        for r in poison_targets:
            r["goals"], r["label"] = [99, 88], 2
        original = [r for r in rows if r["league"] == league and r["date"] == day]
        for n, spec in SPECS.items():
            p = fit_predict([adapt(r) for r in past], [adapt(r) for r in poison_targets], spec)
            np.testing.assert_allclose(p, [r["arms"][n] for r in original], rtol=0, atol=1e-12)
        probes.append({"league": league, "date": day, "future_and_target_pollution": "PASS"})
    for p, digest in json.loads((current/"source_hashes.json").read_text()).items():
        assert hashlib.sha256(Path(p).read_bytes()).hexdigest() == digest
    report = {"status": "PASS", "raw_sources": len(raw), "scalar_feature_rows": len(features),
              "samples": 258, "folds": 88, "refits": 264, "probes": probes,
              "arms": len(summary["overall"]), "scope": "posthoc_research_not_online_acceptance"}
    assert output.parent.is_dir() and not output.exists()
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2)+"\n")
    print(json.dumps(report, ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for n in ("capture", "source", "current", "output"):
        p.add_argument("--"+n, required=True)
    a = p.parse_args()
    run(a.capture, a.source, a.current, a.output)
