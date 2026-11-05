#!/usr/bin/env python3
"""五联赛原生27赛季逐日重训回溯；只写新研究目录，不写预测账本。"""
import argparse
from collections import Counter
from datetime import datetime, timezone
import gzip
import hashlib
import json
import math
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from domain.prediction_evidence import BEIJING
from domain.market_quality import assess_full_real_market
from domain.research_walkforward import (
    MIN_TRAINING, describe, documents, fit, infer, tune, validate_documents,
)

LEAGUES = {"EPL": "premier_league", "La_liga": "la_liga", "Serie_A": "serie_a",
           "Bundesliga": "bundesliga", "Ligue_1": "ligue_1"}
# 只用于显示名称对照；赛事仍必须唯一且日期、开球时间、主客顺序、比分全相同。
# 不生成 Understat ID，不更新在线别名库，不用于球队历史依赖匹配。
RESEARCH_NAMES = {
    "premier_league": {"Brighton": "布莱顿", "Coventry": "考文垂", "Crystal Palace": "水晶宫",
                      "Fulham": "富勒姆", "Hull": "赫尔城", "Leeds": "利兹联", "Sunderland": "桑德兰"},
    "la_liga": {"Athletic Club": "毕尔巴鄂竞技", "Celta Vigo": "塞尔塔", "Elche": "埃尔切",
                "Levante": "莱万特", "Malaga": "马拉加", "Racing Santander": "桑坦德竞技",
                "Rayo Vallecano": "巴列卡诺", "Real Betis": "皇家贝蒂斯"},
    "serie_a": {"Atalanta": "亚特兰大", "Cagliari": "卡利亚里", "Genoa": "热那亚",
                "Lecce": "莱切", "Monza": "蒙扎", "Parma Calcio 1913": "帕尔马",
                "Sassuolo": "萨索洛", "Torino": "都灵", "Udinese": "乌迪内斯", "Venezia": "威尼斯"},
    "bundesliga": {"Bayer Leverkusen": "勒沃库森", "Borussia Dortmund": "多特蒙德",
                   "Borussia M.Gladbach": "门兴格拉德巴赫", "FC Cologne": "科隆",
                   "Hamburger SV": "汉堡", "Hoffenheim": "霍芬海姆", "Mainz 05": "美因茨",
                   "Paderborn": "帕德博恩", "RasenBallsport Leipzig": "莱比锡红牛",
                   "VfB Stuttgart": "斯图加特"},
    "ligue_1": {"Le Mans": "勒芒", "Paris Saint Germain": "巴黎圣日耳曼", "Troyes": "特鲁瓦"},
}


def native_time(value):
    time = datetime.fromisoformat(value)
    time = time.replace(tzinfo=timezone.utc) if time.tzinfo is None else time
    if time.utcoffset().total_seconds() != 0:
        raise ValueError("native_understat_timezone_conflict")
    return time


def queue(document, *, league, cutoff):
    finished, seen = [], set()
    excluded = []
    for index, raw in enumerate(document["dates"]):
        if raw.get("isResult") is not True:
            continue
        identity = str(raw["id"])
        if identity in seen:
            raise ValueError("duplicate_native_match_id")
        seen.add(identity)
        time = native_time(raw["datetime"])
        day = time.astimezone(BEIJING).date().isoformat()
        row = {"id": identity, "league": league, "date": day, "kickoff": time.isoformat(),
               "home_id": str(raw["h"]["id"]), "away_id": str(raw["a"]["id"]),
               "home": raw["h"]["title"], "away": raw["a"]["title"],
               "xg": [float(raw["xG"]["h"]), float(raw["xG"]["a"])],
               "goals": [int(raw["goals"]["h"]), int(raw["goals"]["a"])],
               "pointer": "/dates/" + str(index)}
        if (row["home_id"] == row["away_id"] or not day.startswith("2026-")
                or any(not math.isfinite(x) or x < 0 for x in row["xg"] + row["goals"])):
            raise ValueError("native_finished_row_invalid")
        if day >= cutoff:
            excluded.append({**row, "reason": "as_of_same_day_or_future"})
            continue
        row["label"] = 0 if row["goals"][0] > row["goals"][1] else (
            1 if row["goals"][0] == row["goals"][1] else 2)
        finished.append(row)
    finished.sort(key=lambda row: (row["date"], row["kickoff"], row["id"]))
    usable = []
    for row in finished:
        dependencies, features = {}, []
        for side in ("home", "away"):
            team = row[side + "_id"]
            history = [old for old in finished if old["date"] < row["date"]
                       and team in (old["home_id"], old["away_id"])]
            dependencies[side] = [old["id"] for old in history]
            if len(history) < 3:
                break
            for direction in ("for", "against"):
                features.append(math.fsum(old["xg"][0 if
                    (old["home_id"] == team) == (direction == "for") else 1]
                    for old in history) / len(history))
        row = {**row, "history_ids": dependencies}
        if len(features) != 4:
            excluded.append({**row, "reason": "fewer_than_three_prior_team_matches"})
        else:
            usable.append({**row, "features": features})
    return finished, usable, excluded


