"""独立标量复算球员贡献窗口，检验全量分母和逐日训练。"""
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
from scripts.research_change_player_contribution import SPECS, FIELDS, adapt, build_features
from scripts.research_change_shots import normalize
from scripts.research_change_opponent_style import fit_predict
from scripts.verify_change_direction import check_metrics


def scalar_team(observations):
    n = min(3, len(observations)-1)
    reference, recent = observations[:-n], observations[-n:]
    ids = sorted(set(pid for p in observations for pid in p))
    active = set(pid for p in recent for pid in p)
    def value(p, pid, c):
        return p[pid][c] if pid in p else 0.
    result = []
    for c in range(1, 5):
        known = [(v[0], v[c]) for p in reference for v in p.values() if v[c] is not None]
        minutes = sum(v[0] for v in known)
        prior = sum(v[1] for v in known)/minutes if minutes else 0.
        baseline, expected, measured, lost = 0., 0., 0., 0.
        for pid in ids:
            old_minutes = sum(value(p, pid, 0) for p in reference)
            valid = [p for p in reference if value(p, pid, c) is not None]
            rate = (sum(value(p, pid, c) for p in valid)+180*prior)/(
                sum(value(p, pid, 0) for p in valid)+180)
            usual = old_minutes/len(reference)*rate
            changed = (sum(value(p, pid, 0) for p in recent)+3*old_minutes/len(reference))/(
                len(recent)+3)*rate
            observed = sum(value(p, pid, c) if value(p, pid, c) is not None
                           else value(p, pid, 0)*rate for p in recent)
            baseline += usual
            expected += changed
            measured += (observed+3*usual)/(len(recent)+3)
            if pid not in active:
                lost += usual
        coverage = sum(v[c] is not None for p in observations for v in p.values())/(
            sum(len(p) for p in observations))
        result.extend([expected-baseline, measured-expected, lost/(baseline+1e-8), coverage])
    old_ids = set(pid for p in reference for pid in p)
    old_minutes = sum(v[0] for p in reference for v in p.values())/len(reference)
    new_minutes = sum(v[0] for p in recent for v in p.values())
    newcomer = sum(v[0] for p in recent for pid, v in p.items() if pid not in old_ids)
    result.extend([newcomer/max(new_minutes, 1.),
                   (new_minutes/len(recent)-old_minutes)/max(old_minutes, 1.)])
    return result


