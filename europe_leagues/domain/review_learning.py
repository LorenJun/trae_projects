"""模块说明：从近期已完赛样本中提炼比分/大小球失真复盘，并输出可供增强预测读取的学习摘要。"""

from __future__ import annotations

import json
import math
import statistics
from collections import Counter
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

from runtime.paths import get_default_paths
from domain.market_review import build_market_review_snapshot
from domain.review_bias import ReviewBiasService
from domain.prediction_evidence import certified_prediction
from domain.totals_settlement import totals_pick, settle_totals
from storage.frozen_inputs import read_text, snapshot_state


class PredictionReviewLearningService:
    SUMMARY_MAX_AGE_HOURS = 48
    OU_SETTLEMENT_SCHEMA = 2

    def __init__(self, base_dir: Optional[str] = None):
        self.base_dir = base_dir
        self.paths = get_default_paths(base_dir)
        self.review_bias = ReviewBiasService({}, base_dir)
        self._as_of_summary_cache: Dict[tuple[str, int, int], Dict[str, Any]] = {}

    @staticmethod
    def _bounded_multiplier(value: Any, default: float = 1.0) -> float:
        try:
            numeric = float(value)
        except Exception:
            return float(default)
        return max(0.85, min(1.3, numeric))

    def _league_learning_bias(self, league_code: Optional[str]) -> Dict[str, float]:
        outcome_bias = self.review_bias.section("outcome", league_code)
        learning_cfg = outcome_bias.get("learning_multipliers") if isinstance(outcome_bias.get("learning_multipliers"), dict) else {}
        return {
            "draw_multiplier": self._bounded_multiplier(learning_cfg.get("draw_multiplier"), 1.0),
            "upset_multiplier": self._bounded_multiplier(learning_cfg.get("upset_multiplier"), 1.0),
            "stratified_max_draw_shift": max(0.0, float(learning_cfg.get("stratified_max_draw_shift") or 0.02)),
            "stratified_max_upset_shift": max(0.0, float(learning_cfg.get("stratified_max_upset_shift") or 0.016)),
            "three_layer_max_draw_shift": max(0.0, float(learning_cfg.get("three_layer_max_draw_shift") or 0.024)),
            "three_layer_max_upset_shift": max(0.0, float(learning_cfg.get("three_layer_max_upset_shift") or 0.02)),
        }

    def summary_path(self):
        return self.paths.runtime_file("prediction_review_learning.json")

    @staticmethod
    def _parse_score(score_text: str) -> Optional[tuple[int, int]]:
        raw = str(score_text or "").strip()
        if "-" not in raw:
            return None
        try:
            home, away = [int(part.strip()) for part in raw.split("-", 1)]
        except Exception:
            return None
        return home, away

    @staticmethod
    def _winner_label(winner_key: str) -> str:
        mapping = {"home": "主胜", "draw": "平局", "away": "客胜"}
        return mapping.get(str(winner_key or "").strip(), str(winner_key or "").strip())

    @staticmethod
    def _safe_float(value: Any) -> Optional[float]:
        try:
            return float(value)
        except Exception:
            return None

    @staticmethod
    def _wilson_lower_bound(successes: int, sample_count: int, z: float = 1.96) -> float:
        if sample_count <= 0:
            return 0.0
        observed = max(0.0, min(1.0, float(successes) / float(sample_count)))
        z2 = z * z
        denominator = 1.0 + z2 / sample_count
        centre = observed + z2 / (2.0 * sample_count)
        margin = z * math.sqrt(
            (observed * (1.0 - observed) + z2 / (4.0 * sample_count)) / sample_count
        )
        return max(0.0, (centre - margin) / denominator)

    @staticmethod
    def _beta_binomial_rate(
        successes: int,
        sample_count: int,
        *,
        prior_rate: float,
        prior_strength: float,
    ) -> float:
        strength = max(0.0, float(prior_strength))
        bounded_prior = max(0.0, min(1.0, float(prior_rate)))
        denominator = float(sample_count) + strength
        if denominator <= 0:
            return bounded_prior
        return (float(successes) + bounded_prior * strength) / denominator

    @staticmethod
    def _parse_match_date(value: Any) -> Optional[datetime]:
        try:
            return datetime.fromisoformat(str(value or "").strip()[:10])
        except (TypeError, ValueError):
            return None

    def _load_completed_samples(self, days: int, as_of_date: Optional[str] = None) -> List[Dict[str, Any]]:
        from result_manager import ResultManager

        manager = ResultManager(self.base_dir)
        as_of = self._parse_match_date(as_of_date or datetime.now().date().isoformat())
        payload = manager._build_unified_prediction_samples(days=0 if as_of else days)
        rag_market_lookup = self._load_rag_market_lookup()
        completed: List[Dict[str, Any]] = []
        for sample in payload.values():
            if sample.get("identity_conflicts"):
                continue
            if as_of is not None:
                sample_date = self._parse_match_date(sample.get("match_date"))
                if sample_date is None or sample_date >= as_of:
                    continue
                if days > 0 and sample_date < as_of - timedelta(days=int(days)):
                    continue
            actual_pair = self._parse_score(str(sample.get("actual_score") or ""))
            frozen, frozen_status = certified_prediction(
                sample, before_date=as_of.date().isoformat() if as_of else as_of_date)
            if frozen is None:
                continue
            frozen_prob = frozen.get('final_probabilities') or {}
            frozen_labels = {'主胜': 'home', '平局': 'draw', '客胜': 'away'}
            predicted_winner = frozen_labels.get(
                str(frozen.get('main_prediction') or frozen.get('prediction') or ''),
                str(frozen.get('predicted_winner') or ''))
            if predicted_winner not in {'home', 'draw', 'away'} and frozen_prob:
                from domain.prediction_evidence import probabilities, WINNERS
                p = probabilities(frozen_prob)
                if p is not None:
                    predicted_winner = WINNERS[max(range(3), key=p.__getitem__)]
            if not actual_pair or predicted_winner not in {"home", "draw", "away"}:
                continue
            frozen_sample = {**sample, **frozen, 'full_prediction': frozen}
            market_meta = self._match_market_meta(frozen_sample, {})
            market_review_snapshot = frozen.get('market_review_snapshot') or {}
            predicted_scores = [
                str(item[0] if isinstance(item, (list, tuple)) else item).strip()
                for item in (frozen.get("top_scores") or frozen.get("predicted_scores") or [])
                if self._parse_score(str(item[0] if isinstance(item, (list, tuple)) else item))
            ]
            frozen_ou = (frozen or {}).get("over_under") or {}
            predicted_ou = totals_pick(frozen_ou) if frozen else None
            completed.append(
                {
                    "match_id": str(sample.get("match_id") or "").strip(),
                    "league": str(sample.get("league") or "").strip(),
                    "league_name": str(sample.get("league_name") or "").strip(),
                    "match_date": str(sample.get("match_date") or "").strip(),
                    "match_time": str(sample.get("match_time") or "").strip(),
                    "home_team": str(sample.get("home_team") or "").strip(),
                    "away_team": str(sample.get("away_team") or "").strip(),
                    "actual_score": str(sample.get("actual_score") or "").strip(),
                    "actual_winner": str(sample.get("actual_winner") or "").strip(),
                    "predicted_winner": predicted_winner,
                    "predicted_scores": predicted_scores,
                    "predicted_ou": predicted_ou,
                    "ou_probs": frozen_ou,
                    "ou_evidence_verified": frozen is not None,
                    "asian_line": market_meta.get("asian_line"),
                    "euro_home": market_meta.get("euro_home"),
                    "euro_draw": market_meta.get("euro_draw"),
                    "euro_away": market_meta.get("euro_away"),
                    "market_review_snapshot": market_review_snapshot,
                    "euro_move_direction": self._nested_market_value(market_review_snapshot, "euro", "direction"),
                    "asian_move_direction": self._nested_market_value(market_review_snapshot, "asian", "direction"),
                    "asian_handicap_move": self._nested_market_value(market_review_snapshot, "asian", "handicap_move"),
                    "totals_move_direction": self._nested_market_value(market_review_snapshot, "totals", "direction"),
                    "market_alignment": market_review_snapshot.get("alignment") if isinstance(market_review_snapshot, dict) else "unknown",
                    "line_source": str(sample.get("line_source") or "unknown").strip() or "unknown",
                    "storage_mode": str(sample.get("storage_mode") or "unknown").strip() or "unknown",
                    "source_presence": list(sample.get("source_presence") or []),
                }
            )
        completed.sort(key=lambda item: (item.get("match_date") or "", item.get("match_id") or ""), reverse=True)
        return completed

    def _load_archive_ou_prob_lookup(self) -> Dict[str, Dict[str, Any]]:
        """从归档读出每场的 over_under 原始概率（over/under/line），按 match_id / meta 键索引。

        用于中性场（模型对低边际故意不落单边，predicted_ou.side 为空）补出倾向方向——
        低信心也仍有偏向，复盘/学习层必须给出可判定的方向，绝不弃权。
        """
        archive_path = self.paths.runtime_dir / "prediction_archive.json"
        if not archive_path.exists():
            return {}
        try:
            archive = json.loads(read_text(archive_path, encoding="utf-8"))
        except Exception:
            return {}
        if not isinstance(archive, dict):
            return {}

        lookup: Dict[str, Dict[str, Any]] = {}
        for archive_key, entry in archive.items():
            if not isinstance(entry, dict):
                continue
            full_prediction = entry.get("full_prediction") if isinstance(entry.get("full_prediction"), dict) else {}
            over_under = entry.get("over_under") if isinstance(entry.get("over_under"), dict) else {}
            fp_over_under = full_prediction.get("over_under") if isinstance(full_prediction.get("over_under"), dict) else {}
            over = self._safe_float(over_under.get("over"))
            if over is None:
                over = self._safe_float(fp_over_under.get("over"))
            under = self._safe_float(over_under.get("under"))
            if under is None:
                under = self._safe_float(fp_over_under.get("under"))
            line = self._safe_float(over_under.get("line"))
            if line is None:
                line = self._safe_float(fp_over_under.get("line"))
            if over is None and under is None and line is None:
                continue
            probs = {"over": over, "under": under, "line": line}
            keys = self._match_lookup_keys(entry)
            fallback_key = str(
                entry.get("match_id")
                or entry.get("external_match_id")
                or entry.get("teams_match_id")
                or entry.get("internal_match_id")
                or archive_key
            ).strip()
            if fallback_key:
                keys.append(f"id:{fallback_key}")
            for key in keys:
                lookup.setdefault(key, probs)
        return lookup

    def _match_ou_probs(self, sample: Dict[str, Any], lookup: Dict[str, Dict[str, Any]]) -> Optional[Dict[str, Any]]:
        for key in self._match_lookup_keys(sample):
            matched = lookup.get(key)
            if isinstance(matched, dict):
                return matched
        return None

    def _resolve_ou_side_and_line(self, sample: Dict[str, Any]) -> tuple[Optional[str], Optional[float]]:
        """仅采用已提交方向；加载的正式样本必须有赛前冻结证据。"""
        if sample.get("ou_evidence_verified") is False or sample.get("ou_neutral"):
            return None, None
        ou = sample.get("ou_probs") or {}
        if ou and totals_pick(ou) is None:
            return None, None
        pick = totals_pick(sample.get("predicted_ou"))
        return (pick["side"], pick["line"]) if pick else (None, None)

    @staticmethod
    def _match_lookup_keys(sample: Dict[str, Any]) -> List[str]:
        match_id = str(sample.get("match_id") or "").strip()
        league = str(sample.get("league") or sample.get("league_code") or "").strip()
        match_date = str(sample.get("match_date") or "").strip()
        home_team = str(sample.get("home_team") or "").strip()
        away_team = str(sample.get("away_team") or "").strip()
        keys = []
        if match_id:
            keys.append(f"id:{match_id}")
        if league and match_date and home_team and away_team:
            keys.append(f"meta:{league}|{match_date}|{home_team}|{away_team}")
        return keys

    def _load_rag_market_lookup(self) -> Dict[str, Dict[str, Any]]:
        rag_path = self.paths.runtime_dir / "rag_cases.json"
        lookup: Dict[str, Dict[str, Any]] = {}
        if rag_path.exists():
            try:
                payload = json.loads(read_text(rag_path, encoding="utf-8"))
            except Exception:
                payload = {}
            cases = payload.get("cases") if isinstance(payload, dict) else None
            if isinstance(cases, list):
                for case in cases:
                    if not isinstance(case, dict):
                        continue
                    if str(case.get("case_type") or "") != "prediction_case":
                        continue
                    market_meta = {
                        "asian_line": self._safe_float(case.get("asian_line")),
                        "euro_home": self._safe_float(case.get("euro_home")),
                        "euro_draw": self._safe_float(case.get("euro_draw")),
                        "euro_away": self._safe_float(case.get("euro_away")),
                    }
                    market_review_snapshot = self._build_case_market_review_snapshot(case)
                    if market_review_snapshot:
                        market_meta["market_review_snapshot"] = market_review_snapshot
                    for key in self._match_lookup_keys(case):
                        lookup[key] = market_meta
        lookup.update(self._load_snapshot_market_lookup())
        return lookup

    def _build_case_market_review_snapshot(self, case: Dict[str, Any]) -> Dict[str, Any]:
        market_review_snapshot = case.get("market_review_snapshot") if isinstance(case.get("market_review_snapshot"), dict) else {}
        if not market_review_snapshot:
            market_review_snapshot = build_market_review_snapshot(case)
        if not market_review_snapshot.get("available"):
            market_review_snapshot = build_market_review_snapshot(
                {
                    "market_snapshot": {
                        "欧赔": {
                            "final": {
                                "home": case.get("euro_home"),
                                "draw": case.get("euro_draw"),
                                "away": case.get("euro_away"),
                            }
                        },
                        "亚值": {"final": {"handicap_value": case.get("asian_line")}},
                    }
                }
            )
        return market_review_snapshot if market_review_snapshot.get("available") else {}

    def _load_snapshot_market_lookup(self) -> Dict[str, Dict[str, Any]]:
        snapshots_root = self.paths.base_dir / ".okooo-scraper" / "snapshots"
        if not snapshots_root.exists():
            return {}
        lookup: Dict[str, Dict[str, Any]] = {}
        for file_path in snapshots_root.glob("*/*.json"):
            try:
                payload = json.loads(read_text(file_path, encoding="utf-8"))
            except Exception:
                continue
            if not isinstance(payload, dict):
                continue
            market_review_snapshot = build_market_review_snapshot(payload)
            if not market_review_snapshot.get("available"):
                continue
            league_code = self._snapshot_league_code(file_path, payload)
            enriched = dict(payload)
            if league_code:
                enriched["league"] = league_code
            euro_final = market_review_snapshot.get("euro", {}).get("final", {})
            asian_final = market_review_snapshot.get("asian", {}).get("final", {})
            market_meta = {
                "asian_line": self._safe_float(asian_final.get("handicap_value")) if isinstance(asian_final, dict) else None,
                "euro_home": self._safe_float(euro_final.get("home")) if isinstance(euro_final, dict) else None,
                "euro_draw": self._safe_float(euro_final.get("draw")) if isinstance(euro_final, dict) else None,
                "euro_away": self._safe_float(euro_final.get("away")) if isinstance(euro_final, dict) else None,
                "market_review_snapshot": market_review_snapshot,
            }
            for key in self._match_lookup_keys(enriched):
                lookup[key] = market_meta
        return lookup

    @staticmethod
    def _snapshot_league_code(file_path: Path, payload: Dict[str, Any]) -> str:
        raw = str(payload.get("league") or file_path.parent.name or "").strip()
        mapping = {
            "英超": "premier_league",
            "西甲": "la_liga",
            "意甲": "serie_a",
            "德甲": "bundesliga",
            "法甲": "ligue_1",
        }
        return mapping.get(raw, raw)

    def _match_market_meta(self, sample: Dict[str, Any], market_lookup: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
        direct_snapshot = sample.get("market_review_snapshot") if isinstance(sample.get("market_review_snapshot"), dict) else {}
        if direct_snapshot:
            euro_final = self._nested_market_value(direct_snapshot, "euro", "final") or {}
            asian_final = self._nested_market_value(direct_snapshot, "asian", "final") or {}
            return {
                "asian_line": self._safe_float(asian_final.get("handicap_value")) if isinstance(asian_final, dict) else None,
                "euro_home": self._safe_float(euro_final.get("home")) if isinstance(euro_final, dict) else None,
                "euro_draw": self._safe_float(euro_final.get("draw")) if isinstance(euro_final, dict) else None,
                "euro_away": self._safe_float(euro_final.get("away")) if isinstance(euro_final, dict) else None,
                "market_review_snapshot": direct_snapshot,
            }
        for key in self._match_lookup_keys(sample):
            matched = market_lookup.get(key)
            if isinstance(matched, dict):
                return matched
        return {"asian_line": None, "euro_home": None, "euro_draw": None, "euro_away": None}

    @staticmethod
    def _nested_market_value(payload: Dict[str, Any], *keys: str) -> Any:
        current: Any = payload
        for key in keys:
            if not isinstance(current, dict):
                return None
            current = current.get(key)
        return current

    def _match_market_review_snapshot(self, sample: Dict[str, Any], market_meta: Dict[str, Any]) -> Dict[str, Any]:
        direct = sample.get("market_review_snapshot") if isinstance(sample.get("market_review_snapshot"), dict) else {}
        if direct:
            return direct
        lookup_snapshot = market_meta.get("market_review_snapshot") if isinstance(market_meta.get("market_review_snapshot"), dict) else {}
        if lookup_snapshot:
            return lookup_snapshot
        built = build_market_review_snapshot(sample)
        return built if built.get("available") else {}

    @staticmethod
    def _implied_probs_from_euro(home_odds: Any, draw_odds: Any, away_odds: Any) -> Dict[str, Optional[float]]:
        oh = PredictionReviewLearningService._safe_float(home_odds)
        od = PredictionReviewLearningService._safe_float(draw_odds)
        oa = PredictionReviewLearningService._safe_float(away_odds)
        if not oh or not od or not oa or oh <= 1.01 or od <= 1.01 or oa <= 1.01:
            return {"home": None, "draw": None, "away": None}
        raw_home = 1.0 / oh
        raw_draw = 1.0 / od
        raw_away = 1.0 / oa
        total = raw_home + raw_draw + raw_away
        if total <= 0:
            return {"home": None, "draw": None, "away": None}
        return {
            "home": raw_home / total,
            "draw": raw_draw / total,
            "away": raw_away / total,
        }

    @classmethod
    def _classify_euro_support_bucket(
        cls,
        *,
        predicted_winner: str,
        euro_home: Any,
        euro_draw: Any,
        euro_away: Any,
    ) -> str:
        implied = cls._implied_probs_from_euro(euro_home, euro_draw, euro_away)
        ph = implied.get("home")
        pd = implied.get("draw")
        pa = implied.get("away")
        if ph is None or pd is None or pa is None:
            return "unknown"

        if predicted_winner == "draw":
            if pd >= max(ph, pa) + 0.02:
                return "draw_supported"
            if pd >= max(ph, pa) - 0.01:
                return "draw_live"
            return "draw_soft"

        pred_prob = ph if predicted_winner == "home" else pa
        opp_prob = pa if predicted_winner == "home" else ph
        if opp_prob >= pred_prob + 0.03:
            return "market_opposes"
        if pd >= pred_prob - 0.01:
            return "draw_guarded"
        if pred_prob >= max(pd, opp_prob) + 0.08:
            return "strong_support"
        if pred_prob >= max(pd, opp_prob) + 0.03:
            return "support"
        return "soft_support"

    @staticmethod
    def _classify_handicap_depth(asian_line: Any) -> str:
        line = PredictionReviewLearningService._safe_float(asian_line)
        if line is None:
            return "unknown"
        depth = abs(float(line))
        if depth < 0.125:
            return "level_ball"
        if depth <= 0.25:
            return "level_shallow"
        if depth <= 0.75:
            return "level_medium"
        if depth <= 1.25:
            return "level_deep"
        return "level_very_deep"

    @staticmethod
    def _classify_strength_gap_bucket(strength_diff: Any) -> str:
        gap = abs(float(strength_diff or 0.0))
        if gap <= 8:
            return "balanced"
        if gap <= 16:
            return "edge"
        if gap <= 24:
            return "clear"
        return "huge"

    @staticmethod
    def _strength_vs_handicap_mismatch(strength_diff: Any, asian_line: Any, predicted_winner: str) -> str:
        gap = float(strength_diff or 0.0)
        depth = abs(float(PredictionReviewLearningService._safe_float(asian_line) or 0.0))
        if predicted_winner == "home":
            if gap >= 18 and depth <= 0.5:
                return "strong_home_shallow_line"
            if gap <= 8 and depth >= 1.0:
                return "balanced_match_deep_home_line"
        if predicted_winner == "away":
            if gap <= -18 and depth <= 0.5:
                return "strong_away_shallow_line"
            if gap >= -8 and depth >= 1.0:
                return "balanced_match_deep_away_line"
        return ""

    def _build_outcome_stratified_review(self, samples: List[Dict[str, Any]], league_code: Optional[str] = None) -> Dict[str, Any]:
        depth_names = {
            "level_ball": "平手盘",
            "level_shallow": "平半/半球浅盘",
            "level_medium": "半球至半一",
            "level_deep": "一球至球半",
            "level_very_deep": "球半及以上",
            "unknown": "缺盘口",
        }
        winner_names = {"home": "主胜", "draw": "平局", "away": "客胜"}
        grouped: Dict[str, Dict[str, Any]] = {}
        for sample in samples:
            predicted_winner = str(sample.get("predicted_winner") or "").strip()
            actual_winner = str(sample.get("actual_winner") or "").strip()
            if predicted_winner not in {"home", "away", "draw"} or actual_winner not in {"home", "away", "draw"}:
                continue
            depth_bucket = self._classify_handicap_depth(sample.get("asian_line"))
            key = f"{predicted_winner}:{depth_bucket}"
            bucket = grouped.setdefault(
                key,
                {
                    "predicted_winner": predicted_winner,
                    "predicted_winner_label": winner_names.get(predicted_winner, predicted_winner),
                    "handicap_bucket": depth_bucket,
                    "handicap_bucket_label": depth_names.get(depth_bucket, depth_bucket),
                    "sample_count": 0,
                    "hit_count": 0,
                    "miss_count": 0,
                    "draw_miss_count": 0,
                    "opposite_miss_count": 0,
                    "examples": [],
                },
            )
            bucket["sample_count"] += 1
            if predicted_winner == actual_winner:
                bucket["hit_count"] += 1
            else:
                bucket["miss_count"] += 1
                if actual_winner == "draw":
                    bucket["draw_miss_count"] += 1
                elif actual_winner in {"home", "away"} and actual_winner != predicted_winner:
                    bucket["opposite_miss_count"] += 1
                if len(bucket["examples"]) < 4:
                    bucket["examples"].append(
                        {
                            "teams": f"{sample.get('home_team')} vs {sample.get('away_team')}",
                            "actual_score": sample.get("actual_score"),
                            "actual_winner": winner_names.get(actual_winner, actual_winner),
                        }
                    )

        learning_bias = self._league_learning_bias(league_code)
        result: Dict[str, Any] = {}
        for key, bucket in grouped.items():
            sample_count = int(bucket["sample_count"])
            miss_count = int(bucket["miss_count"])
            bucket["hit_rate"] = round(int(bucket["hit_count"]) / sample_count, 4) if sample_count else 0.0
            bucket["miss_rate"] = round(miss_count / sample_count, 4) if sample_count else 0.0
            bucket["draw_miss_rate"] = round(int(bucket["draw_miss_count"]) / sample_count, 4) if sample_count else 0.0
            bucket["opposite_miss_rate"] = round(int(bucket["opposite_miss_count"]) / sample_count, 4) if sample_count else 0.0
            if bucket["predicted_winner"] in {"home", "away"} and sample_count >= 3:
                draw_shift = min(
                    learning_bias["stratified_max_draw_shift"],
                    max(0.0, bucket["draw_miss_rate"] - 0.16) * 0.08 * learning_bias["draw_multiplier"],
                )
                upset_shift = min(
                    learning_bias["stratified_max_upset_shift"],
                    max(0.0, bucket["opposite_miss_rate"] - 0.1) * 0.08 * learning_bias["upset_multiplier"],
                )
            else:
                draw_shift = 0.0
                upset_shift = 0.0
            bucket["recommended_draw_shift"] = round(draw_shift, 4)
            bucket["recommended_upset_shift"] = round(upset_shift, 4)
            bucket["learning_multiplier"] = {
                "draw": learning_bias["draw_multiplier"],
                "upset": learning_bias["upset_multiplier"],
            }
            result[key] = bucket
        return result

    def _build_three_layer_outcome_review(self, samples: List[Dict[str, Any]], league_code: Optional[str] = None) -> Dict[str, Any]:
        grouped: Dict[str, Dict[str, Any]] = {}
        euro_support_labels = {
            "strong_support": "欧赔强支持",
            "support": "欧赔支持",
            "soft_support": "欧赔弱支持",
            "draw_guarded": "平局防守强",
            "market_opposes": "市场反向",
            "draw_supported": "欧赔主打平局",
            "draw_live": "欧赔平局活跃",
            "draw_soft": "欧赔平局弱支持",
            "unknown": "缺欧赔",
        }
        for sample in samples:
            predicted_winner = str(sample.get("predicted_winner") or "").strip()
            actual_winner = str(sample.get("actual_winner") or "").strip()
            if predicted_winner not in {"home", "away", "draw"} or actual_winner not in {"home", "away", "draw"}:
                continue
            depth_bucket = self._classify_handicap_depth(sample.get("asian_line"))
            euro_support_bucket = self._classify_euro_support_bucket(
                predicted_winner=predicted_winner,
                euro_home=sample.get("euro_home"),
                euro_draw=sample.get("euro_draw"),
                euro_away=sample.get("euro_away"),
            )
            key = f"{predicted_winner}:{depth_bucket}:{euro_support_bucket}"
            bucket = grouped.setdefault(
                key,
                {
                    "predicted_winner": predicted_winner,
                    "handicap_bucket": depth_bucket,
                    "euro_support_bucket": euro_support_bucket,
                    "euro_support_label": euro_support_labels.get(euro_support_bucket, euro_support_bucket),
                    "sample_count": 0,
                    "hit_count": 0,
                    "miss_count": 0,
                    "draw_miss_count": 0,
                    "opposite_miss_count": 0,
                },
            )
            bucket["sample_count"] += 1
            if predicted_winner == actual_winner:
                bucket["hit_count"] += 1
            else:
                bucket["miss_count"] += 1
                if actual_winner == "draw":
                    bucket["draw_miss_count"] += 1
                elif actual_winner in {"home", "away"} and actual_winner != predicted_winner:
                    bucket["opposite_miss_count"] += 1

        learning_bias = self._league_learning_bias(league_code)
        result: Dict[str, Any] = {}
        for key, bucket in grouped.items():
            sample_count = int(bucket["sample_count"])
            bucket["hit_rate"] = round(int(bucket["hit_count"]) / sample_count, 4) if sample_count else 0.0
            bucket["miss_rate"] = round(int(bucket["miss_count"]) / sample_count, 4) if sample_count else 0.0
            bucket["draw_miss_rate"] = round(int(bucket["draw_miss_count"]) / sample_count, 4) if sample_count else 0.0
            bucket["opposite_miss_rate"] = round(int(bucket["opposite_miss_count"]) / sample_count, 4) if sample_count else 0.0
            draw_shift = 0.0
            upset_shift = 0.0
            if sample_count >= 2 and bucket["predicted_winner"] in {"home", "away"}:
                draw_shift = min(
                    learning_bias["three_layer_max_draw_shift"],
                    max(0.0, bucket["draw_miss_rate"] - 0.15) * 0.09 * learning_bias["draw_multiplier"],
                )
                upset_shift = min(
                    learning_bias["three_layer_max_upset_shift"],
                    max(0.0, bucket["opposite_miss_rate"] - 0.1) * 0.09 * learning_bias["upset_multiplier"],
                )
                if bucket["euro_support_bucket"] in {"draw_guarded", "soft_support"}:
                    draw_shift = min(learning_bias["three_layer_max_draw_shift"] + 0.004, draw_shift + 0.004)
                if bucket["euro_support_bucket"] == "market_opposes":
                    upset_shift = min(learning_bias["three_layer_max_upset_shift"] + 0.004, upset_shift + 0.006)
            bucket["recommended_draw_shift"] = round(draw_shift, 4)
            bucket["recommended_upset_shift"] = round(upset_shift, 4)
            bucket["learning_multiplier"] = {
                "draw": learning_bias["draw_multiplier"],
                "upset": learning_bias["upset_multiplier"],
            }
            result[key] = bucket
        return result

    def _build_market_movement_outcome_review(
        self,
        samples: List[Dict[str, Any]],
        league_code: Optional[str] = None,
        prior_review: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        grouped: Dict[str, Dict[str, Any]] = {}
        for sample in samples:
            predicted_winner = str(sample.get("predicted_winner") or "").strip()
            actual_winner = str(sample.get("actual_winner") or "").strip()
            if predicted_winner not in {"home", "away", "draw"} or actual_winner not in {"home", "away", "draw"}:
                continue
            euro_direction = str(sample.get("euro_move_direction") or "unknown").strip() or "unknown"
            asian_direction = str(sample.get("asian_move_direction") or "unknown").strip() or "unknown"
            handicap_move = str(sample.get("asian_handicap_move") or "unknown").strip() or "unknown"
            totals_direction = str(sample.get("totals_move_direction") or "unknown").strip() or "unknown"
            alignment = str(sample.get("market_alignment") or "unknown").strip() or "unknown"
            if {euro_direction, asian_direction, handicap_move, alignment} <= {"unknown"}:
                continue
            key = f"{predicted_winner}:{euro_direction}:{asian_direction}:{handicap_move}:{alignment}"
            bucket = grouped.setdefault(
                key,
                {
                    "predicted_winner": predicted_winner,
                    "euro_move_direction": euro_direction,
                    "asian_move_direction": asian_direction,
                    "asian_handicap_move": handicap_move,
                    "totals_move_direction": totals_direction,
                    "market_alignment": alignment,
                    "sample_count": 0,
                    "hit_count": 0,
                    "miss_count": 0,
                    "draw_miss_count": 0,
                    "opposite_miss_count": 0,
                    "examples": [],
                },
            )
            bucket["sample_count"] += 1
            if predicted_winner == actual_winner:
                bucket["hit_count"] += 1
            else:
                bucket["miss_count"] += 1
                if actual_winner == "draw":
                    bucket["draw_miss_count"] += 1
                elif actual_winner in {"home", "away"}:
                    bucket["opposite_miss_count"] += 1
                if len(bucket["examples"]) < 4:
                    bucket["examples"].append(
                        {
                            "teams": f"{sample.get('home_team')} vs {sample.get('away_team')}",
                            "actual_score": sample.get("actual_score"),
                            "actual_winner": self._winner_label(actual_winner),
                        }
                    )

        learning_bias = self._league_learning_bias(league_code)
        result: Dict[str, Any] = {}
        for key, bucket in grouped.items():
            sample_count = int(bucket["sample_count"])
            miss_count = int(bucket["miss_count"])
            bucket["hit_rate"] = round(int(bucket["hit_count"]) / sample_count, 4) if sample_count else 0.0
            bucket["miss_rate"] = round(miss_count / sample_count, 4) if sample_count else 0.0
            bucket["draw_miss_rate"] = round(int(bucket["draw_miss_count"]) / sample_count, 4) if sample_count else 0.0
            bucket["opposite_miss_rate"] = round(int(bucket["opposite_miss_count"]) / sample_count, 4) if sample_count else 0.0
            prior_bucket = (
                prior_review.get(key)
                if isinstance(prior_review, dict) and isinstance(prior_review.get(key), dict)
                else {}
            )
            prior_strength = min(5.0, float(prior_bucket.get("sample_count") or 0.0))
            prior_scope = "overall_same_bucket" if prior_strength > 0 else "neutral_beta"
            if prior_strength <= 0:
                prior_strength = 2.0
            posterior_rates = {}
            wilson_lower = {}
            for metric_name, count_name, default_prior in (
                ("miss_rate", "miss_count", 0.5),
                ("draw_miss_rate", "draw_miss_count", 0.25),
                ("opposite_miss_rate", "opposite_miss_count", 0.25),
            ):
                prior_rate = float(prior_bucket.get(metric_name) or default_prior)
                success_count = int(bucket.get(count_name) or 0)
                posterior_rates[metric_name] = round(
                    self._beta_binomial_rate(
                        success_count,
                        sample_count,
                        prior_rate=prior_rate,
                        prior_strength=prior_strength,
                    ),
                    4,
                )
                wilson_lower[metric_name] = round(
                    self._wilson_lower_bound(success_count, sample_count),
                    4,
                )
            if sample_count < 3:
                adjustment_tier = "insufficient"
            elif sample_count < 5:
                adjustment_tier = "confidence_only"
            elif sample_count < 8:
                adjustment_tier = "light_adjustment"
            else:
                adjustment_tier = "full_adjustment"
            bucket["posterior_rates"] = posterior_rates
            bucket["wilson_lower_bounds"] = wilson_lower
            bucket["shrinkage"] = {
                "method": "beta_binomial",
                "prior_scope": prior_scope,
                "prior_strength": round(prior_strength, 2),
            }
            bucket["adjustment_tier"] = adjustment_tier
            bucket["allow_probability_adjustment"] = sample_count >= 5
            bucket["allow_direction_flip"] = bool(
                sample_count >= 8 and wilson_lower["miss_rate"] >= 0.45
            )
            if sample_count >= 5 and bucket["predicted_winner"] in {"home", "away"}:
                draw_shift = min(
                    learning_bias["three_layer_max_draw_shift"],
                    max(0.0, posterior_rates["draw_miss_rate"] - 0.18) * 0.07 * learning_bias["draw_multiplier"],
                )
                upset_shift = min(
                    learning_bias["three_layer_max_upset_shift"],
                    max(0.0, posterior_rates["opposite_miss_rate"] - 0.12) * 0.07 * learning_bias["upset_multiplier"],
                )
                if bucket["market_alignment"] == "euro_asian_divergence":
                    draw_shift = min(learning_bias["three_layer_max_draw_shift"], draw_shift + 0.003)
                    upset_shift = min(learning_bias["three_layer_max_upset_shift"], upset_shift + 0.003)
                if adjustment_tier == "light_adjustment":
                    draw_shift = min(draw_shift, 0.008)
                    upset_shift = min(upset_shift, 0.006)
            else:
                draw_shift = 0.0
                upset_shift = 0.0
            bucket["recommended_draw_shift"] = round(draw_shift, 4)
            bucket["recommended_upset_shift"] = round(upset_shift, 4)
            result[key] = bucket
        return result

    def _load_recent_league_review(self, recent_days: int) -> Dict[str, Dict[str, Any]]:
        try:
            from domain.recent_review import summarize_recent_five_leagues_cases

            summary = summarize_recent_five_leagues_cases(
                self.base_dir or str(self.paths.base_dir),
                recent_days=recent_days,
            )
        except Exception:
            return {}

        league_sections = summary.get("league_sections") if isinstance(summary, dict) else {}
        if not isinstance(league_sections, dict):
            return {}
        return league_sections

    def _classify_score_miss(self, sample: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        predicted_scores = list(sample.get("predicted_scores") or [])
        actual_score = str(sample.get("actual_score") or "").strip()
        if not predicted_scores or actual_score in predicted_scores:
            return None

        actual_pair = self._parse_score(actual_score)
        if not actual_pair:
            return None
        actual_home, actual_away = actual_pair
        actual_total = actual_home + actual_away

        predicted_pairs = [self._parse_score(item) for item in predicted_scores]
        predicted_pairs = [pair for pair in predicted_pairs if pair]
        if not predicted_pairs:
            return None

        predicted_totals = [home + away for home, away in predicted_pairs]
        avg_pred_total = statistics.mean(predicted_totals) if predicted_totals else 0.0
        max_pred_home = max(home for home, _away in predicted_pairs)
        max_pred_away = max(away for _home, away in predicted_pairs)
        all_drawish = all(home == away for home, away in predicted_pairs)
        all_one_goal_or_lower = all((home + away) <= 1 for home, away in predicted_pairs)
        all_btts = all(home >= 1 and away >= 1 for home, away in predicted_pairs)

        tags: List[str] = []
        if sample.get("predicted_winner") != sample.get("actual_winner"):
            tags.append("赛果方向判断偏差")
        if (
            sample.get("predicted_winner") == "home"
            and sample.get("actual_winner") == "home"
            and actual_total >= 3
            and avg_pred_total <= actual_total - 1
        ):
            tags.append("主胜方向命中但比分保守")
        if (
            sample.get("predicted_winner") == "away"
            and sample.get("actual_winner") == "away"
            and actual_total >= 3
            and avg_pred_total <= actual_total - 1
        ):
            tags.append("客胜方向命中但比分保守")
        if avg_pred_total <= actual_total - 1:
            tags.append("总进球低估")
        if avg_pred_total >= actual_total + 1 and actual_total <= 1:
            tags.append("高比分预期过热")
        if max_pred_home < actual_home:
            tags.append("主队进球上沿低估")
        if max_pred_away < actual_away:
            tags.append("客队进球上沿低估")
        if actual_away == 0 and all_btts:
            tags.append("零封场景覆盖不足")
        if sample.get("actual_winner") == "home" and (all_drawish or all_one_goal_or_lower):
            tags.append("主队强势取胜覆盖不足")
        if not tags:
            tags.append("比分候选覆盖不足")

        priority = [
            "赛果方向判断偏差",
            "主胜方向命中但比分保守",
            "客胜方向命中但比分保守",
            "总进球低估",
            "高比分预期过热",
            "主队进球上沿低估",
            "客队进球上沿低估",
            "零封场景覆盖不足",
            "主队强势取胜覆盖不足",
            "比分候选覆盖不足",
        ]
        primary_reason = next((item for item in priority if item in tags), tags[0])
        return {
            "match_id": sample.get("match_id"),
            "match_date": sample.get("match_date"),
            "league": sample.get("league"),
            "league_name": sample.get("league_name"),
            "teams": f"{sample.get('home_team')} vs {sample.get('away_team')}",
            "predicted_winner": self._winner_label(str(sample.get("predicted_winner") or "")),
            "actual_winner": self._winner_label(str(sample.get("actual_winner") or "")),
            "actual_score": actual_score,
            "predicted_scores": predicted_scores,
            "actual_total_goals": actual_total,
            "avg_pred_total_goals": round(float(avg_pred_total), 3),
            "primary_reason": primary_reason,
            "reason_tags": tags,
        }

    def _classify_ou_miss(self, sample: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        actual_pair = self._parse_score(str(sample.get("actual_score") or ""))
        if not actual_pair:
            return None

        side, line = self._resolve_ou_side_and_line(sample)
        if side not in {"大", "小"} or line is None:
            return None

        actual_home, actual_away = actual_pair
        actual_total = actual_home + actual_away
        settlement = settle_totals(actual_total, line, side)
        if settlement["units"] >= 0:
            return None
        actual_side = "大" if actual_total > line else "小"

        tags: List[str] = []
        if side == "小" and actual_side == "大":
            tags.append("小球倾向过重")
            if sample.get("actual_winner") == "home" and actual_home >= 2:
                tags.append("主队强势赢球时低估进球")
            if actual_total - line >= 1.0:
                tags.append("大比分上沿释放不足")
        if side == "大" and actual_side == "小":
            tags.append("大球倾向过热")
            if actual_total <= 1:
                tags.append("低转化比赛识别不足")
            if actual_home == 0 or actual_away == 0:
                tags.append("单边哑火风险漏判")
        if not tags:
            tags.append("大小球方向失真")

        priority = [
            "小球倾向过重",
            "大球倾向过热",
            "主队强势赢球时低估进球",
            "大比分上沿释放不足",
            "低转化比赛识别不足",
            "单边哑火风险漏判",
            "大小球方向失真",
        ]
        primary_reason = next((item for item in priority if item in tags), tags[0])
        return {
            "match_id": sample.get("match_id"),
            "match_date": sample.get("match_date"),
            "league": sample.get("league"),
            "league_name": sample.get("league_name"),
            "teams": f"{sample.get('home_team')} vs {sample.get('away_team')}",
            "actual_score": str(sample.get("actual_score") or "").strip(),
            "predicted_side": side,
            "actual_side": actual_side,
            "line": line,
            "settlement": settlement["label"],
            "primary_reason": primary_reason,
            "reason_tags": tags,
            "line_source": sample.get("line_source"),
        }

    @staticmethod
    def _count_tags(items: List[Dict[str, Any]]) -> Dict[str, int]:
        counter: Counter[str] = Counter()
        for item in items:
            for tag in item.get("reason_tags") or []:
                counter[str(tag)] += 1
        return dict(counter.most_common())

    @staticmethod
    def _preview_items(items: List[Dict[str, Any]], limit: int = 6) -> List[Dict[str, Any]]:
        return items[: max(0, int(limit))]

    def _build_learning_context_bundle(self, reviewed: List[Dict[str, Any]]) -> Dict[str, Any]:
        score_candidates = [item for item in reviewed if item.get("predicted_scores")]
        score_hits = [item for item in score_candidates if str(item.get("actual_score") or "") in list(item.get("predicted_scores") or [])]
        score_misses = [item for item in (self._classify_score_miss(sample) for sample in reviewed) if item]

        ou_candidates: List[Dict[str, Any]] = []
        ou_hits = 0
        ou_misses: List[Dict[str, Any]] = []
        ou_with_actual = 0
        ou_abstained = 0
        ou_settlements: Counter[str] = Counter()
        for sample in reviewed:
            actual_pair = self._parse_score(str(sample.get("actual_score") or ""))
            if not actual_pair:
                continue
            ou_with_actual += 1
            side, line = self._resolve_ou_side_and_line(sample)
            if side not in {"大", "小"} or line is None:
                ou_abstained += 1
                continue
            total_goals = actual_pair[0] + actual_pair[1]
            settlement = settle_totals(total_goals, line, side)
            ou_settlements[settlement["label"]] += 1
            if settlement["label"] == "push":
                continue
            ou_candidates.append(sample)
            if settlement["units"] > 0:
                ou_hits += 1
            else:
                miss = self._classify_ou_miss(sample)
                if miss:
                    ou_misses.append(miss)

        score_reason_counts = self._count_tags(score_misses)
        ou_reason_counts = self._count_tags(ou_misses)
        score_miss_count = len(score_misses)
        ou_miss_count = len(ou_misses)
        score_sample_count = len(score_candidates)
        ou_sample_count = len(ou_candidates)

        score_bias = {
            "available": score_miss_count > 0,
            "sample_count": score_sample_count,
            "hit_count": len(score_hits),
            "miss_count": score_miss_count,
            "miss_rate": round(score_miss_count / score_sample_count, 4) if score_sample_count else 0.0,
            "conservative_home_win_rate": round(score_reason_counts.get("主胜方向命中但比分保守", 0) / score_miss_count, 4) if score_miss_count else 0.0,
            "conservative_away_win_rate": round(score_reason_counts.get("客胜方向命中但比分保守", 0) / score_miss_count, 4) if score_miss_count else 0.0,
            "low_total_underestimate_rate": round(score_reason_counts.get("总进球低估", 0) / score_miss_count, 4) if score_miss_count else 0.0,
            "home_goal_ceiling_underestimate_rate": round(score_reason_counts.get("主队进球上沿低估", 0) / score_miss_count, 4) if score_miss_count else 0.0,
            "away_goal_ceiling_underestimate_rate": round(score_reason_counts.get("客队进球上沿低估", 0) / score_miss_count, 4) if score_miss_count else 0.0,
            "clean_sheet_coverage_gap_rate": round(score_reason_counts.get("零封场景覆盖不足", 0) / score_miss_count, 4) if score_miss_count else 0.0,
            "coverage_expansion_rate": round(
                (
                    score_reason_counts.get("比分候选覆盖不足", 0)
                    + score_reason_counts.get("零封场景覆盖不足", 0)
                    + score_reason_counts.get("主队强势取胜覆盖不足", 0)
                )
                / score_miss_count,
                4,
            ) if score_miss_count else 0.0,
            "recommended_home_goal_boost": round(min(0.08, 0.01 + score_reason_counts.get("主队进球上沿低估", 0) * 0.01), 4) if score_miss_count else 0.0,
            "recommended_away_goal_boost": round(min(0.08, 0.01 + score_reason_counts.get("客队进球上沿低估", 0) * 0.01), 4) if score_miss_count else 0.0,
            "recommended_low_total_penalty": round(min(0.05, 0.01 + score_reason_counts.get("总进球低估", 0) * 0.005), 4) if score_miss_count else 0.0,
            "recommended_score_coverage_expansion": round(
                min(
                    0.08,
                    0.01
                    + (
                        score_reason_counts.get("比分候选覆盖不足", 0)
                        + score_reason_counts.get("零封场景覆盖不足", 0)
                        + score_reason_counts.get("主队强势取胜覆盖不足", 0)
                    ) * 0.01,
                ),
                4,
            ) if score_miss_count else 0.0,
        }
        ou_bias = {
            "available": ou_miss_count > 0,
            "sample_count": ou_sample_count,
            "hit_count": ou_hits,
            "miss_count": ou_miss_count,
            "miss_rate": round(ou_miss_count / ou_sample_count, 4) if ou_sample_count else 0.0,
            "under_to_over_rate": round(ou_reason_counts.get("小球倾向过重", 0) / ou_miss_count, 4) if ou_miss_count else 0.0,
            "over_to_under_rate": round(ou_reason_counts.get("大球倾向过热", 0) / ou_miss_count, 4) if ou_miss_count else 0.0,
            "home_win_under_to_over_rate": round(ou_reason_counts.get("主队强势赢球时低估进球", 0) / ou_miss_count, 4) if ou_miss_count else 0.0,
            "low_conversion_overheat_rate": round(ou_reason_counts.get("低转化比赛识别不足", 0) / ou_miss_count, 4) if ou_miss_count else 0.0,
            "recommended_over_shift": round(min(0.04, 0.01 + ou_reason_counts.get("小球倾向过重", 0) * 0.006), 4) if ou_reason_counts.get("小球倾向过重") else 0.0,
            "recommended_under_shift": round(min(0.025, 0.006 + ou_reason_counts.get("大球倾向过热", 0) * 0.005), 4) if ou_reason_counts.get("大球倾向过热") else 0.0,
        }

        recommendations: List[str] = []
        if score_bias["conservative_home_win_rate"] >= 0.4 or score_bias["home_goal_ceiling_underestimate_rate"] >= 0.4:
            recommendations.append("主胜场景下减少 0-0/1-0 低比分拥挤，适度抬升 2-1/3-0/3-1 候选权重。")
        if score_bias["low_total_underestimate_rate"] >= 0.4:
            recommendations.append("当总进球分布集中在 1-2 球但主队优势明确时，放宽 3 球以上比分候选。")
        if ou_bias["under_to_over_rate"] >= 0.5:
            recommendations.append("大小球对 2.5/3.5 附近盘口减少机械压小，强势主队场景增加向上偏置。")
        if ou_bias["over_to_under_rate"] >= 0.25:
            recommendations.append("对杯赛或单边哑火风险场景保留 1-0/0-0/0-1 等低转化分支。")

        return {
            "score_bias": score_bias,
            "over_under_bias": ou_bias,
            "recommendations": recommendations,
            "score_review": {
                "sample_count": score_sample_count,
                "hit_count": len(score_hits),
                "miss_count": score_miss_count,
                "miss_rate": round(score_miss_count / score_sample_count, 4) if score_sample_count else 0.0,
                "reason_counts": score_reason_counts,
                "miss_examples": self._preview_items(score_misses),
            },
            "over_under_review": {
                "sample_count": ou_sample_count,
                "hit_count": ou_hits,
                "miss_count": ou_miss_count,
                "miss_rate": round(ou_miss_count / ou_sample_count, 4) if ou_sample_count else 0.0,
                "reason_counts": ou_reason_counts,
                "miss_examples": self._preview_items(ou_misses),
                "with_actual_count": ou_with_actual,
                "abstained_count": ou_abstained,
                "push_count": ou_settlements["push"],
                "settlements": dict(ou_settlements),
                "settlement_rule": "asian_split_positive_return_excluding_push",
                "coverage_rate": round(ou_sample_count / ou_with_actual, 4) if ou_with_actual else 0.0,
            },
        }

    def build_summary(
        self,
        *,
        days: int = 30,
        sample_limit: int = 12,
        as_of_date: Optional[str] = None,
    ) -> Dict[str, Any]:
        completed = self._load_completed_samples(days=days, as_of_date=as_of_date)
        reviewed = completed[: max(1, int(sample_limit or 12))]
        overall_learning_multipliers = self._league_learning_bias(None)
        learning_bundle = self._build_learning_context_bundle(reviewed)
        score_bias = learning_bundle["score_bias"]
        ou_bias = learning_bundle["over_under_bias"]
        recommendations = list(learning_bundle["recommendations"])

        outcome_stratified_review = self._build_outcome_stratified_review(completed)
        three_layer_outcome_review = self._build_three_layer_outcome_review(completed)
        market_movement_outcome_review = self._build_market_movement_outcome_review(completed)
        league_outcome_stratified_review: Dict[str, Dict[str, Any]] = {}
        league_three_layer_outcome_review: Dict[str, Dict[str, Any]] = {}
        league_market_movement_outcome_review: Dict[str, Dict[str, Any]] = {}
        for league_code in sorted({str(sample.get("league") or "").strip() for sample in completed if str(sample.get("league") or "").strip()}):
            league_outcome_stratified_review[league_code] = self._build_outcome_stratified_review(
                [sample for sample in completed if str(sample.get("league") or "").strip() == league_code],
                league_code=league_code,
            )
            league_three_layer_outcome_review[league_code] = self._build_three_layer_outcome_review(
                [sample for sample in completed if str(sample.get("league") or "").strip() == league_code],
                league_code=league_code,
            )
            league_market_movement_outcome_review[league_code] = self._build_market_movement_outcome_review(
                [sample for sample in completed if str(sample.get("league") or "").strip() == league_code],
                league_code=league_code,
                prior_review=market_movement_outcome_review,
            )

        league_overview: Dict[str, Dict[str, Any]] = {}
        for sample in reviewed:
            league_code = str(sample.get("league") or "").strip()
            if not league_code:
                continue
            bucket = league_overview.setdefault(
                league_code,
                {
                    "league_name": sample.get("league_name"),
                    "completed_count": 0,
                    "score_sample_count": 0,
                    "score_miss_count": 0,
                    "ou_sample_count": 0,
                    "ou_miss_count": 0,
                },
            )
            bucket["completed_count"] += 1
            if sample.get("predicted_scores"):
                bucket["score_sample_count"] += 1
                if str(sample.get("actual_score") or "") not in list(sample.get("predicted_scores") or []):
                    bucket["score_miss_count"] += 1
            actual_pair = self._parse_score(str(sample.get("actual_score") or ""))
            if actual_pair:
                side, line = self._resolve_ou_side_and_line(sample)
                if side in {"大", "小"} and line is not None:
                    total_goals = actual_pair[0] + actual_pair[1]
                    settlement = settle_totals(total_goals, line, side)
                    if settlement["label"] == "push":
                        continue
                    bucket["ou_sample_count"] += 1
                    if settlement["units"] < 0:
                        bucket["ou_miss_count"] += 1

        learning_context_by_league: Dict[str, Dict[str, Any]] = {}
        for league_code in sorted({str(sample.get("league") or "").strip() for sample in reviewed if str(sample.get("league") or "").strip()}):
            league_reviewed = [sample for sample in reviewed if str(sample.get("league") or "").strip() == league_code]
            league_bundle = self._build_learning_context_bundle(league_reviewed)
            learning_context_by_league[league_code] = {
                "reviewed_sample_count": len(league_reviewed),
                "score_bias": league_bundle["score_bias"],
                "over_under_bias": league_bundle["over_under_bias"],
                "recommendations": list(league_bundle["recommendations"]),
                "learning_multipliers": self._league_learning_bias(league_code),
            }

        reviewed_preview = [
            {
                "match_id": sample.get("match_id"),
                "match_date": sample.get("match_date"),
                "league": sample.get("league"),
                "teams": f"{sample.get('home_team')} vs {sample.get('away_team')}",
                "actual_score": sample.get("actual_score"),
                "predicted_winner": self._winner_label(str(sample.get("predicted_winner") or "")),
                "actual_winner": self._winner_label(str(sample.get("actual_winner") or "")),
                "predicted_scores": sample.get("predicted_scores"),
                "predicted_ou": sample.get("predicted_ou"),
                "market_review_snapshot": sample.get("market_review_snapshot"),
                "market_review_tags": {
                    "euro_move_direction": sample.get("euro_move_direction"),
                    "asian_move_direction": sample.get("asian_move_direction"),
                    "asian_handicap_move": sample.get("asian_handicap_move"),
                    "totals_move_direction": sample.get("totals_move_direction"),
                    "market_alignment": sample.get("market_alignment"),
                },
            }
            for sample in reviewed
        ]

        payload = {
            "updated_at": datetime.now().isoformat(),
            "ou_settlement_schema": self.OU_SETTLEMENT_SCHEMA,
            "days": int(days),
            "as_of_date": str(as_of_date or ""),
            "reviewed_sample_limit": int(sample_limit),
            "completed_sample_count": len(completed),
            "reviewed_sample_count": len(reviewed),
            "reviewed_matches": reviewed_preview,
            "score_review": learning_bundle["score_review"],
            "over_under_review": learning_bundle["over_under_review"],
            "learning_context": {
                "score_bias": score_bias,
                "over_under_bias": ou_bias,
                "recommendations": recommendations,
                "learning_multipliers": overall_learning_multipliers,
                "by_league": learning_context_by_league,
            },
            "league_overview": league_overview,
            "outcome_stratified_review": {
                "overall": outcome_stratified_review,
                "by_league": league_outcome_stratified_review,
            },
            "three_layer_outcome_review": {
                "overall": three_layer_outcome_review,
                "by_league": league_three_layer_outcome_review,
            },
            "market_movement_outcome_review": {
                "overall": market_movement_outcome_review,
                "by_league": league_market_movement_outcome_review,
            },
        }
        # Loop-Engineering 收敛层（Phase 2）：对复盘桶里的 recommended shift 做小样本阻尼 +
        # 跨轮 EMA + 步长封顶，抑制小样本抖动。读取上一轮持久化 summary 作为 EMA 基线；
        # 任何异常都降级为原始 payload，绝不阻断复盘产出。
        if as_of_date:
            payload["convergence"] = {
                "enabled": False,
                "reason": "historical_as_of_replay_does_not_use_future_persisted_baseline",
            }
        else:
            try:
                self._apply_shift_convergence(payload)
            except Exception:
                payload.setdefault("convergence", {"enabled": False, "error": True})
        return payload

    def _load_previous_summary(self) -> Optional[Dict[str, Any]]:
        """直接读盘上一轮 summary（不经 load_summary，避免触发重算/递归）。"""
        path = self.summary_path()
        if not path.exists():
            return None
        try:
            payload = json.loads(read_text(path, encoding="utf-8"))
        except Exception:
            return None
        return payload if isinstance(payload, dict) else None

    def _apply_shift_convergence(self, payload: Dict[str, Any]) -> None:
        from domain.convergence import ShiftConvergenceService

        ShiftConvergenceService(self.base_dir).apply_to_summary(payload, self._load_previous_summary())

    def refresh_summary(self, *, days: int = 30, sample_limit: int = 12) -> Dict[str, Any]:
        payload = self.build_summary(days=days, sample_limit=sample_limit)
        self.summary_path().write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        return payload

    def load_summary(
        self,
        *,
        days: int = 30,
        sample_limit: int = 12,
        as_of_date: Optional[str] = None,
    ) -> Dict[str, Any]:
        normalized_as_of = str(as_of_date or "").strip()[:10]
        if normalized_as_of:
            frozen = snapshot_state()
            cache_key = (normalized_as_of, int(days), int(sample_limit),
                         frozen["snapshot_id"] if frozen else None)
            if cache_key not in self._as_of_summary_cache:
                self._as_of_summary_cache[cache_key] = self.build_summary(
                    days=days,
                    sample_limit=sample_limit,
                    as_of_date=normalized_as_of,
                )
            return self._as_of_summary_cache[cache_key]
        path = self.summary_path()
        if not path.exists():
            return self.refresh_summary(days=days, sample_limit=sample_limit)
        try:
            payload = json.loads(read_text(path, encoding="utf-8"))
        except Exception:
            return self.refresh_summary(days=days, sample_limit=sample_limit)
        if not isinstance(payload, dict) or "learning_context" not in payload:
            return self.refresh_summary(days=days, sample_limit=sample_limit)
        if payload.get("ou_settlement_schema") != self.OU_SETTLEMENT_SCHEMA:
            return self.refresh_summary(days=days, sample_limit=sample_limit)
        if not isinstance(payload.get("outcome_stratified_review"), dict):
            return self.refresh_summary(days=days, sample_limit=sample_limit)
        if not isinstance(payload.get("three_layer_outcome_review"), dict):
            return self.refresh_summary(days=days, sample_limit=sample_limit)
        if int(payload.get("days") or 0) != int(days):
            return self.refresh_summary(days=days, sample_limit=sample_limit)
        if (
            payload.get("reviewed_sample_limit") is not None
            and int(payload.get("reviewed_sample_limit") or 0) != int(sample_limit)
        ):
            return self.refresh_summary(days=days, sample_limit=sample_limit)
        try:
            updated_at = datetime.fromisoformat(str(payload.get("updated_at") or ""))
            if datetime.now() - updated_at > timedelta(hours=self.SUMMARY_MAX_AGE_HOURS):
                return self.refresh_summary(days=days, sample_limit=sample_limit)
        except (TypeError, ValueError):
            return self.refresh_summary(days=days, sample_limit=sample_limit)
        return payload

    def build_prediction_context(
        self,
        *,
        league_code: str,
        days: int = 30,
        sample_limit: int = 12,
        as_of_date: Optional[str] = None,
    ) -> Dict[str, Any]:
        payload = self.load_summary(days=days, sample_limit=sample_limit, as_of_date=as_of_date)
        learning_context = payload.get("learning_context") if isinstance(payload.get("learning_context"), dict) else {}
        league_overview = payload.get("league_overview") if isinstance(payload.get("league_overview"), dict) else {}
        league_bucket = league_overview.get(league_code) if isinstance(league_overview.get(league_code), dict) else {}
        recent_league_review = {} if as_of_date else self._load_recent_league_review(recent_days=days)
        league_review_bucket = recent_league_review.get(league_code) if isinstance(recent_league_review.get(league_code), dict) else {}
        outcome_stratified_review = payload.get("outcome_stratified_review") if isinstance(payload.get("outcome_stratified_review"), dict) else {}
        outcome_by_league = outcome_stratified_review.get("by_league") if isinstance(outcome_stratified_review.get("by_league"), dict) else {}
        stratified_league = outcome_by_league.get(league_code) if isinstance(outcome_by_league.get(league_code), dict) else {}
        stratified_overall = outcome_stratified_review.get("overall") if isinstance(outcome_stratified_review.get("overall"), dict) else {}
        selected_stratified_review = stratified_league or stratified_overall
        three_layer_outcome_review = payload.get("three_layer_outcome_review") if isinstance(payload.get("three_layer_outcome_review"), dict) else {}
        three_layer_by_league = three_layer_outcome_review.get("by_league") if isinstance(three_layer_outcome_review.get("by_league"), dict) else {}
        three_layer_league = three_layer_by_league.get(league_code) if isinstance(three_layer_by_league.get(league_code), dict) else {}
        three_layer_overall = three_layer_outcome_review.get("overall") if isinstance(three_layer_outcome_review.get("overall"), dict) else {}
        selected_three_layer_review = three_layer_league or three_layer_overall
        market_movement_review = payload.get("market_movement_outcome_review") if isinstance(payload.get("market_movement_outcome_review"), dict) else {}
        market_movement_by_league = market_movement_review.get("by_league") if isinstance(market_movement_review.get("by_league"), dict) else {}
        market_movement_league = market_movement_by_league.get(league_code) if isinstance(market_movement_by_league.get(league_code), dict) else {}
        market_movement_overall = market_movement_review.get("overall") if isinstance(market_movement_review.get("overall"), dict) else {}
        selected_market_movement_review = market_movement_league or market_movement_overall
        learning_by_league = learning_context.get("by_league") if isinstance(learning_context.get("by_league"), dict) else {}
        league_learning_bundle = learning_by_league.get(league_code) if isinstance(learning_by_league.get(league_code), dict) else {}
        overall_learning_multipliers = learning_context.get("learning_multipliers") if isinstance(learning_context.get("learning_multipliers"), dict) else self._league_learning_bias(None)
        league_learning_multipliers = league_learning_bundle.get("learning_multipliers") if isinstance(league_learning_bundle.get("learning_multipliers"), dict) else {}
        selected_learning_multipliers = league_learning_multipliers or overall_learning_multipliers
        recommendations = list(league_learning_bundle.get("recommendations") or []) + list(learning_context.get("recommendations") or [])
        overall_score_bias = learning_context.get("score_bias") if isinstance(learning_context.get("score_bias"), dict) else {}
        overall_ou_bias = learning_context.get("over_under_bias") if isinstance(learning_context.get("over_under_bias"), dict) else {}
        league_score_bias = league_learning_bundle.get("score_bias") if isinstance(league_learning_bundle.get("score_bias"), dict) else {}
        league_ou_bias = league_learning_bundle.get("over_under_bias") if isinstance(league_learning_bundle.get("over_under_bias"), dict) else {}
        use_league_score_bias = bool(league_score_bias.get("available"))
        use_league_ou_bias = bool(league_ou_bias.get("available"))
        score_bias = league_score_bias if use_league_score_bias else overall_score_bias
        ou_bias = league_ou_bias if use_league_ou_bias else overall_ou_bias
        completed_count = int(league_review_bucket.get("completed_count") or 0)
        prediction_count = int(league_review_bucket.get("prediction_count") or 0)
        unpredicted_completed_count = int(league_review_bucket.get("unpredicted_completed_count") or 0)
        prediction_coverage_rate = round(prediction_count / completed_count, 4) if completed_count else 0.0
        top_problem_group_text = str(league_review_bucket.get("top_problem_group_text") or "").strip()
        league_review = {
            "league_tags": list(league_review_bucket.get("league_tags") or []),
            "completed_count": completed_count,
            "prediction_count": prediction_count,
            "unpredicted_completed_count": unpredicted_completed_count,
            "prediction_coverage_rate": prediction_coverage_rate,
            "top_case_tags": list(league_review_bucket.get("top_case_tags") or []),
            "top_problem_group_text": top_problem_group_text,
            "top_problem_groups": list(league_review_bucket.get("top_problem_groups") or []),
        }
        if "主胜偏置" in " ".join(league_review["league_tags"]):
            recommendations.append("联赛近期存在主胜偏置，1X2 主胜结论需额外防平/防客。")
        if "平局防守不足" in " ".join(league_review["league_tags"]):
            recommendations.append("联赛近期平局低估较明显，均势盘需提高平局分支权重。")
        if "客胜冷门敏感度不足" in " ".join(league_review["league_tags"]):
            recommendations.append("联赛近期对客胜冷门识别不足，强侧浅让场景需保留客胜分支。")
        if prediction_coverage_rate < 0.6:
            recommendations.append("联赛近期预测覆盖率偏低，需下调主方向置信度并扩大风险提示。")
        for bucket in selected_stratified_review.values():
            if not isinstance(bucket, dict):
                continue
            if float(bucket.get("recommended_draw_shift") or 0.0) >= 0.01:
                recommendations.append(
                    f"{bucket.get('predicted_winner_label', '')}{bucket.get('handicap_bucket_label', '')}样本平局漏防偏多，浅深盘交界场景应提高平局分支。"
                )
                break
        for bucket in selected_stratified_review.values():
            if not isinstance(bucket, dict):
                continue
            if float(bucket.get("recommended_upset_shift") or 0.0) >= 0.008:
                recommendations.append(
                    f"{bucket.get('predicted_winner_label', '')}{bucket.get('handicap_bucket_label', '')}样本存在反向赛果漏判，强侧结论需保留冷门分支。"
                )
                break
        for bucket in selected_three_layer_review.values():
            if not isinstance(bucket, dict):
                continue
            euro_support_bucket = str(bucket.get("euro_support_bucket") or "")
            if euro_support_bucket in {"draw_guarded", "market_opposes"} and float(bucket.get("recommended_draw_shift") or 0.0) >= 0.01:
                recommendations.append("欧赔对强侧支持不足且平局参与度偏高时，应提前扩展平局保护。")
                break
        deduped_recommendations = list(dict.fromkeys(recommendations))
        if not score_bias and not ou_bias and not league_review["league_tags"] and completed_count <= 0:
            return {"available": False}
        return {
            "available": True,
            "source": "prediction_review_learning",
            "updated_at": payload.get("updated_at"),
            "as_of_date": payload.get("as_of_date") or "",
            "reviewed_sample_count": int(payload.get("reviewed_sample_count") or 0),
            "days": int(payload.get("days") or days),
            "league_focus": {
                "league_code": league_code,
                "completed_count": int(league_bucket.get("completed_count") or 0),
                "score_sample_count": int(league_bucket.get("score_sample_count") or 0),
                "score_miss_count": int(league_bucket.get("score_miss_count") or 0),
                "ou_sample_count": int(league_bucket.get("ou_sample_count") or 0),
                "ou_miss_count": int(league_bucket.get("ou_miss_count") or 0),
            },
            "league_review": league_review,
            "outcome_stratified_review": selected_stratified_review,
            "three_layer_outcome_review": selected_three_layer_review,
            "market_movement_outcome_review": selected_market_movement_review,
            "score_bias": score_bias,
            "over_under_bias": ou_bias,
            "learning_multipliers": selected_learning_multipliers,
            "learning_multiplier_scope": "league" if league_learning_multipliers else "overall",
            "score_bias_scope": "league" if use_league_score_bias else "overall",
            "over_under_bias_scope": "league" if use_league_ou_bias else "overall",
            "recommendations": deduped_recommendations[:5],
        }
