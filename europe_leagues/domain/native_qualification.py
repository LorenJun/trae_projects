"""重读赛事双源与原文翻译绑定；verified或比分相同不能替代身份。"""
from datetime import datetime, timedelta, timezone
import json
import re
import unicodedata

from domain.evidence_records import evidence_eligible
from domain.native_source_facts import parse_native_document
from domain.prediction_evidence import BEIJING, parse_time
from domain.source_capture import load_source_response, decode_source_document
from storage.revisions import digest

IDENTITY_SCHEMA = "native_cross_source_identity_v1"
IDENTITY_SCHEMA_V2 = "native_cross_source_identity_v2"
IDENTITY_SCHEMAS = {IDENTITY_SCHEMA, IDENTITY_SCHEMA_V2}
PROVIDER_PAIRS = {frozenset(("understat", "sofascore")), frozenset(("understat", "okooo"))}
COMPETITIONS = {
    "premier_league": ("EPL", "17"), "la_liga": ("La_liga", "8"),
    "serie_a": ("Serie_A", "23"), "bundesliga": ("Bundesliga", "35"),
    "ligue_1": ("Ligue_1", "34"),
}
FIXTURE_FIELDS = ("league", "season", "home_team", "away_team", "kickoff", "status")


def _name_key(name):
    """只接受大小写、空白和连字符排印差异；不猜缩写或中文译名。"""
    if not isinstance(name, str) or not name.strip():
        raise ValueError("native_mapping_name_invalid")
    text = unicodedata.normalize("NFC", name).casefold()
    return " ".join(re.sub(r"[-‐‑–—]", " ", text).split())


def _alias_binding(fixture, sources):
    return {"schema": "native_typographic_alias_v1", "teams": {
        side: {"canonical_name": fixture[side + "_team"],
               "name_key": _name_key(fixture[side + "_team"]),
               "sources": [{"provider": metadata["provider"],
                            **native["teams"][side]} for metadata, native in sources]}
        for side in ("home", "away")}}


def _matched_team_name(metadata, native, side, name):
    """Only names explicitly attached to this native team ID may bind."""
    team = native["teams"][side]
    fields = {"name": team["source_name"]}
    fields.update((native.get("native_team_names") or {}).get(side, {}))
    matched = next((key for key, value in fields.items()
                    if isinstance(value, str) and value.strip()
                    and _name_key(value) == _name_key(name)), None)
    if matched is None:
        raise ValueError("native_mapping_competition_kickoff_or_names_mismatch")
    pointer = (native.get("native_name_pointers") or {}).get(side, {}).get(matched) or native["json_pointer"] + (
        "/" + side + "Team/" + matched if metadata["provider"] == "sofascore"
        else "/teams/" + side + "/source_name" if metadata["provider"] == "okooo"
        else ("/h/title" if side == "home" else "/a/title"))
    return {"provider": metadata["provider"], "team_id": team["team_id"],
            "field": matched if matched != "name" or metadata["provider"] != "understat" else "title",
            "value": fields[matched], "json_pointer": pointer,
            **({"registry_connections": native["native_registry_connections"][side]}
               if side in native.get("native_registry_connections", {}) else {})}


def _evidenced_name_binding(fixture, sources):
    proofs = {side: [_matched_team_name(metadata, native, side, fixture[side + "_team"])
                    for metadata, native in sources] for side in ("home", "away")}
    aliases = _alias_binding(fixture, sources)
    if any(proof["field"] not in {"name", "title"} for values in proofs.values() for proof in values):
        aliases["schema"] = "native_source_named_alias_v1"
        for side, values in proofs.items():
            aliases["teams"][side]["native_name_bindings"] = values
    return aliases


