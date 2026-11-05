"""一次性可恢复全量官网历史采集；原文散列、固定队列、失败分母均保留。"""
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import gzip
import hashlib
import json
from pathlib import Path
import sys
import threading
import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from domain.fotmob_history import LEAGUES, VERSION, fixtures, league_url, match


def dump(path, value):
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, allow_nan=False, indent=2))
    temporary.replace(path)


def run(output, seasons, workers=2):
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    raw_dir = output / "raw"
    raw_dir.mkdir(exist_ok=True)
    queue_path = output / "queue.json"
    stop = threading.Event()
    clients = threading.local()

    def fetch(url, name):
        if stop.is_set():
            raise ValueError("fotmob_batch_access_blocked")
        if not hasattr(clients, "session"):
            clients.session = requests.Session()
        response = clients.session.get(url, timeout=30)
        now = datetime.now(timezone.utc).isoformat()
        body = response.content
        path = raw_dir / (name + "." + hashlib.sha256(body).hexdigest()[:12] + ".html.gz")
        path.write_bytes(gzip.compress(body, mtime=0))
        metadata = {"url": url, "final_url": response.url, "http_status": response.status_code,
                    "captured_at": now, "raw_file": str(path.relative_to(output)),
                    "sha256": hashlib.sha256(body).hexdigest(), "bytes": len(body)}
        dump(raw_dir / (name + ".metadata.json"), metadata)
        if response.status_code in (401, 403, 429):
            stop.set()
        if response.status_code != 200:
            error = ValueError("fotmob_http_" + str(response.status_code))
            error.metadata = metadata
            raise error
        if response.url != url:
            error = ValueError("fotmob_unexpected_redirect")
            error.metadata = metadata
            raise error
        return body, metadata

    if queue_path.exists():
        queue = json.loads(queue_path.read_text())
        if queue["seasons"] != seasons or queue["parser_version"] != VERSION:
            raise ValueError("fotmob_resume_queue_conflict")
    else:
        queue = {"parser_version": VERSION, "seasons": seasons, "leagues": [], "targets": []}
        for league in LEAGUES:
            for season in seasons:
                name = f"league_{league}_{season}"
                prior = raw_dir / (name + ".metadata.json")
                if prior.exists():
                    metadata = json.loads(prior.read_text())
                    raw = gzip.decompress((output / metadata["raw_file"]).read_bytes())
                    if (metadata["http_status"] != 200
                            or hashlib.sha256(raw).hexdigest() != metadata["sha256"]):
                        raise ValueError("fotmob_inventory_resume_invalid")
                else:
                    raw, metadata = fetch(league_url(league, season), name)
                rows = fixtures(raw, league, season)
                queue["leagues"].append({"league": league, "season": season,
                                        "source": metadata, "fixtures": rows})
                queue["targets"].extend(row for row in rows if row["status"] == "finished")
                print(json.dumps({"event": "league_inventory", "league": league, "season": season,
                                  "listed": len(rows), "finished": sum(r["status"] == "finished" for r in rows)}),
                      flush=True)
        if len({row["native_event_id"] for row in queue["targets"]}) != len(queue["targets"]):
            raise ValueError("fotmob_cross_season_event_duplicate")
        dump(queue_path, queue)
    results_path = output / "results.json"
    results = json.loads(results_path.read_text()) if results_path.exists() else {}
    for row in queue["targets"]:
        event = row["native_event_id"]
        cached = raw_dir / ("match_" + event + ".metadata.json")
        if event not in results and cached.exists():
            metadata = json.loads(cached.read_text())
            raw = gzip.decompress((output / metadata["raw_file"]).read_bytes())
            if metadata["http_status"] == 200 and hashlib.sha256(raw).hexdigest() == metadata["sha256"]:
                try:
                    results[event] = {"status": "complete", "fact": match(raw, row), "source": metadata}
                except (ValueError, KeyError, TypeError):
                    pass
    # Resumption independently re-reads bytes and parses the actual response.
    for event, item in list(results.items()):
        if item["status"] != "complete":
            continue
        raw = gzip.decompress((output / item["source"]["raw_file"]).read_bytes())
        if hashlib.sha256(raw).hexdigest() != item["source"]["sha256"]:
            raise ValueError("fotmob_resume_raw_hash_conflict:" + event)
        expected = next(row for row in queue["targets"] if row["native_event_id"] == event)
        if match(raw, expected) != item["fact"]:
            raise ValueError("fotmob_resume_fact_conflict:" + event)

    def capture(row):
        metadata = None
        attempts = []
        try:
            try:
                raw, metadata = fetch(row["url"], "match_" + row["native_event_id"])
            except (requests.ConnectionError, requests.Timeout) as exc:
                attempts.append({"error": str(exc), "observed_at": datetime.now(timezone.utc).isoformat(),
                                 "status": "transport_failed", "source": None})
                # 仅传输故障允许一次重试；HTTP访问拒绝和解析问题不进入此分支。
                raw, metadata = fetch(row["url"], "match_" + row["native_event_id"])
            return {"status": "complete", "fact": match(raw, row), "source": metadata,
                    "attempts": attempts}
        except Exception as exc:
            reason = str(exc)
            return {"status": ("xg_missing" if reason == "fotmob_published_xg_missing" else
                               "identity_conflict" if "conflict" in reason else "fetch_failed"),
                    "error": reason, "source": getattr(exc, "metadata", metadata),
                    "expected": row, "attempts": attempts, "four_checks": {
                        "match_id_and_sides": {"frozen_league_inventory": "verified",
                                               "match_page": "unavailable" if metadata is None else "checked_or_failed"},
                        "status_change": {"original": row["status"], "latest": "unverified" if metadata is None else "checked_or_failed"},
                        "time_change": {"original_utc": row["kickoff"], "latest": "unverified" if metadata is None else "checked_or_failed"},
                        "layout": {"path": "NEXT_DATA/Periods/All/expected_goals",
                                   "latest": "unavailable" if metadata is None else "checked_or_failed"}}}

    pending = sorted([row for row in queue["targets"]
                      if results.get(row["native_event_id"], {}).get("status") != "complete"],
                     key=lambda row: (-int(row["native_season"]), row["league"], row["kickoff"]))
    with ThreadPoolExecutor(max_workers=workers) as executor:
        futures = {executor.submit(capture, row): row for row in pending}
        for future in as_completed(futures):
            row = futures[future]
            result = future.result()
            if row["native_event_id"] in results:
                previous = results[row["native_event_id"]]
                result["previous_attempts"] = previous.get("previous_attempts", []) + [previous]
            results[row["native_event_id"]] = result
            dump(results_path, results)
            if len(results) % 10 == 0 or result["status"] != "complete":
                print(json.dumps({"event": "capture_progress", "done": len(results),
                                  "total": len(queue["targets"]),
                                  "complete": sum(r["status"] == "complete" for r in results.values()),
                                  "latest": row["native_event_id"], "status": result["status"],
                                  "error": result.get("error")}), flush=True)
            if stop.is_set():
                for other in futures:
                    other.cancel()
                break
    dump(results_path, results)
    return audit(output)


