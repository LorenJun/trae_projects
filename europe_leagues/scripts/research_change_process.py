"""采集同源历史过程统计，研究非点球xG、压迫和推进的变化。"""
import argparse
from datetime import date
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.research_change_direction import np, train_predict, summarize
from scripts.research_native_walkforward import LEAGUES

STAT_NAMES = ["npxg", "npxga", "pressing", "opponent_pressing",
              "deep", "deep_allowed", "xpts", "penalty_xg_share"]
POLICY = {
    "schema": "native_process_change_research_v1", "league_independent": True,
    "old_weight": .25, "same_beijing_day_exclusive": True,
    "old_gap_days": 2, "recent_games": 3, "prior_games": 3,
    "native_fields": STAT_NAMES, "forecast_field_consumed": False,
    "production_activation": False, "untouched_holdout": False,
    "previously_inspected_cohort": True,
    "scope": "postmatch_refetched_native_history_research",
}
SPECS = {
    "process_sparse": {"kind": "linear", "C": .003},
    "process_linear": {"kind": "linear", "C": .03},
    "process_boost": {"kind": "boost", "iterations": 120, "leaves": 4, "l2": 15.},
    "process_forest": {"kind": "forest", "trees": 200, "leaf": 20},
}


def bind_statistics(raw, payloads):
    old_docs = {l: json.loads((ROOT/l/"team_xg_understat.json").read_text())[
        "historical_seasons"]["2025"] for l in LEAGUES.values()}
    enriched, evidence, errors = [], [], []
    for row in raw:
        payload = payloads[row["league"], row["season"]]
        names = ([old_docs[row["league"]][team]["title_en"] for team in (
            row["home_id"], row["away_id"])] if row["season"] == "2025" else None)
        candidates = []
        for m in payload["dates"]:
            if not m["isResult"]:
                continue
            if names is not None:
                if [m[s]["title"] for s in ("h", "a")] != names:
                    continue
            elif str(m["id"]) != row["id"]:
                continue
            if abs((date.fromisoformat(m["datetime"][:10])-date.fromisoformat(row["date"])).days) > 1:
                continue
            if [int(m["goals"][s]) for s in ("h", "a")] != row["goals"]:
                continue
            if any(abs(float(m["xG"][s])-row["xg"][j]) > 1e-5 for j, s in enumerate(("h", "a"))):
                continue
            candidates.append(m)
        if len(candidates) != 1:
            errors.append({"id": row["id"], "reason": "native_fixture_binding", "candidates": len(candidates)})
            continue
        match = candidates[0]
        sides, pointers = [], []
        for j, side in enumerate(("h", "a")):
            team = payload["teams"][match[side]["id"]]
            found = [(i, h) for i, h in enumerate(team["history"])
                     if h["date"] == match["datetime"] and h["h_a"] == side]
            if len(found) != 1:
                break
            i, h = found[0]
            if [h["scored"], h["missed"]] != [row["goals"][j], row["goals"][1-j]]:
                break
            if abs(h["xG"]-row["xg"][j]) > 1e-5 or abs(h["xGA"]-row["xg"][1-j]) > 1e-5:
                break
            sides.append([
                h["npxG"], h["npxGA"], np.log1p(h["ppda"]["att"]/max(1, h["ppda"]["def"])),
                np.log1p(h["ppda_allowed"]["att"]/max(1, h["ppda_allowed"]["def"])),
                h["deep"], h["deep_allowed"], h["xpts"],
                (h["xG"]-h["npxG"])/max(.1, h["xG"]),
            ])
            pointers.append({"native_team_id": match[side]["id"], "history_pointer": i})
        if len(sides) != 2 or not np.isfinite(sides).all():
            errors.append({"id": row["id"], "reason": "native_history_binding"})
            continue
        enriched.append({**row, "process_statistics": sides})
        evidence.append({"id": row["id"], "league": row["league"], "season": row["season"],
                         "native_match_id": match["id"], "native_datetime": match["datetime"],
                         "pointers": pointers, "binding": "explicit_stored_title_or_existing_match_id_goals_xg"})
    return enriched, evidence, errors


