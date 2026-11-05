"""复核比赛状态机会统计、历史窗口、完整指标及逐日模型输出。"""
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
from scripts.research_change_game_state import build_features, SPECS, NAMES, DEFAULTS
from scripts.research_change_shots import normalize
from scripts.research_change_opponent_style import fit_predict
from scripts.research_change_shot_draw import fit_predict as draw_fit, SPECS as DRAW_SPECS
from scripts.verify_change_direction import check_metrics


def independent_leaves(row, doc):
    doc, _ = normalize(doc)
    events = [(s, event) for s, key in enumerate(("h", "a")) for event in doc["shots"][key]]
    goals = [(int(e["minute"]), s if e["result"] == "Goal" else 1-s)
             for s, e in events if e["result"] in ("Goal", "OwnGoal")]
    minutes = {m for m, _ in goals}
    first = min(minutes) if minutes else 90
    results = []
    for side in (0, 1):
        shots = [e for s, e in events if s == side and e["result"] != "OwnGoal"]
        groups = [[], [], []]
        for e in shots:
            at = int(e["minute"])
            if at in minutes:
                continue
            difference = sum((1 if team == side else -1) for minute, team in goals if minute < at)
            groups[0 if difference == 0 else 1 if difference > 0 else 2].append(float(e["xG"]))
        total = sum(len(g) for g in groups)
        share = [len(g)/total if total else 0. for g in groups]
        mean = [sum(g)/len(g) if g else .1 for g in groups]
        xg = sum(float(e["xG"]) for e in shots)
        actions = [{"BallRecovery", "Interception", "Tackle", "TakeOn"},
                   {"Throughball"}, {"Cross", "HeadPass"}, {"Rebound"}]
        ratios = [sum(float(e["xG"]) for e in shots if e["lastAction"] in a)/xg
                  if xg else 0. for a in actions]
        before = [e for e in shots if int(e["minute"]) < first]
        vector = [share[0], mean[0], share[1], share[2], mean[1], mean[2], *ratios,
                  sum(float(e["X"]) < .83 for e in shots)/max(1, len(shots)),
                  sum(float(e["xG"]) for e in before)*90/max(15, first),
                  len(before)*90/max(15, first), row["shot_statistics"][side][-1]]
        if not vector[-1]:
            for j in (1, 4, 5, 6, 7, 8, 9, 11):
                vector[j] = None
        results.append(vector)
    return results


def run(capture, source, current, output):
    capture, source, current, output = map(lambda p: Path(p).resolve(), (capture, source, current, output))
    raw = json.loads((capture/"enriched_raw.json").read_text())
    old = json.loads((source/"features.json").read_text())
    features = json.loads((current/"features.json").read_text())
    stats = json.loads((current/"statistics.json").read_text())
    history = defaultdict(list)
    audit = json.loads((capture/"capture_audit.json").read_text())
    for q in sorted(raw, key=lambda r: (r["date"], r["id"])):
        p = capture/(q["id"].split(":")[-1]+".raw")
        assert hashlib.sha256(p.read_bytes()).hexdigest() == audit["records"][q["id"]]["sha256"]
        expected = independent_leaves(q, json.loads(p.read_bytes()))
        np.testing.assert_allclose(np.array(expected, dtype=float), np.array(stats[q["id"]], dtype=float),
                                   rtol=0, atol=1e-12, equal_nan=True)
        for s, team in enumerate((q["home_id"], q["away_id"])):
            history[q["league"], team].append((q, s))
    for r in features:
        states, deps = [], set()
        gap = 2 if r["season"] == "2025" else 1
        for side, team in enumerate((r["home_id"], r["away_id"])):
            tail = [(q, s) for q, s in history[r["league"], team] if
                    (date.fromisoformat(r["date"])-date.fromisoformat(q["date"])).days >= gap][-16:]
            values = [stats[q["id"]][s]+stats[q["id"]][1-s] for q, s in tail]
            base, recent, venue = [], [], []
            for j in range(2*len(NAMES)):
                col = [v[j] for v in values]
                known = [v for v in col if v is not None]
                b = sum(known)/len(known) if known else DEFAULTS[j % len(NAMES)]
                rec = [v for v in col[-3:] if v is not None]
                atvenue = [v[j] for v, (_, s) in zip(values, tail) if s == side and v[j] is not None]
                base.append(b)
                recent.append((sum(rec)+3*b)/(len(rec)+3)-b)
                venue.append((sum(atvenue)+3*b)/(len(atvenue)+3)-b)
            states.append(base+recent+venue)
            deps.update(q["id"] for q, _ in tail)
        h, a = states
        extra = [x-y for x, y in zip(h, a)]+[
            (x+y)/2 for x, y in zip(h[:2*len(NAMES)], a[:2*len(NAMES)])]
        np.testing.assert_allclose(extra, r["game_state_features"], rtol=0, atol=1e-10)
        assert deps == set(r["game_state_dependency_ids"])
    print(len(raw), len(features), "independent game state leaves and scalar windows PASS", flush=True)
    rows = json.loads((current/"predictions.json").read_text())
    before = json.loads((source/"predictions.json").read_text())
    fi, oi = ({r["id"]: r for r in records} for records in (features, before))
    assert len(rows) == len({r["id"] for r in rows}) == 258
    assert {r["id"] for r in rows} == set(oi)
    for r in rows:
        assert all(r[k] == oi[r["id"]][k] for k in ("date", "league", "label", "goals"))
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
        def adapt(r):
            return {**r, "style_features": r["style_features"]+r["game_state_features"]}
        for n, spec in SPECS.items():
            p = fit_predict([adapt(r) for r in past], [adapt(fi[r["id"]]) for r in targets], spec)
            np.testing.assert_allclose(p, [r["arms"][n] for r in targets], rtol=0, atol=1e-12)
        def symmetric(r):
            v = r["game_state_features"]
            return {**r, "shot_features": np.abs(v[:6*len(NAMES)]).tolist()+v[6*len(NAMES):]}
        ds = draw_fit([symmetric(r) for r in past], [symmetric(fi[r["id"]]) for r in targets],
                      DRAW_SPECS["shot_draw_linear03"])
        np.testing.assert_allclose(ds, [r["arms"]["state_draw_native"][1] for r in targets],
                                   rtol=0, atol=1e-12)
        print(f["date"], f["league"], "game state refits PASS", flush=True)
    for p, digest in json.loads((current/"source_hashes.json").read_text()).items():
        assert hashlib.sha256(Path(p).read_bytes()).hexdigest() == digest
    result = {"status": "PASS", "independent_raw_leaves": len(raw),
              "independent_scalar_feature_rows": len(features), "samples": len(rows),
              "folds": 88, "refits": 440, "arms": len(summary["overall"]),
              "scope": "posthoc_research_not_online_acceptance"}
    assert output.parent.is_dir() and not output.exists()
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2)+"\n")
    print(json.dumps(result, ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for n in ("capture", "source", "current", "output"):
        p.add_argument("--"+n, required=True)
    a = p.parse_args()
    run(a.capture, a.source, a.current, a.output)
