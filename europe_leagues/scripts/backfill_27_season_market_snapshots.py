#!/usr/bin/env python3
"""Backfill real market snapshots for completed 2026-27 five-league matches."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from domain.market_review import build_market_review_snapshot  # noqa: E402
from domain.review_learning import PredictionReviewLearningService  # noqa: E402
from result_manager import ResultManager  # noqa: E402


LEAGUES = ("premier_league", "la_liga", "serie_a", "bundesliga", "ligue_1")
LEAGUE_CN = {
    "premier_league": "英超",
    "la_liga": "西甲",
    "serie_a": "意甲",
    "bundesliga": "德甲",
    "ligue_1": "法甲",
}


def _safe_float(value: Any) -> Optional[float]:
    try:
        if value is None:
            return None
        text = str(value).strip()
        if not text:
            return None
        return float(text)
    except Exception:
        return None


def _has_three_way(block: Any) -> bool:
    if not isinstance(block, dict):
        return False
    return all(_safe_float(block.get(key)) is not None for key in ("home", "draw", "away"))


def _has_complete_change_snapshot(snapshot: Dict[str, Any]) -> bool:
    """Require true change data, not final-only compact odds."""
    if not isinstance(snapshot, dict) or not snapshot.get("available"):
        return False
    euro = snapshot.get("euro") if isinstance(snapshot.get("euro"), dict) else {}
    asian = snapshot.get("asian") if isinstance(snapshot.get("asian"), dict) else {}
    totals = snapshot.get("totals") if isinstance(snapshot.get("totals"), dict) else {}
    asian_initial = asian.get("initial") if isinstance(asian.get("initial"), dict) else {}
    asian_final = asian.get("final") if isinstance(asian.get("final"), dict) else {}
    totals_initial = totals.get("initial") if isinstance(totals.get("initial"), dict) else {}
    totals_final = totals.get("final") if isinstance(totals.get("final"), dict) else {}
    return bool(
        _has_three_way(euro.get("initial"))
        and _has_three_way(euro.get("final"))
        and _safe_float(asian_initial.get("handicap_value")) is not None
        and _safe_float(asian_final.get("handicap_value")) is not None
        and _safe_float(totals_initial.get("line")) is not None
        and _safe_float(totals_final.get("line")) is not None
    )


def _market_payload_from_archive(entry: Dict[str, Any]) -> Dict[str, Any]:
    for source in (entry, entry.get("full_prediction") if isinstance(entry, dict) else None):
        if not isinstance(source, dict):
            continue
        market = source.get("market_snapshot")
        if isinstance(market, dict) and market:
            return dict(market)
    return {}


def _snapshot_dirs(base_dir: Path, league: str) -> Iterable[Path]:
    root = base_dir / ".okooo-scraper" / "snapshots"
    yield root / league
    yield root / LEAGUE_CN.get(league, league)


def _find_existing_snapshot(base_dir: Path, sample: Dict[str, Any]) -> Tuple[Optional[Path], Dict[str, Any]]:
    league = str(sample.get("league") or "").strip()
    date = str(sample.get("match_date") or "").strip()
    home = str(sample.get("home_team") or "").strip()
    away = str(sample.get("away_team") or "").strip()
    match_ids = {
        str(sample.get("match_id") or "").strip(),
        str(sample.get("external_match_id") or "").strip(),
    }
    match_ids.discard("")
    fallback_path: Optional[Path] = None
    fallback_payload: Dict[str, Any] = {}
    for snap_dir in _snapshot_dirs(base_dir, league):
        if not snap_dir.exists():
            continue
        for file_path in sorted(snap_dir.glob("*.json")):
            try:
                payload = json.loads(file_path.read_text(encoding="utf-8"))
            except Exception:
                continue
            if not isinstance(payload, dict):
                continue
            if match_ids and str(payload.get("match_id") or "").strip() in match_ids:
                return file_path, payload
            if (
                not fallback_payload
                and str(payload.get("match_date") or "").strip() == date
                and str(payload.get("home_team") or "").strip() == home
                and str(payload.get("away_team") or "").strip() == away
            ):
                fallback_path = file_path
                fallback_payload = payload
    return fallback_path, fallback_payload


def _season_samples(base_dir: Path, start_date: str, end_date: str) -> List[Dict[str, Any]]:
    manager = ResultManager(str(base_dir))
    samples = manager._build_unified_prediction_samples(days=3650)
    rows: List[Dict[str, Any]] = []
    for sample in samples.values():
        league = str(sample.get("league") or "").strip()
        date = str(sample.get("match_date") or "").strip()
        if league not in LEAGUES or not (start_date <= date <= end_date):
            continue
        if str(sample.get("actual_winner") or "").strip() not in {"home", "draw", "away"}:
            continue
        if str(sample.get("predicted_winner") or "").strip() not in {"home", "draw", "away"}:
            continue
        rows.append(sample)
    rows.sort(key=lambda item: (str(item.get("match_date") or ""), str(item.get("league") or ""), str(item.get("home_team") or "")))
    return rows


def _run_snapshot_command(sample: Dict[str, Any], args: argparse.Namespace) -> Dict[str, Any]:
    league = str(sample.get("league") or "").strip()
    cmd = [
        sys.executable,
        str(PROJECT_ROOT / "okooo_save_snapshot.py"),
        "--league",
        LEAGUE_CN.get(league, league),
        "--team1",
        str(sample.get("home_team") or ""),
        "--team2",
        str(sample.get("away_team") or ""),
        "--date",
        str(sample.get("match_date") or ""),
        "--driver",
        "local-chrome",
        "--strict-identity",
        "--overwrite",
        "--market-dwell",
        str(args.market_dwell),
        "--min-request-interval",
        str(args.min_request_interval),
    ]
    match_time = str(sample.get("match_time") or "").strip()
    if match_time:
        cmd.extend(["--time", match_time])
    if args.out_dir:
        cmd.extend(["--out-dir", str(args.out_dir)])
    started = time.time()
    proc = subprocess.run(
        cmd,
        cwd=str(PROJECT_ROOT),
        capture_output=True,
        text=True,
        timeout=args.timeout,
    )
    stdout = (proc.stdout or "").strip()
    stderr = (proc.stderr or "").strip()
    snapshot_path = ""
    for line in reversed(stdout.splitlines()):
        line = line.strip()
        if line.endswith(".json"):
            snapshot_path = line
            break
    return {
        "returncode": proc.returncode,
        "elapsed_seconds": round(time.time() - started, 2),
        "snapshot_path": snapshot_path,
        "stdout_tail": stdout.splitlines()[-5:],
        "stderr_tail": stderr.splitlines()[-8:],
        "command": cmd,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start-date", default="2026-08-01")
    parser.add_argument("--end-date", default=datetime.now().strftime("%Y-%m-%d"))
    parser.add_argument("--limit", type=int, default=0, help="0 means all missing samples")
    parser.add_argument("--sleep", type=float, default=2.0)
    parser.add_argument("--timeout", type=int, default=180)
    parser.add_argument("--market-dwell", type=float, default=5.0)
    parser.add_argument("--min-request-interval", type=float, default=3.5)
    parser.add_argument("--force", action="store_true", help="Refetch even if a complete change snapshot exists")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--refresh-review", action="store_true")
    parser.add_argument("--out-dir", type=Path, default=PROJECT_ROOT / ".okooo-scraper" / "snapshots")
    parser.add_argument("--report", type=Path, default=PROJECT_ROOT / ".okooo-scraper" / "runtime" / "backfill_27_market_snapshots_report.json")
    args = parser.parse_args()

    rows = _season_samples(PROJECT_ROOT, args.start_date, args.end_date)
    manager = ResultManager(str(PROJECT_ROOT))
    archive = manager._load_prediction_archive()
    archive_lookup = manager._archive_lookup(archive)
    pending: List[Dict[str, Any]] = []
    complete_count = 0
    partial_count = 0
    for sample in rows:
        match_id = str(sample.get("match_id") or "").strip()
        external_match_id = str(sample.get("external_match_id") or "").strip()
        archive_entry = (
            archive_lookup.get(external_match_id)
            or archive_lookup.get(match_id)
            or archive.get(match_id)
            or {}
        )
        payload = _market_payload_from_archive(
            archive_entry if isinstance(archive_entry, dict) else {}
        )
        if not payload:
            _path, payload = _find_existing_snapshot(PROJECT_ROOT, sample)
        review = build_market_review_snapshot(payload) if payload else {}
        complete = _has_complete_change_snapshot(review)
        if complete:
            complete_count += 1
        elif review.get("available"):
            partial_count += 1
        if args.force or not complete:
            pending.append(sample)
    if args.limit and args.limit > 0:
        pending = pending[: args.limit]

    report: Dict[str, Any] = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "start_date": args.start_date,
        "end_date": args.end_date,
        "total_completed_samples": len(rows),
        "existing_complete_change_snapshots": complete_count,
        "existing_partial_snapshots": partial_count,
        "selected_for_fetch": len(pending),
        "dry_run": bool(args.dry_run),
        "items": [],
    }

    if args.dry_run:
        report["items"] = [
            {
                "match_id": sample.get("match_id"),
                "league": sample.get("league"),
                "match_date": sample.get("match_date"),
                "match_time": sample.get("match_time"),
                "home_team": sample.get("home_team"),
                "away_team": sample.get("away_team"),
                "status": "pending",
            }
            for sample in pending
        ]
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return

    args.report.parent.mkdir(parents=True, exist_ok=True)
    for index, sample in enumerate(pending, start=1):
        item = {
            "match_id": sample.get("match_id"),
            "league": sample.get("league"),
            "match_date": sample.get("match_date"),
            "match_time": sample.get("match_time"),
            "home_team": sample.get("home_team"),
            "away_team": sample.get("away_team"),
            "index": index,
            "total": len(pending),
        }
        print(f"[{index}/{len(pending)}] {item['league']} {item['match_date']} {item['home_team']} vs {item['away_team']}", flush=True)
        try:
            run = _run_snapshot_command(sample, args)
            item.update(run)
            payload = {}
            if run.get("snapshot_path"):
                try:
                    payload = json.loads(Path(str(run["snapshot_path"])).read_text(encoding="utf-8"))
                except Exception:
                    payload = {}
            review = build_market_review_snapshot(payload) if payload else {}
            item["status"] = "success" if _has_complete_change_snapshot(review) else "partial_or_empty"
            item["market_review_available"] = bool(review.get("available"))
            item["complete_change_snapshot"] = bool(_has_complete_change_snapshot(review))
        except subprocess.TimeoutExpired as exc:
            item["status"] = "timeout"
            item["error"] = str(exc)
        except Exception as exc:
            item["status"] = "error"
            item["error"] = str(exc)
        report["items"].append(item)
        args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        if item["status"] in {"timeout", "error"}:
            continue
        if item["status"] == "partial_or_empty":
            # Verification or data wall: keep progress and stop before burning the IP.
            break
        if args.sleep > 0 and index < len(pending):
            time.sleep(args.sleep)

    if args.refresh_review:
        service = PredictionReviewLearningService(str(PROJECT_ROOT))
        refreshed = service.refresh_summary(days=60, sample_limit=300)
        report["review_learning"] = {
            "path": str(service.summary_path()),
            "completed_sample_count": refreshed.get("completed_sample_count"),
            "market_movement_buckets": len((refreshed.get("market_movement_outcome_review") or {}).get("overall") or {}),
        }
        args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