def _translation_binding(repository, fixture, sources, references, before):
    if not isinstance(references, dict) or set(references) != {"home", "away"}:
        raise ValueError("native_translation_references_invalid")
    teams, bindings = {}, []
    for side in ("home", "away"):
        reference = references[side]
        row = _record(repository, reference, "source_response", before)
        raw, metadata = load_source_response(repository, reference)
        _record(repository, metadata.get("body_object"), "input_object", row["recorded_at"])
        if (metadata.get("provider") != "dongqiudi" or metadata.get("origin") != "network"
                or metadata.get("verified") is not True
                or not evidence_eligible(metadata, as_of=before)):
            raise ValueError("native_translation_source_unavailable")
        document = decode_source_document(raw, metadata)
        if (document.get("schema") != "dongqiudi_native_team_translation_v1"
                or document["chinese_name"] != fixture[side + "_team"]):
            raise ValueError("native_translation_name_or_team_mismatch")
        proofs = []
        for meta, native in sources:
            if meta["provider"] == "okooo":
                try:
                    proof = _matched_team_name(meta, native, side, document["chinese_name"])
                except ValueError:
                    # 中文简称只能经同 ID 球队页的原生英文名与翻译页精确桥接。
                    # 没有 team_sources 时英文字段不存在，仍拒绝，不猜中文别名。
                    proof = _matched_team_name(meta, native, side, document["english_name"])
            else:
                proof = _matched_team_name(meta, native, side, document["english_name"])
            proofs.append(proof)
        teams[side] = {
            "canonical_name": fixture[side + "_team"], "translation": document,
            "translation_source": reference,
            "sources": [{"provider": metadata["provider"], **native["teams"][side]}
                        for metadata, native in sources]}
        if any(proof["field"] not in {"name", "title"} for proof in proofs):
            teams[side]["native_name_bindings"] = proofs
        bindings.extend((reference, metadata["body_object"]))
    if teams["home"]["translation"]["team_id"] == teams["away"]["translation"]["team_id"]:
        raise ValueError("native_translation_duplicate_team")
    return {"schema": "native_evidenced_translation_alias_v1", "teams": teams}, bindings


def _okooo_team_binding(repository, sources, references, before):
    """同供应商球队页原文绑定同 ID 的长名/英文名；不猜译名，不用静态别名。"""
    if references is None:
        return sources, []
    if (not isinstance(references, dict) or set(references) != {"home", "away"}
            or sum(meta["provider"] == "okooo" for meta, _ in sources) != 1):
        raise ValueError("native_okooo_team_references_invalid")
    bindings, enriched = [], []
    for meta, native in sources:
        if meta["provider"] != "okooo":
            enriched.append((meta, native))
            continue
        names, pointers = {}, {}
        for side in ("home", "away"):
            ref = references[side]
            row = _record(repository, ref, "source_response", before)
            raw, metadata = load_source_response(repository, ref)
            _record(repository, metadata.get("body_object"), "input_object", row["recorded_at"])
            if (metadata["provider"] != "okooo" or metadata.get("verified") is not True
                    or metadata.get("origin") != "network"
                    or not evidence_eligible(metadata, as_of=before)):
                raise ValueError("native_okooo_team_source_unavailable")
            document = decode_source_document(raw, metadata)
            if (document.get("schema") != "okooo_native_team_translation_v1"
                    or document["team_id"] != native["teams"][side]["team_id"]):
                raise ValueError("native_okooo_team_id_mismatch")
            names[side] = {key: document[key] for key in ("chinese_name", "english_name")}
            # Pointer is explicitly scoped to the auxiliary source record.
            pointers[side] = {key: ref["record_id"] + "#/" + key for key in names[side]}
            bindings += [ref, metadata["body_object"]]
        enriched.append((meta, {**native, "native_team_names": names, "native_name_pointers": pointers}))
    return tuple(enriched), bindings


def _sofa_season_valid(native, start):
    end = str(int(start) + 1)
    full, short = start + "/" + end, start[-2:] + "/" + end[-2:]
    name, year = native.get("native_season_name"), native.get("native_season_year")
    # Native name may include a competition prefix. The season token must be
    # terminal, bounded and consistent with year whenever supplied.
    return (type(native.get("native_season")) is int and native["native_season"] > 0
            and isinstance(name, str)
            and re.search(r"(?:^|[ ])(?:" + re.escape(full) + "|" + re.escape(short) + r")$", name) is not None
            and (year is None or year in (full, short)))


