"""原生赛程历史负荷研究；缺失覆盖保留为未知，不消费目标日赛事。"""
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone, timedelta
import hashlib
import json
from pathlib import Path
import sys
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scripts.research_change_joint_markets import fit_predict
from scripts.research_change_direction import summarize

LEAGUES = {"premier_league": "eng.1", "la_liga": "esp.1", "serie_a": "ita.1",
           "bundesliga": "ger.1", "ligue_1": "fra.1"}
BASE = "https://site.api.espn.com/apis/site/v2/sports/soccer/"
BJ = timezone(timedelta(hours=8))
POLICY = {"scope": "postmatch_refetch_research", "production_activation": False,
          "same_beijing_day_exclusive": True, "league_independent": True,
          "untouched_holdout": False, "previously_inspected_cohort": True,
          "friendlies_excluded": True, "future_fixture_features": False,
          "missing_schedule_is_unknown": True,
          "native_ids_not_interchangeable": True}
ALIASES = {"Borussia M.Gladbach": "Borussia Mönchengladbach", "Hamburger SV": "Hamburg SV",
           "Mainz 05": "Mainz", "RasenBallsport Leipzig": "RB Leipzig",
           "St. Pauli": "St. Pauli", "Wolfsburg": "VfL Wolfsburg",
           "Alaves": "Alavés", "Atletico Madrid": "Atlético Madrid",
           "Deportivo La Coruna": "Deportivo", "Malaga": "Málaga",
           "Mallorca": "Mallorca", "Real Oviedo": "Real Oviedo",
           "Le Havre": "Le Havre AC", "Paris Saint Germain": "Paris Saint-Germain",
           "Tottenham": "Tottenham Hotspur", "West Ham": "West Ham United",
           "Wolverhampton Wanderers": "Wolverhampton Wanderers", "Inter": "Internazionale",
           "Parma Calcio 1913": "Parma", "Roma": "AS Roma", "Verona": "Hellas Verona"}


def fetch(url, path):
    raw = urllib.request.urlopen(url, timeout=45).read()
    data = json.loads(raw)
    path.write_bytes(raw)
    return data, {"url": url, "path": str(path),
                  "sha256": hashlib.sha256(raw).hexdigest(),
                  "captured_at": datetime.now(timezone.utc).isoformat()}


def capture(source, output):
    assert output.parent.is_dir()
    output.mkdir(exist_ok=True)
    rows = json.loads((source/"features.json").read_text())
    wanted = {(r["league"], r[side], str(r[side+"_id"]))
              for r in rows for side in ("home", "away")}
    teams = {}
    receipts = json.loads((output/"receipts.json").read_text()) if (output/"receipts.json").exists() else []
    for league, slug in LEAGUES.items():
        for year in (2025, 2026):
            path = output/f"teams_{slug}_{year}.json"
            if path.exists():
                d = json.loads(path.read_text())
            else:
                d, receipt = fetch(BASE+slug+f"/teams?limit=100&season={year}", path)
                receipts.append(receipt)
            for item in d["sports"][0]["leagues"][0]["teams"]:
                t = item["team"]
                teams[(league, str(t["id"]))] = t
        second = slug.replace(".1", ".2")
        path = output/f"teams_{second}_2026.json"
        if path.exists():
            d = json.loads(path.read_text())
        else:
            d, receipt = fetch(BASE+second+"/teams?limit=100&season=2026", path)
            receipts.append(receipt)
        for item in d["sports"][0]["leagues"][0]["teams"]:
            t = item["team"]
            teams[(league, str(t["id"]))] = t
    mapping, unknown = [], []
    for league, name, native in sorted(wanted):
        expected = ALIASES.get(name, name)
        candidates = [t for (lg, _), t in teams.items() if lg == league and
                      expected in {t.get(k) for k in
                                   ("displayName", "name", "shortDisplayName", "location")}]
        if len(candidates) != 1:
            unknown.append({"league": league, "native_name": name,
                            "native_id": native, "candidates": candidates})
            continue
        t = candidates[0]
        mapping.append({"league": league, "native_name": name, "native_id": native,
                        "espn_id": str(t["id"]), "espn_name": t["displayName"],
                        "mapping_basis": "explicit_alias" if name in ALIASES
                        else "exact_provider_name_with_league"})
    (output/"mapping.json").write_text(json.dumps(mapping, ensure_ascii=False, indent=2))
    (output/"unmatched.json").write_text(json.dumps({
        "unknown": unknown, "available": {lg: sorted(t["displayName"] for
            (l, _), t in teams.items() if l == lg) for lg in LEAGUES}}, ensure_ascii=False, indent=2))
    (output/"receipts.json").write_text(json.dumps(receipts, indent=2))
    print("mapping", len(mapping), "unmatched", len(unknown), flush=True)
    print(json.dumps(unknown, ensure_ascii=False, indent=2), flush=True)