def build_features(raw, adjusted):
    result = []
    for row in adjusted:
        gap = 2 if row["season"] == "2025" else 1
        past = [r for r in raw if r["league"] == row["league"] and r["season"] == row["season"]
                and (date.fromisoformat(row["date"])-date.fromisoformat(r["date"])).days >= gap]
        states, dependencies = [], []
        for side, team in enumerate((row["home_id"], row["away_id"])):
            history = [(r, int(r["away_id"] == team)) for r in sorted(past, key=lambda r: (r["date"], r["id"]))
                       if team in (r["home_id"], r["away_id"])]
            values = np.array([r["process_statistics"][s] for r, s in history])
            level = values.mean(axis=0)
            recent = values[-3:]
            before = values[:-3].mean(axis=0) if len(values) > 3 else level
            change = (recent.sum(axis=0)+3*before)/(len(recent)+3)-before
            venue = np.array([r["process_statistics"][s] for r, s in history if s == side])
            venue_delta = ((venue.sum(axis=0)+3*level)/(len(venue)+3)-level
                           if len(venue) else np.zeros(len(STAT_NAMES)))
            states.append([*level, *change, *venue_delta])
            dependencies.append([r["id"] for r, _ in history])
        features = [*row["change_features"], *states[0], *states[1],
                    *[h-a for h, a in zip(*states)]]
        if not np.isfinite(features).all():
            raise ValueError("invalid_process_features")
        result.append({**row, "change_features": features, "process_dependency_ids": dependencies})
    return result


def run(source, round4, output):
    import requests
    source, round4, output = map(lambda p: Path(p).resolve(), (source, round4, output))
    if output.exists() or not output.parent.is_dir():
        raise ValueError("output_must_be_new")
    output.mkdir()
    paths = [source/"training/raw_rows.json", round4/"features.json", round4/"predictions.json",
             Path(__file__), ROOT/"scripts/research_change_direction.py"]
    payloads, hashes, captures = {}, {}, []
    for code, league in LEAGUES.items():
        url = f"https://understat.com/getLeagueData/{code}/2025"
        response = requests.get(url, headers={
            "User-Agent": "Mozilla/5.0", "X-Requested-With": "XMLHttpRequest"}, timeout=45)
        path = output/(code+"_2025.raw")
        path.write_bytes(response.content)
        response.raise_for_status()
        payloads[league, "2025"] = response.json()
        hashes[str(path)] = hashlib.sha256(path.read_bytes()).hexdigest()
        captures.append({"url": url, "path": str(path), "http_status": response.status_code,
                         "availability": "captured_now_not_historical_prematch"})
        current = ROOT.parent/"admission_source_completion_2026-10-31/native_features"/(code+".raw")
        payloads[league, "2026"] = json.loads(current.read_text())
        paths.extend([current, ROOT/league/"team_xg_understat.json"])
        print(league, "native detailed history captured", flush=True)
    raw, adjusted, previous = [json.loads(p.read_text()) for p in paths[:3]]
    enriched, bindings, errors = bind_statistics(raw, payloads)
    (output/"capture_audit.json").write_text(json.dumps(
        {"captures": captures, "bindings": bindings, "errors": errors}, ensure_ascii=False, indent=2)+"\n")
    if errors or len(enriched) != len(raw):
        raise ValueError("native_process_binding_incomplete:"+str(len(errors)))
    features = build_features(enriched, adjusted)
    indexed = {r["id"]: r for r in features}
    if len(features) != 1390 or len(previous) != 258:
        raise ValueError("denominator_changed")
    predictions, folds = [], []
    for day in sorted({r["date"] for r in previous}):
        for league in sorted({r["league"] for r in previous if r["date"] == day}):
            past = [r for r in features if r["league"] == league and r["date"] < day]
            targets = [r for r in previous if r["date"] == day and r["league"] == league]
            ft = [indexed[r["id"]] for r in targets]
            probs = {name: train_predict(past, ft, spec) for name, spec in SPECS.items()}
            folds.append({"date": day, "league": league, "training_ids": [r["id"] for r in past],
                          "maximum_training_date": max(r["date"] for r in past)})
            for j, row in enumerate(targets):
                arms = {a: row["arms"][a] for a in ("market", "round3_composite")}
                for name, ps in probs.items():
                    arms[name] = ps[j]
                    for w in (.15, .3, .5):
                        arms[name+"_blend"+str(int(w*100))] = (
                            (1-w)*np.array(arms["market"])+w*np.array(ps[j])).tolist()
                predictions.append({**{k: row[k] for k in (
                    "id", "league", "date", "label", "home", "away", "goals")}, "arms": arms})
        print(day, len(predictions), "process-statistic folds completed", flush=True)
    summary = {**summarize(predictions, list(predictions[0]["arms"])), "policy": POLICY,
               "feature_rows": len(features), "market_rows": len(predictions)}
    for name, data in (("enriched_raw", enriched), ("features", features),
                       ("predictions", predictions), ("folds", folds), ("summary", summary),
                       ("policy", {"policy": POLICY, "specs": SPECS, "feature_count": len(features[0]["change_features"])})):
        (output/(name+".json")).write_text(json.dumps(data, ensure_ascii=False, indent=2)+"\n")
    hashes.update({str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths})
    (output/"source_hashes.json").write_text(json.dumps(hashes, indent=2)+"\n")
    print(json.dumps(summary["overall"], indent=2))
    return summary


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source", required=True)
    p.add_argument("--round4", required=True)
    p.add_argument("--output", required=True)
    a = p.parse_args()
    run(a.source, a.round4, a.output)
