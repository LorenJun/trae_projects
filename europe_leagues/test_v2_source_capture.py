"""响应原文、双时间与派生来源绑定，使用隔离账本和HTTP响应夹具。"""
from datetime import datetime, timedelta
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import requests

from domain.evidence_records import evidence_eligible
from domain.prediction_evidence import BEIJING
from domain.source_capture import (capture_json_response, load_source_response,
                                  record_file_read_package, decode_source_document)
from fetch_understat_team_xg import _record_xg_evidence, fetch_understat_league
from sofascore_team_context import build_team_state, build_match_team_context
from storage.backup import verify_ledger, backup_ledger, restore_ledger
from storage.revisions import RevisionRepository


def response(raw, url="https://understat.com/getLeagueData/EPL/2026", status=200):
    item = requests.Response()
    item._content, item.status_code, item.url = raw, status, url
    return item


def team_html(team_id="101", chinese="甲队", english="A"):
    block = 'id:' + json.dumps(team_id) + ',name:b,englishName:' + json.dumps(english)
    block += ',sportType:"soccer",contentId:' + team_id
    return ('<h1 class="tp-hero__name">' + chinese +
            '</h1><p class="tp-hero__en">' + english +
            '</p><script>window.__NUXT__=(function(a,b){return {data:[{teamInfo:{' +
            block + '}}]}}("",' + json.dumps(chinese) + '));</script>').encode()