def market_binding(row, audit, snapshot_dir=None):
    aliases = audit["aliases"].get(row["league"], {})
    def name(value):
        return aliases.get(value, RESEARCH_NAMES.get(row["league"], {}).get(value, value))
    candidates = [job for job in audit["jobs"]
                  if job["record"]["league"] == row["league"]
                  and job["record"]["date"] == row["date"]
                  and name(job["record"]["home"]) == name(row["home"])
                  and name(job["record"]["away"]) == name(row["away"])]
    if len(candidates) != 1:
        if not candidates and snapshot_dir is not None:
            # 补读已保留的真实文件；只读，不重新抓取或倒签赛前时钟。
            path = (Path(snapshot_dir) / row["league"] / (name(row["home"]) + "vs" +
                    name(row["away"]) + ".json")).resolve()
            if path.is_relative_to(Path(snapshot_dir).resolve()) and path.is_file():
                raw = path.read_bytes()
                snapshot = json.loads(raw)
                schedule = snapshot.get("schedule") or {}
                times = re.findall(r"(?<!\d)([012]\d:[0-5]\d)(?!\d)",
                                   str(snapshot.get("match_time") or schedule.get("text") or ""))
                expected_time = native_time(row["kickoff"]).astimezone(BEIJING).strftime("%H:%M")
                identity_ok = (
                    snapshot.get("league") == {"premier_league": "英超", "la_liga": "西甲",
                        "serie_a": "意甲", "bundesliga": "德甲", "ligue_1": "法甲"}[row["league"]]
                    and snapshot.get("match_date") == row["date"]
                    and (snapshot.get("home_team"), snapshot.get("away_team")) ==
                        (name(row["home"]), name(row["away"]))
                    and snapshot.get("identity_verified") is True
                    and str(schedule.get("mid")) == str(snapshot.get("match_id"))
                    and ("MatchID=" + str(snapshot.get("match_id"))) in str(schedule.get("href"))
                    and times == [expected_time])
                gate = assess_full_real_market(snapshot)
                if identity_ok and gate["passed"]:
                    euro = snapshot["欧赔"]["final"]
                    inverse = [1 / float(euro[key]) for key in ("home", "draw", "away")]
                    captured = datetime.fromisoformat(snapshot["captured_at"])
                    if captured.tzinfo is None:
                        captured = captured.replace(tzinfo=BEIJING)
                    return {"passed": True, "reason": "retained_real_three_market_snapshot",
                            "gate": gate, "match_id": snapshot["match_id"],
                            "retained_source_path": str(path), "raw_sha256": hashlib.sha256(raw).hexdigest(),
                            "historical_prematch_capture_proven": captured < native_time(row["kickoff"]),
                            "market_prob": [p / math.fsum(inverse) for p in inverse],
                            "market_not_used_in_model": True, "score_basis": "provider_unspecified"}
                return {"passed": False, "reason": "retained_snapshot_identity_or_market_incomplete",
                        "path": str(path), "identity_passed": identity_ok, "gate": gate}
        return {"passed": False, "reason": "historical_market_match_missing_or_ambiguous",
                "candidates": len(candidates)}
    job = candidates[0]
    record = job["record"]
    time = native_time(row["kickoff"]).astimezone(BEIJING)
    if (record.get("match_time") != time.strftime("%H:%M")
            or record["actual"] != "-".join(str(value) for value in row["goals"])):
        return {"passed": False, "reason": "historical_market_time_or_score_conflict",
                "record": record}
    snapshot = job["repaired_snapshot"]
    gate = assess_full_real_market(snapshot)
    euro = (snapshot.get("欧赔") or snapshot.get("胜平负赔率") or {}).get("final") or {}
    inverse = [1 / float(euro[key]) for key in ("home", "draw", "away")] if gate["passed"] else []
    return {"passed": gate["passed"], "reason": "posthoc_real_three_markets" if gate["passed"]
            else "historical_three_market_incomplete", "gate": gate,
            "match_id": record["external_match_id"],
            "snapshot_sha256": hashlib.sha256(json.dumps(snapshot, sort_keys=True,
                ensure_ascii=False).encode()).hexdigest(),
            "historical_prematch_capture_proven": record.get("prematch_capture") is True,
            "market_prob": [p / math.fsum(inverse) for p in inverse],
            "market_not_used_in_model": True}


