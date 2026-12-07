"""官网结构、原文完整性、来源隔离与失败阻断的隔离回归。"""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from domain.fotmob_history import fixtures, league_url, match
from domain.fotmob_runtime import inventory_url_matches, migrate_team_map, record_batch, refresh_history, resolve_batch
from storage.revisions import RevisionRepository


def html(document):
    return ('<script id="__NEXT_DATA__" type="application/json">' +
            json.dumps({"props": {"pageProps": document}}) + '</script>').encode()


class CandidateRevalidationTest(unittest.TestCase):
    def test_mixed_original_adapters_replay_without_current_package_substitution(self):
        from scripts import revalidate_candidate_delivery as repair
        from storage.revisions import digest
        for dependency_changed in (False, True):
            with self.subTest(changed=dependency_changed), TemporaryDirectory() as root:
                base = Path(root)
                repository = RevisionRepository(base)
                dependency = str(base/"domain/market_quality.py")
                originals = []
                for index, adapter in enumerate((None, None, None, "native_company_line_v1")):
                    package = {"models": {"frozen_parameter": .75},
                               "dependencies": {dependency: "old" if dependency_changed else "current"},
                               "recipe": index}
                    if adapter is not None:
                        package["company_line_adapter"] = adapter
                    route = repository.append("league_market_model_route", "premier_league", package)
                    linked = repair.market.reference(route)
                    inputs = {"route": linked, "identity": {"index": index}, "source": {"index": index},
                              "snapshot": {"index": index}, "as_of": f"2026-08-0{index+1}T12:00:00Z"}
                    calculated = {"target": {"league": "premier_league"},
                                  "adapter": adapter, "recipe": index,
                                  "probabilities": [.5, .3, .2]}
                    repository.append("league_market_inference_receipt", f"receipt-{index}",
                                      {"inputs": inputs, "calculated": calculated})
                    originals.append((package, inputs, calculated))
                before = repository.list_records("league_market_model_route")
                before_hash = digest(before)
                seen = []
                def calculate(actual_base, package, identity, source, snapshot, as_of):
                    index = identity["index"]
                    original, inputs, calculated = originals[index]
                    expected = deepcopy(original)
                    expected["dependencies"][dependency] = "current"
                    self.assertEqual(actual_base, base)
                    self.assertEqual(package, expected)
                    self.assertEqual((source, snapshot, as_of),
                                     (inputs["source"], inputs["snapshot"], inputs["as_of"]))
                    seen.append(index)
                    return deepcopy(calculated)
                with patch.object(repair, "BASE", base), \
                        patch.object(repair.activation.trial.score, "ROUTES", ("premier_league",)), \
                        patch.object(repair.activation, "status", return_value={
                            "status": "READY", "leagues": {"premier_league": {"authorized": True}}}), \
                        patch.object(repair.market, "selected_route", return_value=linked), \
                        patch.object(repair.clean, "selected_route", return_value=None), \
                        patch.object(repair.market, "sha", return_value="current"), \
                        patch.object(repair.market, "source_rows", return_value=[]) as sources, \
                        patch.object(repair.market, "verify_historical", return_value={"verified": True}) as history, \
                        patch.object(repair.market, "calculate", side_effect=calculate) as replay:
                    report = repair.revalidate(apply=True if not dependency_changed else False,
                                               verify_frozen=True)
                    self.assertEqual(replay.call_count, 3)
                    replay.side_effect = None
                    replay.return_value = {"probabilities": [.6, .3, .1]}
                    with self.assertRaisesRegex(ValueError, "frozen_compatibility_recomputation_conflict"):
                        repair.revalidate(apply=True, verify_frozen=True)
                self.assertEqual(seen, [1, 2, 3])
                self.assertEqual(replay.call_count, 4)
                self.assertEqual(sources.call_count, 2)
                sources.assert_called_with(base.parent)
                self.assertEqual(history.call_count, 2)
                history.assert_called_with(base, [])
                self.assertEqual(len(report["frozen_checks"]), 3)
                self.assertTrue(report["old_records_unchanged"])
                self.assertFalse(report["models_retrained"])
                self.assertEqual(digest(repository.list_records("league_market_model_route")), before_hash)
                if not dependency_changed:
                    self.assertEqual(report["status"], "READY")
                    self.assertEqual(report["compatibility_status"], "VERIFIED")
                    self.assertEqual(report["changed_routes"], [])
                else:
                    self.assertEqual(report["status"], "VERIFIED")
                    self.assertEqual(len(report["changed_routes"]), 1)


