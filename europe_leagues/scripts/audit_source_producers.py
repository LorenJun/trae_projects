"""实际逐源采集审计：只保存原始观察，不改teams/xG投影、不生成或发送预测。"""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import time

import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from domain.source_capture import capture_json_response, load_source_response
from storage.revisions import RevisionRepository
from runtime.paths import current_season


def audit(base_dir, output):
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    rows = []
    report = {"status": "RUNNING", "started_at": datetime.now(timezone.utc).isoformat(),
              "prediction_created": False, "external_delivery": False, "rows": rows}

    def save():
        output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")

    def collect(provider, url, entity):
        started = time.monotonic()
        value = None
        try:
            response = requests.get(url, headers={"User-Agent": "europe-leagues-source-audit/2.0",
                "X-Requested-With": "XMLHttpRequest"}, timeout=25)
            value, ref = capture_json_response(response, base_dir=base_dir, provider=provider,
                                              source_url=url, entity=entity)
            raw, evidence = load_source_response(RevisionRepository(base_dir), ref)
            rows.append({"provider": provider, "entity": entity, "status": "CAPTURED",
                         "raw_bytes": len(raw), "raw_sha256": evidence["raw_sha256"],
                         "first_seen_at": evidence["first_seen_at"], "reference": ref,
                         "native_fact_time": evidence["native_fact_time"], "model_qualified": False})
        except Exception as exc:
            rows.append({"provider": provider, "entity": entity, "status": "FETCH_FAILED",
                         "error_type": type(exc).__name__, "model_qualified": False})
            ref = getattr(exc, "source_reference", None)
            if ref:
                raw, evidence = load_source_response(RevisionRepository(base_dir), ref)
                rows[-1].update(reference=ref, raw_bytes=len(raw), raw_sha256=evidence["raw_sha256"],
                                http_status=evidence["http_status"], capture_error=evidence["error"])
        rows[-1]["seconds"] = round(time.monotonic() - started, 3)
        save()
        return value

    save()
    season = current_season().split("-")[0]
    for code in ("EPL", "La_liga", "Serie_A", "Bundesliga", "Ligue_1"):
        collect("understat", f"https://understat.com/getLeagueData/{code}/{season}", f"{code}:{season}")
    data = collect("sofascore", "https://api.sofascore.com/api/v1/team/42/events/last/0",
                   "team:42:events:last:0")
    event = next((row for row in (data or {}).get("events", [])
                  if (row.get("status") or {}).get("type") == "finished"
                  and 42 in ((row.get("homeTeam") or {}).get("id"),
                             (row.get("awayTeam") or {}).get("id"))), None)
    if event and isinstance(event.get("id"), int):
        event_id = event["id"]
        for kind in ("statistics", "lineups"):
            collect("sofascore", f"https://api.sofascore.com/api/v1/event/{event_id}/{kind}",
                    f"event:{event_id}:{kind}")
    report.update(status="CAPTURE_AUDIT_COMPLETE",
                  finished_at=datetime.now(timezone.utc).isoformat(),
                  captured=sum(row["status"] == "CAPTURED" for row in rows),
                  failed=sum(row["status"] == "FETCH_FAILED" for row in rows))
    save()
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-dir", type=Path, default=ROOT)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(audit(args.base_dir, args.output), ensure_ascii=False))
