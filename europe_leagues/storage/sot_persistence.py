"""Runtime facade for SQLite machine-SoT writes, reads and cutover state."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Mapping, Optional

from domain.market_quality import assess_full_real_market
from runtime.paths import get_default_paths
from storage._jsonio import atomic_write_json, commit_snapshot, json_transaction, safe_read_json
from storage.sot_store import SotStore, SotConflictError, canonical_json, digest, utc_now


VALID_MODES = {"shadow", "dual_write", "sqlite_primary", "json_rollback"}
DEFAULT_DATABASE = "prediction_sot_candidate.sqlite3"


@dataclass(frozen=True)
class SotRuntimeState:
    mode: str = "shadow"
    database: str = DEFAULT_DATABASE
    machine_sot: bool = False
    updated_at: str = ""
    reason: str = ""

    @property
    def writes_enabled(self) -> bool:
        return self.mode in {"dual_write", "sqlite_primary"}

    @property
    def sqlite_primary(self) -> bool:
        return self.mode == "sqlite_primary" and self.machine_sot


def _parse_time(value: Any) -> Optional[datetime]:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone(timedelta(hours=8)))


def _kickoff_at(match_date: Any, match_time: Any) -> Optional[str]:
    date_text = str(match_date or "").strip()
    time_text = str(match_time or "").strip()
    if not date_text or not time_text:
        return None
    if len(time_text) == 5:
        time_text += ":00"
    try:
        return datetime.fromisoformat(
            f"{date_text}T{time_text}+08:00"
        ).isoformat()
    except ValueError:
        return None


def _captured_at(payload: Mapping[str, Any]) -> Optional[str]:
    for key in (
        "captured_at",
        "latest_as_of",
        "as_of_time",
        "timestamp",
        "updated_at",
    ):
        value = str(payload.get(key) or "").strip()
        if value:
            return value
    values: list[str] = []
    for market_name in ("欧赔", "胜平负赔率", "亚值", "大小球"):
        market = payload.get(market_name)
        if not isinstance(market, Mapping):
            continue
        for block_name in ("final", "current", "latest"):
            block = market.get(block_name)
            if not isinstance(block, Mapping):
                continue
            for key in ("captured_at", "as_of_time", "timestamp"):
                value = str(block.get(key) or "").strip()
                if value:
                    values.append(value)
    return max(values) if values else None


class SotPersistenceFacade:
    def __init__(self, base_dir: str | Path):
        self.paths = get_default_paths(base_dir)
        self.state_path = self.paths.runtime_dir / "sot_state.json"

    def load_state(self) -> SotRuntimeState:
        payload = safe_read_json(self.state_path, {}) if self.state_path.is_file() else {}
        payload = payload if isinstance(payload, dict) else {}
        mode = str(payload.get("mode") or "shadow")
        if mode not in VALID_MODES:
            raise RuntimeError(f"invalid_sot_mode:{mode}")
        return SotRuntimeState(
            mode=mode,
            database=str(payload.get("database") or DEFAULT_DATABASE),
            machine_sot=payload.get("machine_sot") is True,
            updated_at=str(payload.get("updated_at") or ""),
            reason=str(payload.get("reason") or ""),
        )

    def save_state(
        self,
        *,
        mode: str,
        database: str = DEFAULT_DATABASE,
        machine_sot: bool = False,
        reason: str = "",
    ) -> SotRuntimeState:
        if mode not in VALID_MODES:
            raise ValueError(f"invalid_sot_mode:{mode}")
        if mode == "sqlite_primary" and not machine_sot:
            raise ValueError("sqlite_primary_requires_machine_sot")
        if mode == "sqlite_primary":
            database_path = Path(database)
            if not database_path.is_absolute():
                database_path = self.paths.runtime_dir / database_path
            candidate = SotStore(database_path)
            if candidate.metadata("machine_sot", "false") != "true":
                raise ValueError("sqlite_primary_requires_verified_database")
        state = SotRuntimeState(
            mode=mode,
            database=database,
            machine_sot=bool(machine_sot),
            updated_at=utc_now(),
            reason=reason,
        )
        commit_snapshot(self.state_path, asdict(state))
        return state

    def store(self, state: Optional[SotRuntimeState] = None) -> SotStore:
        current = state or self.load_state()
        database_path = Path(current.database)
        if not database_path.is_absolute():
            database_path = self.paths.runtime_dir / database_path
        return SotStore(database_path)

    def _resolve_match_id(
        self,
        store: SotStore,
        *,
        match_id: str = "",
        external_match_id: str = "",
        teams_match_id: str = "",
        league_code: str = "",
        match_date: str = "",
        home_team: str = "",
        away_team: str = "",
    ) -> str:
        candidates = [
            str(teams_match_id or "").strip(),
            str(match_id or "").strip(),
            str(external_match_id or "").strip(),
        ]
        if store.path.is_file():
            connection = store.read_connection()
            try:
                if teams_match_id:
                    row = connection.execute(
                        "SELECT match_id FROM matches WHERE teams_match_id=?",
                        (teams_match_id,),
                    ).fetchone()
                    if row:
                        return str(row["match_id"])
                if external_match_id:
                    row = connection.execute(
                        "SELECT match_id FROM matches WHERE external_match_id=?",
                        (external_match_id,),
                    ).fetchone()
                    if row:
                        return str(row["match_id"])
                if league_code and match_date and home_team and away_team:
                    row = connection.execute(
                        "SELECT match_id FROM matches WHERE league_code=? "
                        "AND match_date=? AND home_team=? AND away_team=?",
                        (league_code, match_date, home_team, away_team),
                    ).fetchone()
                    if row:
                        return str(row["match_id"])
            finally:
                connection.close()
        resolved = next((value for value in candidates if value), "")
        if resolved:
            return resolved
        return "fixture:" + digest(
            league_code, match_date, home_team, away_team
        )[:32]

    def _ensure_match(
        self,
        store: SotStore,
        *,
        match_id: str = "",
        external_match_id: str = "",
        teams_match_id: str = "",
        league_code: str = "",
        match_date: str = "",
        match_time: str = "",
        home_team: str = "",
        away_team: str = "",
    ) -> str:
        resolved = self._resolve_match_id(
            store,
            match_id=match_id,
            external_match_id=external_match_id,
            teams_match_id=teams_match_id,
            league_code=league_code,
            match_date=match_date,
            home_team=home_team,
            away_team=away_team,
        )
        identity_status = (
            "verified"
            if external_match_id and teams_match_id
            else "partial"
            if external_match_id or teams_match_id
            else "unverified"
        )
        store.upsert_match(
            match_id=resolved,
            external_match_id=external_match_id or None,
            teams_match_id=teams_match_id or None,
            league_code=league_code or None,
            match_date=match_date or None,
            kickoff_at=_kickoff_at(match_date, match_time),
            home_team=home_team or None,
            away_team=away_team or None,
            identity_status=identity_status,
        )
        return resolved

    def record_capture(
        self,
        *,
        payload: Mapping[str, Any],
        match_id: str = "",
        external_match_id: str = "",
        teams_match_id: str = "",
        league_code: str = "",
        match_date: str = "",
        match_time: str = "",
        home_team: str = "",
        away_team: str = "",
        realtime: Optional[Mapping[str, Any]] = None,
        capture_status: str = "captured",
        source_name: str = "okooo",
    ) -> dict[str, Any]:
        state = self.load_state()
        if not state.writes_enabled:
            return {"status": "disabled", "mode": state.mode}
        store = self.store(state)
        store.initialize()
        resolved = self._ensure_match(
            store,
            match_id=match_id,
            external_match_id=external_match_id,
            teams_match_id=teams_match_id,
            league_code=league_code,
            match_date=match_date,
            match_time=match_time,
            home_team=home_team,
            away_team=away_team,
        )
        payload_dict = dict(payload)
        captured_at = _captured_at(payload_dict)
        request_fingerprint = digest(
            source_name,
            resolved,
            match_date,
            match_time,
            capture_status,
            (realtime or {}).get("okooo", {})
            if isinstance(realtime, Mapping)
            else {},
        )
        capture_id = store.append_raw_capture(
            source_name=source_name,
            request_fingerprint=request_fingerprint,
            payload={
                "market_snapshot": payload_dict,
                "realtime": dict(realtime or {}),
            },
            match_id=resolved,
            external_match_id=external_match_id or None,
            captured_at=captured_at,
            capture_status=capture_status,
            parser_version="runtime_sot_v1",
        )
        if not payload_dict:
            return {
                "status": "captured_without_market",
                "match_id": resolved,
                "capture_id": capture_id,
            }
        gate = assess_full_real_market(payload_dict)
        kickoff = _parse_time(_kickoff_at(match_date, match_time))
        observed = _parse_time(captured_at)
        is_prematch = bool(kickoff and observed and observed < kickoff)
        snapshot_id = store.append_market_snapshot(
            match_id=resolved,
            capture_id=capture_id,
            payload=payload_dict,
            captured_at=captured_at,
            euro_complete=bool(gate["checks"]["euro_final"]),
            asian_complete=bool(gate["checks"]["asian_final"]),
            totals_complete=bool(gate["checks"]["totals_final"]),
            is_prematch=is_prematch,
            normalizer_version="market_quality_v1",
        )
        return {
            "status": "qualified" if gate["passed"] and is_prematch else "blocked",
            "match_id": resolved,
            "capture_id": capture_id,
            "snapshot_id": snapshot_id,
            "captured_at": captured_at,
            "missing_markets": list(gate["missing_markets"]),
            "is_prematch": is_prematch,
        }

    def record_blocked_prediction(
        self, prediction: Mapping[str, Any], league_code: str
    ) -> dict[str, Any]:
        state = self.load_state()
        if not state.writes_enabled:
            return {"status": "disabled", "mode": state.mode}
        market = prediction.get("market_snapshot")
        market = market if isinstance(market, Mapping) else {}
        realtime = prediction.get("realtime")
        realtime = realtime if isinstance(realtime, Mapping) else {}
        okooo = realtime.get("okooo")
        okooo = okooo if isinstance(okooo, Mapping) else {}
        capture = self.record_capture(
            payload=market,
            match_id=str(prediction.get("internal_match_id") or prediction.get("match_id") or ""),
            external_match_id=str(
                prediction.get("external_match_id") or okooo.get("match_id") or ""
            ),
            teams_match_id=str(prediction.get("teams_match_id") or ""),
            league_code=league_code,
            match_date=str(prediction.get("match_date") or ""),
            match_time=str(prediction.get("match_time") or ""),
            home_team=str(prediction.get("home_team") or ""),
            away_team=str(prediction.get("away_team") or ""),
            realtime=realtime,
            capture_status="prediction_blocked",
        )
        store = self.store(state)
        gate = prediction.get("market_quality_gate")
        gate = gate if isinstance(gate, Mapping) else assess_full_real_market(market)
        audit_id = store.record_blocked_prediction(
            match_id=str(capture.get("match_id") or "") or None,
            capture_id=str(capture.get("capture_id") or "") or None,
            snapshot_id=str(capture.get("snapshot_id") or "") or None,
            blocked_reason=str(
                prediction.get("blocked_reason")
                or prediction.get("prediction_storage_status")
                or "prediction_blocked"
            ),
            missing_markets=list(gate.get("missing_markets") or []),
            payload=dict(prediction),
            model_version=str(prediction.get("model_version") or "") or None,
            policy_hash=str(prediction.get("policy_hash") or "") or None,
        )
        return {**capture, "status": "blocked_audited", "audit_id": audit_id}

    def record_prediction_entry(
        self, entry: Mapping[str, Any]
    ) -> dict[str, Any]:
        state = self.load_state()
        if not state.writes_enabled:
            return {"status": "disabled", "mode": state.mode}
        payload = dict(entry)
        full = payload.get("full_prediction")
        full = full if isinstance(full, Mapping) else {}
        market = payload.get("market_snapshot")
        if not isinstance(market, Mapping):
            market = full.get("market_snapshot")
        market = market if isinstance(market, Mapping) else {}
        market = dict(market)
        realtime = payload.get("realtime")
        realtime = realtime if isinstance(realtime, Mapping) else {}
        okooo = realtime.get("okooo")
        okooo = okooo if isinstance(okooo, Mapping) else {}
        capture = self.record_capture(
            payload=market,
            match_id=str(payload.get("internal_match_id") or payload.get("match_id") or ""),
            external_match_id=str(
                payload.get("external_match_id") or okooo.get("match_id") or ""
            ),
            teams_match_id=str(payload.get("teams_match_id") or ""),
            league_code=str(payload.get("league") or payload.get("league_code") or ""),
            match_date=str(payload.get("match_date") or ""),
            match_time=str(payload.get("match_time") or ""),
            home_team=str(payload.get("home_team") or ""),
            away_team=str(payload.get("away_team") or ""),
            realtime=realtime,
            capture_status="prediction_input",
        )
        store = self.store(state)
        match_id = str(capture["match_id"])
        as_of_time = str(
            payload.get("as_of_time")
            or payload.get("generated_at")
            or ""
        )
        model_version = str(payload.get("model_version") or "enhanced-predictor")
        policy_hash = str(payload.get("policy_hash") or "runtime-policy-unknown")
        storage_mode = str(payload.get("storage_mode") or "runtime_only")
        payload.setdefault(
            "probabilities",
            payload.get("final_probabilities")
            if isinstance(payload.get("final_probabilities"), Mapping)
            else full.get("final_probabilities")
            if isinstance(full.get("final_probabilities"), Mapping)
            else {},
        )
        if (
            capture.get("status") == "qualified"
            and capture.get("snapshot_id")
            and as_of_time
        ):
            try:
                prediction_id = store.freeze_prediction(
                    match_id=match_id,
                    market_snapshot_id=str(capture["snapshot_id"]),
                    as_of_time=as_of_time,
                    decision=payload,
                    model_version=model_version,
                    policy_hash=policy_hash,
                    storage_mode=storage_mode,
                )
            except SotConflictError as exc:
                if str(exc) not in {
                    "missing_or_invalid_prediction_time", "invalid_prediction_time_order",
                    "invalid_generated_time_order",
                }:
                    raise
                capture["blocked_reason"] = str(exc)
            else:
                return {
                    **capture,
                    "status": "frozen_prematch",
                    "prediction_id": prediction_id,
                }
        prediction_id = store.append_audit_prediction(
            match_id=match_id,
            market_snapshot_id=str(capture.get("snapshot_id") or "") or None,
            as_of_time=as_of_time or None,
            decision=payload,
            model_version=model_version,
            policy_hash=policy_hash,
            storage_mode=storage_mode,
        )
        store.record_blocked_prediction(
            match_id=match_id,
            capture_id=str(capture.get("capture_id") or "") or None,
            snapshot_id=str(capture.get("snapshot_id") or "") or None,
            blocked_reason=str(capture.get("blocked_reason") or
                               "prediction_not_prematch_three_market_qualified"),
            missing_markets=list(capture.get("missing_markets") or []),
            payload=payload,
            model_version=model_version,
            policy_hash=policy_hash,
        )
        return {
            **capture,
            "status": "audit_only",
            "prediction_id": prediction_id,
        }

    def record_result(self, result: Mapping[str, Any]) -> dict[str, Any]:
        state = self.load_state()
        if not state.writes_enabled:
            return {"status": "disabled", "mode": state.mode}
        payload = dict(result)
        match_id = str(payload.get("match_id") or "")
        external_match_id = str(payload.get("external_match_id") or "")
        teams_match_id = str(payload.get("teams_match_id") or "")
        store = self.store(state)
        store.initialize()
        resolved = self._ensure_match(
            store,
            match_id=match_id,
            external_match_id=external_match_id,
            teams_match_id=teams_match_id,
            league_code=str(payload.get("league") or payload.get("league_code") or ""),
            match_date=str(payload.get("match_date") or ""),
            match_time=str(payload.get("match_time") or ""),
            home_team=str(payload.get("home_team") or ""),
            away_team=str(payload.get("away_team") or ""),
        )
        score = str(payload.get("actual_score") or "")
        try:
            home_score, away_score = [
                int(part.strip()) for part in score.replace(":", "-").split("-", 1)
            ]
        except (TypeError, ValueError):
            raise ValueError(f"invalid_result_score:{score}")
        version = store.write_result(
            match_id=resolved,
            status=str(payload.get("result_status") or "completed"),
            home_score=home_score,
            away_score=away_score,
            winner=str(payload.get("actual_winner") or "") or None,
            source_name=str(payload.get("source") or "result_manager"),
            payload=payload,
            expected_previous_version=store.current_result_version(resolved),
            source_quoted_at=str(payload.get("result_available_at") or "") or None,
            synced_at=utc_now(),
        )
        return {
            "status": "recorded",
            "match_id": resolved,
            "result_version": version,
        }

    def revoke_result(self, result: Mapping[str, Any], *, reason: str) -> dict[str, Any]:
        """Append an invalidation version; retain frozen predictions and prior results."""
        if not reason:
            raise ValueError("result_revocation_reason_required")
        state = self.load_state()
        if not state.writes_enabled:
            return {"status": "disabled", "mode": state.mode}
        store = self.store(state)
        if not store.path.is_file():
            return {"status": "missing"}
        resolved = self._resolve_match_id(
            store, match_id=str(result.get("match_id") or ""),
            teams_match_id=str(result.get("teams_match_id") or ""),
            external_match_id=str(result.get("external_match_id") or ""),
            league_code=str(result.get("league_code") or result.get("league") or ""),
            match_date=str(result.get("match_date") or ""),
            home_team=str(result.get("home_team") or ""),
            away_team=str(result.get("away_team") or ""),
        )
        previous = store.current_result_version(resolved)
        if not previous:
            return {"status": "missing", "match_id": resolved}
        payload = {"match_id": resolved, "result_status": "pending",
                   "reason": reason, "source": "teams_sot",
                   "teams_match_id": str(result.get("teams_match_id") or ""),
                   "match_date": str(result.get("match_date") or ""),
                   "match_time": str(result.get("match_time") or "")}
        version = store.write_result(
            match_id=resolved, status="pending", home_score=None, away_score=None,
            winner=None, source_name="teams_sot", payload=payload,
            expected_previous_version=previous, synced_at=utc_now(),
        )
        return {"status": "revoked", "match_id": resolved, "result_version": version}

    def load_archive_view(self) -> dict[str, dict[str, Any]]:
        state = self.load_state()
        if not state.sqlite_primary:
            raise RuntimeError("sqlite_archive_view_requires_primary_mode")
        store = self.store(state)
        if not store.path.is_file():
            raise RuntimeError(f"sqlite_sot_missing:{store.path}")
        if store.metadata("machine_sot", "false") != "true":
            raise RuntimeError("sqlite_sot_metadata_not_verified")
        return self._archive_view_from_store(store)

    def build_archive_view(
        self, database: Optional[str | Path] = None
    ) -> dict[str, dict[str, Any]]:
        store = SotStore(database) if database is not None else self.store()
        if not store.path.is_file():
            raise RuntimeError(f"sqlite_sot_missing:{store.path}")
        return self._archive_view_from_store(store)

    @staticmethod
    def _archive_view_from_store(
        store: SotStore,
        connection=None,
    ) -> dict[str, dict[str, Any]]:
        owned = connection is None
        connection = connection or store.read_connection()
        try:
            if owned:
                connection.execute("BEGIN")
            rows = connection.execute(
                "SELECT p.prediction_id,p.decision_payload_json,p.match_id,p.status,p.version,"
                "p.source_name,p.source_key,"
                "m.external_match_id,m.teams_match_id,m.identity_status,r.home_score,r.away_score,"
                "r.winner,r.source_quoted_at,rv.payload_json AS result_payload,"
                "r.status AS result_status FROM prediction_versions p "
                "JOIN matches m ON m.match_id=p.match_id "
                "LEFT JOIN results r ON r.match_id=p.match_id "
                "LEFT JOIN result_versions rv ON rv.match_id=r.match_id "
                "AND rv.result_version=r.result_version "
                "WHERE (p.source_name='prediction_archive' AND p.version=("
                "SELECT MAX(ranked.version) FROM prediction_versions ranked "
                "WHERE ranked.source_name='prediction_archive' "
                "AND ranked.source_key=p.source_key)) "
                "OR (p.source_name='runtime_archive' AND p.version=("
                "SELECT MAX(ranked.version) FROM prediction_versions ranked "
                "WHERE ranked.source_name='runtime_archive' "
                "AND ranked.match_id=p.match_id)) "
                "ORDER BY CASE p.source_name WHEN 'prediction_archive' THEN 0 ELSE 1 END,"
                "p.match_id,p.version"
            ).fetchall()
            archive: dict[str, dict[str, Any]] = {}
            tables = {row[0] for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            )}
            revisions = {}
            quarantine = {}
            for item in connection.execute(
                "SELECT entity_id,reason FROM quarantine_records WHERE status='open'"
            ):
                quarantine[str(item["entity_id"])] = str(item["reason"])
            if "archive_metadata_revisions" in tables:
                import json
                for revision in connection.execute(
                    "SELECT * FROM archive_metadata_revisions ORDER BY revision"
                ):
                    revisions.setdefault(revision["prediction_id"], []).extend(
                        json.loads(revision["patch_json"])
                    )
            winner_text = {"home": "主胜", "draw": "平局", "away": "客胜"}
            for row in rows:
                try:
                    payload = safe_read_json_text(row["decision_payload_json"])
                except ValueError:
                    continue
                for patch in revisions.get(row["prediction_id"], []):
                    node = payload
                    for name in patch["path"][:-1]:
                        node = node.setdefault(name, {})
                    node[patch["path"][-1]] = patch["value"]
                payload.setdefault("match_id", str(row["match_id"]))
                if row["external_match_id"]:
                    payload.setdefault("external_match_id", row["external_match_id"])
                if row["teams_match_id"]:
                    payload.setdefault("teams_match_id", row["teams_match_id"])
                payload["sqlite_prediction_status"] = str(row["status"])
                payload["sqlite_prediction_id"] = str(row["prediction_id"])
                payload["result_status"] = row["result_status"] or "pending"
                reason = quarantine.get(str(row["prediction_id"])) or quarantine.get(str(row["match_id"]))
                if reason or row["identity_status"] == "conflict" or row["status"] == "audit_only":
                    payload["historical_eligibility"] = "quarantined"
                    payload["historical_quarantine_reason"] = reason or (
                        "market_identity_conflict" if row["identity_status"] == "conflict"
                        else "audit_only_prediction"
                    )
                if row["result_status"] in ("quarantined", "mismatch"):
                    payload["status"] = row["result_status"]
                for current in (payload, payload.get("full_prediction")):
                    if not isinstance(current, dict):
                        continue
                    for field in ("actual_score", "actual_winner", "actual_result",
                                  "result_updated_at", "result_available_at",
                                  "result_revision_record"):
                        current.pop(field, None)
                    current["result_status"] = payload["result_status"]
                    if current.get("status") in ("completed", "pending", "quarantined", "mismatch"):
                        current["status"] = payload["result_status"]
                if (row["result_status"] == "completed"
                        and row["home_score"] is not None and row["away_score"] is not None):
                    payload["actual_score"] = (
                        f"{int(row['home_score'])}-{int(row['away_score'])}"
                    )
                    payload["actual_winner"] = row["winner"]
                    payload["actual_result"] = winner_text.get(
                        str(row["winner"]), str(row["winner"] or "")
                    )
                    result_payload = safe_read_json_text(row["result_payload"])
                    for field in ("result_updated_at", "result_available_at", "result_revision_record"):
                        if result_payload.get(field):
                            payload[field] = result_payload[field]
                    if row["source_quoted_at"]:
                        payload["result_available_at"] = row["source_quoted_at"]
                    if isinstance(payload.get("full_prediction"), dict):
                        payload["full_prediction"]["actual_score"] = payload["actual_score"]
                        payload["full_prediction"]["actual_winner"] = row["winner"]
                key = str(
                    row["source_key"]
                    if row["source_name"] == "prediction_archive" and row["source_key"]
                    else row["teams_match_id"]
                    or payload.get("match_id")
                    or row["external_match_id"]
                    or row["match_id"]
                )
                archive[key] = payload
            return archive
        finally:
            if owned:
                connection.close()

    def revise_archive_metadata(self, proposed: Mapping[str, Any]) -> None:
        """Append validated metadata patches with optimistic baseline checks."""
        from copy import deepcopy
        state = self.load_state()
        if not state.sqlite_primary:
            raise RuntimeError("metadata_revision_requires_sqlite_primary")
        baseline = getattr(proposed, "baseline", None)
        if baseline is None:
            raise SotConflictError("metadata_revision_requires_read_baseline")
        allowed = {"league", "league_code", "league_name", "snapshot_dir",
                   "snapshot_dir_aliases", "snapshot_dir_alias", "snapshot_path",
                   "source_snapshot", "line_source"}
        allowed_parents = {(), ("full_prediction",), ("realtime",),
                           ("realtime", "okooo"), ("full_prediction", "realtime"),
                           ("full_prediction", "realtime", "okooo"),
                           ("over_under",), ("full_prediction", "over_under")}

        def patches(old, new, path=()):
            changes = []
            for key in old.keys() | new.keys():
                if old.get(key) == new.get(key) and (key in old) == (key in new):
                    continue
                location = path + (key,)
                if key == "runtime_profile" and not path:
                    changes.append({"path": list(location), "value": deepcopy(new[key])})
                elif key in allowed and path in allowed_parents and key in new:
                    changes.append({"path": list(location), "value": deepcopy(new[key])})
                elif isinstance(new.get(key), Mapping) and isinstance(old.get(key, {}), Mapping):
                    changes.extend(patches(old.get(key, {}), new[key], location))
                else:
                    raise SotConflictError("frozen_archive_field_change:" + ".".join(location))
            return changes

        if baseline.keys() != proposed.keys():
            raise SotConflictError("metadata_revision_cannot_add_or_remove_predictions")
        store = self.store(state)
        with store.transaction() as connection:
            current = self._archive_view_from_store(store, connection)
            for key, value in proposed.items():
                patch = patches(baseline[key], value)
                if not patch:
                    continue
                if current.get(key) != baseline[key]:
                    raise SotConflictError("archive_metadata_version_conflict:" + key)
                prediction_id = current[key]["sqlite_prediction_id"]
                revision = connection.execute(
                    "SELECT COALESCE(MAX(revision),0)+1 FROM archive_metadata_revisions "
                    "WHERE prediction_id=?", (prediction_id,)
                ).fetchone()[0]
                connection.execute(
                    "INSERT INTO archive_metadata_revisions VALUES(?,?,?,?)",
                    (prediction_id, revision, canonical_json(patch), utc_now()),
                )
                store.enqueue(
                    connection, aggregate_type="prediction_metadata",
                    aggregate_id=prediction_id, aggregate_version=revision,
                    event_type="prediction.metadata_revised", payload={"patch": patch},
                )

    def export_archive(self, output_path: Optional[Path] = None) -> dict[str, Any]:
        state = self.load_state()
        if not state.sqlite_primary:
            raise RuntimeError("archive_export_requires_sqlite_primary")
        target = Path(output_path or self.paths.runtime_file("prediction_archive.sqlite.json"))
        store = self.store(state)
        if store.metadata("machine_sot", "false") != "true":
            raise RuntimeError("sqlite_sot_metadata_not_verified")
        # Serialize exporters per target, while concurrent database writers remain free.
        with json_transaction(target):
            connection = store.read_connection()
            try:
                connection.execute("BEGIN")
                archive = self._archive_view_from_store(store, connection)
                events = [str(row["event_id"]) for row in connection.execute(
                    "SELECT event_id FROM outbox_events WHERE status IN "
                    "('pending','retry') AND event_type IN "
                    "('prediction.frozen','prediction.metadata_revised','result.recorded') "
                    "ORDER BY event_id"
                )]
                watermark = digest(canonical_json(archive), events)
            finally:
                connection.close()
            atomic_write_json(target, archive)
            import hashlib
            import json
            output_bytes = target.read_bytes()
            if canonical_json(json.loads(output_bytes)) != canonical_json(archive):
                raise RuntimeError("archive_export_content_mismatch")
            output_hash = hashlib.sha256(output_bytes).hexdigest()
            # Manifest and exact event acknowledgements either both commit or both roll back.
            with store.transaction() as connection:
                connection.execute(
                    "INSERT INTO export_manifests("
                    "export_id,export_type,database_watermark,output_path,output_hash,"
                    "record_count,status,generated_at) VALUES(?,?,?,?,?,?,?,?) "
                    "ON CONFLICT(export_id) DO UPDATE SET output_hash=excluded.output_hash,"
                    "record_count=excluded.record_count,status=excluded.status,"
                    "generated_at=excluded.generated_at",
                    (digest("prediction_archive_export", watermark, str(target)),
                     "prediction_archive", watermark, str(target), output_hash,
                     len(archive), "completed", utc_now()),
                )
                connection.executemany(
                    "UPDATE outbox_events SET status='done',processed_at=?,last_error=NULL "
                    "WHERE event_id=? AND status IN ('pending','retry')",
                    [(utc_now(), event_id) for event_id in events],
                )
        return {
            "output_path": str(target),
            "output_hash": output_hash,
            "record_count": len(archive),
            "database_watermark": watermark,
        }


def safe_read_json_text(value: Any) -> dict[str, Any]:
    import json

    try:
        parsed = json.loads(str(value or "{}"))
    except json.JSONDecodeError as exc:
        raise ValueError("invalid_json_payload") from exc
    if not isinstance(parsed, dict):
        raise ValueError("json_payload_not_object")
    return parsed
