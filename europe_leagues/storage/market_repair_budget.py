"""Durable acquisition claims in the existing immutable evidence ledger."""
from datetime import datetime, timedelta, timezone
import json
from uuid import uuid4

from domain.prediction_evidence import parse_time
from storage.revisions import RevisionRepository, digest


class MarketRepairLimit(ValueError):
    """A local budget decision, not a transport failure."""


class MarketRepairBudget:
    """Commit claims before I/O; a crashed worker cannot restore its allowance."""
    KIND = "market_repair_budget"
    MAX_REFRESHES = 2
    MARKETS = ("欧赔", "亚值", "大小球")

    def __init__(self, base_dir, binding, *, run_id=None, clock=None):
        self.repository = RevisionRepository(base_dir)
        self.run_id = str(run_id or uuid4().hex)
        self.binding = digest(binding)
        self.clock = clock or (lambda: datetime.now(timezone.utc))
        self.kickoff = parse_time(binding.get("kickoff"))
        with self.repository.transaction() as connection:
            state = self._load(connection)
            if state is None:
                state = {"binding": self.binding, "kickoff": binding.get("kickoff"),
                         "refreshes": 0, "attempts": {}, "repair_deadline": None,
                         "stop": "", "inflight": {}, "created_at": self.clock().isoformat()}
                self._save(connection, state)
            elif state["binding"] != self.binding:
                raise ValueError("pilot_budget_identity_conflict")

    def _load(self, connection):
        row = connection.execute(
            "SELECT payload FROM revisions WHERE kind=? AND entity=? "
            "ORDER BY revision DESC LIMIT 1", (self.KIND, self.run_id)).fetchone()
        return json.loads(row[0]) if row else None

    def _save(self, connection, state):
        self.repository.append_in_transaction(connection, self.KIND, self.run_id, state)

    def state(self):
        rows = self.repository._read_rows(
            "SELECT payload FROM revisions WHERE kind=? AND entity=? "
            "ORDER BY revision DESC LIMIT 1", (self.KIND, self.run_id))
        return json.loads(rows[0][0])

    def save_completed_capture(self, snapshot, realtime):
        """Bind an acquired three-market input to this attempt, never a prediction."""
        from domain.market_quality import assess_full_real_market
        captured = parse_time((snapshot or {}).get("captured_at"))
        now = self.clock()
        if (not assess_full_real_market(snapshot)["passed"]
                or snapshot.get("identity_verified") is not True
                or not (realtime.get("okooo") or {}).get("refreshed")
                or captured is None or self.kickoff is None or not captured <= now < self.kickoff
                or self.state()["stop"]):
            return
        payload = {"binding": self.binding, "snapshot": snapshot, "realtime": realtime,
                   "saved_at": now.isoformat()}
        self.repository.append("completed_market_capture", self.run_id, payload,
                               idempotency_key=digest(payload))

    def completed_capture(self):
        """Same checkpoint only; stale/changed/blocked inputs go through fresh capture."""
        from domain.market_quality import assess_full_real_market
        rows = self.repository.history("completed_market_capture", self.run_id)
        if not rows:
            return None
        payload = rows[-1]["payload"]
        snapshot, realtime = payload["snapshot"], payload["realtime"]
        captured, saved, now = (parse_time(snapshot.get("captured_at")),
                                parse_time(payload.get("saved_at")), self.clock())
        if (payload["binding"] != self.binding or self.state()["stop"]
                or captured is None or saved is None or self.kickoff is None
                or not captured <= saved <= now < self.kickoff - timedelta(seconds=60)
                or (now - captured).total_seconds() > 600
                or snapshot.get("identity_verified") is not True
                or not (realtime.get("okooo") or {}).get("refreshed")
                or not assess_full_real_market(snapshot)["passed"]):
            return None
        return snapshot, realtime

    def _remaining(self, state):
        if state["stop"]:
            raise ValueError(state["stop"])
        if self.kickoff is None:
            raise ValueError("pilot_missing_kickoff")
        now = self.clock()
        remaining = (self.kickoff - timedelta(seconds=60) - now).total_seconds()
        if remaining <= 0:
            raise MarketRepairLimit("pilot_kickoff_deadline")
        deadline = parse_time(state["repair_deadline"])
        if deadline:
            repair = (deadline - now).total_seconds()
            if repair <= 0:
                raise MarketRepairLimit("pilot_elapsed_deadline")
            remaining = min(remaining, repair)
        return remaining

    def check(self):
        """Return remaining seconds for transport timeouts as well as node checks."""
        return self._remaining(self.state())

    def start_repair(self):
        with self.repository.transaction() as connection:
            state = self._load(connection)
            self._remaining(state)
            if not state["repair_deadline"]:
                state["repair_deadline"] = (
                    self.clock() + timedelta(seconds=120)).isoformat()
                self._save(connection, state)

    def claim(self, market):
        with self.repository.transaction() as connection:
            state = self._load(connection)
            self._remaining(state)
            if market == "refresh":
                if state.get("inflight"):
                    raise MarketRepairLimit("pilot_market_repair_in_progress")
                if state["refreshes"] >= self.MAX_REFRESHES:
                    raise MarketRepairLimit("pilot_refresh_budget_exhausted")
                state["refreshes"] += 1
            elif market in self.MARKETS:
                if state["attempts"].get(market):
                    raise MarketRepairLimit("pilot_market_repair_in_progress" if state.get(
                        "inflight", {}).get(market) else "pilot_market_budget_exhausted")
                state["attempts"][market] = 1
                state.setdefault("inflight", {})[market] = True
            else:
                raise ValueError("pilot_unknown_market")
            self._save(connection, state)

    def finish(self, market):
        with self.repository.transaction() as connection:
            state = self._load(connection)
            state.setdefault("inflight", {}).pop(market, None)
            self._save(connection, state)

    def stop(self, reason):
        with self.repository.transaction() as connection:
            state = self._load(connection)
            if not state["stop"]:
                state["stop"] = str(reason)
                self._save(connection, state)