class SourceCaptureTest(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.records = RevisionRepository(self.root)
        self.url = "https://understat.com/getLeagueData/EPL/2026"

    def capture(self, item, **kwargs):
        return capture_json_response(item, base_dir=self.root, provider="understat",
                                     source_url=self.url, entity="EPL:2026", **kwargs)

    def test_raw_bytes_preserved_and_not_eligible_before_capture(self):
        raw = b'\xef\xbb\xbf{\r\n"dates": [], "name": "\\u4e2d"\r\n}'
        _, ref = self.capture(response(raw))
        restored, evidence = load_source_response(self.records, ref)
        self.assertEqual(restored, raw)
        self.assertEqual(evidence["raw_sha256"], hashlib.sha256(raw).hexdigest())
        self.assertFalse(evidence_eligible(evidence, as_of="2020-01-01T00:00:00+08:00"))
        self.assertTrue(evidence_eligible(evidence, as_of=datetime.now(BEIJING).isoformat()))
        self.assertIsNone(evidence["source_published_at"])
        self.assertIsNone(evidence["native_fact_time"])

    def test_official_json_requires_named_route_entity_and_exact_event(self):
        from domain.native_source_facts import record_native_source_facts, load_native_source_batch
        url = "https://www.sofascore.com/api/v1/event/900"
        event = {"id": 900, "homeTeam": {"id": 1, "name": "A"},
                 "awayTeam": {"id": 2, "name": "B"}, "startTimestamp": 1793383200,
                 "status": {"type": "notstarted"}}
        raw = json.dumps({"event": event}).encode()
        metadata = {"provider": "sofascore", "source_url": url,
                    "source_entity": "event:900", "document_format": "sofascore_official_json"}
        for change in ({"source_entity": "event:901"},
                       {"source_url": url + "?token=unknown"},
                       {"source_url": url.replace("www.", "api.")},
                       {"source_url": url.replace("/event/900", "/search/all")}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                decode_source_document(raw, {**metadata, **change})
        with self.assertRaises(ValueError):
            decode_source_document(raw.replace(b'900', b'901'), metadata)
        _, ref = capture_json_response(response(raw, url=url), base_dir=self.root,
            provider="sofascore", source_url=url, entity="event:900",
            document_format="sofascore_official_json")
        self.assertEqual(load_source_response(self.records, ref)[0], raw)
        batch = load_native_source_batch(self.records, record_native_source_facts(self.root, ref))
        self.assertEqual(batch["parsed_rows"], 1)
        self.assertFalse(batch["model_qualified"])
        self.assertFalse(evidence_eligible(load_source_response(self.records, ref)[1],
                                         as_of="2020-01-01T00:00:00+00:00"))

    def test_repeated_response_keeps_distinct_observations_and_one_content_object(self):
        for _ in range(2):
            self.capture(response(b'{"dates":[]}'))
        self.assertEqual(len(self.records.list_records("source_response")), 2)
        self.assertEqual(len(self.records.list_records("input_object")), 1)
        self.assertEqual(verify_ledger(self.records.path)["integrity"], "ok")

    def test_http_and_json_failures_keep_raw_evidence_without_qualification(self):
        with self.assertRaises(requests.HTTPError):
            self.capture(response(b"access blocked", status=403))
        with self.assertRaises(ValueError):
            self.capture(response(b'{"number":NaN}'))
        with self.assertRaises(ValueError):
            self.capture(response(b"\xff", status=200))
        rows = self.records.list_records("source_response")
        self.assertEqual(len(rows), 3)
        self.assertTrue(all(not item["payload"]["verified"] for item in rows))
        self.assertEqual(load_source_response(self.records, rows[-1])[0], b"\xff")
        verify_ledger(self.records.path)

    def test_imported_response_and_untrusted_redirect_cannot_certify_live(self):
        _, ref = self.capture(response(b"{}"), origin="imported")
        self.assertIsNone(load_source_response(self.records, ref)[1]["available_at"])
        with self.assertRaises(ValueError):
            self.capture(response(b"{}", url="https://untrusted.invalid/"))
        self.assertFalse(self.records.list_records("source_response")[-1]["payload"]["verified"])

    def test_understat_real_fetch_boundary_records_bytes_and_reference(self):
        with patch("fetch_understat_team_xg.BASE_DIR", self.root), \
                patch("fetch_understat_team_xg.requests.get",
                      return_value=response(b'{"dates": []}')) as get:
            value = fetch_understat_league("EPL")
        get.assert_called_once()
        self.assertEqual(load_source_response(self.records, value["_source_capture"])[0], b'{"dates": []}')

    def test_xg_observation_requires_exact_source_binding_and_sot_revision(self):
        native = {"id": "one", "isResult": True, "datetime": "2020-01-01 12:00:00",
                  "goals": {"h": "1", "a": "0"}, "xG": {"h": "1.2", "a": "0.2"}}
        data, ref = self.capture(response(json.dumps({"dates": [native]}).encode()))
        row = {"source_id": "one", "source_datetime": "2020-01-01 12:00:00",
               "home": "A", "away": "B", "hg": 1, "ag": 0, "xh": 1.2, "xa": .2, "date": "2020-01-01"}
        refs = _record_xg_evidence(self.root, "test", [row], ref, {**data, "_source_capture": ref})
        item = self.records.get(refs["one"]["record_id"])
        self.assertEqual(item["event_time"], "2020-01-01T12:00:00+00:00")
        self.assertFalse(item["verified"])
        self.assertEqual(item["missing_reason"], "immutable_sot_score_revision_binding_required")
        with self.assertRaisesRegex(ValueError, "payload_mismatch"):
            _record_xg_evidence(self.root, "test", [row], ref, {"dates": [1]})
        with self.assertRaisesRegex(ValueError, "row_not_bound"):
            _record_xg_evidence(self.root, "test", [{**row, "source_id": "missing"}],
                               ref, {**data, "_source_capture": ref})
        with self.assertRaisesRegex(ValueError, "row_not_bound"):
            _record_xg_evidence(self.root, "test", [{**row, "xh": 9}],
                               ref, {**data, "_source_capture": ref})

    def test_actual_file_read_binding_preserves_bytes_without_native_availability(self):
        path = self.root / "observed.json"
        raw = b'{\r\n"name":"\\u4e2d"\r\n}'
        path.write_bytes(raw)
        provenance = {"file_inputs": {str(path): {"sha256": hashlib.sha256(raw).hexdigest(),
                                                  "byte_length": len(raw)}}}
        package = record_file_read_package(self.records, provenance)
        self.assertTrue(package["complete"])
        item = self.records.get_record(package["references"][0]["record_id"])
        self.assertFalse(item["payload"]["verified"])
        self.assertIsNone(item["payload"]["available_at"])
        self.assertEqual(verify_ledger(self.records.path)["integrity"], "ok")
        path.write_bytes(b"changed")
        self.assertFalse(record_file_read_package(self.records, provenance)["complete"])

    def test_sofascore_records_every_response_and_excludes_same_day_and_wrong_team(self):
        runtime = self.root / ".okooo-scraper/runtime"
        runtime.mkdir(parents=True)
        (runtime / "sofascore_team_ids.json").write_text(json.dumps({
            "test": {"a": {"team_id": 10, "name": "A"}}}))
        now = datetime.now(BEIJING)
        events = []
        for event_id, stamp, home_id in ((1, now - timedelta(days=1), 10),
                                         (2, now, 10), (3, now - timedelta(days=2), 99)):
            events.append({"id": event_id, "startTimestamp": int(stamp.timestamp()),
                           "status": {"type": "finished"}, "homeTeam": {"id": home_id},
                           "awayTeam": {"id": 20}, "homeScore": {"current": 2},
                           "awayScore": {"current": 1}, "winnerCode": 1})

        def get(url, **kwargs):
            if "/events/" in url:
                payload = {"events": events}
            elif "/statistics" in url:
                payload = {"statistics": []}
            else:
                payload = {"home": {"team": {"id": 10}, "formation": "4-4-2", "players": []}}
            return response(json.dumps(payload).encode(), url=url)

        with patch("sofascore_team_context.requests.get", side_effect=get) as http, \
                patch("sofascore_team_context.time.sleep"):
            result = build_team_state(str(self.root), "test", "A")
        self.assertEqual(http.call_count, 3)
        self.assertEqual(result["recent"], {"matches": 1, "points": 3, "gf": 2, "ga": 1})
        self.assertEqual(len(result["source_evidence"]["references"]), 3)
        self.assertFalse(result["source_evidence"]["feature_qualified"])
        self.assertEqual(len(self.records.list_records("source_response")), 3)

    def test_access_block_stops_aliases_and_other_team_with_failure_reference(self):
        for status in (401, 403, 429):
            with self.subTest(status=status), patch(
                "sofascore_team_context.requests.get",
                return_value=response(b"blocked", url="https://api.sofascore.com/api/v1/search/all",
                                      status=status)) as http:
                result = build_match_team_context(str(self.root), "test", "A", "B",
                                                  home_aliases=["Alias A", "Another A"])
                http.assert_called_once()
                self.assertFalse(result["ok"])
                self.assertEqual(result["home"]["status"], "access_blocked")
                self.assertFalse(result["away"]["diag"]["attempted"])
                ref = result["home"]["source_evidence"]["references"][0]
                raw, payload = load_source_response(self.records, ref)
                self.assertEqual(raw, b"blocked")
                self.assertFalse(payload["verified"])
                self.assertIsNone(payload["available_at"])

    def test_statistics_access_block_stops_lineup_and_remaining_events(self):
        runtime = self.root / ".okooo-scraper/runtime"
        runtime.mkdir(parents=True)
        (runtime / "sofascore_team_ids.json").write_text(json.dumps({
            "test": {"a": {"team_id": 10, "name": "A"}}}))
        event = {"id": 900, "startTimestamp": int((datetime.now(BEIJING)
            - timedelta(days=2)).timestamp()), "status": {"type": "finished"},
            "homeTeam": {"id": 10}, "awayTeam": {"id": 20}}

        def get(url, **kwargs):
            if "/events/" in url:
                return response(json.dumps({"events": [event, {**event, "id": 901}]}).encode(), url=url)
            return response(b"denied", url=url, status=403)

        with patch("sofascore_team_context.requests.get", side_effect=get) as http:
            value = build_team_state(str(self.root), "test", "A")
        self.assertEqual(http.call_count, 2)
        self.assertEqual(value["status"], "access_blocked")
        self.assertEqual(len(value["source_evidence"]["references"]), 2)

    def test_ssr_preserves_html_and_rejects_wrong_or_duplicate_native_event(self):
        from domain.native_source_facts import record_native_source_facts, load_native_source_batch
        url = "https://www.sofascore.com/football/match/a-b/Abc"
        event = {"id": 900, "homeTeam": {"id": 1, "name": "A"},
                 "awayTeam": {"id": 2, "name": "B"}, "startTimestamp": 1793383200,
                 "status": {"type": "notstarted"}}
        script = '<script id="__NEXT_DATA__" type="application/json">' + json.dumps({
            "props": {"pageProps": {"event": event}}}) + "</script>"
        raw = ("<html>" + script + "</html>").encode()

        def capture(body, entity="event:900", origin="network"):
            return capture_json_response(response(body, url=url), base_dir=self.root,
                provider="sofascore", source_url=url, entity=entity, origin=origin,
                document_format="sofascore_next_data_html")

        _, ref = capture(raw)
        self.assertEqual(load_source_response(self.records, ref)[0], raw)
        batch = record_native_source_facts(self.root, ref)
        checked = load_native_source_batch(self.records, batch)
        self.assertEqual(checked["parsed_rows"], 1)
        self.assertFalse(checked["model_qualified"])
        with self.assertRaises(ValueError):
            capture(raw, entity="event:901")
        with self.assertRaises(ValueError):
            capture(("<html>" + script + script + "</html>").encode())
        missing = b'<script id="__NEXT_DATA__">{"props":{"pageProps":{"event":null}}}</script>'
        with self.assertRaises(ValueError) as failure:
            capture(missing)
        failed_raw, failed_metadata = load_source_response(self.records, failure.exception.source_reference)
        self.assertEqual(failed_raw, missing)
        self.assertFalse(failed_metadata["verified"])
        _, imported = capture(raw, origin="imported")
        self.assertFalse(load_source_response(self.records, imported)[1]["verified"])
        with self.assertRaises(ValueError):
            decode_source_document(raw, {"provider": "sofascore",
                "source_url": "https://api.sofascore.com/api/v1/event/900",
                "source_entity": "900", "document_format": "sofascore_next_data_html"})
        with TemporaryDirectory() as directory:
            target = Path(directory)
            backup_ledger(self.root, target / "copy.sqlite3")
            restore_ledger(target / "copy.sqlite3", target / "restored")
            restored = RevisionRepository(target / "restored")
            self.assertEqual(load_source_response(restored, ref)[0], raw)
            self.assertEqual(load_native_source_batch(restored, batch)["parsed_rows"], 1)

    def test_team_translation_rejects_wrong_id_sport_dom_native_name_and_script(self):
        raw = team_html()
        metadata = {"provider": "dongqiudi", "source_url": "https://pc.dongqiudi.com/team/101",
                    "source_entity": "team:101", "document_format": "dongqiudi_team_html"}
        self.assertEqual(decode_source_document(raw, metadata)["chinese_name"], "甲队")
        changes = [
            raw.replace(b'contentId:101', b'contentId:102'),
            raw.replace(b'"soccer"', b'"basketball"'),
            raw.replace(b'englishName:"A"', b'englishName:"B"'),
            raw.replace(b'<h1', '<h1 class="tp-hero__name">假名</h1><h1'.encode()),
            raw.replace(b'name:b', b'name:untrusted'),
            raw.replace(b'("",', b'(run(),'),
        ]
        for body in changes:
            with self.subTest(body=body), self.assertRaises((ValueError, KeyError)):
                decode_source_document(body, metadata)
        with self.assertRaises(ValueError):
            decode_source_document(raw, {**metadata, "source_entity": "team:102"})

    def test_ssr_and_translation_coverage_are_observations_and_do_not_promote_model(self):
        from domain.production_feature_coverage import production_feature_coverage
        event = {"id": 900, "homeTeam": {"id": 1, "name": "A"},
                 "awayTeam": {"id": 2, "name": "B"}, "startTimestamp": 1793383200,
                 "status": {"type": "notstarted"}}
        raw = ('<script id="__NEXT_DATA__">' + json.dumps({
            "props": {"pageProps": {"event": event}}}) + "</script>").encode()
        url = "https://www.sofascore.com/football/match/a-b/Abc"
        capture_json_response(response(raw, url=url), base_dir=self.root, provider="sofascore",
            source_url=url, entity="event:900", document_format="sofascore_next_data_html")
        url = "https://pc.dongqiudi.com/team/101"
        capture_json_response(response(team_html(), url=url), base_dir=self.root, provider="dongqiudi",
            source_url=url, entity="team:101", document_format="dongqiudi_team_html")
        report = production_feature_coverage(self.root)
        self.assertEqual(report["source_failures"], [])
        self.assertEqual(report["ledger_writes"], 0)
        self.assertFalse(report["qualification_granted"])
        self.assertTrue(all(not league["production_ready"] for league in report["leagues"].values()))


if __name__ == "__main__":
    unittest.main()
