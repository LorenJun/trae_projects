"""真实更早赛季采集及三季攻防变化研究；不写生产账本。"""
import argparse
from datetime import datetime, timezone, date
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from sklearn.preprocessing import StandardScaler
from sklearn.linear_model import LogisticRegression
from sklearn.svm import SVC
from sklearn.ensemble import HistGradientBoostingClassifier
from scripts.research_native_walkforward import LEAGUES, native_time, BEIJING
from scripts.research_change_complete_history import native_rows
from scripts.research_change_adjusted_state import build_features as adjusted
from scripts.research_change_process import build_features as process
from scripts.research_change_opponent_style import build_features as style
from scripts.research_change_compact import compact
from scripts.research_change_direction import summarize

POLICY = {"league_independent": True, "same_beijing_day_exclusive": True,
          "old_seasons": ["2024", "2025"], "current_season": "2026",
          "old_weight": .25, "old_gap_days": 2, "new_gap_days": 1,
          "native_numeric_ids_only": True, "score_scope": "provider_unspecified",
          "forecast_consumed": False, "production_activation": False,
          "scope": "postmatch_refetch_research", "untouched_holdout": False,
          "previously_inspected_cohort": True, "full_market_denominator": 258}
SPECS = {"native_linear003": ("linear", .03), "native_linear03": ("linear", .3),
         "native_rbf03": ("rbf", .3), "native_rbf1": ("rbf", 1.),
         "native_boost": ("boost", 15.)}


def load(path):
    return json.loads(path.read_text())


def save(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2)+"\n")


def capture(output):
    import requests
    assert output.parent.is_dir() and not output.exists()
    output.mkdir()
    rows, audit = [], []
    for code, league in LEAGUES.items():
        url = f"https://understat.com/getLeagueData/{code}/2024"
        started = datetime.now(timezone.utc).isoformat()
        response = requests.get(url, headers={"User-Agent": "Mozilla/5.0",
            "X-Requested-With": "XMLHttpRequest"}, timeout=45)
        path = output/(code+"_2024.raw")
        path.write_bytes(response.content)
        record = {"url": url, "path": str(path), "captured_at_utc": started,
                  "completed_at_utc": datetime.now(timezone.utc).isoformat(),
                  "http_status": response.status_code,
                  "sha256": hashlib.sha256(response.content).hexdigest(),
                  "availability": "captured_now_not_historical_prematch"}
        audit.append(record)
        save(output/"capture_audit.json", audit)
        response.raise_for_status()
        payload = response.json()
        matches = native_rows(payload, league)
        by_id = {str(m["id"]): m for m in payload["dates"] if m["isResult"]}
        assert len(matches) == len(by_id)
        for r in matches:
            ident = r["id"].rsplit(":", 1)[1]
            m = by_id[ident]
            assert m["h"]["id"] != m["a"]["id"]
            for j, side in enumerate(("h", "a")):
                team = payload["teams"][str(m[side]["id"])]
                assert str(team["id"]) == str(m[side]["id"])
                h = team["history"][r["native_history_pointers"][j]]
                assert h["date"] == m["datetime"] and h["h_a"] == side
                assert [h["scored"], h["missed"]] == [r["goals"][j], r["goals"][1-j]]
                assert abs(h["xGA"]-r["xg"][1-j]) <= 1e-5
                assert np.isfinite(r["process_statistics"]).all()
            assert "2024-07-01" <= r["date"] < "2025-07-01"
            r.update(id="native2024:"+league+":"+ident, season="2024",
                     native_match_id=ident, source_sha256=record["sha256"],
                     score_scope="provider_unspecified")
        rows.extend(matches)
        record["verified_completed_rows"] = len(matches)
        save(output/"capture_audit.json", audit)
        print(league, len(matches), "reciprocal native records verified", flush=True)
    assert len({r["id"] for r in rows}) == len(rows)
    save(output/"raw.json", rows)
    save(output/"policy.json", POLICY)


def alias_old(rows):
    # Legacy feature functions use 2025 as the two-day-gap flag only.
    # True seasons are restored by immutable row IDs, never used for weights.
    return [{**r, "season": "2025" if r["season"] != "2026" else "2026"} for r in rows]


def build(raw, existing):
    earliest = [r for r in raw if r["season"] == "2024"]
    ready = []
    for r in earliest:
        past = [q for q in earliest if q["league"] == r["league"] and
                (date.fromisoformat(r["date"])-date.fromisoformat(q["date"])).days >= 2]
        if min(sum(t in (q["home_id"], q["away_id"]) for q in past)
               for t in (r["home_id"], r["away_id"])) >= 3:
            ready.append(r)
    eraw, eready = alias_old(earliest), alias_old(ready)
    extra = process(eraw, adjusted(eraw, eready))
    extra = [{**r, "season": "2024"} for r in extra]
    current = [r for r in existing if r["season"] == "2026"]
    continuous = [{**r, "season": "2026"} for r in raw]
    current = process(continuous, adjusted(continuous, current))
    features = extra+[r for r in existing if r["season"] == "2025"]+current
    season_by_id = {r["id"]: r["season"] for r in features}
    features = style(alias_old(raw), alias_old(features))
    return [{**r, "season": season_by_id[r["id"]]} for r in features]


