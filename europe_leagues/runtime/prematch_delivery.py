"""Durable independent card/image checkpoints; contains references, never credentials."""
import json
from datetime import datetime, timezone
from pathlib import Path

from storage._jsonio import atomic_write_json, json_transaction
from storage.revisions import digest


class PrematchDeliveries:
    TERMINAL = frozenset(("ACCEPTED", "DELIVERED", "UNKNOWN", "CANCELLED"))

    def __init__(self, base_dir, namespace="prematch"):
        if namespace not in ("prematch", "nightly"):
            raise ValueError("delivery_namespace_invalid")
        self.path = Path(base_dir) / "runtime" / (namespace + "_deliveries.json")
        self.objects = self.path.parent / (namespace + "_delivery_objects")

    def read(self):
        with json_transaction(self.path):
            state = self._read()
            migrated = False
            for entry in state.values():
                if "data" in entry:
                    reference = self.store_data(entry["data"])
                    # Verify preserved content before removing the inline copy.
                    self.load_data({"data_ref": reference})
                    entry["data_ref"] = reference
                    del entry["data"]
                    migrated = True
            if migrated:
                atomic_write_json(self.path, state)
            return state

    def _read(self):
        if not self.path.exists():
            return {}
        value = json.loads(self.path.read_text(encoding="utf-8"))
        if not isinstance(value, dict):
            raise ValueError("prematch_delivery_state_invalid")
        return value

    def store_data(self, data):
        reference = digest(data)
        path = self.objects / (reference + ".json")
        if not path.exists():
            atomic_write_json(path, data)
        self.load_data({"data_ref": reference})
        return reference

    def load_data(self, entry):
        reference = entry["data_ref"]
        if (not isinstance(reference, str) or len(reference) != 64
                or any(c not in "0123456789abcdef" for c in reference)):
            raise ValueError("prematch_delivery_reference_invalid")
        data = json.loads((self.objects / (reference + ".json")).read_text(encoding="utf-8"))
        if digest(data) != reference:
            raise ValueError("prematch_delivery_data_hash_conflict")
        return data

    def pending(self, webhook):
        return [(key, entry, [k for k in ("card", "screenshot")
                             if entry[k]["status"] not in self.TERMINAL])
                for key, entry in self.read().items()
                if entry["channel_hash"] == digest(webhook)
                and any(entry[k]["status"] not in self.TERMINAL for k in ("card", "screenshot"))]

    def register(self, match, data, webhook):
        key = digest([match["match_id"], match["kickoff"].isoformat(), digest(webhook)])
        with json_transaction(self.path):
            state = self.read()
            state.setdefault(key, {
                "match": {k: (v.isoformat() if k == "kickoff" else v)
                          for k, v in match.items()},
                "data_ref": self.store_data(data), "channel_hash": digest(webhook),
                "card": {"status": "PENDING", "attempts": 0},
                "screenshot": {"status": "PENDING", "attempts": 0},
            })
            atomic_write_json(self.path, state)
        return key

    def update(self, key, kind, **fields):
        with json_transaction(self.path):
            state = self.read()
            state[key][kind].update(fields)
            atomic_write_json(self.path, state)

    def claimed_matches(self, upcoming, webhook):
        identities = {m["match_id"]: m["kickoff"].isoformat() for m in upcoming}
        with json_transaction(self.path):
            return {entry["match"]["match_id"] for entry in self.read().values()
                    if entry["channel_hash"] == digest(webhook)
                    and identities.get(entry["match"]["match_id"]) == entry["match"]["kickoff"]}

    def card_checkpoints(self, upcoming, webhook):
        """精确匹配比赛、开球与目的地；旧state或截图成功不证明卡片交付。"""
        identities = {m["match_id"]: m["kickoff"].isoformat() for m in upcoming}
        return {entry["match"]["match_id"]: entry for entry in self.read().values()
                if entry["channel_hash"] == digest(webhook)
                and identities.get(entry["match"]["match_id"]) == entry["match"]["kickoff"]
                and entry["card"]["status"] in ("ACCEPTED", "DELIVERED", "UNKNOWN")}

    def attempt(self, key, kind, sender):
        if kind not in ("card", "screenshot"):
            raise ValueError("prematch_delivery_channel_invalid")
        # Serialize the whole attempt independently per channel, including remote
        # I/O; callbacks only take the compact index lock. Recovery retains outbox.
        with json_transaction(self.objects / (key + "." + kind)):
            return self._attempt(key, kind, sender)

    def _attempt(self, key, kind, sender):
        entry = self.read()[key]
        previous = entry[kind]
        status = previous["status"]
        if status in self.TERMINAL:
            return {**previous, "attempted_delivery": False}
        if previous["attempts"] >= 3 and status not in ("SENDING", "BUSY"):
            self.update(key, kind, status="CANCELLED", error="preparation_retry_budget_exhausted")
            return {**self.read()[key][kind], "attempted_delivery": False}
        entry["data"] = self.load_data(entry)
        # Preserve the exact outbox before remote I/O. Crash recovery reuses it.
        self.update(key, kind, attempts=previous["attempts"] + 1)
        def prepared(outbox):
            self.update(key, kind, status="SENDING", outbox_id=outbox)
        try:
            outcome = sender(entry, on_prepared=prepared,
                             resume_outbox_id=previous.get("outbox_id"), return_outcome=True)
            if not isinstance(outcome, dict):
                outcome = {"status": "ACCEPTED" if outcome else "RETRYABLE"}
        except Exception as exc:
            # Rendering failures occur before send; any prepared outbox stays pinned.
            outcome = {"status": "RETRYABLE", "error": type(exc).__name__}
        outcome.setdefault("received_at", datetime.now(timezone.utc).isoformat())
        self.update(key, kind, **outcome)
        return {**outcome, "attempted_delivery": True}