class FotmobHistoryTest(unittest.TestCase):
    def test_parsed_cache_preserves_hash_time_identity_and_mutation_checks(self):
        import domain.fotmob_runtime as runtime
        linked = self.batch()
        runtime._parsed_matches.clear()
        kwargs = dict(league="premier_league", season="2026",
                      as_of=datetime.now(timezone.utc).isoformat())
        with patch.object(runtime, "match", wraps=runtime.match) as parse:
            first = resolve_batch(self.repository, linked, **kwargs)
            first[2][0]["xg"]["home"] = 999
            second = resolve_batch(self.repository, linked, **kwargs)
            self.assertEqual(second[2][0]["xg"]["home"], 1.5)
            self.assertEqual(parse.call_count, 1)
            with self.assertRaisesRegex(ValueError, "unavailable"):
                resolve_batch(self.repository, linked, **dict(kwargs, as_of="2026-01-01T00:00:00Z"))
            changed = deepcopy(self.expected)
            changed["native_event_id"] = "124"
            with self.assertRaisesRegex(ValueError, "identity_or_time"):
                runtime.verified_match(html(self.document), changed)
            with patch.object(runtime, "parser_hash", return_value="new-parser"), \
                    self.assertRaisesRegex(ValueError, "invalid_or_unavailable"):
                resolve_batch(self.repository, linked, **kwargs)
            original_load = runtime.load_input_object
            def corrupted(repository, reference):
                text = original_load(repository, reference)
                return text + " " if reference != second[0]["inventory_object"] else text
            with patch.object(runtime, "load_input_object", side_effect=corrupted), \
                    self.assertRaisesRegex(ValueError, "hash_or_capture_conflict"):
                resolve_batch(self.repository, linked, **kwargs)

    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.repository = RevisionRepository(self.root)
        self.entry = {"id": "123", "home": {"id": "10", "name": "A"},
                      "away": {"id": "20", "name": "B"},
                      "status": {"utcTime": "2026-08-01T19:00:00Z", "finished": True,
                                 "cancelled": False, "awarded": False, "scoreStr": "1 - 0"}}
        self.league = {"details": {"id": 47, "selectedSeason": "2026/2027"},
                       "fixtures": {"allMatches": [self.entry]}}
        self.document = {
            "general": {"matchId": "123", "leagueId": 47,
                        "matchTimeUTCDate": "2026-08-01T19:00:00.000Z", "finished": True,
                        "homeTeam": {"id": 10}, "awayTeam": {"id": 20}},
            "header": {"status": deepcopy(self.entry["status"]),
                       "teams": [{"id": 10, "score": 1}, {"id": 20, "score": 0}]},
            "content": {"stats": {"Periods": {"All": {"stats": [
                {"stats": [{"key": "expected_goals", "type": "text", "stats": ["1.50", "0.00"]}]}]}}},
                "shotmap": {"shots": [{"teamId": 10, "expectedGoals": .8}]}}}
        self.expected = fixtures(html(self.league), "premier_league", "2026")[0]

    def captured(self, raw, url):
        return {"raw": raw, "metadata": {"url": url, "final_url": url, "http_status": 200,
            "captured_at": datetime.now(timezone.utc).isoformat(), "bytes": len(raw),
            "sha256": hashlib.sha256(raw).hexdigest()}}

    def batch(self):
        return record_batch(self.root, "premier_league", "2026",
                            self.captured(html(self.league), league_url("premier_league", "2026")),
                            {"123": self.captured(html(self.document), self.expected["url"])})

    def test_fixtures_duplicate_and_wrong_season_are_rejected(self):
        self.league["fixtures"]["allMatches"].append(deepcopy(self.entry))
        with self.assertRaisesRegex(ValueError, "duplicate"):
            fixtures(html(self.league), "premier_league", "2026")
        with self.assertRaisesRegex(ValueError, "season_conflict"):
            fixtures(html(self.league), "premier_league", "2025")

    def test_fixtures_cancelled_finished_is_excluded_from_training(self):
        self.entry["status"]["cancelled"] = True
        self.entry["status"].pop("awarded")
        row = fixtures(html(self.league), "premier_league", "2026")[0]
        self.assertEqual(row["status"], "cancelled")
        self.assertIsNone(row["score"])

    def test_only_verified_inventory_second_conflict_is_corrected(self):
        self.league["details"]["selectedSeason"] = "2024/2025"
        self.entry.update(id="4506360", home={"id": "8456", "name": "Manchester City"},
                          away={"id": "10204", "name": "Brighton & Hove Albion"})
        self.entry["status"].update(utcTime="2025-03-15T15:00:01Z", scoreStr="2 - 2")
        row = fixtures(html(self.league), "premier_league", "2024")[0]
        self.assertEqual(row["kickoff"], "2025-03-15T15:00:00+00:00")
        self.assertEqual(row["kickoff_correction"]["original_kickoff"], "2025-03-15T15:00:01+00:00")
        self.entry["id"] = "4506361"
        other = fixtures(html(self.league), "premier_league", "2024")[0]
        self.assertEqual(other["kickoff"], "2025-03-15T15:00:01+00:00")
        self.assertNotIn("kickoff_correction", other)

    def test_match_uses_published_team_xg_even_when_shot_sum_differs(self):
        fact = match(html(self.document), self.expected)
        self.assertEqual(fact["xg"], {"home": 1.5, "away": 0.})
        self.assertEqual(fact["shot_xg_sum_diagnostic"]["home"], .8)
        self.assertFalse(fact["shot_sum_equivalence_claimed"])
        self.assertEqual(fact["score_period"], "provider_unspecified")

    def test_result_period_requires_fulltime_and_matching_second_half_end(self):
        from domain.prematch_information import match_result
        status = self.document["header"]["status"]
        status.update(reason={"short": "FT", "shortKey": "fulltime_short"},
                      halfs={"secondHalfEnded": "22:37:57", "gameEnded": "22:37:57",
                             "firstExtraHalfStarted": "", "secondExtraHalfStarted": ""},
                      whoLostOnPenalties=None)
        original = deepcopy(self.expected)
        parsed = match_result(self.document, self.expected)
        self.assertEqual(parsed["score_period"], "normaltime")
        self.assertEqual(self.expected, original)
        for change in ({"reason": {}}, {"whoLostOnPenalties": "away"},
                       {"halfs": {}}, {"halfs": dict(status["halfs"], firstExtraHalfStarted="22:40")},
                       {"halfs": dict(status["halfs"], gameEnded="23:10")}):
            with self.subTest(change=change):
                d = deepcopy(self.document)
                d["header"]["status"].update(change)
                self.assertEqual(match_result(d, self.expected)["score_period"], "provider_unspecified")
        self.document["general"]["matchId"] = "999"
        with self.assertRaisesRegex(ValueError, "identity"):
            match_result(self.document, self.expected)

    def test_company_line_adapter_preserves_legacy_and_rejects_conflicting_aliases(self):
        from domain.league_market_runtime import company_line_snapshot
        quote = {"亚值": {"companies": [{"company": "Bet365",
            "initial": {"line": -.25}, "final": {"line": -.5}}]}}
        before = deepcopy(quote)
        self.assertIs(company_line_snapshot(quote, {}), quote)
        fixed = company_line_snapshot(quote, {"company_line_adapter": "native_company_line_v1"})
        self.assertEqual(fixed["亚值"]["companies"][0]["final"]["handicap_value"], -.5)
        self.assertEqual(quote, before)
        quote["亚值"]["companies"][0]["final"]["handicap_value"] = .5
        with self.assertRaisesRegex(ValueError, "alias_conflict"):
            company_line_snapshot(quote, {"company_line_adapter": "native_company_line_v1"})

    def test_result_capture_upgrades_existing_unspecified_and_replays_raw(self):
        import gzip
        from domain.prematch_information import capture_results
        from domain.freeze_scoring import resolve_result
        self.document["header"]["status"].update(
            reason={"short": "FT", "shortKey": "fulltime_short"},
            halfs={"secondHalfEnded": "22:37:57", "gameEnded": "22:37:57",
                   "firstExtraHalfStarted": "", "secondExtraHalfStarted": ""},
            whoLostOnPenalties=None)
        target = {"id": "fotmob:123", "league": "premier_league", "season": "2026",
                  "kickoff": self.expected["kickoff"], "home_id": "10", "away_id": "20"}
        old = self.repository.append("prematch_information_result", target["id"],
                                     {"fact": self.expected, "score_period": "provider_unspecified"})
        now = datetime.now(timezone.utc)
        owner = self
        class Clock(datetime):
            @classmethod
            def now(cls, tz=None):
                return (now+timedelta(minutes=11)).astimezone(tz)
        def fetch(capture, url, **kwargs):
            document = owner.league if "/leagues/" in url else owner.document
            raw = html(document)
            source = {"raw_file": f"raw/{len(capture.sources)}.gz", "url": url,
                      "sha256": hashlib.sha256(raw).hexdigest(),
                      "captured_at": Clock.now(timezone.utc).isoformat()}
            (capture.root/source["raw_file"]).write_bytes(gzip.compress(raw))
            capture.sources.append(source)
            return document, source
        with patch("domain.prematch_information.datetime", Clock), \
                patch("storage.revisions.datetime", Clock), \
                patch("collectors.fotmob_prematch.Capture.fetch", fetch):
            capture_results(self.root, [{"payload": {"target": target}}])
            rows = self.repository.history("prematch_information_result", target["id"])
            self.assertEqual(len(rows), 2)
            self.assertEqual(rows[0]["record_id"], old["record_id"])
            as_of = (Clock.now(timezone.utc)+timedelta(seconds=1)).isoformat()
            resolved = resolve_result(self.repository, target, as_of=as_of)
            self.assertEqual(resolved[1]["score_period"], "normaltime")
            capture_results(self.root, [{"payload": {"target": target}}])
            self.assertEqual(len(self.repository.history("prematch_information_result", target["id"])), 2)
            altered = deepcopy(rows[-1]["payload"])
            altered["fact"]["score_period_evidence"]["reason"]["short"] = "AET"
            self.repository.append("prematch_information_result", target["id"], altered)
            with self.assertRaisesRegex(ValueError, "recomputation_conflict"):
                resolve_result(self.repository, target, as_of=as_of)

    def test_local_result_reuse_failure_does_not_reset_remote_cooldown(self):
        from domain.prematch_information import capture_results
        now = datetime.now(timezone.utc)
        target = {"id": "fotmob:123", "league": "premier_league", "season": "2026",
                  "kickoff": self.expected["kickoff"], "home_id": "10", "away_id": "20"}
        key = "premier_league:2026"
        self.repository.append("prematch_information_result_failure", key, {
            "error": "remote access blocked", "access_blocked": True,
            "observed_at": (now-timedelta(minutes=30)).isoformat()})
        with patch("domain.prematch_information.reuse_result_pages",
                   side_effect=ValueError("stale local parser")) as reuse, \
                patch("domain.prematch_information.Capture", autospec=True) as capture:
            capture_results(self.root, [{"payload": {"target": target}}])
        reuse.assert_called_once()
        capture.assert_not_called()
        self.assertEqual(len(self.repository.history("prematch_information_result_failure", key)), 2)
        later = now+timedelta(minutes=31)
        with patch("domain.prematch_information.datetime") as clock, \
                patch("domain.prematch_information.reuse_result_pages",
                      side_effect=ValueError("stale local parser")) as reuse, \
                patch("domain.prematch_information.Capture", autospec=True) as capture:
            clock.now.return_value = later
            capture.return_value.session = Mock(spec=["close"])
            capture.return_value.sources = []
            capture.return_value.fetch.side_effect = ValueError("isolated remote failure")
            capture_results(self.root, [{"payload": {"target": target}}])
        reuse.assert_called_once()
        capture.assert_called_once()
        capture.return_value.fetch.assert_called_once_with(league_url("premier_league", "2026"))
        capture.return_value.session.close.assert_called_once()

    def test_match_wrong_event_and_changed_kickoff_are_rejected(self):
        for field, value in (("matchId", "124"), ("matchTimeUTCDate", "2026-08-01T20:00:00Z")):
            with self.subTest(field=field):
                document = deepcopy(self.document)
                document["general"][field] = value
                with self.assertRaisesRegex(ValueError, "identity_or_time_conflict"):
                    match(html(document), self.expected)

    def test_match_reversed_sides_are_rejected(self):
        self.document["header"]["teams"].reverse()
        with self.assertRaisesRegex(ValueError, "team_or_score_conflict"):
            match(html(self.document), self.expected)

    def test_match_missing_xg_and_conflicting_duplicate_values_are_rejected(self):
        groups = self.document["content"]["stats"]["Periods"]["All"]["stats"]
        groups.append({"stats": [{"key": "expected_goals", "type": "text", "stats": [1.6, 0]}]})
        with self.assertRaisesRegex(ValueError, "xg_conflicting"):
            match(html(self.document), self.expected)
        groups.clear()
        with self.assertRaisesRegex(ValueError, "xg_missing"):
            match(html(self.document), self.expected)

    def test_record_and_resolve_preserve_raw_and_do_not_backdate_availability(self):
        linked = self.batch()
        body, rows, facts = resolve_batch(self.repository, linked, league="premier_league",
                                          season="2026", as_of=datetime.now(timezone.utc).isoformat())
        self.assertEqual(len(rows), 1)
        self.assertEqual(facts[0]["xg"]["home"], 1.5)
        self.assertFalse(body["historical_availability_backdated"])
        self.assertEqual(len(self.repository.list_records("model_activation")), 0)
        with self.assertRaisesRegex(ValueError, "unavailable"):
            resolve_batch(self.repository, linked, league="premier_league", season="2026",
                          as_of="2026-08-02T00:00:00+00:00")

    def test_record_incomplete_coverage_and_tampered_raw_are_rejected(self):
        inventory = self.captured(html(self.league), league_url("premier_league", "2026"))
        with self.assertRaisesRegex(ValueError, "coverage"):
            record_batch(self.root, "premier_league", "2026", inventory, {})
        document = self.captured(html(self.document), self.expected["url"])
        document["metadata"]["sha256"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "capture_invalid"):
            record_batch(self.root, "premier_league", "2026", inventory, {"123": document})

    def test_resolve_wrong_league_and_reference_hash_are_rejected(self):
        linked = self.batch()
        for changes in ({"league": "serie_a"}, {"linked": {**linked, "payload_hash": "0" * 64}}):
            kwargs = {"linked": linked, "league": "premier_league", "season": "2026",
                      "as_of": datetime.now(timezone.utc).isoformat(), **changes}
            with self.assertRaisesRegex(ValueError, "invalid"):
                resolve_batch(self.repository, **kwargs)

    def test_migrate_ids_requires_multiple_matching_fixtures_and_does_not_compare_xg(self):
        new = match(html(self.document), self.expected)
        new2 = {**deepcopy(new), "native_event_id": "124", "kickoff": "2026-08-09T19:00:00+00:00"}
        old, old2 = deepcopy(new), deepcopy(new2)
        for event, fact in (("1", old), ("2", old2)):
            fact["native_event_id"] = event
            fact["teams"]["home"]["team_id"] = "90"
            fact["xg"]["home"] = 9.
        binding = {"甲": {"team_id": "90", "dependencies": [
            {"event_id": "1", "side": "home"}, {"event_id": "2", "side": "home"}]}}
        mapping = migrate_team_map({}, [old, old2], [new, new2], binding, {}, "premier_league")
        self.assertEqual(mapping["甲"]["team_id"], "10")
        self.assertEqual(len(mapping["甲"]["dependencies"]), 2)
        with self.assertRaisesRegex(ValueError, "multiple_fixture"):
            migrate_team_map({}, [old, old2], [new], binding, {}, "premier_league")

    def test_refresh_http_denial_does_not_fall_back_or_create_success_batch(self):
        self.batch()
        before = len(self.repository.list_records("fotmob_history_batch"))
        response = Mock(spec=["status_code", "url"])
        response.status_code, response.url = 403, league_url("premier_league", "2026")
        with patch("requests.get", return_value=response) as get:
            with self.assertRaisesRegex(ValueError, "blocked:403"):
                refresh_history(self.root, "premier_league", "2026")
            get.assert_called_once()
        self.assertEqual(before, len(self.repository.list_records("fotmob_history_batch")))
        from requests.exceptions import ConnectTimeout, ReadTimeout
        from domain.league_market_runtime import prediction_result
        for error_type in (ConnectTimeout, ReadTimeout):
            error = error_type("transient connection failure")
            with self.subTest(error=error_type.__name__), patch("requests.get", side_effect=error) as get:
                with self.assertRaises(error_type):
                    refresh_history(self.root, "premier_league", "2026")
                get.assert_called_once()
            failure = error.fotmob_refresh_failure
            self.assertTrue(failure["retryable"])
            self.assertEqual(failure["status"], "transient_error")
            self.assertEqual(failure["error_type"], error_type.__name__)
            self.assertEqual(before, len(self.repository.list_records("fotmob_history_batch")))
            package = {"models": {"training_ids": {"market": []}}}
            with patch("domain.league_market_runtime.resolve_route", return_value=package), \
                    patch("domain.fotmob_runtime.refresh_history", side_effect=error):
                result = prediction_result(self.root, {}, {"passed": True}, league="premier_league",
                    match_date="2026-11-08", current_odds={}, home_team="A", away_team="B",
                    match_time="23:00", realtime={"okooo": {"refreshed": True}}, analysis_context={})
            self.assertEqual(result["candidate_execution_failure"], failure)
            self.assertTrue(result["prediction_blocked"])
            self.assertEqual(result["probabilities"], {})

    def test_only_same_host_same_league_same_season_canonical_slug_is_accepted(self):
        requested = league_url("serie_a", "2026")
        final = requested.replace("/serie-a?", "/serie?")
        self.assertTrue(inventory_url_matches(requested, final, "serie_a", "2026"))
        for changed in (final.replace("www.fotmob.com", "other.example"),
                        final.replace("/55/", "/47/"), final.replace("2026-2027", "2025-2026"),
                        final.replace("https:", "http:"), final + "&extra=1"):
            with self.subTest(final=changed):
                self.assertFalse(inventory_url_matches(requested, changed, "serie_a", "2026"))
        self.assertFalse(inventory_url_matches(final, final, "serie_a", "2026"))
        self.assertFalse(inventory_url_matches(requested, final, "premier_league", "2026"))

    def test_canonical_inventory_refresh_preserves_requested_and_final_urls(self):
        self.league["details"]["id"] = self.document["general"]["leagueId"] = 55
        expected = fixtures(html(self.league), "serie_a", "2026")[0]
        requested = league_url("serie_a", "2026")
        canonical = requested.replace("/serie-a?", "/serie?")
        record_batch(
            self.root, "serie_a", "2026", self.captured(html(self.league), requested),
            {"123": self.captured(html(self.document), expected["url"])})
        response = Mock(status_code=200, url=canonical, content=html(self.league))
        with patch("requests.get", return_value=response) as get:
            linked = refresh_history(self.root, "serie_a", "2026")
            get.assert_called_once_with(requested, timeout=(5, 15))
        body, rows, facts = resolve_batch(self.repository, linked, league="serie_a",
            season="2026", as_of=datetime.now(timezone.utc).isoformat())
        self.assertEqual(body["inventory_source"]["url"], requested)
        self.assertEqual(body["inventory_source"]["final_url"], canonical)
        self.assertEqual(len(rows), 1)
        self.assertEqual(facts[0]["xg"], {"home": 1.5, "away": 0.})
        self.assertFalse(body["historical_availability_backdated"])

    def test_resolve_revalidates_inventory_origin_status_and_capture_time(self):
        linked = self.batch()
        original = self.repository.get_record(linked["record_id"])["payload"]
        for field, value in (("final_url", "https://other.example/"),
                             ("url", league_url("serie_a", "2026")),
                             ("http_status", 403), ("captured_at", "2099-01-01T00:00:00Z")):
            with self.subTest(field=field):
                body = deepcopy(original)
                body["inventory_source"][field] = value
                row = self.repository.append("fotmob_history_batch", "premier_league:2026", body)
                with self.assertRaisesRegex(ValueError, "inventory_capture_invalid"):
                    resolve_batch(self.repository, row, league="premier_league", season="2026",
                                  as_of=datetime.now(timezone.utc).isoformat())

    def test_canonical_slug_does_not_allow_wrong_raw_league_or_season(self):
        requested = league_url("serie_a", "2026")
        inventory = self.captured(html(self.league), requested)
        inventory["metadata"]["final_url"] = requested.replace("/serie-a?", "/serie?")
        with self.assertRaisesRegex(ValueError, "league_season_conflict"):
            record_batch(self.root, "serie_a", "2026", inventory, {})
        self.league["details"].update(id=55, selectedSeason="2025/2026")
        inventory = self.captured(html(self.league), requested)
        inventory["metadata"]["final_url"] = requested.replace("/serie-a?", "/serie?")
        with self.assertRaisesRegex(ValueError, "season_conflict"):
            record_batch(self.root, "serie_a", "2026", inventory, {})

    def test_match_document_redirect_remains_blocked(self):
        self.league["details"]["id"] = 55
        requested = league_url("serie_a", "2026")
        response = Mock(status_code=200, url=requested, content=html(self.league))
        document = Mock(status_code=200, url="https://www.fotmob.com/other", content=b"")
        with patch("requests.get", side_effect=[response, document]):
            with self.assertRaisesRegex(ValueError, "redirect_blocked:200"):
                refresh_history(self.root, "serie_a", "2026")
        self.assertEqual(self.repository.list_records("fotmob_history_batch"), [])

    def test_unverified_inventory_redirect_does_not_create_success_batch(self):
        response = Mock(status_code=200, url="https://www.fotmob.com/login", content=b"")
        with patch("requests.get", return_value=response):
            with self.assertRaisesRegex(ValueError, "redirect_blocked:200"):
                refresh_history(self.root, "serie_a", "2026")
        self.assertEqual(self.repository.list_records("fotmob_history_batch"), [])