def capture_schedules(output):
    mapping = json.loads((output/"mapping.json").read_text())
    receipts = json.loads((output/"receipts.json").read_text())
    jobs = [(t, year) for t in mapping for year in (2025, 2026)]
    failures = []
    def job(t, year):
        path = output/f"schedule_{t['espn_id']}_{year}.json"
        data, receipt = fetch(BASE+f"all/teams/{t['espn_id']}/schedule?season={year}", path)
        assert str(data["team"]["id"]) == t["espn_id"]
        assert data.get("status") == "success" and data.get("requestedSeason", {}).get("year") == year
        receipt.update(team=t["espn_id"], season=year, events=len(data["events"]))
        return receipt
    with ThreadPoolExecutor(max_workers=4) as pool:
        pending = {pool.submit(job, t, year): (t, year) for t, year in jobs}
        for i, future in enumerate(as_completed(pending), 1):
            t, year = pending[future]
            try:
                receipts.append(future.result())
            except Exception as exc:
                failures.append({"team": t, "season": year, "error": repr(exc)})
            if i % 10 == 0:
                print("captured", i, "/", len(jobs), "failures", len(failures), flush=True)
    (output/"receipts.json").write_text(json.dumps(receipts, indent=2))
    (output/"failures.json").write_text(json.dumps(failures, ensure_ascii=False, indent=2))


def events_for_team(output, t):
    events, covered = {}, True
    failed = json.loads((output/"failures.json").read_text())
    for year in (2025, 2026):
        path = output/f"schedule_{t['espn_id']}_{year}.json"
        if not path.exists() or any(x["team"]["espn_id"] == t["espn_id"] and
                                   x["season"] == year for x in failed):
            covered = False
            continue
        data = json.loads(path.read_text())
        assert str(data["team"]["id"]) == t["espn_id"]
        assert data["status"] == "success" and data["requestedSeason"]["year"] == year
        for e in data["events"]:
            c = e["competitions"][0]
            mine = [x for x in c["competitors"] if str(x["team"]["id"]) == t["espn_id"]]
            assert len(mine) == 1
            status = c["status"]["type"]
            slug = e.get("league", {}).get("slug", "")
            if not slug:
                links = e.get("links", [])
                hints = [x["href"].split("leagueAbbrev=")[1].split("&")[0]
                         for x in links if "leagueAbbrev=" in x.get("href", "")]
                slug = hints[0] if hints else ""
            if not slug or "friendly" in slug or status.get("completed") is not True:
                continue
            dt = datetime.fromisoformat(e["date"].replace("Z", "+00:00"))
            event = {"id": str(e["id"]), "date": dt.astimezone(BJ).date().isoformat(),
                     "kickoff": dt.isoformat(), "league": slug,
                     "away": mine[0]["homeAway"] == "away",
                     "opponent_id": next(str(x["team"]["id"]) for x in c["competitors"]
                                         if str(x["team"]["id"]) != t["espn_id"]),
                     "extra_time": c["status"].get("clock", 0) > 6000,
                     "source": str(path)}
            if event["id"] in events:
                assert events[event["id"]]["kickoff"] == event["kickoff"]
            events[event["id"]] = event
    return sorted(events.values(), key=lambda x: x["kickoff"]), covered


