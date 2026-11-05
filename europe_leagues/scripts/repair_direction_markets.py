"""冻结方向模型自身三盘队列，修正原文亚盘与可证实赛程字段，不改旧实验。"""
import argparse
from collections import Counter
from datetime import datetime
import hashlib
import json
import math
from pathlib import Path
import re
import sys
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from domain.direction_market_cohort import binding_for, frozen_bindings, reparse_asian
from domain.market_quality import assess_full_real_market
from domain.research_walkforward import describe
from domain.source_capture import load_source_response
from storage.revisions import RevisionRepository
from storage.teams_md import TeamsMarkdownStore
from scripts.research_direction_away_diagnosis import predict
from scripts.research_draw_season_transfer import dump

BEIJING = ZoneInfo("Asia/Shanghai")


def run(source, output, *, base_dir=ROOT, fresh_dir=None):
    source, output, base_dir = Path(source), Path(output), Path(base_dir)
    if output.exists():
        raise ValueError("direction_repair_output_exists")
    output.mkdir(parents=True)
    frozen = output/"sources"
    frozen.mkdir()
    hashes = {}

    def freeze(path, *, text=False):
        path = Path(path).resolve()
        raw = path.read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        if str(path) not in hashes:
            destination = frozen/(digest+path.suffix)
            destination.write_bytes(raw)
            hashes[str(path)] = digest
        return raw.decode("utf-8") if text else json.loads(raw)

    predictions = freeze(source/"predictions.json")
    packages = freeze(source/"packages.json")
    package_index = {(p["league"], p["date"]): p for p in packages}
    bindings = frozen_bindings(base_dir)
    aliases = freeze(base_dir/"okooo_team_aliases.json")
    def same_team(league, left, right):
        if left == right:
            return True
        return any(left in [canonical]+names and right in [canonical]+names
                   for canonical, names in aliases.get(league, {}).items())
    for entry in bindings.values():
        freeze(entry["source_path"])
    schedules = {}
    for path in sorted((base_dir/".okooo-scraper/schedules").glob("*/*.json")):
        document = json.loads(path.read_bytes())
        for match in document.get("matches") or []:
            schedules.setdefault(str(match.get("match_id")), []).append((path, document, match))
    latest = {}
    if fresh_dir:
        for path in sorted(Path(fresh_dir).glob("*.json")):
            document = freeze(path)
            if "source_response" not in document or "document" not in document:
                continue
            raw, metadata = load_source_response(RevisionRepository(base_dir), document["source_response"])
            from domain.source_capture import decode_source_document
            if decode_source_document(raw, metadata) != document["document"]:
                raise ValueError("direction_fresh_source_redecode_changed")
            raw_path = frozen/(metadata["raw_sha256"]+".raw")
            raw_path.write_bytes(raw)
            for fixture in document["document"].get("fixtures") or []:
                latest.setdefault(str(fixture["id"]), []).append(
                    {"fixture": fixture, "source_response": document["source_response"],
                     "source_url": metadata["source_url"], "raw_sha256": metadata["raw_sha256"]})
    audited, issues, probability_error = [], [], 0.
    for row in predictions:
        binding = binding_for(row, bindings)
        original_passed = binding["passed"]
        if not original_passed and binding.get("path"):
            snapshot_path = Path(binding["path"])
            snapshot = freeze(snapshot_path)
            repaired, corrections = reparse_asian(snapshot)
            mid = str(snapshot.get("match_id"))
            clock = datetime.fromisoformat(row["kickoff"]).astimezone(BEIJING).strftime("%H:%M")
            evidence, candidates = [], []
            for path, document, match in schedules.get(mid, []):
                # Raw row, enclosing date, current fields, order and ID must all agree.
                raw = str(match.get("raw_text") or "")
                identity = (
                    document.get("league_code") == row["league"]
                    and document.get("date") == row["date"]
                    and row["date"] in raw and clock in raw
                    and match.get("kickoff_time") == clock
                    and same_team(row["league"], match.get("home_team"), snapshot.get("home_team"))
                    and same_team(row["league"], match.get("away_team"), snapshot.get("away_team"))
                    and raw.find(match["home_team"]) < raw.find(match["away_team"])
                    and re.search(r"MatchID="+re.escape(mid)+r"(?:&|$)", match.get("history_url", ""))
                    and document.get("league") == snapshot.get("league"))
                freeze(path)
                evidence.append({"path": str(path), "sha256": hashes[str(path.resolve())],
                                 "date": document.get("date"), "match": match,
                                 "target_fields_agree": bool(identity)})
                if identity:
                    candidates.append((document, match))
            fresh_path = Path(fresh_dir)/row["league"]/(snapshot_path.name) if fresh_dir else None
            if fresh_path and fresh_path.exists():
                fresh = freeze(fresh_path)
                # Fresh quotes are usable only with the separately observed schedule identity.
                if str(fresh.get("match_id")) == mid and all(same_team(
                        row["league"], fresh.get(key), snapshot.get(key))
                        for key in ("home_team", "away_team")):
                    repaired, extra = reparse_asian(fresh)
                    corrections.extend(extra)
            gate = assess_full_real_market(repaired)
            latest_evidence = latest.get(mid, [])
            latest_conflicts = [entry for entry in latest_evidence if (
                entry["fixture"].get("native_date_beijing") != row["date"]
                or entry["fixture"].get("status") != "finished"
                or [entry["fixture"].get("score", {}).get(key) for key in ("home", "away")] != row["goals"])]
            sot_evidence = []
            # Current SoT fields may supply a missing clock; no independent identity gate.
            # Require a native same-ID finished record with the same day/order/score.
            if not candidates and latest_evidence and not latest_conflicts:
                store = TeamsMarkdownStore(str(base_dir))
                path = Path(store.path_for_league(row["league"]))
                content = freeze(path, text=True)
                native_order = all(all(same_team(row["league"],
                    entry["fixture"]["teams"][side]["source_name"], snapshot.get(key))
                    for side, key in (("home", "home_team"), ("away", "away_team")))
                    for entry in latest_evidence)
                for number, line in enumerate(content.splitlines(), 1):
                    cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
                    if len(cells) != 6 or not native_order:
                        continue
                    if (cells[0] == row["date"] and cells[1] == clock
                            and same_team(row["league"], cells[2], snapshot.get("home_team"))
                            and same_team(row["league"], cells[4], snapshot.get("away_team"))
                            and cells[3] == "-".join(map(str, row["goals"]))
                            and re.search(r"MatchID:\s*"+re.escape(mid)+r"(?!\d)", cells[5])):
                        sot_evidence.append({"path": str(path.resolve()), "line": number,
                                             "raw_row": line, "sha256": hashes[str(path.resolve())],
                                             "basis": "current_sot_fields_plus_native_same_id_finished"})
            identity_passed = bool(candidates or len(sot_evidence) == 1) and not latest_conflicts
            if identity_passed:
                repaired.update(match_date=row["date"], match_time=clock)
                # Evidence is explicit; do not forge an independent verification flag.
                repaired["schedule_repair_evidence"] = evidence
            destination = output/(row["id"]+"_snapshot.json")
            dump(destination, repaired)
            passed = identity_passed and gate["passed"]
            euro = (repaired.get("欧赔") or {}).get("final") or {}
            inverse = [1/float(euro[k]) for k in ("home", "draw", "away")] if passed else []
            binding = {**binding, "passed": passed, "identity_passed": identity_passed,
                       "reason": "reparsed_market_and_schedule_bound" if passed else
                                 "unresolved_schedule_identity" if not identity_passed else
                                 "historical_three_market_incomplete",
                       "gate": gate, "match_id": mid, "schedule_evidence": evidence,
                       "latest_source_evidence": latest_evidence, "latest_conflicts": latest_conflicts,
                       "sot_evidence": sot_evidence,
                       "snapshot_source_sha256": hashes[str(snapshot_path.resolve())],
                       "repaired_snapshot": str(destination.resolve()),
                       "repaired_snapshot_sha256": hashlib.sha256(destination.read_bytes()).hexdigest(),
                       "market_prob": [v/math.fsum(inverse) for v in inverse],
                       "historical_prematch_capture_proven": False,
                       "market_not_used_in_model": True, "score_basis": "provider_unspecified"}
            issues.append({"id": row["id"], "league": row["league"], "home": row["home"],
                           "away": row["away"], "target_date": row["date"], "target_time": clock,
                           "original_snapshot_date": snapshot.get("match_date"), "match_id": mid,
                           "corrections": corrections, "binding": binding,
                           "checks": {"match_id_and_order": "schedule_raw_rows_checked",
                                      "status": [e["match"].get("status") for e in evidence],
                                      "date_and_time": identity_passed,
                                      "ui_and_parser": "raw_asian_rows_reparsed_gate_rechecked"}})
        model = package_index[(row["league"], row["date"])]["models"]["stronger_ridge"]
        if model["maximum_training_date"] >= row["date"]:
            raise ValueError("direction_fold_time_leakage")
        for arm in ("no_interaction", "stronger_ridge", "grouped_shrink"):
            actual = predict(package_index[(row["league"], row["date"])]["models"][arm], row)
            error = max(abs(a-b) for a, b in zip(actual, row["probabilities"][arm]))
            probability_error = max(probability_error, error)
            if error > 1e-12:
                raise ValueError("direction_probability_changed")
        audited.append({**row, "market_binding": binding, "market_passed": binding["passed"],
                        "original_own_market_passed": original_passed,
                        "common_comparison_market_passed": row["market_passed"]})
    eligible = [r for r in audited if r["market_passed"]]
    common = [r for r in audited if r["common_comparison_market_passed"]]
    metrics = lambda rows, arm: describe([{**r, "prob": r["probabilities"][arm]} for r in rows])
    summary = {"total": len(audited), "original_own_three_market_count":
               sum(r["original_own_market_passed"] for r in audited),
               "recovered_snapshot_count": sum(i["binding"]["passed"] for i in issues),
               "own_three_market_count": len(eligible), "common_comparison_count": len(common),
               "blocked_count": len(audited)-len(eligible),
               "blocked_reasons": dict(Counter(r["market_binding"]["reason"] for r in audited
                                               if not r["market_passed"])),
               "maximum_probability_error": probability_error, "production_activation": False,
               "scope": "posthoc_real_three_markets_prior_day_folds_no_market_features",
               "own_metrics": {arm: metrics(eligible, arm) for arm in
                               ("no_interaction", "stronger_ridge", "grouped_shrink")},
               "common_metrics": {"stronger_ridge": metrics(common, "stronger_ridge")},
               "market": describe([{**r, "prob": r["market_binding"]["market_prob"]} for r in eligible]),
               "league_counts": dict(Counter(r["league"] for r in eligible))}
    summary["newly_included_metrics"] = metrics(
        [r for r in eligible if not r["common_comparison_market_passed"]], "stronger_ridge")
    dump(output/"predictions.json", audited)
    dump(output/"issues.json", issues)
    dump(output/"summary.json", summary)
    for original, expected in hashes.items():
        if hashlib.sha256(Path(original).read_bytes()).hexdigest() != expected:
            raise ValueError("direction_source_changed_during_repair")
    dump(output/"source_hashes.json", hashes)
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--fresh-dir")
    args = parser.parse_args()
    print(json.dumps(run(args.source, args.output, fresh_dir=args.fresh_dir),
                     ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
