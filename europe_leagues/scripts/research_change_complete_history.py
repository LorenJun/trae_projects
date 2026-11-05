"""完整原生上赛季历史与北京时间纠正后的变化模型研究。"""
import argparse
from datetime import date, timedelta
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.research_change_direction import np, summarize
from scripts.research_native_walkforward import LEAGUES, native_time, BEIJING
from scripts.research_change_adjusted_state import build_features as adjusted_features
from scripts.research_change_process import build_features as process_features
from scripts.research_change_transfer_objective import fit_predict

POLICY = {
    "schema": "complete_native_history_change_v1", "league_independent": True,
    "old_history": "all_native_completed_fixtures", "timezone": "Asia/Shanghai",
    "minimum_team_history": 3, "old_gap_days": 2, "new_gap_days": 1,
    "same_beijing_day_exclusive": True, "complete_market_denominator": 258,
    "untouched_holdout": False, "previously_inspected_cohort": True,
    "scope": "postmatch_refetched_history_research", "production_activation": False,
    "cross_season_team_id_inference": False, "native_forecast_consumed": False,
}
SPECS = {
    f"full_rbf_w{w}_c{c}": {"kind": "rbf", "weight": w, "C": c, "select": None}
    for w in (.1, .25, 1.) for c in (.3, 1., 3.)
}


def native_rows(payload, league):
    rows = []
    for m in payload["dates"]:
        if not m["isResult"]:
            continue
        statistics, pointers = [], []
        for side in ("h", "a"):
            entries = [(i, h) for i, h in enumerate(payload["teams"][m[side]["id"]]["history"])
                       if h["date"] == m["datetime"] and h["h_a"] == side]
            if len(entries) != 1:
                raise ValueError("native_history_ambiguous:"+str(m["id"]))
            i, h = entries[0]
            if (int(m["goals"][side]) != h["scored"]
                    or abs(float(m["xG"][side])-h["xG"]) > 1e-5):
                raise ValueError("native_history_mismatch:"+str(m["id"]))
            statistics.append([
                h["npxG"], h["npxGA"],
                np.log1p(h["ppda"]["att"]/max(1, h["ppda"]["def"])),
                np.log1p(h["ppda_allowed"]["att"]/max(1, h["ppda_allowed"]["def"])),
                h["deep"], h["deep_allowed"], h["xpts"],
                (h["xG"]-h["npxG"])/max(.1, h["xG"]),
            ])
            pointers.append(i)
        goals = [int(m["goals"][s]) for s in ("h", "a")]
        rows.append({
            "id": "native2025:"+league+":"+str(m["id"]), "league": league,
            "season": "2025", "date": native_time(m["datetime"]).astimezone(BEIJING).date().isoformat(),
            "kickoff": m["datetime"], "home_id": str(m["h"]["id"]), "away_id": str(m["a"]["id"]),
            "home": m["h"]["title"], "away": m["a"]["title"], "goals": goals,
            "xg": [float(m["xG"][s]) for s in ("h", "a")],
            "label": 0 if goals[0] > goals[1] else (1 if goals[0] == goals[1] else 2),
            "process_statistics": statistics, "native_history_pointers": pointers,
        })
    return rows


def eligible(raw):
    result = []
    for r in raw:
        cutoff = (date.fromisoformat(r["date"])-timedelta(
            days=2 if r["season"] == "2025" else 1)).isoformat()
        past = [q for q in raw if q["league"] == r["league"] and q["season"] == r["season"]
                and q["date"] <= cutoff]
        if min(sum(t in (q["home_id"], q["away_id"]) for q in past)
               for t in (r["home_id"], r["away_id"])) >= 3:
            result.append(r)
    return result


def run(round5, round2, round6, output):
    round5, round2, round6, output = [Path(p).resolve()
                                    for p in (round5, round2, round6, output)]
    if output.exists() or not output.parent.is_dir():
        raise ValueError("output_must_be_new")
    paths = [round5/"enriched_raw.json", round2/"predictions.json", round6/"predictions.json",
             Path(__file__), ROOT/"scripts/research_change_adjusted_state.py",
             ROOT/"scripts/research_change_process.py",
             ROOT/"scripts/research_change_transfer_objective.py",
             ROOT/"scripts/research_change_compact.py", ROOT/"scripts/research_opponent_direction.py"]
    raw = [r for r in json.loads(paths[0].read_text()) if r["season"] == "2026"]
    for code, league in LEAGUES.items():
        path = round5/(code+"_2025.raw")
        paths.append(path)
        raw.extend(native_rows(json.loads(path.read_text()), league))
    ready = eligible(raw)
    features = process_features(raw, adjusted_features(raw, ready))
    residual, previous = [json.loads(p.read_text()) for p in paths[1:3]]
    index, ri = {r["id"]: r for r in features}, {r["id"]: r for r in residual}
    assert len(previous) == 258 and all(r["id"] in index for r in previous)
    output.mkdir()
    predictions, folds = [], []
    for day in sorted({r["date"] for r in previous}):
        for league in sorted({r["league"] for r in previous if r["date"] == day}):
            past = [r for r in features if r["league"] == league and r["date"] < day]
            targets = [r for r in previous if r["league"] == league and r["date"] == day]
            probs = {n: fit_predict(past, [index[r["id"]] for r in targets], s)[0]
                     for n, s in SPECS.items()}
            folds.append({"date": day, "league": league, "training_ids": [r["id"] for r in past],
                          "maximum_training_date": max(r["date"] for r in past)})
            for j, r in enumerate(targets):
                arms = {"market": r["arms"]["market"],
                        "round6_best": r["arms"]["compact_svc1_blend50_draw_residual"]}
                pd = ri[r["id"]]["arms"]["draw_residual_1.0"][1]
                for n, ps in probs.items():
                    arms[n] = ps[j]
                    for w in (.25, .5, .75):
                        p = (1-w)*np.array(arms["market"])+w*np.array(ps[j])
                        name = n+"_blend"+str(int(w*100))
                        arms[name] = p.tolist()
                        conditional = p[[0, 2]]/p[[0, 2]].sum()
                        arms[name+"_draw"] = [(1-pd)*conditional[0], pd, (1-pd)*conditional[1]]
                predictions.append({**{k: r[k] for k in (
                    "id", "league", "date", "label", "home", "away", "goals")}, "arms": arms})
        print(day, len(predictions), "complete-history models finished", flush=True)
    summary = {**summarize(predictions, list(predictions[0]["arms"])), "policy": POLICY,
               "raw_rows": len(raw), "feature_rows": len(features), "market_rows": len(predictions)}
    for n, data in (("raw", raw), ("features", features), ("predictions", predictions),
                    ("folds", folds), ("summary", summary), ("policy", {"policy": POLICY, "specs": SPECS})):
        (output/(n+".json")).write_text(json.dumps(data, ensure_ascii=False, indent=2)+"\n")
    (output/"source_hashes.json").write_text(json.dumps({
        str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}, indent=2)+"\n")
    print(json.dumps(sorted(summary["overall"].items(), key=lambda x: x[1]["hits"],
                            reverse=True)[:8], ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for n in ("round5", "round2", "round6", "output"):
        p.add_argument("--"+n, required=True)
    a = p.parse_args()
    run(a.round5, a.round2, a.round6, a.output)
