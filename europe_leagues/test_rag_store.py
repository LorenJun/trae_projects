import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from runtime.rag_store import (
    _annotate_review_dimensions,
    _build_query,
    _derive_review_tags,
    _iter_case_documents,
    _load_rag_artifacts,
    _odds_history_records,
    _rating_similarity_bonus,
    _rag_source_state,
    _select_top_group,
    _snapshot_market_records,
    _temporal_bonus,
    retrieve_hybrid_context,
    retrieve_structured_cases,
)


class RagTemporalScoringTest(unittest.TestCase):
    def test_temporal_bonus_prefers_same_season_and_recent_cases(self):
        query = _build_query(
            league_code="la_liga",
            home_team="巴塞罗那",
            away_team="皇家马德里",
            market_snapshot={},
            match_date="2026-05-15",
            analysis_context={},
        )
        same_season_near = _temporal_bonus({"match_date": "2026-04-20"}, query)
        adjacent_season = _temporal_bonus({"match_date": "2024-10-20"}, query)
        far_history = _temporal_bonus({"match_date": "2023-04-20"}, query)

        self.assertTrue(same_season_near["season_match"])
        self.assertGreater(same_season_near["season_bonus"], adjacent_season["season_bonus"])
        self.assertGreater(same_season_near["time_decay_bonus"], adjacent_season["time_decay_bonus"])
        self.assertGreater(adjacent_season["temporal_bonus"], far_history["temporal_bonus"])

    def test_temporal_bonus_ignores_future_matches(self):
        query = _build_query(
            league_code="la_liga",
            home_team="巴塞罗那",
            away_team="皇家马德里",
            market_snapshot={},
            match_date="2026-05-15",
            analysis_context={},
        )
        future_case = _temporal_bonus({"match_date": "2026-05-18"}, query)

        self.assertEqual(future_case["temporal_bonus"], 0.0)
        self.assertEqual(future_case["season_bonus"], 0.0)
        self.assertEqual(future_case["time_decay_bonus"], 0.0)
        self.assertIsNone(future_case["month_gap"])

    def test_temporal_bonus_gracefully_degrades_for_missing_or_bad_dates(self):
        query = _build_query(
            league_code="la_liga",
            home_team="巴塞罗那",
            away_team="皇家马德里",
            market_snapshot={},
            match_date="",
            analysis_context={},
        )
        missing = _temporal_bonus({"match_date": ""}, query)
        malformed = _temporal_bonus({"match_date": "not-a-date"}, query)

        self.assertEqual(missing["temporal_bonus"], 0.0)
        self.assertEqual(missing["season_bonus"], 0.0)
        self.assertEqual(missing["time_decay_bonus"], 0.0)
        self.assertEqual(malformed["temporal_bonus"], 0.0)
        self.assertFalse(malformed["season_match"])

    def test_select_top_group_exposes_temporal_fields(self):
        doc = {
            "match_id": "hist-1",
            "league_code": "la_liga",
            "league_name": "西甲",
            "competition_stage_name": "",
            "match_date": "2026-04-20",
            "home_team": "马竞",
            "away_team": "塞维利亚",
            "prediction": "主胜",
            "confidence": 0.61,
            "actual_score": "2-1",
            "actual_result": "主胜",
            "storage_mode": "archive",
            "risk_points": [],
            "predicted_ou_direction": "大球",
            "ou_line": 2.5,
            "predicted_scores": ["2-1"],
            "case_type": "prediction_case",
            "text": "西甲 | 马竞 vs 塞维利亚",
        }
        selected = _select_top_group(
            [
                (
                    8.6,
                    3.1,
                    1.2,
                    2.4,
                    doc,
                    {
                        "season": "2025-2026",
                        "season_match": True,
                        "season_distance": 0,
                        "month_gap": 0.8,
                        "season_bonus": 0.35,
                        "time_decay_bonus": 0.234,
                        "temporal_bonus": 0.584,
                    },
                )
            ],
            "prediction_case",
            top_k=3,
            min_score=0.75,
        )

        self.assertEqual(len(selected), 1)
        self.assertEqual(selected[0]["season"], "2025-2026")
        self.assertTrue(selected[0]["season_match"])
        self.assertAlmostEqual(selected[0]["season_bonus"], 0.35)
        self.assertAlmostEqual(selected[0]["time_decay_bonus"], 0.234)
        self.assertAlmostEqual(selected[0]["temporal_bonus"], 0.584)

    def test_retrieve_hybrid_context_uses_temporal_score_to_prefer_prediction_cases(self):
        documents = [
            {
                "match_id": "pred-near",
                "league_code": "la_liga",
                "league_name": "西甲",
                "competition_stage_name": "",
                "competition_bucket": "domestic_league",
                "match_date": "2026-05-10",
                "home_team": "历史主队",
                "away_team": "历史客队",
                "prediction": "主胜",
                "confidence": 0.6,
                "actual_score": "1-0",
                "actual_result": "主胜",
                "storage_mode": "archive",
                "risk_points": [],
                "predicted_ou_direction": "",
                "ou_line": 2.5,
                "predicted_scores": ["1-0"],
                "case_type": "prediction_case",
                "text": "西甲 历史主队 历史客队",
                "terms": ["西甲", "历史主队", "历史客队"],
                "term_counts": {"西甲": 1, "历史主队": 1, "历史客队": 1},
                "doc_length": 3,
                "completed": True,
            },
            {
                "match_id": "pred-far",
                "league_code": "la_liga",
                "league_name": "西甲",
                "competition_stage_name": "",
                "competition_bucket": "domestic_league",
                "match_date": "2024-05-10",
                "home_team": "历史主队",
                "away_team": "历史客队",
                "prediction": "主胜",
                "confidence": 0.6,
                "actual_score": "1-0",
                "actual_result": "主胜",
                "storage_mode": "archive",
                "risk_points": [],
                "predicted_ou_direction": "",
                "ou_line": 2.5,
                "predicted_scores": ["1-0"],
                "case_type": "prediction_case",
                "text": "西甲 历史主队 历史客队",
                "terms": ["西甲", "历史主队", "历史客队"],
                "term_counts": {"西甲": 1, "历史主队": 1, "历史客队": 1},
                "doc_length": 3,
                "completed": True,
            },
            {
                "match_id": "market-near",
                "league_code": "la_liga",
                "league_name": "西甲",
                "competition_stage_name": "",
                "competition_bucket": "domestic_league",
                "match_date": "2026-05-10",
                "home_team": "历史主队",
                "away_team": "历史客队",
                "prediction": "",
                "confidence": None,
                "actual_score": "1-0",
                "actual_result": "主胜",
                "storage_mode": "archive",
                "risk_points": [],
                "predicted_ou_direction": "",
                "ou_line": 2.5,
                "predicted_scores": [],
                "case_type": "market_case",
                "text": "西甲 历史主队 历史客队",
                "terms": ["西甲", "历史主队", "历史客队"],
                "term_counts": {"西甲": 1, "历史主队": 1, "历史客队": 1},
                "doc_length": 3,
                "completed": True,
            },
        ]
        index_payload = {
            "document_count": len(documents),
            "avgdl": 3.0,
            "document_frequencies": {"西甲": 3, "历史主队": 3, "历史客队": 3},
        }
        with patch("runtime.rag_store._load_rag_artifacts", return_value=({"cases": documents}, index_payload)):
            result = retrieve_hybrid_context(
                None,
                league_code="la_liga",
                home_team="历史主队",
                away_team="历史客队",
                market_snapshot={},
                match_date="2026-05-15",
                top_k=3,
                min_score=0.0,
            )

        self.assertEqual(result["similar_cases"][0]["match_id"], "pred-near")
        self.assertEqual(result["similar_cases"][1]["match_id"], "pred-far")
        base_score_near = (
            result["similar_cases"][0]["bm25_score"]
            + result["similar_cases"][0]["market_bonus"]
            + result["similar_cases"][0]["structured_bonus"]
        )
        base_score_far = (
            result["similar_cases"][1]["bm25_score"]
            + result["similar_cases"][1]["market_bonus"]
            + result["similar_cases"][1]["structured_bonus"]
        )
        self.assertAlmostEqual(base_score_near, base_score_far)
        self.assertGreater(result["similar_cases"][0]["temporal_bonus"], result["similar_cases"][1]["temporal_bonus"])
        self.assertGreater(result["similar_cases"][0]["similarity_score"], result["similar_cases"][1]["similarity_score"])
        self.assertEqual(result["market_cases"][0]["match_id"], "market-near")
        self.assertGreater(result["market_cases"][0]["temporal_bonus"], 0.0)


    def test_load_rag_artifacts_rebuilds_once_when_artifacts_missing(self):
        rebuilt = {"cases": [{"match_id": "m1"}], "index": {"document_frequencies": {"x": 1}}}
        with tempfile.TemporaryDirectory() as temp_dir, patch(
            "runtime.rag_store.build_hybrid_rag_index", return_value=rebuilt
        ) as mock_build:
            cases_payload, index_payload = _load_rag_artifacts(base_dir=temp_dir, limit=5)

        self.assertEqual(cases_payload, rebuilt)
        self.assertEqual(index_payload, rebuilt["index"])
        mock_build.assert_called_once_with(base_dir=temp_dir, limit=5)

    def test_load_rag_artifacts_rebuilds_when_archive_source_changes(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            base = Path(temp_dir)
            runtime = base / ".okooo-scraper" / "runtime"
            runtime.mkdir(parents=True)
            archive = runtime / "prediction_archive.json"
            archive.write_text(json.dumps({"m1": {"match_id": "m1"}}), encoding="utf-8")
            (runtime / "rag_cases.json").write_text(
                json.dumps({"cases": [{"match_id": "old"}]}), encoding="utf-8"
            )
            (runtime / "rag_index.json").write_text(
                json.dumps({"document_frequencies": {"old": 1}}), encoding="utf-8"
            )
            (runtime / "rag_registry.json").write_text(
                json.dumps({"source_state": _rag_source_state(str(base))}), encoding="utf-8"
            )
            archive.write_text(
                json.dumps({"m1": {"match_id": "m1"}, "m2": {"match_id": "m2"}}),
                encoding="utf-8",
            )
            rebuilt = {
                "cases": [{"match_id": "new"}],
                "index": {"document_frequencies": {"new": 1}},
            }
            with patch(
                "runtime.rag_store.build_hybrid_rag_index", return_value=rebuilt
            ) as mock_build:
                cases_payload, index_payload = _load_rag_artifacts(
                    base_dir=str(base), limit=5
                )

        self.assertEqual(cases_payload, rebuilt)
        self.assertEqual(index_payload, rebuilt["index"])
        mock_build.assert_called_once_with(base_dir=str(base), limit=5)

    def test_stale_rag_rebuild_during_frozen_inference_is_memory_only(self):
        rebuilt = {
            "cases": [{"match_id": "fresh"}],
            "index": {"document_frequencies": {"fresh": 1}},
        }
        with tempfile.TemporaryDirectory() as temp_dir, patch(
            "runtime.rag_store.build_hybrid_rag_index", return_value=rebuilt
        ) as mock_build, patch(
            "storage.frozen_inputs.snapshot_state", return_value={"run_id": "frozen"}
        ):
            cases_payload, index_payload = _load_rag_artifacts(
                base_dir=temp_dir, limit=5
            )

        self.assertEqual(cases_payload, rebuilt)
        self.assertEqual(index_payload, rebuilt["index"])
        mock_build.assert_called_once_with(
            base_dir=temp_dir, limit=5, persist=False
        )

    def test_retrieve_structured_cases_passes_match_date_through_query(self):
        result = {
            "mode": "hybrid-structured-bm25-v2",
            "query": {"match_date": "2026-05-15", "season": "2025-2026"},
            "summary": {},
            "similar_cases": [{"match_id": "pred-near"}],
            "market_cases": [],
            "upset_cases": [],
        }
        with patch("runtime.rag_store.retrieve_hybrid_context", return_value=result) as mock_retrieve:
            payload = retrieve_structured_cases(
                None,
                league_code="la_liga",
                home_team="历史主队",
                away_team="历史客队",
                market_snapshot={},
                match_id="match-1",
                match_date="2026-05-15",
                top_k=3,
            )

        self.assertEqual(payload["query"]["match_date"], "2026-05-15")
        mock_retrieve.assert_called_once_with(
            None,
            league_code="la_liga",
            home_team="历史主队",
            away_team="历史客队",
            market_snapshot={},
            match_id="match-1",
            match_date="2026-05-15",
            analysis_context=None,
            top_k=3,
        )


class RagReviewTagTest(unittest.TestCase):
    def test_future_outcomes_cannot_change_prior_tags_or_bm25(self):
        from copy import deepcopy
        import runtime.rag_store as rag
        past = {"case_type": "prediction_case", "match_id": "old", "match_date": "2026-10-01",
                "league_code": "la_liga", "league_name": "La Liga", "home_team": "A", "away_team": "B",
                "prediction": "draw", "actual_result": "draw", "actual_score": "1-1", "completed": True,
                "ou_line": 2.5, "text": "la_liga A B", "terms": ["la_liga", "a", "b"], "doc_length": 3,
                "term_counts": {"la_liga": 1, "a": 1, "b": 1}}
        future = {**past, "match_id": "future", "match_date": "2026-11-03",
                  "prediction": "主胜", "actual_result": "客胜", "actual_score": "0-1", "confidence": .8}
        outputs = []
        for source in ([past], [past, future]):
            documents = deepcopy(source)
            rag._annotate_review_dimensions(documents)
            with patch.object(rag, "_load_rag_artifacts",
                              return_value=({"cases": documents}, rag._build_index_statistics(documents))):
                outputs.append(rag.retrieve_hybrid_context(
                    None, league_code="la_liga", home_team="A", away_team="B", market_snapshot={},
                    match_id="target", match_date="2026-11-01", min_score=0))
        self.assertEqual(outputs[0]["similar_cases"], outputs[1]["similar_cases"])
        self.assertEqual(outputs[1]["summary"]["temporal_excluded_count"], 1)

    def test_derive_review_tags_for_home_bias_miss(self):
        base = {
            "prediction": "主胜",
            "actual_result": "客胜",
            "actual_score": "0-1",
            "confidence": 0.67,
            "predicted_scores": ["1-0", "2-1"],
            "predicted_ou_direction": "",
            "ou_line": None,
        }
        tags = _derive_review_tags(base)
        self.assertIn("主胜高估", tags)
        self.assertIn("客胜冷门漏判", tags)
        self.assertIn("高信心误判", tags)
        self.assertIn("比分模板偏主胜", tags)
        self.assertIn("大小球盘口线缺失", tags)

    def test_annotate_review_dimensions_adds_league_level_tags(self):
        documents = [
            {
                "match_id": "m1",
                "archive_key": "m1",
                "league_code": "premier_league",
                "league_name": "英超",
                "competition_stage_name": "",
                "competition_bucket": "domestic_league",
                "home_team": "A",
                "away_team": "B",
                "match_date": "2026-05-10",
                "prediction": "主胜",
                "confidence": 0.7,
                "actual_score": "0-1",
                "actual_result": "客胜",
                "storage_mode": "archive",
                "risk_points": [],
                "market_snapshot": {},
                "market_summary": "",
                "ou_line": None,
                "predicted_ou_direction": "",
                "asian_line": None,
                "euro_home": None,
                "euro_draw": None,
                "euro_away": None,
                "actual_total_goals": 1,
                "predicted_scores": ["1-0", "2-1"],
                "completed": True,
                "archived_at": "2026-05-10T12:00:00",
                "case_type": "prediction_case",
                "text": "英超 | A vs B | 预测:主胜 | 赛果:客胜 0-1",
            },
            {
                "match_id": "m2",
                "archive_key": "m2",
                "league_code": "premier_league",
                "league_name": "英超",
                "competition_stage_name": "",
                "competition_bucket": "domestic_league",
                "home_team": "C",
                "away_team": "D",
                "match_date": "2026-05-10",
                "prediction": "主胜",
                "confidence": 0.65,
                "actual_score": "1-1",
                "actual_result": "平局",
                "storage_mode": "archive",
                "risk_points": [],
                "market_snapshot": {},
                "market_summary": "",
                "ou_line": None,
                "predicted_ou_direction": "",
                "asian_line": None,
                "euro_home": None,
                "euro_draw": None,
                "euro_away": None,
                "actual_total_goals": 2,
                "predicted_scores": ["1-0", "2-1"],
                "completed": True,
                "archived_at": "2026-05-10T12:00:00",
                "case_type": "prediction_case",
                "text": "英超 | C vs D | 预测:主胜 | 赛果:平局 1-1",
            },
        ]
        _annotate_review_dimensions(documents, recent_days=30)
        for doc in documents:
            self.assertIn("主胜高估", doc["review_tags"])
            self.assertIn("英超-主胜偏置", doc["league_review_tags"])
            self.assertIn("英超-大小球盘口线缺失", doc["league_review_tags"])
            self.assertIn("错因标签:", doc["text"])
            self.assertIn("联赛复盘:", doc["text"])

    def test_english_actual_result_does_not_create_false_upset_case(self):
        archive = {
            "match-1": {
                "match_id": "match-1",
                "league": "champions_league",
                "league_name": "欧冠",
                "match_date": "2026-10-01",
                "home_team": "主队",
                "away_team": "客队",
                "prediction": "主胜",
                "actual_result": "home",
                "actual_score": "2-0",
                "storage_mode": "league_sot",
            }
        }

        documents = _iter_case_documents(archive, {})

        self.assertEqual([item["case_type"] for item in documents], ["prediction_case"])
        self.assertEqual(documents[0]["actual_result"], "主胜")

    def test_runtime_only_archive_is_excluded_from_rag_cases(self):
        archive = {
            "match-1": {
                "match_id": "match-1",
                "league": "uefa_nations_league",
                "league_name": "欧国联",
                "match_date": "2026-10-01",
                "home_team": "主队",
                "away_team": "客队",
                "prediction": "主胜",
                "storage_mode": "runtime_only",
            }
        }

        self.assertEqual(_iter_case_documents(archive, {}), [])

    def test_nested_runtime_only_snapshot_uses_payload_competition_identity(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            snapshot_dir = Path(temp_dir) / ".okooo-scraper" / "snapshots" / "runtime_only" / "欧国联"
            snapshot_dir.mkdir(parents=True)
            (snapshot_dir / "主队vs客队.json").write_text(
                json.dumps(
                    {
                        "match_id": "123",
                        "league": "欧国联",
                        "home_team": "主队",
                        "away_team": "客队",
                        "match_date": "2026-10-01",
                        "欧赔": {"final": {"home": 2.0, "draw": 3.2, "away": 3.8}},
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )

            records = _snapshot_market_records(temp_dir)

        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["league_code"], "uefa_nations_league")

    def test_market_sources_reject_match_id_fixture_mismatch(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            schedule_dir = (
                root / ".okooo-scraper" / "schedules" / "premier_league"
            )
            snapshot_dir = (
                root / ".okooo-scraper" / "snapshots" / "premier_league"
            )
            odds_dir = root / "premier_league" / "analysis" / "odds"
            schedule_dir.mkdir(parents=True)
            snapshot_dir.mkdir(parents=True)
            odds_dir.mkdir(parents=True)
            (schedule_dir / "2026-05-09.json").write_text(
                json.dumps({
                    "matches": [{
                        "match_id": "1296088",
                        "home_team": "利物浦",
                        "away_team": "切尔西",
                    }]
                }, ensure_ascii=False),
                encoding="utf-8",
            )
            market = {
                "欧赔": {
                    "initial": {"home": 2.0, "draw": 3.2, "away": 3.8},
                    "final": {"home": 1.9, "draw": 3.3, "away": 4.0},
                }
            }
            (snapshot_dir / "桑德兰vs曼联.json").write_text(
                json.dumps({
                    "match_id": "1296088",
                    "league": "英超",
                    "home_team": "桑德兰",
                    "away_team": "曼联",
                    "match_date": "2026-05-09",
                    **market,
                }, ensure_ascii=False),
                encoding="utf-8",
            )
            (odds_dir / "history_odds.json").write_text(
                json.dumps({
                    "league_code": "premier_league",
                    "matches": [
                        {
                            "match_id": "1296088",
                            "match_date": "2026-05-09",
                            "home_team": "利物浦",
                            "away_team": "切尔西",
                            **market,
                        },
                        {
                            "match_id": "1296088",
                            "match_date": "2026-05-09",
                            "home_team": "桑德兰",
                            "away_team": "曼联",
                            **market,
                        },
                    ],
                }, ensure_ascii=False),
                encoding="utf-8",
            )

            snapshots = _snapshot_market_records(temp_dir)
            odds = _odds_history_records(temp_dir)

        self.assertEqual(snapshots, [])
        self.assertEqual(len(odds), 1)
        self.assertEqual(odds[0]["home_team"], "利物浦")


class RagRatingSimilarityTest(unittest.TestCase):
    def test_bonus_zero_when_elo_missing(self):
        # 任一方无 elo_diff 时不加分，保证评分库为空时 RAG 检索零回归。
        self.assertEqual(_rating_similarity_bonus({}, {"elo_diff": 120.0}), 0.0)
        self.assertEqual(_rating_similarity_bonus({"elo_diff": 120.0}, {}), 0.0)

    def test_bonus_higher_for_closer_strength_gap(self):
        query = {"elo_diff": 120.0}
        near = _rating_similarity_bonus({"elo_diff": 110.0}, query)
        far = _rating_similarity_bonus({"elo_diff": 60.0}, query)
        self.assertGreater(near, far)
        self.assertGreater(far, 0.0)

    def test_bonus_zero_beyond_threshold(self):
        # 实力差相差 ≥200 视为不相似。
        self.assertEqual(_rating_similarity_bonus({"elo_diff": -100.0}, {"elo_diff": 120.0}), 0.0)

    def test_identical_gap_hits_cap(self):
        self.assertAlmostEqual(_rating_similarity_bonus({"elo_diff": 80.0}, {"elo_diff": 80.0}), 1.5)

    def test_rating_bonus_breaks_tie_only_in_undated_current_retrieval(self):
        # 两条历史案例文本/市场/时间完全一致，仅实力差不同：与当前更接近的应排在前。
        common = {
            "league_code": "friendly",
            "league_name": "友谊赛",
            "competition_stage_name": "",
            "competition_bucket": "friendly",
            "match_date": "2026-05-10",
            "home_team": "历史主队",
            "away_team": "历史客队",
            "prediction": "主胜",
            "confidence": 0.6,
            "actual_score": "1-0",
            "actual_result": "主胜",
            "storage_mode": "archive",
            "risk_points": [],
            "predicted_ou_direction": "",
            "ou_line": 2.5,
            "predicted_scores": ["1-0"],
            "case_type": "prediction_case",
            "text": "友谊赛 历史主队 历史客队",
            "terms": ["友谊赛", "历史主队", "历史客队"],
            "term_counts": {"友谊赛": 1, "历史主队": 1, "历史客队": 1},
            "doc_length": 3,
            "completed": True,
        }
        doc_similar = {**common, "match_id": "elo-similar", "elo_diff": 100.0}
        doc_distant = {**common, "match_id": "elo-distant", "elo_diff": 10.0}
        documents = [doc_distant, doc_similar]
        index_payload = {
            "document_count": 2,
            "avgdl": 3.0,
            "document_frequencies": {"友谊赛": 2, "历史主队": 2, "历史客队": 2},
        }

        def fake_annotate_query_elo(query, base_dir):
            query["elo_diff"] = 110.0

        with patch("runtime.rag_store._load_rag_artifacts", return_value=({"cases": documents}, index_payload)), \
             patch("runtime.rag_store._annotate_query_elo", side_effect=fake_annotate_query_elo):
            result = retrieve_hybrid_context(
                None,
                league_code="friendly",
                home_team="当前主队",
                away_team="当前客队",
                market_snapshot={},
                match_date="",
                top_k=3,
                min_score=0.0,
            )

        ids = [case["match_id"] for case in result["similar_cases"]]
        self.assertEqual(ids[0], "elo-similar")
        self.assertEqual(result["similar_cases"][0]["elo_diff"], 100.0)


if __name__ == "__main__":
    unittest.main()
