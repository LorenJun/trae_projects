"""隔离账本验证澳客双源准入；错身份、日期推断与自报赛果必须阻断。"""
from datetime import datetime, timedelta, timezone
import json
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from domain.okooo_native import FORMAT, decode, endpoint
from domain.source_capture import capture_json_response
from domain.native_qualification import record_native_identity, verify_native_identity, record_native_leaf
from domain.native_source_facts import record_native_source_facts, load_native_source_batch
from domain.feature_transforms import _native_team_side
from storage.revisions import RevisionRepository
from storage.native_backup import verify_native_records
from test_native_fixture_helpers import native_clock, native_sources
from test_v2_source_capture import response


def schedule(clock="02:00", score="", duplicate=False, day="2035-10-02"):
    row = f'''<div class="item"><a class="lunci" href="/saishi/34/lunci-9-110657-4/">第9轮</a>
    <a class="team" href="/team/f483/">主队短名</a>
    <a class="middle" href="/match/history.php?MatchID=1328563&amp;from=">
    <div class="top">{clock}</div>{score}</a>
    <a class="team" href="/team/f426/">客队短名</a></div>'''
    return (f'''<html><head><title>法甲赛程-35/36—澳客</title></head><body>
    <div class="new-page-header"><div class="name">法甲 35/36</div></div>
    <div class="saiku-saicheng-listbox"><div class="title">{day}</div>
    {row}{row if duplicate else ""}</div></body></html>''').encode()


def team(team_id, chinese, english):
    return f'''<div class="name-panel"><div class="panel-left"><div class="title">{chinese}</div>
    <div>{english}</div></div><div class="panel-right">
    <img src="https://imgv1.okoooimg.com/Upload/Team/soccer/{team_id}.png"></div></div>'''.encode()