def run(source_dir, audit_path, output, cutoff, snapshot_dir=None):
    output = Path(output).resolve()
    if output.exists():
        raise ValueError("research_output_already_exists")
    if not output.parent.is_dir():
        raise ValueError("research_output_parent_missing")
    source_dir, audit_path = Path(source_dir), Path(audit_path)
    audit_bytes = audit_path.read_bytes()
    audit = json.loads(gzip.decompress(audit_bytes))
    refresh = json.loads((source_dir / "refresh.json").read_text())
    hashes, queues, finished, exclusions = {}, {}, {}, []
    for code, league in LEAGUES.items():
        raw = (source_dir / (code + ".raw")).read_bytes()
        sha = hashlib.sha256(raw).hexdigest()
        receipt = next(item for item in refresh if item["league"] == league)
        if sha != receipt["sha256"]:
            raise ValueError("native_source_hash_mismatch:" + league)
        hashes[league] = {"sha256": sha, "source_response": receipt["source_response"]}
        finished[league], queues[league], removed = queue(json.loads(raw), league=league, cutoff=cutoff)
        exclusions.extend(removed)
        for row in queues[league]:
            row["market_binding"] = market_binding(row, audit, snapshot_dir)
    output.mkdir()
    supplemental = output / "supplemental_inputs"
    retained = [row["market_binding"] for rows in queues.values() for row in rows
                if row["market_binding"].get("retained_source_path")]
    if retained:
        supplemental.mkdir()
        for binding in retained:
            raw = Path(binding["retained_source_path"]).read_bytes()
            if hashlib.sha256(raw).hexdigest() != binding["raw_sha256"]:
                raise ValueError("retained_snapshot_changed_during_freeze")
            (supplemental / (str(binding["match_id"]) + ".json")).write_bytes(raw)
    predictions, packages, oof = [], [], {league: [] for league in LEAGUES.values()}
    days = sorted({row["date"] for rows in queues.values() for row in rows})
    for day in days:
        # Gather once before any same-day league output: cross-league calibration
        # cannot see earlier kickoffs on this target day.
        pooled = [row for rows in oof.values() for row in rows if row["date"] < day]
        for league, rows in queues.items():
            queries = [row for row in rows if row["date"] == day]
            if not queries:
                continue
            training = [row for row in rows if row["date"] < day]
            if len(training) < MIN_TRAINING or len({row["date"] for row in training}) < 2:
                exclusions.extend({**row, "reason": "insufficient_prior_model_training",
                                   "training_count": len(training)} for row in queries)
                continue
            model = fit(training)
            previous = [row for row in oof[league] if row["date"] < day]
            weight, temperature, tuning = tune(previous, pooled, league=league)
            package = documents(model, weight, temperature)
            validate_documents(package, input_schema="research-native-v1")
            raw_package = json.dumps(package, sort_keys=True, ensure_ascii=False)
            identity = hashlib.sha256(raw_package.encode()).hexdigest()
            packages.append({"league": league, "date": day, "sha256": identity,
                             "documents": package, "training_ids": model["training_ids"],
                             "training_max_day": max(row["date"] for row in training),
                             "tuning_ids": [row["id"] for row in previous],
                             "pooled_tuning_ids": [row["id"] for row in pooled] if league == "ligue_1" else [],
                             "tuning": tuning})
            base_package = documents(model, 1., 1.)
            for row in queries:
                prob = infer(package, row)
                base = infer(base_package, row)
                prediction = {**row, "prob": prob, "prior": model["prior"],
                              "model_prob": base, "fitted_weight": weight,
                              "temperature": temperature, "package_sha256": identity,
                              "training_max_day": max(old["date"] for old in training),
                              "predicted": max(range(3), key=lambda i: prob[i])}
                predictions.append(prediction)
                oof[league].append(prediction)
            print(json.dumps({"day": day, "league": league, "training": len(training),
                              "evaluated": len(queries), "weight": weight,
                              "temperature": temperature}), flush=True)
    eligible = [row for row in predictions if row["market_binding"]["passed"]]
    summary = {"mode": "POSTHOC_EXPANDING_WALK_FORWARD", "season": "2026-27",
               "cutoff_exclusive_beijing": cutoff, "production_activation_authorized": False,
               "model": "multinomial_softmax_l2_v1_with_prior_fusion_and_temperature",
               "not_full_legacy_ensemble": True, "score_basis": "provider_unspecified",
               "contract_required": False, "additional_target_proof_required": False,
               "minimum_training": MIN_TRAINING, "minimum_team_history": 3,
               "fixed_hyperparameters": {"steps": 400, "l2": .1, "learning_rate": .06},
               "historical_availability_proven": False, "market_not_used_in_model": True,
               "native_sources": hashes, "audit_sha256": hashlib.sha256(audit_bytes).hexdigest(),
               "research_display_names": RESEARCH_NAMES,
               "source_hashes": {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest()
                    for name in ("domain/research_walkforward.py", "domain/candidate_execution.py",
                                 "scripts/research_native_walkforward.py")},
               "finished_before_cutoff": sum(len(rows) for rows in finished.values()),
               "all_finished_in_raw": sum(item["finished"] for item in refresh),
               "evaluated_with_features": len(predictions),
               "real_three_market_sample": describe(eligible),
               "empirical_prior_same_samples": describe(eligible, "prior"),
               "market_baseline_posthoc_same_samples": describe([
                   {**row, "market": row["market_binding"]["market_prob"]} for row in eligible], "market"),
               "feature_only_diagnostic_not_formal_predictions": describe(predictions),
               "exclusions": dict(Counter(row["reason"] for row in exclusions)),
               "market_exclusions": dict(Counter(row["market_binding"]["reason"] for row in predictions
                                                 if not row["market_binding"]["passed"])),
               "retained_snapshot_samples": sum(bool(row["market_binding"].get("retained_source_path"))
                                                for row in eligible),
               "leagues": {}}
    for league in LEAGUES.values():
        all_rows = [row for row in predictions if row["league"] == league]
        selected = [row for row in eligible if row["league"] == league]
        summary["leagues"][league] = {
            "finished_before_cutoff": len(finished[league]), "feature_evaluated": len(all_rows),
            "real_three_market_sample": describe(selected),
            "empirical_prior_same_samples": describe(selected, "prior"),
            "feature_only_diagnostic": describe(all_rows)}
    for name, value in (("predictions.json", predictions), ("packages.json", packages),
                        ("excluded.json", exclusions), ("metrics.json", summary)):
        (output / name).write_text(json.dumps(value, ensure_ascii=False, indent=2,
                                             allow_nan=False) + "\n")
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-dir", required=True)
    parser.add_argument("--market-inputs", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--as-of-date", required=True)
    parser.add_argument("--snapshot-dir")
    args = parser.parse_args()
    datetime.strptime(args.as_of_date, "%Y-%m-%d")
    summary = run(args.source_dir, args.market_inputs, args.output, args.as_of_date, args.snapshot_dir)
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