class _TransactionView:
    def __init__(self, connection):
        self.connection = connection

    def get_record(self, record_id):
        value = self.connection.execute(
            "SELECT kind,entity,revision,payload,payload_hash,recorded_at "
            "FROM revisions WHERE record_id=?", (record_id,)).fetchone()
        if not value:
            return None
        body = json.loads(value[3])
        if digest(body) != value[4]:
            raise ValueError("native_mapping_record_hash_invalid")
        return {"kind": value[0], "entity": value[1], "revision": value[2],
                "payload": body, "payload_hash": value[4], "recorded_at": value[5],
                "record_id": record_id}


def _record(repository, reference, kind, before):
    if not isinstance(reference, dict):
        raise ValueError("native_mapping_reference_missing")
    row = repository.get_record(reference.get("record_id"))
    recorded, clock = parse_time((row or {}).get("recorded_at")), parse_time(before)
    if (not row or row["kind"] != kind or row["payload_hash"] != reference.get("payload_hash")
            or any(key in reference and reference[key] != row[key] for key in ("kind", "entity"))
            or not recorded or not clock or recorded > clock):
        raise ValueError("native_mapping_reference_invalid")
    return row


def _source_fact(repository, reference, event_id, before):
    row = _record(repository, reference, "source_response", before)
    raw, metadata = load_source_response(repository, reference)
    _record(repository, metadata.get("body_object"), "input_object", row["recorded_at"])
    if (metadata.get("origin") != "network" or metadata.get("verified") is not True
            or not evidence_eligible(metadata, as_of=before)):
        raise ValueError("native_mapping_source_unavailable")
    document = decode_source_document(raw, metadata)
    facts, errors = parse_native_document(document, metadata)
    selected = [fact for fact in facts if fact["fact_type"] == "fixture"
                and fact["native_event_id"] == str(event_id)]
    if errors or len(selected) != 1:
        raise ValueError("native_mapping_source_fact_ambiguous")
    fact = selected[0]
    # Both providers must supply their own competition and season identifiers.
    if metadata["provider"] == "sofascore":
        event = (document["props"]["pageProps"]["event"]
                 if fact["json_pointer"] == "/props/pageProps/event"
                 else document.get("event") if fact["json_pointer"] == "/event"
                 else document["events"][int(fact["json_pointer"].rsplit("/", 1)[1])])
        fact = {**fact, "native_season_name": (event.get("season") or {}).get("name"),
                "native_season_year": (event.get("season") or {}).get("year"),
                "native_team_names": {
                    side: {key: event[side + "Team"][key] for key in ("name", "shortName")
                           if isinstance(event[side + "Team"].get(key), str)
                           and event[side + "Team"][key].strip()}
                    for side in ("home", "away")}}
    return row, metadata, fact