class OkoooNativeQualificationTest(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.repository = RevisionRepository(self.tmp.name)
        self.at = datetime(2035, 10, 1, 12, tzinfo=timezone.utc)
        self.fixture = {"fixture_id": "future", "league": "ligue_1", "season": "2035-36",
                        "home_team": "A", "away_team": "B",
                        "kickoff": "2035-10-01T18:00:00+00:00", "status": "scheduled"}

    def capture(self, raw, url="https://m.okooo.com/saishi/34/", entity="schedule:34",
                effective=None, origin="network"):
        with native_clock(self.at):
            _, ref = capture_json_response(response(raw, url=effective or url),
                base_dir=self.tmp.name, provider="okooo", source_url=url, entity=entity,
                document_format=FORMAT, origin=origin)
            return ref

    def inputs(self, **changes):
        _, under, _, under_id = native_sources(self.repository, self.fixture, at=self.at,
            under_changes={"isResult": False})
        source = self.capture(schedule(**changes))
        teams = {side: self.capture(team(team_id, name, english),
                    url="https://m.okooo.com/team/f" + team_id + "/", entity="team:" + team_id)
                 for side, team_id, name, english in
                 (("home", "483", "主队长名", "A"), ("away", "426", "客队长名", "B"))}
        return source, under, under_id, teams

    def identity(self, inputs=None, **changes):
        source, under, under_id, teams = inputs or self.inputs()
        options = dict(source_response=source, provider_id="1328563",
                       corroborating_source=under, corroborating_event_id=under_id, team_sources=teams)
        options.update(changes)
        with native_clock(self.at):
            return record_native_identity(self.repository, self.fixture, **options)

    def test_exact_utc_and_native_team_page_proofs_qualify(self):
        ref = self.identity()
        checked = verify_native_identity(self.repository, ref, self.fixture, before=self.at.isoformat())
        self.assertEqual(checked["provider"], "okooo")
        self.assertEqual(checked["corroborating_provider"], "understat")
        self.assertEqual(checked["fact"]["kickoff"], self.fixture["kickoff"])
        self.assertEqual(len(checked["bindings"]), 9)
        self.assertEqual(self.repository.get_record(ref["record_id"])["payload"]["schema"],
                         "native_cross_source_identity_v2")
        self.assertIn("#/english_name", checked["alias_binding"]["teams"]["home"][
            "native_name_bindings"][0]["json_pointer"])

    def test_verified_round_layout_suffix_does_not_change_identity(self):
        metadata = {"provider": "okooo", "source_url": "https://m.okooo.com/saishi/34/",
                    "source_entity": "schedule:34", "document_format": FORMAT}
        raw = schedule()
        self.assertEqual(decode(raw, metadata), decode(raw.replace(b"-110657-4/", b"-110657-1/"), metadata))
        for changed in (raw.replace(b"-110657-4/", b"-110657-99/"),
                        raw.replace(b"/saishi/34/lunci", b"/saishi/17/lunci")):
            with self.assertRaises(ValueError):
                decode(changed, metadata)

    def test_reverse_primary_provider_also_qualifies(self):
        source, under, under_id, teams = self.inputs()
        ref = self.identity((source, under, under_id, teams), source_response=under,
            provider_id=under_id, corroborating_source=source, corroborating_event_id="1328563")
        checked = verify_native_identity(self.repository, ref, self.fixture, before=self.at.isoformat())
        self.assertEqual(checked["corroborating_provider"], "okooo")

    def test_two_line_clock_requires_matching_native_group_date(self):
        metadata = {"provider": "okooo", "source_url": "https://m.okooo.com/saishi/34/",
                    "source_entity": "schedule:34", "document_format": FORMAT}
        original = schedule()
        expanded = original.replace(b'<div class="top">02:00</div>',
                                   b'<div class="top">10-02</div><div class="top">02:00</div>')
        self.assertEqual(decode(original, metadata), decode(expanded, metadata))
        with self.assertRaisesRegex(ValueError, "clock_date_conflict"):
            decode(expanded.replace(b">10-02<", b">10-03<"), metadata)

    def test_league_specific_round_layout_cannot_cross_bind(self):
        for entity, name, layout in (("8", "西甲", "36"), ("23", "意甲", "33"), ("35", "德甲", "42")):
            raw = schedule().decode().replace("法甲", name).replace("/saishi/34/", "/saishi/" + entity + "/")
            raw = raw.replace("-110657-4/", "-110657-" + layout + "/").encode()
            metadata = {"provider": "okooo", "source_url": "https://m.okooo.com/saishi/" + entity + "/",
                        "source_entity": "schedule:" + entity, "document_format": FORMAT}
            self.assertEqual(len(decode(raw, metadata)["fixtures"]), 1)
            with self.assertRaisesRegex(ValueError, "round_binding"):
                decode(raw.replace(("-110657-" + layout + "/").encode(), b"-110657-99/"), metadata)

    def test_static_names_cannot_replace_team_raw(self):
        with self.assertRaisesRegex(ValueError, "names_mismatch"):
            self.identity(team_sources=None)

    def test_wrong_auxiliary_team_id_rejected_and_mapping_rolled_back(self):
        inputs = self.inputs()
        teams = {**inputs[3], "home": inputs[3]["away"]}
        with self.assertRaisesRegex(ValueError, "team_id_mismatch"):
            self.identity(inputs, team_sources=teams)
        self.assertEqual(self.repository.history("fixture_evidence", "okooo:1328563"), [])

    def test_match_query_preserved_and_duplicate_query_rejected(self):
        url = "https://m.okooo.com/match/history.php?MatchID=1328563&from="
        self.assertEqual(endpoint(url)[2], url.removesuffix("&from="))
        for url in ("https://m.okooo.com/match/history.php?MatchID=1&MatchID=2",
                    "https://m.okooo.com/match/history.php",
                    "https://m.okooo.com/match/history.php?MatchID=1&unknown=2"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                endpoint(url)

    def test_redirect_to_another_match_id_is_recorded_but_rejected(self):
        raw = '''<div class="match-nav-content"><div><a href="/team/f483/">A</a></div>
        <div class="date">明天02:00</div><div><a href="/team/f426/">B</a></div></div>
        <div class="tab-row"><a class="active" href="/match/history.php?MatchID=1328563">分析</a></div>
        <script>var matchStatusGlobal="-1";</script>'''.encode()
        url = "https://m.okooo.com/match/history.php?MatchID=1328563"
        with self.assertRaisesRegex(ValueError, "redirect"):
            self.capture(raw, url, "match:1328563", effective=url.replace("1328563", "1328564"))
        row = self.repository.history("source_response", "okooo:match:1328563")[-1]
        self.assertFalse(row["payload"]["verified"])
        self.assertIn("MatchID=1328563", row["payload"]["source_url"])

    def test_duplicate_fixture_rows_do_not_qualify(self):
        with self.assertRaises(ValueError):
            self.capture(schedule(duplicate=True))

    def test_kickoff_conflict_not_tolerated(self):
        with self.assertRaisesRegex(ValueError, "kickoff_conflict"):
            self.identity(self.inputs(clock="02:01"))

    def test_finished_date_is_not_inferred_from_other_provider(self):
        source = self.capture(schedule(clock="完", score='<div class="score">1:0</div>'))
        from domain.source_capture import load_source_response, decode_source_document
        raw, metadata = load_source_response(self.repository, source)
        document = decode_source_document(raw, metadata)
        fact = document["fixtures"][0]
        self.assertIsNone(fact["kickoff"])
        self.assertEqual(fact["score_period"], "provider_unspecified")
        self.assertIn("precise_kickoff_missing", fact["missing"])
        self.assertIn("90minute_score_period_unproven", fact["missing"])

    def test_imported_raw_cannot_gain_network_qualification(self):
        source, under, under_id, teams = self.inputs()
        imported = self.capture(schedule(), origin="legacy_import")
        with self.assertRaisesRegex(ValueError, "source_unavailable"):
            self.identity((imported, under, under_id, teams))

    def test_tampered_team_reference_and_pair_declaration_rejected(self):
        ref = self.identity()
        original = self.repository.get_record(ref["record_id"])["payload"]
        for changes in ({"corroborating_provider": "sofascore"}, {"schema": "native_cross_source_identity_v1"},
                        {"team_sources": None},
                        {"team_sources": {**original["team_sources"], "home": {
                            **original["team_sources"]["home"], "payload_hash": "0" * 64}}}):
            with self.subTest(changes=changes), native_clock(self.at):
                forged = self.repository.append("fixture_evidence", "forged", {**original, **changes})
                with self.assertRaises(ValueError):
                    verify_native_identity(self.repository, forged, self.fixture, before=self.at.isoformat())

    def test_scheduled_source_cannot_become_result_or_xg(self):
        ref = self.identity()
        for kind in ("result_evidence", "xg_evidence"):
            with self.subTest(kind=kind), native_clock(self.at), self.assertRaises(ValueError):
                record_native_leaf(self.repository, ref, kind=kind)

    def test_native_batch_and_backup_preserve_auxiliary_closure(self):
        source, under, under_id, teams = self.inputs()
        ref = self.identity((source, under, under_id, teams))
        with native_clock(self.at), patch("domain.native_source_facts.datetime", wraps=datetime) as clock:
            clock.now.return_value = self.at
            batch = record_native_source_facts(self.tmp.name, source)
        loaded = load_native_source_batch(self.repository, batch)
        self.assertTrue(loaded["source_rows_reverified"])
        with self.repository.transaction() as connection:
            counts = verify_native_records(connection)
        self.assertEqual(counts["identities"], 1)
        self.assertEqual(counts["batches"], 1)

    def test_mixed_provider_population_is_explicitly_blocked(self):
        ref = self.identity()
        checked = verify_native_identity(self.repository, ref, self.fixture, before=self.at.isoformat())
        other = json.loads(json.dumps(checked))
        other["alias_binding"]["teams"]["home"]["sources"][0]["provider"] = "sofascore"
        with self.assertRaisesRegex(ValueError, "provider_pair_mismatch"):
            _native_team_side(checked, other, "home", required=True)

    def test_capture_failure_has_four_checks_and_no_fixture_side_effect(self):
        from scripts.capture_okooo_fixture_identity import capture_case
        source, under, under_id, teams = self.inputs()
        with patch("scripts.capture_okooo_fixture_identity.capture_okooo_page",
                   side_effect=ValueError("verification_required")), native_clock(self.at):
            report = capture_case(self.tmp.name, understat_reference=under,
                understat_event_id=under_id, schedule_url="https://m.okooo.com/saishi/34/",
                match_id="1328563")
        self.assertEqual(report["status"], "BLOCKED")
        self.assertEqual(len(report["identity_checks"]), 4)
        self.assertFalse(report["retry_automatically"])
        self.assertFalse(report["prediction_created"])
        self.assertEqual(self.repository.history("fixture", "ligue_1:understat:" + under_id), [])

    def test_sofascore_ssr_result_uses_shared_native_label_audit(self):
        from domain.source_capture import load_source_response
        from domain.candidate_evaluation import _native_label
        fixture = {**self.fixture, "fixture_id": "finished",
                   "kickoff": "2035-09-30T18:00:00+00:00", "status": "finished"}
        sofa, under, event, under_id = native_sources(self.repository, fixture, at=self.at)
        raw, _ = load_source_response(self.repository, sofa)
        event_document = json.loads(raw)["event"]
        html = ('<script id="__NEXT_DATA__">' + json.dumps(
            {"props": {"pageProps": {"event": event_document}}}) + "</script>").encode()
        url = "https://www.sofascore.com/football/match/a-b/ab"
        with native_clock(self.at):
            _, page = capture_json_response(response(html, url=url), base_dir=self.tmp.name,
                provider="sofascore", source_url=url, entity="event:" + event,
                document_format="sofascore_next_data_html")
            identity = record_native_identity(self.repository, fixture,
                source_response=page, provider_id=event, corroborating_source=under,
                corroborating_event_id=under_id)
            leaf = record_native_leaf(self.repository, identity, kind="result_evidence")
        self.assertEqual(_native_label(self.repository, leaf, fixture, before=self.at.isoformat()), 0)

    def registry_inputs(self):
        self.fixture.update(home_team="Lille", away_team="Lens")
        inputs = self.inputs()
        teams = {side: self.capture(team(team_id, chinese, english),
                    url="https://m.okooo.com/team/f" + team_id + "/", entity="team:" + team_id)
                 for side, team_id, chinese, english in (
                     ("home", "483", "里尔", "Lille OSC"), ("away", "426", "朗斯", "RC Lens"))}
        return (*inputs[:3], teams)

    def registry(self, *, names=("Lille", "Lille OSC", "LOSC Lille"), entity="Q19516",
                 origin="network", country="Q142", sport="Q2736", club="Q476028"):
        claims = {prop: [{"rank": "normal", "mainsnak": {"snaktype": "value",
                  "property": prop, "datavalue": {"type": "wikibase-entityid",
                  "value": {"entity-type": "item", "id": value}}}}]
                  for prop, value in (("P31", club), ("P641", sport), ("P17", country))}
        raw = json.dumps({"entities": {entity: {"id": entity, "type": "item", "lastrevid": 123,
            "labels": {"en": {"language": "en", "value": names[0]}},
            "aliases": {"en": [{"language": "en", "value": name} for name in names[1:]]},
            "claims": claims}}}).encode()
        url = "https://www.wikidata.org/wiki/Special:EntityData/" + entity + ".json"
        with native_clock(self.at):
            _, ref = capture_json_response(response(raw, url=url), base_dir=self.tmp.name,
                provider="wikidata", source_url=url, entity="name:" + entity, origin=origin)
        return ref

    def translated_registry(self, inputs, registry):
        from test_v2_source_capture import team_html
        translations = {}
        with native_clock(self.at):
            for side, team_id, cn, en in (
                    ("home", "101", "里尔", "LOSC Lille"), ("away", "102", "朗斯", "Lens")):
                url = "https://pc.dongqiudi.com/team/" + team_id
                _, translations[side] = capture_json_response(response(team_html(team_id, cn, en), url=url),
                    base_dir=self.tmp.name, provider="dongqiudi", source_url=url, entity="team:" + team_id,
                    document_format="dongqiudi_team_html")
        self.fixture.update(home_team="里尔", away_team="朗斯")
        return self.identity(inputs, name_sources={"home": registry}, translation_sources=translations)

    def test_registry_connects_exact_original_names_and_chinese_translation(self):
        inputs = self.registry_inputs()
        ref = self.translated_registry(inputs, self.registry())
        checked = verify_native_identity(self.repository, ref, self.fixture, before=self.at.isoformat())
        self.assertEqual(len(checked["bindings"]), 15)
        proof = checked["alias_binding"]["teams"]["home"]["native_name_bindings"][1]
        self.assertTrue(proof["field"].startswith("registry_name_"))
        self.assertEqual(proof["value"], "LOSC Lille")
        self.assertEqual({p["anchor"] for p in proof["registry_connections"]}, {"Lille", "Lille OSC"})
        self.assertTrue(all(p["anchor_pointer"] for p in proof["registry_connections"]))

    def test_registry_missing_original_anchor_does_not_guess_acronyms(self):
        inputs = self.registry_inputs()
        for names in (("Lille", "LOSC Lille"), ("Lille OSC", "LOSC Lille")):
            with self.subTest(names=names), self.assertRaisesRegex(ValueError, "anchor_mismatch"):
                self.identity(inputs, name_sources={"home": self.registry(names=names)})
        self.assertEqual(self.repository.list_records("fixture_evidence"), [])

    def test_registry_wrong_country_cannot_bind(self):
        inputs = self.registry_inputs()
        with self.assertRaisesRegex(ValueError, "country_mismatch"):
            self.identity(inputs, name_sources={"home": self.registry(country="Q29")})

    def test_registry_missing_football_type_cannot_be_captured_as_verified(self):
        for changes in ({"club": "Q5"}, {"sport": "Q847"}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.registry(**changes)

    def test_imported_registry_cannot_grant_names(self):
        inputs = self.registry_inputs()
        with self.assertRaisesRegex(ValueError, "source_unavailable"):
            self.identity(inputs, name_sources={"home": self.registry(origin="imported")})

    def test_registry_matching_opposing_team_is_ambiguous(self):
        inputs = self.registry_inputs()
        with self.assertRaisesRegex(ValueError, "duplicate_team"):
            self.identity(inputs, name_sources={"home": self.registry(
                names=("Lille", "Lille OSC", "Lens", "RC Lens"))})

    def test_registry_wrong_side_and_static_reference_rejected(self):
        inputs = self.registry_inputs()
        ref = self.registry()
        for sources in ({"away": ref}, {}, {"home": {"entity_id": "Q19516"}}, {"unknown": ref}):
            with self.subTest(sources=sources), self.assertRaises(ValueError):
                self.identity(inputs, name_sources=sources)

    def test_registry_deleted_or_forged_connection_rejected_on_reread(self):
        inputs = self.registry_inputs()
        identity = self.translated_registry(inputs, self.registry())
        original = self.repository.get_record(identity["record_id"])["payload"]
        altered = json.loads(json.dumps(original["alias_binding"]))
        altered["teams"]["home"]["native_name_bindings"][1]["registry_connections"][0]["anchor"] = "Fake"
        for changes in ({"name_sources": None}, {"alias_binding": altered},
                        {"name_sources": {"home": {**original["name_sources"]["home"],
                                                  "payload_hash": "0" * 64}}}):
            with self.subTest(changes=changes), native_clock(self.at):
                forged = self.repository.append("fixture_evidence", "forged-registry", {**original, **changes})
                with self.assertRaises(ValueError):
                    verify_native_identity(self.repository, forged, self.fixture, before=self.at.isoformat())
        with self.assertRaises(ValueError):
            verify_native_identity(self.repository, identity, self.fixture,
                                   before=(self.at - timedelta(seconds=1)).isoformat())

    def test_registry_backup_restore_keeps_raw_closure_and_requalification(self):
        from pathlib import Path
        from storage.backup import backup_ledger, restore_ledger
        inputs = self.registry_inputs()
        identity = self.translated_registry(inputs, self.registry())
        with TemporaryDirectory() as directory:
            backup_ledger(self.tmp.name, Path(directory) / "copy.sqlite3")
            restore_ledger(Path(directory) / "copy.sqlite3", Path(directory) / "restored")
            restored = RevisionRepository(Path(directory) / "restored")
            self.assertEqual(verify_native_identity(restored, identity, self.fixture,
                before=self.at.isoformat())["bindings"],
                verify_native_identity(self.repository, identity, self.fixture,
                before=self.at.isoformat())["bindings"])
        with native_clock(self.at):
            original = self.repository.get_record(identity["record_id"])["payload"]
            self.repository.append("fixture_evidence", "broken-registry", {**original,
                "name_sources": {"home": {"record_id": "absent", "payload_hash": "0" * 64}}})
        with self.repository.transaction() as connection, self.assertRaisesRegex(ValueError, "typed_reference"):
            verify_native_records(connection)

    def test_registry_url_and_entity_id_must_match(self):
        from domain.source_capture import load_source_response
        reference = self.registry()
        raw, metadata = load_source_response(self.repository, reference)
        for changes in ({"source_entity": "name:Q42"},
                        {"source_url": metadata["source_url"] + "?redirect=1"},
                        {"source_url": "https://www.wikidata.org/wiki/Q19516"},
                        {"document_format": "sofascore_next_data_html"}):
            from domain.source_capture import decode_source_document
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                decode_source_document(raw, {**metadata, **changes})

    def test_registry_loaded_verifier_is_part_of_fixed_execution_root(self):
        from domain.candidate_execution import execution_fingerprint
        original = execution_fingerprint()
        self.assertIn("domain/native_name_registry.py", original["sources"])
        with patch("domain.native_name_registry.bind_registry", lambda *args: ((), [])):
            with self.assertRaises(ValueError):
                execution_fingerprint()

    def test_registry_invalid_raw_container_is_preserved_as_failed_response(self):
        url = "https://www.wikidata.org/wiki/Special:EntityData/Q19516.json"
        for raw in (b"[]", b'{"entities":{"Q19516":[]}}',
                    b'{"entities":{"Q19516":{"id":"Q19516","type":"item","lastrevid":1,"aliases":[]}}}'):
            with self.subTest(raw=raw), native_clock(self.at), self.assertRaises(ValueError):
                capture_json_response(response(raw, url=url), base_dir=self.tmp.name,
                    provider="wikidata", source_url=url, entity="name:Q19516")
        failures = self.repository.history("source_response", "wikidata:name:Q19516")
        self.assertEqual(len(failures), 3)
        self.assertTrue(all(not row["payload"]["verified"] for row in failures))

    def test_capture_success_freezes_qualified_status_and_complete_source_closure(self):
        from scripts.capture_okooo_fixture_identity import capture_case
        from domain.source_capture import load_source_response, decode_source_document
        inputs = self.inputs()
        header = '''<div class="match-nav-content"><div><a href="/team/f483/">主队短名</a></div>
        <div class="date">明天02:00</div><div><a href="/team/f426/">客队短名</a></div></div>
        <div class="tab-row"><a class="active" href="/match/history.php?MatchID=1328563">分析</a></div>
        <script>var matchStatusGlobal="-1";</script>'''.encode()
        head = self.capture(header, "https://m.okooo.com/match/history.php?MatchID=1328563", "match:1328563")
        captures = []
        for ref in (inputs[0], head, inputs[3]["home"], inputs[3]["away"]):
            raw, metadata = load_source_response(self.repository, ref)
            captures.append({"source_response": ref, "document": decode_source_document(raw, metadata)})
        with native_clock(self.at), patch(
                "scripts.capture_okooo_fixture_identity.datetime", wraps=datetime) as clock, patch(
                "scripts.capture_okooo_fixture_identity.capture_okooo_page", side_effect=captures):
            clock.now.return_value = self.at
            report = capture_case(self.tmp.name, understat_reference=inputs[1],
                understat_event_id=inputs[2], schedule_url="https://m.okooo.com/saishi/34/",
                match_id="1328563")
        self.assertEqual(report["status"], "IDENTITY_QUALIFIED", report.get("error"))
        frozen = self.repository.get_record(report["freeze_reference"]["record_id"])["payload"]
        self.assertEqual(frozen["status"], "IDENTITY_QUALIFIED")
        self.assertTrue(frozen["prematch_capture_verified"])
        ids = {ref["record_id"] for ref in frozen["freeze_bindings"]}
        self.assertIn(head["record_id"], ids)
        self.assertIn(report["fixture_reference"]["record_id"], ids)
        self.assertTrue({ref["record_id"] for ref in report["bindings"]} <= ids)
        original_append = RevisionRepository.append

        def failed_freeze(repository, kind, entity, payload, *args, **kwargs):
            if kind == "prematch_evidence_freeze":
                raise RuntimeError("freeze_write_failed")
            return original_append(repository, kind, entity, payload, *args, **kwargs)

        with native_clock(self.at), patch(
                "scripts.capture_okooo_fixture_identity.datetime", wraps=datetime) as clock, patch(
                "scripts.capture_okooo_fixture_identity.capture_okooo_page", side_effect=captures), patch(
                "storage.revisions.RevisionRepository.append", autospec=True, side_effect=failed_freeze):
            clock.now.return_value = self.at
            failed = capture_case(self.tmp.name, understat_reference=inputs[1],
                understat_event_id=inputs[2], schedule_url="https://m.okooo.com/saishi/34/",
                match_id="1328563")
        self.assertEqual(failed["status"], "BLOCKED")
        self.assertIn("freeze_write_failed", failed["error"])
        self.assertNotIn("freeze_reference", failed)


if __name__ == "__main__":
    unittest.main()
