"""本批可复现执行记录；正式CLI抓盘，候选回执单独存档。"""
import json
import argparse
from pathlib import Path
import subprocess
import sys
from datetime import datetime

ROOT = Path(__file__).resolve().parent.parent / "europe_leagues"
OUT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from storage.revisions import RevisionRepository
from domain.prediction_evidence import BEIJING, parse_time
from collectors.aliasing import load_team_alias_map, normalize_team_name


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--only", nargs="*", default=[])
    args = parser.parse_args()
    aliases = load_team_alias_map(ROOT)
    rows = []
    for league in ("serie_a", "ligue_1", "premier_league", "la_liga"):
        source = json.loads((ROOT / ".okooo-scraper/schedules" / league / "2026-11-03.json").read_text())
        for row in source["matches"]:
            rows.append(dict(row, league=league, date=source["date"]))
    rows.sort(key=lambda r: (r["date"], r["kickoff_time"], r["match_id"]))
    repository = RevisionRepository(ROOT)
    for row in rows:
        if args.only and row["match_id"] not in args.only:
            continue
        row["source_home_team"] = row["home_team"]
        row["source_away_team"] = row["away_team"]
        row["home_team"] = normalize_team_name(row["league"], row["home_team"], aliases)
        row["away_team"] = normalize_team_name(row["league"], row["away_team"], aliases)
        prefix = OUT / row["match_id"]
        if prefix.with_suffix(".evidence.json").exists():
            prefix.with_suffix(".attempt1.json").write_text(prefix.with_suffix(".evidence.json").read_text())
        clock = datetime.now(BEIJING).isoformat()
        print(clock, "START", row["league"], row["home_team"], row["away_team"], flush=True)
        command = [sys.executable, "-B", str(ROOT / "app/cli.py"), "predict-match",
            "--league", row["league"], "--home-team", row["home_team"],
            "--away-team", row["away_team"], "--match-id", row["match_id"],
            "--date", row["date"], "--time", row["kickoff_time"],
            "--okooo-driver", "local-chrome", "--json", "--no-write"]
        result = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, timeout=360)
        prefix.with_suffix(".public.json").write_text(result.stdout)
        prefix.with_suffix(".stderr.txt").write_text(result.stderr)
        receipts = [r for r in repository.list_records("league_market_inference_receipt")
                    if r["payload"]["inputs"]["snapshot"].get("match_id") == row["match_id"]
                    and parse_time(r["recorded_at"]) >= parse_time(clock)]
        failures = [r for r in repository.history(
            "league_market_execution_failure", row["league"]+":"+row["match_id"])
                    if parse_time(r["recorded_at"]) >= parse_time(clock)]
        evidence = {"match": row, "command": command, "started_at": clock,
                    "finished_at": datetime.now(BEIJING).isoformat(),
                    "returncode": result.returncode, "receipt": receipts[-1] if receipts else None,
                    "failure": failures[-1] if failures else None}
        prefix.with_suffix(".evidence.json").write_text(json.dumps(evidence, ensure_ascii=False, indent=2))
        print(evidence["finished_at"], "COMPLETE" if receipts else "BLOCKED",
              row["match_id"], (receipts[-1]["payload"]["calculated"]["probabilities"]
              if receipts else failures[-1]["payload"]["error"] if failures else result.stdout[-500:]), flush=True)


if __name__ == "__main__":
    main()