def run(capture, source, current, output):
    capture, source, current, output = map(lambda p: Path(p).resolve(),
                                         (capture, source, current, output))
    raw = json.loads((capture/"enriched_raw.json").read_text())
    audit = json.loads((capture/"capture_audit.json").read_text())
    features = json.loads((current/"features.json").read_text())
    history, maps = defaultdict(list), {}
    for q in sorted(raw, key=lambda r: (r["date"], r["id"])):
        path = capture/(q["id"].split(":")[-1]+".raw")
        assert hashlib.sha256(path.read_bytes()).hexdigest() == audit["records"][q["id"]]["sha256"]
        doc = json.loads(path.read_bytes())
        for s, key in enumerate(("h", "a")):
            grouped = defaultdict(list)
            for p in doc["rosters"][key].values():
                grouped[str(p["player_id"])].append(p)
            for players in grouped.values():
                for field in ("key_passes", "xA", "xGChain", "xGBuildup"):
                    if len({p[field] for p in players}) > 1:
                        for p in players:
                            p[field] = None
        doc = normalize(doc)[0]
        for s, team in enumerate((q["home_id"], q["away_id"])):
            players = {}
            for p in doc["rosters"][("h", "a")[s]].values():
                values = [float(p["time"])] + [
                    float(p[c]) if p[c] is not None and (
                        q["shot_statistics"][s][-1] or c == "shots") else None for c in FIELDS]
                pid = str(p["player_id"])
                assert pid not in players or players[pid] == values
                players[pid] = values
            maps[q["id"], s] = players
            history[q["league"], team].append((q, s))
    for r in features:
        gap = 2 if r["season"] == "2025" else 1
        parts, deps = [], set()
        for team in (r["home_id"], r["away_id"]):
            tail = [(q, s) for q, s in history[r["league"], team]
                    if (date.fromisoformat(r["date"])-date.fromisoformat(q["date"])).days >= gap][-16:]
            parts.append(scalar_team([maps[q["id"], s] for q, s in tail]))
            deps.update(q["id"] for q, _ in tail)
        h, a = parts
        expected = [x-y for x, y in zip(h, a)]+[(x+y)/2 for x, y in zip(h, a)]
        np.testing.assert_allclose(expected, r["contribution_features"], rtol=0, atol=1e-10)
        assert deps == set(r["contribution_dependency_ids"])
    print(len(features), "independent scalar contribution reconstruction PASS", flush=True)
    before = json.loads((source/"predictions.json").read_text())
    rows = json.loads((current/"predictions.json").read_text())
    fi, oi = ({r["id"]: r for r in data} for data in (features, before))
    assert len(rows) == len({r["id"] for r in rows}) == len(oi) == 258
    assert {r["id"] for r in rows} == set(oi)
    for r in rows:
        assert all(r[k] == oi[r["id"]][k] for k in ("date", "league", "label", "goals"))
        assert r["arms"]["market"] == oi[r["id"]]["arms"]["market"]
        assert r["arms"]["round13_best"] == oi[r["id"]]["arms"]["style_linear03_blend50_draw"]
        for name in SPECS:
            for weight in (.25, .5):
                key = name+"_blend"+str(int(weight*100))
                expected = [(1-weight)*m+weight*p for m, p in zip(
                    r["arms"]["market"], r["arms"][name])]
                np.testing.assert_allclose(expected, r["arms"][key], rtol=0, atol=1e-12)
                pd = r["arms"]["round13_best"][1]
                denom = expected[0]+expected[2]
                expected_draw = [(1-pd)*expected[0]/denom, pd, (1-pd)*expected[2]/denom]
                np.testing.assert_allclose(expected_draw, r["arms"][key+"_draw"],
                                           rtol=0, atol=1e-12)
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
        for n, spec in SPECS.items():
            p = fit_predict([adapt(r) for r in past], [adapt(fi[r["id"]]) for r in targets], spec)
            np.testing.assert_allclose(p, [r["arms"][n] for r in targets], rtol=0, atol=1e-12)
        print(f["date"], f["league"], "contribution refits PASS", flush=True)
    probes = []
    for league in sorted({r["league"] for r in rows}):
        day = max(r["date"] for r in rows if r["league"] == league)
        targets = [fi[r["id"]] for r in rows if r["league"] == league and r["date"] == day]
        poison = deepcopy(raw)
        for q in poison:
            if q["date"] >= day:
                q["goals"], q["label"] = [99, 88], 2
                for s in (0, 1):
                    q["shot_statistics"][s][-1] = 0
        rebuilt = build_features(poison, targets, capture)
        for r, t in zip(rebuilt, targets):
            assert r["contribution_dependency_ids"] == t["contribution_dependency_ids"]
            np.testing.assert_allclose(r["contribution_features"], t["contribution_features"],
                                       rtol=0, atol=1e-12)
        poisoned_targets = deepcopy(targets)
        for r in poisoned_targets:
            r["goals"], r["label"] = [99, 88], 2
        past = [r for r in features if r["league"] == league and r["date"] < day]
        original = [r for r in rows if r["league"] == league and r["date"] == day]
        for n, spec in SPECS.items():
            p = fit_predict([adapt(r) for r in past], [adapt(r) for r in poisoned_targets], spec)
            np.testing.assert_allclose(p, [r["arms"][n] for r in original], rtol=0, atol=1e-12)
        probes.append({"league": league, "date": day,
                       "future_raw_quality_and_target_score_pollution": "PASS"})
    for p, digest in json.loads((current/"source_hashes.json").read_text()).items():
        assert hashlib.sha256(Path(p).read_bytes()).hexdigest() == digest
    report = {"status": "PASS", "raw_source_hashes": len(raw), "feature_rows": len(features),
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