def verify_native_identity(repository, reference, fixture, *, before):
    """重读双源与可选翻译原文；静态中文/缩写映射不授予资格。"""
    identity = _record(repository, reference, "fixture_evidence", before)
    mapping = identity["payload"]
    from domain.historical_native import SCHEMA, verify_historical_identity
    if mapping.get("schema") == SCHEMA:
        return verify_historical_identity(repository, reference, fixture, before=before)
    if (mapping.get("schema") not in IDENTITY_SCHEMAS or mapping.get("verified") is not True
            or not evidence_eligible(mapping, as_of=before)
            or mapping.get("fixture_id") != fixture.get("fixture_id")
            or digest(mapping.get("fixture")) != digest({key: fixture[key] for key in FIXTURE_FIELDS})):
        raise ValueError("native_cross_source_identity_unqualified")
    primary_ref, secondary_ref = mapping.get("source_response"), mapping.get("corroborating_source")
    primary, provider, fact = _source_fact(
        repository, primary_ref, mapping.get("provider_id"), identity["recorded_at"])
    secondary, other_provider, other = _source_fact(
        repository, secondary_ref, mapping.get("corroborating_event_id"), identity["recorded_at"])
    pair = frozenset((provider["provider"], other_provider["provider"]))
    if (pair not in PROVIDER_PAIRS
            or provider["provider"] != mapping.get("provider")
            or (mapping.get("schema") == IDENTITY_SCHEMA and pair != frozenset(("understat", "sofascore")))
            or (mapping.get("schema") == IDENTITY_SCHEMA_V2
                and other_provider["provider"] != mapping.get("corroborating_provider"))
            or primary["record_id"] == secondary["record_id"]):
        raise ValueError("native_cross_source_identity_providers_invalid")
    competition = COMPETITIONS.get(fixture["league"])
    season = re.fullmatch(r"(\d{4})-(\d{2})", fixture["season"])
    if not competition or not season or int(season[2]) != (int(season[1]) + 1) % 100:
        raise ValueError("native_mapping_competition_or_season_unqualified")
    kickoff = parse_time(fixture["kickoff"])
    statuses = {"scheduled": "scheduled", "notstarted": "scheduled",
                "upcoming": "scheduled", "not_started": "scheduled"}
    if statuses.get(fact.get("status"), fact.get("status")) != statuses.get(
            other.get("status"), other.get("status")):
        raise ValueError("native_mapping_source_status_mismatch")
    sources = ((provider, fact), (other_provider, other))
    sources, team_bindings = _okooo_team_binding(
        repository, sources, mapping.get("team_sources"), identity["recorded_at"])
    from domain.native_name_registry import bind_registry
    sources, name_bindings = bind_registry(
        repository, fixture, sources, mapping.get("name_sources"), identity["recorded_at"])
    translation_refs = mapping.get("translation_sources")
    translation_bindings = []
    if translation_refs is not None:
        aliases, translation_bindings = _translation_binding(
            repository, fixture, sources, translation_refs, identity["recorded_at"])
    else:
        aliases = _evidenced_name_binding(fixture, sources)
    for metadata, native in sources:
        from domain.okooo_native import COMPETITION_NAMES
        expected_competition = (COMPETITION_NAMES[fixture["league"]] if metadata["provider"] == "okooo"
                                else competition[0 if metadata["provider"] == "understat" else 1])
        if native.get("native_competition") != expected_competition:
            raise ValueError("native_mapping_competition_mismatch")
        if not kickoff or not parse_time(native.get("kickoff")):
            raise ValueError("native_mapping_precise_kickoff_missing")
        if parse_time(native.get("kickoff")) != kickoff:
            raise ValueError("native_mapping_kickoff_conflict")
        if metadata["provider"] == "understat":
            if native.get("native_season") != season[1]:
                raise ValueError("native_mapping_season_mismatch")
        elif metadata["provider"] == "okooo":
            if (native.get("native_season_name") != fixture["season"]
                    or not re.fullmatch(r"[1-9]\d*", str(native.get("native_season")))
                    or not re.fullmatch(r"[1-9]\d*", str(native.get("native_competition_id")))):
                raise ValueError("native_mapping_season_mismatch")
        elif not _sofa_season_valid(native, season[1]):
            raise ValueError("native_mapping_season_mismatch")
    if (("alias_binding" in mapping and mapping["alias_binding"] != aliases)
            or ((translation_refs is not None or mapping.get("name_sources") is not None)
                and mapping.get("alias_binding") != aliases)):
        raise ValueError("native_mapping_alias_binding_mismatch")
    if (mapping.get("native_home_team_id") != fact["teams"]["home"]["team_id"]
            or mapping.get("native_away_team_id") != fact["teams"]["away"]["team_id"]
            or any(parse_time(row["recorded_at"]) > parse_time(mapping["available_at"])
                   for row in (primary, secondary))):
        raise ValueError("native_mapping_team_or_availability_mismatch")
    if any(parse_time(repository.get_record(ref["record_id"])["recorded_at"]) >
           parse_time(mapping["available_at"]) for ref in translation_bindings + team_bindings + name_bindings):
        raise ValueError("native_translation_availability_mismatch")
    bindings = [reference, primary_ref, secondary_ref,
                provider["body_object"], other_provider["body_object"],
                *translation_bindings, *team_bindings, *name_bindings]
    return {"fact": fact, "corroborating_fact": other, "bindings": bindings,
            "source_response": primary_ref, "corroborating_source": secondary_ref,
            "identity": reference, "identity_recorded_at": identity["recorded_at"],
            "provider": provider["provider"], "corroborating_provider": other_provider["provider"],
            "alias_binding": aliases}


