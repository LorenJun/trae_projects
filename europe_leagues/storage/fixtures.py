"""稳定赛事与有证据的供应商映射；现有 teams 事实源不在此自动迁移。"""
from copy import deepcopy
import json
from uuid import uuid4

from runtime.evidence_clock import parse_time
from storage.revisions import RevisionRepository, RevisionConflict


class FixtureRepository:
    def __init__(self, base_dir):
        self.base_dir = base_dir
        self.records = RevisionRepository(base_dir)

    def team_names_match(self, league, left, right):
        """仅所属联赛显式别名可等价；不做跨联赛或模糊名称回退。"""
        from collectors.aliasing import load_team_alias_map, normalize_team_name
        aliases = load_team_alias_map(str(self.base_dir))
        scoped = {league: aliases.get(league, {})}
        return bool(left and right and
                    normalize_team_name(league, left, scoped) ==
                    normalize_team_name(league, right, scoped))

    def revise(self, fixture, *, provider, provider_id, evidence_id, now, key):
        required = ("league", "season", "home_team", "away_team", "kickoff", "status")
        if not isinstance(fixture, dict) or any(not fixture.get(name) for name in required):
            raise ValueError("fixture_schema_invalid")
        clock, kickoff = parse_time(now), parse_time(fixture["kickoff"])
        proof = self.records.get_record(evidence_id)
        evidence = (proof or {}).get("payload")
        recorded = parse_time((proof or {}).get("recorded_at"))
        if not clock or not kickoff or not provider or not provider_id or not key:
            raise ValueError("fixture_schema_invalid")
        if evidence_id is None and fixture["status"] not in ("scheduled", "upcoming", "not_started"):
            raise ValueError("fixture_unproven_status_invalid")
        if evidence_id is not None and (not proof or proof.get("kind") != "fixture_evidence"
                or not recorded or recorded > clock
                or not isinstance(evidence, dict) or evidence.get("verified") is not True
                or not parse_time(evidence.get("available_at"))
                or parse_time(evidence["available_at"]) > clock):
            raise ValueError("fixture_mapping_evidence_unverified")
        identity = (evidence or {}).get("fixture") or {}
        if evidence_id is not None and any(identity.get(name) != fixture.get(name) for name in required):
            raise ValueError("fixture_mapping_identity_mismatch")
        if evidence_id is not None and ((evidence.get("provider") is not None and evidence["provider"] != provider)
                or (evidence.get("provider_id") is not None
                    and str(evidence["provider_id"]) != str(provider_id))):
            raise ValueError("fixture_mapping_provider_mismatch")
        mapping_key = provider + ":" + str(provider_id)
        with self.records.transaction() as connection:
            row = connection.execute(
                "SELECT payload FROM revisions WHERE kind='provider_mapping' AND entity=? "
                "ORDER BY revision DESC LIMIT 1", (mapping_key,)).fetchone()
            previous = json.loads(row[0]) if row else None
            fixture_id = fixture.get("fixture_id") or (previous or {}).get("fixture_id") or str(uuid4())
            if previous and previous["fixture_id"] != fixture_id:
                raise RevisionConflict("provider_mapping_fixture_conflict")
            payload = {**deepcopy(fixture), "fixture_id": fixture_id,
                       "evidence_id": evidence_id, "effective_at": clock.isoformat(),
                       "provider": provider, "provider_id": str(provider_id)}
            revision = self.records.append_in_transaction(
                connection, "fixture", fixture_id, payload, idempotency_key=key)
            mapping = {"fixture_id": fixture_id, "fixture_revision": revision["revision"],
                       "provider": provider, "provider_id": str(provider_id),
                       "effective_at": clock.isoformat(), "evidence_id": evidence_id}
            self.records.append_in_transaction(connection, "provider_mapping", mapping_key,
                                               mapping, idempotency_key=key)
            prior = connection.execute(
                "SELECT payload FROM revisions WHERE kind='fixture' AND entity=? AND revision<? "
                "ORDER BY revision DESC LIMIT 1", (fixture_id, revision["revision"])).fetchone()
            if prior and any(json.loads(prior[0]).get(name) != fixture.get(name)
                             for name in required):
                tables = {row[0] for row in connection.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'")}
                if "fixture_publication_current" in tables:
                    published = connection.execute(
                        "SELECT prediction_id,record_id FROM fixture_publication_current WHERE fixture_id=?",
                        (fixture_id,)).fetchone()
                    if published:
                        connection.execute("UPDATE publication_current SET revoked=1 WHERE prediction_id=?",
                                           (published[0],))
                        self.records.append_in_transaction(connection, "revocation", published[0],
                            {"reason": "fixture_revision_changed", "revoked_at": clock.isoformat(),
                             "record_id": published[1], "fixture_revision": revision["revision"]})
                if "dag_nodes" in tables:
                    runs = connection.execute(
                        "SELECT entity,payload FROM revisions WHERE kind='dag_run'").fetchall()
                    for run_id, run_payload in runs:
                        if json.loads(run_payload).get("inputs", {}).get("fixture_id") == fixture_id:
                            connection.execute("UPDATE dag_nodes SET status='CANCELLED',token=NULL,"
                                "lease_until=NULL,output=NULL,error='fixture_revision_changed' WHERE run_id=?",
                                (run_id,))
                            self.records.append_in_transaction(connection, "dag_cancel", run_id,
                                {"reason": "fixture_revision_changed", "fixture_revision": revision["revision"]})
        return {**revision, **mapping}

    def resolve(self, provider, provider_id, *, as_of):
        clock = parse_time(as_of)
        history = self.records.history("provider_mapping", provider + ":" + str(provider_id))
        eligible = [row for row in history if clock
                    and parse_time(row["payload"].get("effective_at"))
                    and parse_time(row["recorded_at"])
                    and parse_time(row["recorded_at"]) <= clock
                    and parse_time(row["payload"]["effective_at"]) <= clock]
        return deepcopy(eligible[-1]["payload"]) if eligible else None

    def prediction_identity(self, *, provider, provider_id, league, home, away, kickoff, as_of):
        mapping = self.resolve(provider, provider_id, as_of=as_of) if provider_id else None
        if not mapping:
            return {"passed": False, "reason": "fixture_mapping_missing",
                    "additional_identity_proof_required": False}
        history = self.records.history("fixture", mapping["fixture_id"])
        revision = next((row for row in history if row["revision"] == mapping["fixture_revision"]), None)
        fixture = (revision or {}).get("payload") or {}
        if (fixture.get("league") != league
                or not self.team_names_match(league, fixture.get("home_team"), home)
                or not self.team_names_match(league, fixture.get("away_team"), away)
                or not parse_time(kickoff) or parse_time(fixture.get("kickoff")) != parse_time(kickoff)
                or fixture.get("status") not in ("scheduled", "upcoming", "not_started")):
            return {"passed": False, "reason": "fixture_mapping_identity_or_status_conflict"}
        return {"passed": True, "reason": "verified_fixture_mapping", **mapping,
                "fixture_record_id": revision["record_id"]}

    def bind_current_target(self, snapshot, *, league, home, away, kickoff, as_of):
        """以已核对的当前赛程字段登记目标，不建立独立补证或 verified 标签。"""
        from domain.prediction_evidence import BEIJING
        clock, start = parse_time(as_of), parse_time(kickoff)
        captured = parse_time((snapshot or {}).get("captured_at"))
        if not snapshot:
            return {"passed": False, "reason": "current_fixture_snapshot_missing",
                    "additional_identity_proof_required": False}
        if (not start or not clock or not captured or not captured <= clock < start
                or (snapshot or {}).get("identity_verified") is not True
                or not snapshot.get("match_id")
                or snapshot.get("league_code") != league
                or not self.team_names_match(league, snapshot.get("home_team"), home)
                or not self.team_names_match(league, snapshot.get("away_team"), away)
                or snapshot.get("match_date") != start.astimezone(BEIJING).date().isoformat()):
            return {"passed": False, "reason": "fixture_mapping_identity_or_status_conflict"}
        existing = self.prediction_identity(
            provider="okooo", provider_id=snapshot["match_id"], league=league,
            home=home, away=away, kickoff=kickoff, as_of=as_of)
        if existing["reason"] != "fixture_mapping_missing":
            return existing
        year = start.astimezone(BEIJING).year
        if start.astimezone(BEIJING).month < 7:
            year -= 1
        bound = self.revise({"league": league, "season": f"{year}-{(year + 1) % 100:02d}",
                     "home_team": home, "away_team": away, "kickoff": start.isoformat(),
                     "status": "scheduled",
                     "native_team_ids": deepcopy(snapshot.get("native_team_ids") or {})},
                    provider="okooo", provider_id=snapshot["match_id"], evidence_id=None,
                    now=as_of, key="current-target:" + str(snapshot["match_id"]) + ":" + as_of)
        # 新写入记录的 recorded_at 晚于调用时刻；复读用真实登记完成时点，
        # 保留 resolve 对历史 as_of 的严格限制，不倒签账本时间。
        recorded = parse_time(self.records.get_record(bound["record_id"])["recorded_at"])
        mapping_recorded = parse_time(self.records.history(
            "provider_mapping", "okooo:" + str(snapshot["match_id"]))[-1]["recorded_at"])
        checked = max(clock, recorded, mapping_recorded)
        if checked >= start:
            return {"passed": False, "reason": "current_fixture_binding_after_kickoff"}
        result = self.prediction_identity(
            provider="okooo", provider_id=snapshot["match_id"], league=league,
            home=home, away=away, kickoff=kickoff, as_of=checked.isoformat())
        if result["passed"]:
            result["reason"] = "current_fixture_fields_bound"
        result["checked_at"] = checked.isoformat()
        result["additional_identity_proof_required"] = False
        return result