def audit(output):
    output = Path(output)
    queue = json.loads((output / "queue.json").read_text())
    results = json.loads((output / "results.json").read_text())
    verified, counts = [], []
    for item in queue["leagues"]:
        raw = gzip.decompress((output / item["source"]["raw_file"]).read_bytes())
        if hashlib.sha256(raw).hexdigest() != item["source"]["sha256"]:
            raise ValueError("fotmob_league_raw_hash_conflict")
        if fixtures(raw, item["league"], item["season"]) != item["fixtures"]:
            raise ValueError("fotmob_league_inventory_recomputation_conflict")
        counter = {"league": item["league"], "season": item["season"],
                   "listed": len(item["fixtures"]), "finished": 0, "complete": 0,
                   "awarded": 0, "cancelled": 0, "scheduled": 0,
                   "fetch_failed": 0, "xg_missing": 0, "identity_conflict": 0, "pending": 0}
        for row in item["fixtures"]:
            counter[row["status"]] += 1
            if row["status"] != "finished":
                continue
            result = results.get(row["native_event_id"])
            if result is None:
                counter["pending"] += 1
                continue
            if result["status"] != "complete":
                counter[result["status"]] += 1
                continue
            raw = gzip.decompress((output / result["source"]["raw_file"]).read_bytes())
            if (hashlib.sha256(raw).hexdigest() != result["source"]["sha256"]
                    or len(raw) != result["source"]["bytes"]
                    or result["source"]["http_status"] != 200
                    or result["source"]["url"] != row["url"]):
                raise ValueError("fotmob_match_raw_hash_conflict")
            fact = match(raw, row)
            if fact != result["fact"]:
                raise ValueError("fotmob_fact_recomputation_conflict")
            verified.append({**fact, "source": result["source"]})
            counter["complete"] += 1
        counts.append(counter)
    report = {"parser_version": VERSION, "audit_at": datetime.now(timezone.utc).isoformat(),
              "finished": len(queue["targets"]), "complete": len(verified),
              "full_coverage": len(verified) == len(queue["targets"]), "leagues": counts,
              "failures": [r for r in results.values() if r["status"] != "complete"],
              "historical_availability_backdated": False, "production_activation": False,
              "recovered_capture_failures": sum(r["status"] == "complete" and bool(r.get("previous_attempts"))
                                               for r in results.values()),
              "transport_retry_events": sum(len(r.get("attempts", [])) for r in results.values()),
              "shot_sum_discrepancies": sum(any(abs(r["xg"][s] - r["shot_xg_sum_diagnostic"][s]) > .015
                                              for s in ("home", "away")) for r in verified)}
    dump(output / "facts.json", verified)
    dump(output / "audit.json", report)
    print(json.dumps(report, ensure_ascii=False), flush=True)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--seasons", nargs="+", default=["2024", "2025", "2026"])
    parser.add_argument("--workers", type=int, choices=(1, 2, 3, 4), default=2)
    parser.add_argument("--audit-only", action="store_true")
    args = parser.parse_args()
    if args.audit_only:
        audit(args.output)
    else:
        run(args.output, args.seasons, args.workers)
