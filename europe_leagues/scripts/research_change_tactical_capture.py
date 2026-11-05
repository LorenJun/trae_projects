"""ESPN历史战术与阵容原文补采；只保存研究观察，不读取目标日统计。"""
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone, timedelta
import hashlib
import json
from pathlib import Path
import urllib.request

SLUGS = {"premier_league": "eng.1", "la_liga": "esp.1", "serie_a": "ita.1",
         "bundesliga": "ger.1", "ligue_1": "fra.1"}


def capture(source, output):
    assert output.parent.is_dir()
    output.mkdir(exist_ok=True)
    rows = json.loads((source/"alignment_audit.json").read_text())
    receipts_path = output/"receipts.json"
    receipts = json.loads(receipts_path.read_text()) if receipts_path.exists() else []
    indexed = {r["native_id"]: r for r in receipts}
    failure_path = output/"failures.json"
    if failure_path.exists():
        previous_failures = json.loads(failure_path.read_text())
        if previous_failures:
            history_path = output/"failure_history.json"
            history = json.loads(history_path.read_text()) if history_path.exists() else []
            history.append({"recorded_at": datetime.now(timezone.utc).isoformat(),
                            "failures": previous_failures, "action": "resume_and_revalidate"})
            history_path.write_text(json.dumps(history, ensure_ascii=False, indent=2))
    failures = []
    def job(row):
        matches = row["exact_date_side_opponent_matches"]
        assert len(matches) == 1
        event = matches[0]
        league = row["mapping"][0]["league"]
        url = f"https://site.api.espn.com/apis/site/v2/sports/soccer/{SLUGS[league]}/summary?event={event}"
        path = output/f"summary_{league}_{event}.json"
        if row["id"] in indexed:
            receipt = indexed[row["id"]]
            assert hashlib.sha256(path.read_bytes()).hexdigest() == receipt["sha256"]
            raw = path.read_bytes()
        else:
            raw = urllib.request.urlopen(url, timeout=40).read()
        data = json.loads(raw)
        assert str(data["header"]["id"]) == event
        competition = data["header"]["competitions"][0]
        assert competition["status"]["type"]["completed"] is True
        dt = datetime.fromisoformat(competition["date"].replace("Z", "+00:00"))
        assert dt.astimezone(timezone(timedelta(hours=8))).date().isoformat() == row["date"]
        expected = {m["espn_id"] for m in row["mapping"]}
        assert {str(c["team"]["id"]) for c in competition["competitors"]} == expected
        assert {str(t["team"]["id"]) for t in data["boxscore"]["teams"]} == expected
        for side, mapping in zip(("home", "away"), row["mapping"]):
            c = next(c for c in competition["competitors"] if c["homeAway"] == side)
            assert str(c["team"]["id"]) == mapping["espn_id"]
        if row["id"] in indexed:
            return receipt
        path.write_bytes(raw)
        return {"native_id": row["id"], "event_id": event, "league": league,
                "native_date": row["date"], "header_date": competition["date"],
                "url": url, "path": str(path), "sha256": hashlib.sha256(raw).hexdigest(),
                "captured_at": datetime.now(timezone.utc).isoformat(),
                "mapping": row["mapping"], "boxscore_teams": len(data["boxscore"]["teams"]),
                "roster_teams": len(data.get("rosters", [])),
                "scope": "postmatch_refetch_research"}
    with ThreadPoolExecutor(max_workers=4) as pool:
        pending = {pool.submit(job, row): row for row in rows}
        for i, future in enumerate(as_completed(pending), 1):
            row = pending[future]
            try:
                indexed[row["id"]] = future.result()
            except Exception as exc:
                failures.append({"native_id": row["id"], "alignment": row, "error": repr(exc)})
            if i % 20 == 0 or i == len(rows):
                receipts_path.write_text(json.dumps(list(indexed.values()), ensure_ascii=False, indent=2))
                (output/"failures.json").write_text(json.dumps(failures, ensure_ascii=False, indent=2))
                print("summary capture", i, "/", len(rows), "saved", len(indexed),
                      "failures", len(failures), flush=True)
    (output/"source_hashes.json").write_text(json.dumps({
        str(p): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in (source/"alignment_audit.json", Path(__file__))}, indent=2))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source", required=True)
    p.add_argument("--output", required=True)
    a = p.parse_args()
    capture(Path(a.source).resolve(), Path(a.output).resolve())
