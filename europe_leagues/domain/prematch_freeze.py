"""Append-only pre-kickoff freeze of the snapshot and complete decision.

The live snapshot file is overwritten on every capture, so the T-1h state is lost
once the closing or post-match refetch lands. This archive keeps each fresh
pre-kickoff observation and distinct decision by content hash. Legacy records remain
unchanged. It is review/ledger evidence only and must
not be read back as a pre-match feature.
"""
from datetime import datetime
import hashlib
import json
import os
import tempfile
from pathlib import Path
from typing import Dict, Optional
from domain.decision_record import build_decision_record, canonical_bytes

FREEZE_DIR = Path(".okooo-scraper/runtime/prematch_freeze")


def inference_snapshot(base_dir, data):
    """Resolve immutable candidate inputs; result snapshots are explicit legacy inputs."""
    payload = data or {}
    supplied = payload.get("market_snapshot")
    refs = payload.get("candidate_trial_refs") or {}
    if isinstance(supplied, dict) and refs.get("direction"):
        from domain.league_trial_delivery import receipt
        from storage.revisions import RevisionRepository
        row = receipt(RevisionRepository(base_dir), refs["direction"],
                      "league_market_inference_receipt")["payload"]
        actual = row["inputs"]["snapshot"]
        if canonical_bytes(actual) != canonical_bytes(supplied):
            raise ValueError("freeze_inference_snapshot_conflict")
        return actual, {"source": "immutable_direction_receipt", "reference": refs["direction"],
                        "inference_as_of": row["inputs"]["as_of"],
                        "target": row["calculated"]["target"]}
    return (supplied, {"source": "result_market_snapshot"}) if isinstance(supplied, dict) else (
        None, {"source": "legacy_disk_unbound"})


def identity_binding(snapshot, match, data, provenance):
    """Internal match keys and provider IDs are separate; never compare them by guessing."""
    expected_id = match.get("external_match_id") or (data or {}).get("match_id")
    target = provenance.get("target") or {}
    kickoff = _parse(target.get("kickoff") or (data or {}).get("expires_at") or
                     str(snapshot.get("match_date", "")) + "T" + str(snapshot.get("match_time", "")),
                     match["kickoff"].tzinfo)
    return {
        "provider_id": bool(expected_id) and str(snapshot.get("match_id")) == str(expected_id),
        "league": snapshot.get("league_code") == match["league"],
        "home": snapshot.get("home_team") == match["home_team"],
        "away": snapshot.get("away_team") == match["away_team"],
        "date": snapshot.get("match_date") == match["match_date"],
        "kickoff": kickoff == match["kickoff"],
        "snapshot_time": (not snapshot.get("match_time") or _parse(
            str(snapshot.get("match_date", "")) + "T" + snapshot["match_time"],
            match["kickoff"].tzinfo) == match["kickoff"]),
    }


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
    candidates = []
    for path in (root/match["league"]/name, root/"runtime_only"/match["league"]/name):
        if not path.is_file():
            continue
        data = json.loads(path.read_text(encoding="utf-8"))
        captured = _parse(data.get("captured_at", ""), since.tzinfo)
        if data.get("match_date") == match["match_date"] and captured and captured >= since:
            candidates.append((captured, path))
    return max(candidates, key=lambda item: item[0])[1] if candidates else None


def freeze_prematch(base_dir: Path, match: Dict, outcome_status: str, outcome_reason: str,
                    data: Optional[Dict], since: datetime) -> Optional[Path]:
    actual, provenance = inference_snapshot(base_dir, data)
    path = locate_fresh_snapshot(base_dir, match, since)
    if actual is None and path is None:
        return None
    if actual is not None:
        # An overwritten disk file cannot replace the actual inference input.
        raw = canonical_bytes(actual)
        snapshot = json.loads(raw)
        source = provenance["source"]
        if path is not None:
            disk_raw = path.read_bytes()
            if canonical_bytes(json.loads(disk_raw)) == raw:
                raw, source = disk_raw, str(path)
    else:
        raw = path.read_bytes()
        snapshot = json.loads(raw)
        source = str(path)
    kickoff = match["kickoff"]
    frozen_at = datetime.now(kickoff.tzinfo)
    captured = _parse(snapshot["captured_at"], kickoff.tzinfo)
    if (captured is None or not since <= captured <= frozen_at < kickoff
            or snapshot.get("match_date") != match["match_date"]):
        return None
    checks = identity_binding(snapshot, match, data, provenance)
    bound = actual is not None and all(checks.values())
    if actual is not None and not bound:
        raise ValueError("freeze_snapshot_identity_conflict:" + ",".join(k for k, v in checks.items() if not v))
    binding = {"schema": "inference_snapshot_binding_v1", "bound": bound,
               "run_started_at": since.isoformat(),
               "identity_checks": checks, "provenance": provenance,
               "snapshot_canonical_sha256": hashlib.sha256(canonical_bytes(snapshot)).hexdigest(),
               "raw_bytes_kind": "source_file" if source not in (
                   "immutable_direction_receipt", "result_market_snapshot") else "canonical_input"}
    sha = hashlib.sha256(raw).hexdigest()
    decision, decision_sha = build_decision_record(
        match, outcome_status, outcome_reason, data, snapshot_sha256=sha)
    if bound:
        decision["schema_version"] = "prematch_decision_v3"
    decision["input_binding"] = binding
    decision_sha = hashlib.sha256(canonical_bytes(decision)).hexdigest()
    out = Path(base_dir)/FREEZE_DIR/match["match_date"]/f"{match['match_id']}__{sha[:16]}__{decision_sha}.json"
    if out.exists():
        try:
            from runtime.result_sync import register_frozen_result_sync
            register_frozen_result_sync(base_dir, json.loads(out.read_text()), freeze_path=out)
        except (ValueError, KeyError, TypeError, OSError) as exc:
            import logging
            logging.getLogger(__name__).warning("冻结赛果登记待恢复 %s: %s", match["match_id"], exc)
        return out
    probs = decision["probabilities"]
    record = {"experiment_class": "LIVE_FROZEN", "usage": "postmatch_review_and_ledger_only",
              "match": {k: (v.isoformat() if isinstance(v, datetime) else v) for k, v in match.items()},
              "frozen_at": frozen_at.isoformat(),
              "snapshot_captured_at": captured.isoformat(), "kickoff": kickoff.isoformat(),
              "snapshot_source": source, "snapshot_sha256": sha, "input_binding": binding,
              "prediction_status": outcome_status, "prediction_reason": outcome_reason,
              "probabilities": probs, "snapshot": snapshot,
              "snapshot_raw_utf8": raw.decode("utf-8"),
              "schema_version": decision["schema_version"],
              "decision_sha256": decision_sha, "decision": decision}
    out.parent.mkdir(parents=True, exist_ok=True)
    # Publish without replacement: concurrent writers cannot overwrite evidence.
    fd, tmp = tempfile.mkstemp(prefix=".freeze-", suffix=".tmp", dir=out.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(canonical_bytes(record))
            stream.flush()
            os.fsync(stream.fileno())
        try:
            os.link(tmp, out)
        except FileExistsError:
            pass
    finally:
        os.unlink(tmp)
    try:
        from runtime.result_sync import register_frozen_result_sync
        register_frozen_result_sync(base_dir, record, freeze_path=out)
    except (ValueError, KeyError, TypeError, OSError) as exc:
        import logging
        logging.getLogger(__name__).warning("冻结赛果登记待恢复 %s: %s", match["match_id"], exc)
    return out