def verify_native_leaf(repository, row, *, as_of, cutoff_date=None):
    payload = row["payload"]
    if (payload.get("verified") is not True
            or not evidence_eligible(payload, as_of=as_of, cutoff_date=cutoff_date)):
        raise ValueError("native_leaf_unavailable")
    mapping = _record(repository, payload.get("source_identity"), "fixture_evidence", row["recorded_at"])
    fixture = {**(mapping["payload"].get("fixture") or {}),
               "fixture_id": mapping["payload"].get("fixture_id")}
    result = verify_native_identity(repository, payload["source_identity"], fixture,
                                    before=row["recorded_at"])
    fact = result["fact"]
    kickoff = parse_time(fixture["kickoff"])
    if (row["entity"] != fixture["fixture_id"] or payload.get("league") != fixture["league"]
            or ("fixture_id" in payload and payload["fixture_id"] != fixture["fixture_id"])
            or payload.get("home_team") != fixture["home_team"]
            or payload.get("away_team") != fixture["away_team"]
            or payload.get("match_date") != kickoff.astimezone(BEIJING).date().isoformat()
            or payload.get("source_response") != result["source_response"]
            or parse_time(payload["available_at"]) < parse_time(result["identity_recorded_at"])
            or parse_time(payload["event_time"]) < kickoff
            or parse_time(payload["available_at"]) < kickoff + timedelta(minutes=90)
            or fact.get("status") != "finished"):
        raise ValueError("native_leaf_identity_or_availability_mismatch")
    if row["kind"] == "result_evidence":
        score = fact.get("score")
        single_history = result.get("qualification_mode") == "native_single_source_history_v1"
        if (not score or (not single_history and fact.get("score_period") != "normaltime")
                or (not single_history and result["corroborating_fact"].get("score") is not None
                    and result["corroborating_fact"]["score"] != score)
                or parse_time(payload["event_time"]) < kickoff + timedelta(minutes=90)):
            raise ValueError("native_leaf_90minute_score_unqualified")
        home, away = score["home"], score["away"]
        label = 0 if home > away else 1 if home == away else 2
        if (payload.get("actual_score") != f"{home}-{away}"
                or payload.get("actual_winner") != ("home", "draw", "away")[label]
                or ("actual_result" in payload
                    and payload["actual_result"] != ("主胜", "平局", "客胜")[label])):
            raise ValueError("native_leaf_score_mismatch")
        return {**result, "label": label}
    if row["kind"] == "xg_evidence":
        xg = fact.get("xg")
        single_history = result.get("qualification_mode") == "native_single_source_history_v1"
        if (result["provider"] != "understat" or not xg or fact.get("xg_unit") != "expected_goals"
                or (not single_history and (
                    result["corroborating_fact"].get("status") != "finished"
                    or result["corroborating_fact"].get("score_period") != "normaltime"
                    or fact.get("score") != result["corroborating_fact"].get("score")))
                or payload.get("source_id") != fact["native_event_id"]
                or any(type(payload.get(side + "_xg")) not in (int, float)
                       or payload[side + "_xg"] != xg[side] for side in ("home", "away"))):
            raise ValueError("native_leaf_xg_mismatch")
        return result
    raise ValueError("native_leaf_kind_unqualified")


