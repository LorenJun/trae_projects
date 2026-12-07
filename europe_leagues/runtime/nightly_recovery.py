"""Fixed nightly inventories and bounded recovery; no prediction or remote I/O."""
import json
from datetime import datetime
from pathlib import Path

from storage._jsonio import atomic_write_json, json_transaction
from storage.revisions import RevisionRepository, digest


class NightlyRecovery:
    TERMINAL = frozenset(("ACCEPTED", "DELIVERED", "UNKNOWN", "CANCELLED", "FAILED"))

    def __init__(self, base_dir):
        self.base_dir = Path(base_dir)
        self.path = self.base_dir / "runtime/nightly_recovery.json"

    def read(self):
        if not self.path.exists():
            return {}
        state = json.loads(self.path.read_text(encoding="utf-8"))
        if not isinstance(state, dict):
            raise ValueError("nightly_recovery_state_invalid")
        return state

    def register(self, start, end, matches, webhook, *, legacy=False):
        cycle = digest([end.isoformat(), digest(webhook)])
        with json_transaction(self.path):
            state = self.read()
            batch = state.setdefault(cycle, {
                "start": start.isoformat(), "end": end.isoformat(),
                "channel_hash": digest(webhook), "matches": {},
                "legacy_reconciled": not legacy,
            })
            lo, hi = datetime.fromisoformat(batch["start"]), datetime.fromisoformat(batch["end"])
            for match in matches:
                if not lo <= match["kickoff"] < hi:
                    continue
                key = digest([match["match_id"], match["kickoff"].isoformat(),
                              match["league"], match["home_team"], match["away_team"]])
                batch["matches"].setdefault(key, {
                    "match": {k: v.isoformat() if k == "kickoff" else v
                              for k, v in match.items()},
                    "status": "PENDING", "attempts": 0,
                })
            atomic_write_json(self.path, state)
        return cycle

    def update(self, cycle, key, **fields):
        with json_transaction(self.path):
            state = self.read()
            state[cycle]["matches"][key].update(fields)
            atomic_write_json(self.path, state)

    def claim(self, cycle, key, clock):
        """Persist budget before work; interrupted RUNNING consumes one attempt."""
        slot = clock.replace(minute=clock.minute // 10 * 10, second=0, microsecond=0).isoformat()
        with json_transaction(self.path):
            state = self.read()
            entry = state[cycle]["matches"][key]
            if entry["status"] in self.TERMINAL or entry.get("slot") == slot:
                return False
            if entry["attempts"] >= 3:
                entry.update(status="CANCELLED", error="nightly_retry_budget_exhausted")
                atomic_write_json(self.path, state)
                return False
            entry.update(status="RUNNING", attempts=entry["attempts"] + 1, slot=slot)
            atomic_write_json(self.path, state)
            return True

    def release_wait(self, cycle, key, *, error):
        """A lease/dependency wait launches no work; retain slot and restore its claim."""
        with json_transaction(self.path):
            state = self.read()
            entry = state[cycle]["matches"][key]
            if entry["status"] == "RUNNING":
                entry.update(status="PENDING", attempts=max(0, entry["attempts"] - 1),
                             error=error)
                atomic_write_json(self.path, state)

    def candidates(self, webhook, clock, upcoming):
        from runtime.prematch_delivery import PrematchDeliveries
        deliveries = PrematchDeliveries(self.base_dir, "nightly")
        checkpoints = deliveries.read()
        identities = {(m["match_id"], m["kickoff"].isoformat(), m["league"],
                       m["home_team"], m["away_team"]): m for m in upcoming}
        output = []
        for cycle, batch in self.read().items():
            if batch["channel_hash"] != digest(webhook):
                continue
            if not batch.get("legacy_reconciled", True):
                continue
            for key, entry in batch["matches"].items():
                if entry["status"] in self.TERMINAL:
                    continue
                match = entry["match"]
                delivery_key = digest([match["match_id"], match["kickoff"], digest(webhook)])
                checkpoint = checkpoints.get(delivery_key)
                if checkpoint and checkpoint["channel_hash"] == digest(webhook) and all(
                        checkpoint["match"].get(k) == match.get(k) for k in (
                            "match_id", "kickoff", "league", "home_team", "away_team",
                            "external_match_id", "fixture_id")):
                    status = checkpoint["card"]["status"]
                    outbox = checkpoint["card"].get("outbox_id")
                    # Remote acceptance can be committed before the compact
                    # checkpoint. Read that receipt even after kickoff.
                    if status not in deliveries.TERMINAL and outbox:
                        records = RevisionRepository(self.base_dir)
                        rows = records._read_rows(
                            "SELECT status,payload FROM outbox WHERE id=?", (outbox,))
                        if rows and rows[0][0] in ("ACCEPTED", "DELIVERED", "UNKNOWN"):
                            request = records.history("delivery_request", outbox)
                            events = records.history("delivery_event", outbox)
                            payload = json.loads(rows[0][1])
                            if (not request or not events or
                                    payload.get("channel") != "feishu_webhook:" + digest(webhook) or
                                    digest(payload) != digest(request[-1]["payload"]) or
                                    events[-1]["payload"].get("status") != rows[0][0]):
                                raise ValueError("nightly_delivery_receipt_conflict")
                            status = rows[0][0]
                    if status in ("ACCEPTED", "DELIVERED", "UNKNOWN"):
                        deliveries.load_data(checkpoint)
                        deliveries.update(delivery_key, "card", status=status)
                        self.update(cycle, key, status=status, outbox_id=outbox)
                        continue
                identity = tuple(match[k] for k in (
                    "match_id", "kickoff", "league", "home_team", "away_team"))
                current = identities.get(identity)
                native_changed = current is not None and any(
                    match.get(k) and match.get(k) != current.get(k)
                    for k in ("external_match_id", "fixture_id"))
                kickoff = datetime.fromisoformat(match["kickoff"])
                if (clock >= datetime.fromisoformat(batch["end"]) or kickoff <= clock
                        or current is None or native_changed):
                    self.update(cycle, key, status="CANCELLED", error="schedule_changed_or_started")
                    continue
                output.append((cycle, key, {**match, "kickoff": kickoff}))
        return sorted(output, key=lambda item: item[2]["kickoff"])

    def bootstrap_legacy(self, webhook, clock, upcoming, cutoff_hour, grace_minutes):
        """Recover only an evidenced old nightly batch; never infer sends from logs."""
        from datetime import timedelta
        records = RevisionRepository(self.base_dir)
        rows = records._read_rows(
            "SELECT DISTINCT entity FROM revisions WHERE kind='scheduler_batch' AND recorded_at>=?",
            ((clock - timedelta(days=1)).isoformat(),))
        batches = []
        for (entity,) in rows:
            payload = records.history("scheduler_batch", entity)[-1]["payload"]
            if payload.get("mode") != "nightly":
                continue
            start = datetime.fromisoformat(payload["as_of"])
            end = start.replace(hour=cutoff_hour, minute=0, second=0, microsecond=0)
            if end <= start:
                end += timedelta(days=1)
            if start <= clock < end:
                batches.append((start, end))
        if not batches:
            return
        start, end = min(batches)
        cycle = digest([end.isoformat(), digest(webhook)])
        existing = self.read().get(cycle)
        if existing and existing.get("legacy_reconciled", True):
            return
        cycle = self.register(start - timedelta(minutes=grace_minutes), end, upcoming, webhook, legacy=True)
        # Legacy requests may have been accepted before the compact checkpoint
        # existed. The durable queue is authoritative, including SENDING/UNKNOWN.
        requests = records._read_rows(
            "SELECT id,status,payload FROM outbox WHERE status IN "
            "('ACCEPTED','DELIVERED','UNKNOWN','SENDING')") if records._read_rows(
                "SELECT name FROM sqlite_master WHERE type='table' AND name='outbox'") else []
        for outbox, status, text in requests:
            payload = json.loads(text)
            if payload.get("channel") != "feishu_webhook:" + digest(webhook):
                continue
            if not str(payload.get("metadata", {}).get("league_name", "")).startswith("赛前提前·"):
                continue
            history = records.history("delivery_request", outbox)
            if not history or digest(history[-1]["payload"]) != digest(payload):
                raise ValueError("nightly_legacy_delivery_conflict")
            if status in ("ACCEPTED", "DELIVERED", "UNKNOWN"):
                events = records.history("delivery_event", outbox)
                if not events or events[-1]["payload"].get("status") != status:
                    raise ValueError("nightly_legacy_receipt_missing")
            for member in payload.get("members", []):
                envelope = member.get("candidate_envelope")
                if envelope is None and member.get("record_id"):
                    publication = records.get(member["record_id"]) or {}
                    envelope = publication.get("envelope")
                if not isinstance(envelope, dict):
                    continue
                for key, entry in self.read()[cycle]["matches"].items():
                    match = entry["match"]
                    if all(envelope.get(k) == match.get(k) for k in (
                            "home_team", "away_team", "match_date", "match_time")) and (
                            envelope.get("league_code") == match["league"]) and (
                            not match.get("external_match_id") or
                            str(envelope.get("match_id")) == str(match["external_match_id"])):
                        self.update(cycle, key, status="UNKNOWN" if status == "SENDING" else status,
                                    outbox_id=outbox, legacy_receipt=True)
        with json_transaction(self.path):
            state = self.read()
            state[cycle]["legacy_reconciled"] = True
            atomic_write_json(self.path, state)
