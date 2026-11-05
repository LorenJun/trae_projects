"""Append-only pre-kickoff freeze of the prematch snapshot (lineups, injuries, three markets).

The live snapshot file is overwritten on every capture, so the T-1h state is lost
once the closing or post-match refetch lands. This archive keeps each fresh
pre-kickoff observation by content hash. It is review/ledger evidence only and must
not be read back as a pre-match feature.
"""
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
from typing import Dict, Optional

FREEZE_DIR = Path(".okooo-scraper/runtime/prematch_freeze")
PROB_KEYS = ("final_probabilities", "probabilities")


def _parse(value: str, tz) -> Optional[datetime]:
    try:
        t = datetime.fromisoformat(str(value))
    except ValueError:
        return None
    return t if t.tzinfo else t.replace(tzinfo=tz)


def locate_fresh_snapshot(base_dir: Path, match: Dict, since: datetime) -> Optional[Path]:
    """Snapshot of this fixture captured at or after ``since`` (this run), else None."""
    root = Path(base_dir)/".okooo-scraper/snapshots"
    name = f"{match['home_team']}vs{match['away_team']}.json"
    for path in (root/match["league"]/name, root/"runtime_only"/match["league"]/name):
        if not path.is_file():
            continue
        data = json.loads(path.read_text(encoding="utf-8"))
        captured = _parse(data.get("captured_at", ""), since.tzinfo)
        if data.get("match_date") == match["match_date"] and captured and captured >= since:
            return path
    return None


def freeze_prematch(base_dir: Path, match: Dict, outcome_status: str, outcome_reason: str,
                    data: Optional[Dict], since: datetime) -> Optional[Path]:
    path = locate_fresh_snapshot(base_dir, match, since)
    if path is None:
        return None
    raw = path.read_bytes()
    snapshot = json.loads(raw)
    kickoff = match["kickoff"]
    captured = _parse(snapshot["captured_at"], kickoff.tzinfo)
    if captured >= kickoff:
        return None
    sha = hashlib.sha256(raw).hexdigest()
    out = Path(base_dir)/FREEZE_DIR/match["match_date"]/f"{match['match_id']}__{sha[:16]}.json"
    if out.exists():
        return out
    probs = next((data[k] for k in PROB_KEYS if isinstance(data, dict) and data.get(k)), None)
    record = {"experiment_class": "LIVE_FROZEN", "usage": "postmatch_review_and_ledger_only",
              "match": {k: (v.isoformat() if isinstance(v, datetime) else v) for k, v in match.items()},
              "frozen_at": datetime.now(kickoff.tzinfo).isoformat(),
              "snapshot_captured_at": captured.isoformat(), "kickoff": kickoff.isoformat(),
              "snapshot_source": str(path), "snapshot_sha256": sha,
              "prediction_status": outcome_status, "prediction_reason": outcome_reason,
              "probabilities": probs, "snapshot": snapshot}
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".tmp")
    tmp.write_text(json.dumps(record, ensure_ascii=False, sort_keys=True), encoding="utf-8")
    os.replace(tmp, out)
    return out