def team_vector(events, row, side, covered):
    day = row["date"]
    dt = datetime.fromisoformat(row["kickoff"]).replace(tzinfo=timezone.utc)
    cutoff = (datetime.fromisoformat(day)-timedelta(
        days=1 if row["season"] == "2025" else 0)).date().isoformat()
    past = [e for e in events if e["date"] < cutoff]
    # Target identity/time stays at the existing provider; no inferred future schedule.
    recent = [e for e in past if 0 < (dt-datetime.fromisoformat(e["kickoff"])).total_seconds()/86400 <= 28]
    ages = [(dt-datetime.fromisoformat(e["kickoff"])).total_seconds()/86400 for e in recent]
    if not covered or not recent:
        return [float("nan")]*13, [e["id"] for e in recent]
    slug = LEAGUES[row["league"]]
    vector = [min(ages[-1], 21)/7]
    for lower, upper in ((0, 7), (7, 14), (0, 14), (14, 28)):
        vector.append(sum(lower < a <= upper for a in ages))
    vector.extend([sum(a <= 7 and e["league"] != slug for a, e in zip(ages, recent)),
                   sum(a <= 14 and e["league"].startswith("uefa.") for a, e in zip(ages, recent)),
                   sum(a <= 7 and e["league"].startswith("uefa.") and e["away"]
                       for a, e in zip(ages, recent)),
                   sum(a <= 14 and e["extra_time"] for a, e in zip(ages, recent)),
                   sum(a <= 7 and e["away"] for a, e in zip(ages, recent)),
                   sum(a <= 7 for a in ages)-sum(7 < a <= 14 for a in ages),
                   sum(a <= 14 for a in ages)-sum(14 < a <= 28 for a in ages),
                   sum(np.exp(-a/7) for a in ages)])
    assert len(vector) == 13
    return vector, [e["id"] for e in recent]


def structured_workload(vector, row):
    h, a, diff, total = [np.array(vector[i:i+13]) for i in (0, 13, 26, 39)]
    selected = [0, 1, 2, 5, 6, 7, 10, 11]
    absolute = [0, 1, 6, 7]
    gap = row["market_features"][0]-row["market_features"][2]
    c = row["change_features"]
    interactions = [diff[0]*gap, diff[1]*gap, diff[7]*gap,
                    total[1]*c[51], diff[0]*c[50], total[7]*abs(gap)]
    return np.r_[diff[selected], total[selected], h[absolute], a[absolute], interactions].tolist()