def record_native_identity(repository, fixture, *, source_response, provider_id,
                           corroborating_source, corroborating_event_id, translation_sources=None,
                           team_sources=None, name_sources=None):
    """Append now, qualify by rereading; never overwrite an older mapping or backdate."""
    _, metadata = load_source_response(repository, source_response)
    now = datetime.now(timezone.utc).isoformat()
    _, _, native = _source_fact(repository, source_response, provider_id, now)
    _, other_metadata, other = _source_fact(repository, corroborating_source,
                                            corroborating_event_id, now)
    sources, _ = _okooo_team_binding(repository, ((metadata, native), (other_metadata, other)),
                                     team_sources, now)
    from domain.native_name_registry import bind_registry
    sources, _ = bind_registry(repository, fixture, sources, name_sources, now)
    new_pair = "okooo" in {metadata["provider"], other_metadata["provider"]}
    payload = {"schema": IDENTITY_SCHEMA_V2 if new_pair else IDENTITY_SCHEMA, "fixture_id": fixture["fixture_id"],
               "fixture": {key: fixture[key] for key in FIXTURE_FIELDS},
               "provider": metadata["provider"], "provider_id": str(provider_id),
               "source_response": source_response, "corroborating_source": corroborating_source,
               "corroborating_event_id": str(corroborating_event_id),
               "native_home_team_id": native["teams"]["home"]["team_id"],
               "native_away_team_id": native["teams"]["away"]["team_id"],
               "alias_binding": (_evidenced_name_binding(
                   fixture, sources)
                   if translation_sources is None else None),
               "event_time": now, "first_seen_at": now, "available_at": now, "verified": True}
    if new_pair:
        payload["corroborating_provider"] = other_metadata["provider"]
    if team_sources is not None:
        payload["team_sources"] = team_sources
    if name_sources is not None:
        payload["name_sources"] = name_sources
    if translation_sources is not None:
        payload["translation_sources"] = translation_sources
        payload["alias_binding"], _ = _translation_binding(
            repository, fixture, sources, translation_sources, now)
    # The candidate row exists only in a rollback transaction until qualified.
    with repository.transaction() as connection:
        reference = repository.append_in_transaction(connection, "fixture_evidence",
            metadata["provider"] + ":" + str(provider_id), payload)
        verify_native_identity(_TransactionView(connection), reference, fixture,
                               before=datetime.now(timezone.utc).isoformat())
    return reference


def record_native_leaf(repository, source_identity, *, kind):
    """原生值由源文解析生成，本次入账时间不能由调用者指定。"""
    now = datetime.now(timezone.utc).isoformat()
    identity = _record(repository, source_identity, "fixture_evidence", now)
    mapping = identity["payload"]
    fixture = {**mapping["fixture"], "fixture_id": mapping["fixture_id"]}
    qualified = verify_native_identity(repository, source_identity, fixture, before=now)
    fact = qualified["fact"]
    payload = {"fixture_id": fixture["fixture_id"], "league": fixture["league"], "home_team": fixture["home_team"],
               "away_team": fixture["away_team"], "source_response": mapping["source_response"],
               "source_identity": source_identity, "match_date": parse_time(
                   fixture["kickoff"]).astimezone(BEIJING).date().isoformat(),
               "event_time": now, "first_seen_at": now, "available_at": now, "verified": True}
    if kind == "result_evidence" and fact.get("score"):
        home, away = fact["score"]["home"], fact["score"]["away"]
        payload.update(actual_score=f"{home}-{away}",
                       actual_winner="home" if home > away else "draw" if home == away else "away",
                       actual_result="主胜" if home > away else "平局" if home == away else "客胜")
    elif kind == "xg_evidence" and fact.get("xg"):
        payload.update(source_id=fact["native_event_id"], home_xg=fact["xg"]["home"],
                       away_xg=fact["xg"]["away"])
    else:
        raise ValueError("native_leaf_source_values_missing")
    with repository.transaction() as connection:
        reference = repository.append_in_transaction(connection, kind, fixture["fixture_id"], payload)
        view = _TransactionView(connection)
        verify_native_leaf(view, view.get_record(reference["record_id"]),
                           as_of=datetime.now(timezone.utc).isoformat())
    return reference