def design(r):
    return compact(r["change_features"])+r["style_features"]


def fit_predict(past, targets, spec):
    X, T = np.array([design(r) for r in past]), np.array([design(r) for r in targets])
    w = np.array([.25 if r["season"] != "2026" else 1. for r in past])
    y = np.array([r["label"] for r in past])
    scaler = StandardScaler().fit(X, sample_weight=w)
    X, T = scaler.transform(X), scaler.transform(T)
    kind, strength = spec
    if kind == "linear":
        model = LogisticRegression(C=strength, max_iter=600, random_state=731)
    elif kind == "rbf":
        model = SVC(C=strength, probability=True, random_state=731)
    else:
        model = HistGradientBoostingClassifier(max_iter=100, max_leaf_nodes=4,
            min_samples_leaf=25, l2_regularization=strength, learning_rate=.04,
            early_stopping=False, random_state=731)
    model.fit(X, y, sample_weight=w)
    p = np.full((len(T), 3), 1e-12)
    p[:, model.classes_] = model.predict_proba(T)
    return (p/p.sum(axis=1, keepdims=True)).tolist()


def run(captured, raw_source, feature_source, incumbent, output):
    assert output.parent.is_dir() and not output.exists()
    paths = [captured/"raw.json", raw_source/"raw.json", feature_source/"features.json",
             incumbent/"predictions.json", Path(__file__),
             ROOT/"scripts/research_change_compact.py",
             ROOT/"scripts/research_change_adjusted_state.py",
             ROOT/"scripts/research_change_process.py",
             ROOT/"scripts/research_change_opponent_style.py",
             ROOT/"scripts/research_opponent_direction.py"]
    raw = load(paths[0])+load(paths[1])
    existing, before = load(paths[2]), load(paths[3])
    assert len(existing) == 1867 and len(before) == 258
    assert len({r["id"] for r in raw}) == len(raw)
    assert all(r["home_id"].isdigit() and r["away_id"].isdigit() for r in raw)
    output.mkdir()
    features = build(raw, existing)
    save(output/"raw.json", raw)
    save(output/"features.json", features)
    index = {r["id"]: r for r in features}
    assert all(r["id"] in index for r in before)
    rows, folds = [], []
    for day in sorted({r["date"] for r in before}):
        for league in sorted({r["league"] for r in before if r["date"] == day}):
            past = [r for r in features if r["league"] == league and r["date"] < day]
            targets = [r for r in before if r["league"] == league and r["date"] == day]
            outputs = {n: fit_predict(past, [index[r["id"]] for r in targets], spec)
                       for n, spec in SPECS.items()}
            folds.append({"date": day, "league": league,
                          "training_ids": [r["id"] for r in past],
                          "target_ids": [r["id"] for r in targets]})
            for j, r in enumerate(targets):
                best = np.array(r["arms"]["gate_ridge3.0"])
                arms = {"market": r["arms"]["market"], "round22_best": best.tolist()}
                for n, ps in outputs.items():
                    arms[n] = ps[j]
                    for source in ("market", "round22_best"):
                        for weight in (.25, .5):
                            p = weight*np.array(ps[j])+(1-weight)*np.array(arms[source])
                            name = n+"_"+source+"_blend"+str(int(100*weight))
                            arms[name] = p.tolist()
                            cond = p[[0, 2]]/p[[0, 2]].sum()
                            arms[name+"_incumbent_draw"] = [
                                (1-best[1])*cond[0], best[1], (1-best[1])*cond[1]]
                rows.append({**{k: r[k] for k in (
                    "id", "date", "league", "label", "goals", "home", "away")}, "arms": arms})
        print(day, len(rows), "three-season native folds complete", flush=True)
    assert len(rows) == 258
    summary = {**summarize(rows, list(rows[0]["arms"])), "policy": POLICY,
               "raw_rows": len(raw), "feature_rows": len(features),
               "season_rows": {s: sum(r["season"] == s for r in features)
                               for s in ("2024", "2025", "2026")}}
    for n, value in (("predictions", rows), ("folds", folds), ("summary", summary),
                     ("specs", SPECS), ("policy", POLICY)):
        save(output/(n+".json"), value)
    save(output/"source_hashes.json", {
        str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths})
    print(json.dumps(sorted(summary["overall"].items(), key=lambda x: x[1]["hits"],
                            reverse=True)[:6], indent=2), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capture", action="store_true")
    for name in ("captured", "raw-source", "feature-source", "incumbent"):
        parser.add_argument("--"+name)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    if args.capture:
        capture(Path(args.output).resolve())
    else:
        run(*[Path(p).resolve() for p in (args.captured, args.raw_source,
             args.feature_source, args.incumbent, args.output)])