def run(source, capture_dir, output, design):
    assert output.parent.is_dir() and not output.exists()
    features = json.loads((source/"features.json").read_text())
    before = json.loads((source/"predictions.json").read_text())
    best_path = source.parent/"change_direction_round22_2026-10-31/predictions.json"
    best_index = {r["id"]: r["arms"]["gate_ridge3.0"]
                  for r in json.loads(best_path.read_text())}
    mapping = json.loads((capture_dir/"mapping.json").read_text())
    assert not json.loads((capture_dir/"unmatched.json").read_text())["unknown"]
    for receipt in json.loads((capture_dir/"receipts.json").read_text()):
        assert hashlib.sha256(Path(receipt["path"]).read_bytes()).hexdigest() == receipt["sha256"]
    lookup = {(t["league"], t["native_id"]): t for t in mapping}
    cached = {k: events_for_team(capture_dir, t) for k, t in lookup.items()}
    enriched, dependencies, alignment = [], [], []
    for r in features:
        vs, ids = [], []
        for side in ("home", "away"):
            e, covered = cached.get((r["league"], str(r[side+"_id"])), ([], False))
            v, deps = team_vector(e, r, side, covered)
            vs.append(np.array(v))
            ids.append(deps)
        vector = np.r_[vs[0], vs[1], vs[0]-vs[1], vs[0]+vs[1]].tolist()
        derived = vector if design == "full" else structured_workload(vector, r)
        enriched.append({**r, "workload_features": vector,
                         "market_features": r["market_features"]+derived})
        dependencies.append({"id": r["id"], "date": r["date"], "events": ids})
        home = lookup[(r["league"], str(r["home_id"]))]
        away = lookup[(r["league"], str(r["away_id"]))]
        candidates = [e for e in cached[(r["league"], str(r["home_id"]))][0]
                      if e["league"] == LEAGUES[r["league"]] and not e["away"]
                      and e["opponent_id"] == away["espn_id"] and e["date"] == r["date"]]
        alignment.append({"id": r["id"], "date": r["date"],
                          "exact_date_side_opponent_matches": [e["id"] for e in candidates],
                          "mapping": [home, away]})
    fi = {r["id"]: r for r in enriched}
    specs = {f"workload_{design}_{scope}_r{ridge}": ("offset", scope, ridge, .25)
             for scope in ("market", "joint") for ridge in (.3, 3.)}
    rows, folds = [], []
    output.mkdir()
    for day in sorted({r["date"] for r in before}):
        for league in sorted({r["league"] for r in before if r["date"] == day}):
            past = [r for r in enriched if r["league"] == league and r["date"] < day]
            targets = [r for r in before if r["league"] == league and r["date"] == day]
            ps = {n: fit_predict(past, [fi[r["id"]] for r in targets], spec)
                  for n, spec in specs.items()}
            folds.append({"date": day, "league": league, "training_ids": [r["id"] for r in past]})
            for j, r in enumerate(targets):
                best = r["arms"]["round13_best"]
                incumbent = np.array(best_index[r["id"]])
                arms = {"market": r["arms"]["market"], "round13_best": best,
                        "round22_best": incumbent.tolist()}
                for n, p in ps.items():
                    arms[n] = p[j]
                    arms[n+"_blend50"] = (.5*np.array(p[j])+.5*np.array(arms["market"])).tolist()
                    pd = p[j][1]
                    cond = np.array(best)[[0, 2]]/sum(np.array(best)[[0, 2]])
                    arms[n+"_old_direction"] = [(1-pd)*cond[0], pd, (1-pd)*cond[1]]
                    cond = np.array(p[j])[[0, 2]]/sum(np.array(p[j])[[0, 2]])
                    arms[n+"_old_draw"] = [(1-best[1])*cond[0], best[1], (1-best[1])*cond[1]]
                    arms[n+"_incumbent_blend50"] = (.5*np.array(p[j])+.5*incumbent).tolist()
                    arms[n+"_incumbent_draw"] = [(1-incumbent[1])*cond[0],
                        incumbent[1], (1-incumbent[1])*cond[1]]
                    cond = incumbent[[0, 2]]/incumbent[[0, 2]].sum()
                    arms[n+"_incumbent_direction"] = [(1-pd)*cond[0], pd, (1-pd)*cond[1]]
                rows.append({**{k: r[k] for k in
                    ("id", "league", "date", "label", "home", "away", "goals")}, "arms": arms})
        print(day, len(rows), "workload folds complete", flush=True)
    summary = {**summarize(rows, list(rows[0]["arms"])), "policy": POLICY,
               "feature_rows": len(enriched),
               "rows_with_missing_workload": sum(any(not np.isfinite(x) for x in
                    r["workload_features"]) for r in enriched)}
    for name, data in (("features", enriched), ("predictions", rows), ("summary", summary),
                       ("folds", folds), ("dependencies", dependencies),
                       ("alignment_audit", alignment),
                       ("policy", {"policy": POLICY, "specs": specs, "design": design})):
        (output/(name+".json")).write_text(json.dumps(data, ensure_ascii=False, indent=2))
    paths = [source/"features.json", source/"predictions.json", best_path, Path(__file__),
             capture_dir/"mapping.json", capture_dir/"receipts.json",
             ROOT/"scripts/research_change_joint_markets.py"]
    (output/"source_hashes.json").write_text(json.dumps(
        {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}, indent=2))
    print(json.dumps(sorted(summary["overall"].items(),
                           key=lambda x: x[1]["hits"], reverse=True)[:5], indent=2), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--phase", choices=["teams", "schedules", "run"], required=True)
    p.add_argument("--source", required=True)
    p.add_argument("--capture", required=True)
    p.add_argument("--output")
    p.add_argument("--design", choices=["full", "compact"], default="full")
    a = p.parse_args()
    source, cap = Path(a.source).resolve(), Path(a.capture).resolve()
    if a.phase == "teams":
        capture(source, cap)
    elif a.phase == "schedules":
        capture_schedules(cap)
    else:
        run(source, cap, Path(a.output).resolve(), a.design)
