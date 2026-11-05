from __future__ import annotations

from typing import Any, Dict, List, Tuple

from domain.odds import format_handicap_bucket_label


class SerieAScoreLogic:
    """
    意甲比分策略逻辑（第二阶段第一版）

    目标：
    - 在 legacy rerank 之后做后置接管
    - 接管 template bias / coverage priority / tail rescue candidate 识别
    - 不直接重写 legacy 核心排序逻辑
    """

    TAIL_SCORES = {"0-2", "1-2", "0-3", "1-3"}

    def apply_after_legacy_rerank(
        self,
        *,
        top_scores: List[Tuple[str, float]],
        context,
        legacy_diag: Dict[str, Any],
        score_bias_cfg: Dict[str, Any],
        template_bias_cfg: Dict[str, Any],
    ) -> Dict[str, Any]:
        scores = self._normalize_scores(top_scores)
        signals: List[str] = []

        bucket_cfg = self.resolve_template_bias_cfg(
            template_bias_by_league=template_bias_cfg,
            context=context,
        )

        scores, template_diag = self.apply_template_bias_overlay(
            top_scores=scores,
            template_bias_cfg=bucket_cfg,
            context=context,
        )
        if template_diag.get("applied"):
            signals.extend(template_diag.get("signals") or [])

        scores, priority_diag = self.apply_coverage_priority(
            top_scores=scores,
            template_bias_cfg=bucket_cfg,
            context=context,
        )
        if priority_diag.get("applied"):
            signals.extend(priority_diag.get("signals") or [])

        rescue_diag = self.resolve_tail_rescue_candidates(
            top_scores=scores,
            context=context,
            legacy_diag=legacy_diag,
            template_bias_cfg=bucket_cfg,
        )
        if rescue_diag.get("applied"):
            signals.extend(rescue_diag.get("signals") or [])

        return {
            "top_scores": scores,
            "signals": list(dict.fromkeys(signals)),
            "template_bias_applied": bool(template_diag.get("applied")),
            "coverage_priority_applied": bool(priority_diag.get("applied")),
            "tail_rescue_candidates": rescue_diag.get("tail_rescue_candidates", []),
            "bucket_label": self._resolve_bucket_label(context),
            "predicted_outcome_label": str(context.predicted_outcome_label or "").strip(),
            "phase": "score_logic_overlay_v1",
        }

    def resolve_template_bias_cfg(
        self,
        *,
        template_bias_by_league: Dict[str, Any],
        context,
    ) -> Dict[str, Any]:
        if not isinstance(template_bias_by_league, dict):
            return {}

        bucket_label = self._resolve_bucket_label(context)
        if not bucket_label:
            return {}

        bucket_cfg = template_bias_by_league.get(bucket_label)
        if not isinstance(bucket_cfg, dict):
            return {}

        outcome_label = str(context.predicted_outcome_label or "").strip()
        outcome_cfg = bucket_cfg.get(outcome_label)
        return outcome_cfg if isinstance(outcome_cfg, dict) else {}

    def apply_template_bias_overlay(
        self,
        *,
        top_scores: List[Tuple[str, float]],
        template_bias_cfg: Dict[str, Any],
        context,
    ) -> Tuple[List[Tuple[str, float]], Dict[str, Any]]:
        if not top_scores or not isinstance(template_bias_cfg, dict):
            return top_scores, {"applied": False, "signals": []}

        factors = {
            str(score).strip(): float(value)
            for score, value in (template_bias_cfg.get("template_factors") or {}).items()
            if str(score).strip()
        }
        if not factors:
            return top_scores, {"applied": False, "signals": []}

        adjusted: List[Tuple[str, float]] = []
        changed = False
        for score, prob in top_scores:
            score_name = str(score).strip()
            factor = float(factors.get(score_name, 1.0))
            new_prob = float(prob or 0.0) * factor
            adjusted.append((score_name, new_prob))
            if abs(factor - 1.0) > 1e-9:
                changed = True

        adjusted = self._rescale_and_sort(adjusted)

        if not changed:
            return adjusted, {"applied": False, "signals": []}

        bucket_label = self._resolve_bucket_label(context)
        outcome_label = str(context.predicted_outcome_label or "").strip()
        return adjusted, {
            "applied": True,
            "signals": [f"score-template-bias:serie_a:{bucket_label}:{outcome_label}"],
        }

    def apply_coverage_priority(
        self,
        *,
        top_scores: List[Tuple[str, float]],
        template_bias_cfg: Dict[str, Any],
        context,
    ) -> Tuple[List[Tuple[str, float]], Dict[str, Any]]:
        if not top_scores or not isinstance(template_bias_cfg, dict):
            return top_scores, {"applied": False, "signals": []}

        preferred_scores = [
            str(score).strip()
            for score in (template_bias_cfg.get("preferred_scores") or [])
            if str(score).strip()
        ]
        deprioritized_scores = {
            str(score).strip()
            for score in (template_bias_cfg.get("deprioritized_scores") or [])
            if str(score).strip()
        }

        if not preferred_scores:
            return top_scores, {"applied": False, "signals": []}

        preferred_order = {score: idx for idx, score in enumerate(preferred_scores)}
        reordered = sorted(
            self._normalize_scores(top_scores),
            key=lambda item: (
                0 if item[0] in preferred_order else 2 if item[0] in deprioritized_scores else 1,
                preferred_order.get(item[0], 999),
                -float(item[1] or 0.0),
            ),
        )

        changed = [score for score, _ in reordered] != [score for score, _ in top_scores]
        if not changed:
            return reordered, {"applied": False, "signals": []}

        return reordered, {
            "applied": True,
            "signals": ["score-template-bias-coverage-priority"],
        }

    def resolve_tail_rescue_candidates(
        self,
        *,
        top_scores: List[Tuple[str, float]],
        context,
        legacy_diag: Dict[str, Any],
        template_bias_cfg: Dict[str, Any],
    ) -> Dict[str, Any]:
        rescue_candidates: List[str] = []

        coverage_candidate = str(legacy_diag.get("coverage_expansion_candidate") or "").strip()
        if coverage_candidate in self.TAIL_SCORES:
            rescue_candidates.append(coverage_candidate)

        preferred_scores = [
            str(score).strip()
            for score in (template_bias_cfg.get("preferred_scores") or [])
            if str(score).strip()
        ]
        available_scores = {str(score).strip() for score, _ in self._normalize_scores(top_scores)}

        for score in preferred_scores:
            if score in self.TAIL_SCORES and score in available_scores and score not in rescue_candidates:
                rescue_candidates.append(score)

        rescue_candidates = rescue_candidates[:2]

        if not rescue_candidates:
            return {
                "applied": False,
                "signals": [],
                "tail_rescue_candidates": [],
            }

        return {
            "applied": True,
            "signals": ["score-strategy-tail-rescue"],
            "tail_rescue_candidates": rescue_candidates,
        }

    def resolve_preserve_scores(
        self,
        *,
        top_scores: List[Tuple[str, float]],
        review_score_diag: Dict[str, Any],
    ) -> List[str]:
        coverage_candidate = str(review_score_diag.get("coverage_expansion_candidate") or "").strip()
        tail_rescue_candidates = [
            str(item).strip()
            for item in (review_score_diag.get("tail_rescue_candidates") or [])
            if str(item).strip()
        ]

        rescue_pool = [
            score
            for score in [coverage_candidate, *tail_rescue_candidates]
            if score in self.TAIL_SCORES
        ]
        rescue_pool = list(dict.fromkeys(rescue_pool))
        if len(rescue_pool) >= 2:
            return rescue_pool[:2]

        preserve_scores: List[str] = []
        if top_scores:
            anchor = str(top_scores[0][0]).strip()
            if anchor:
                preserve_scores.append(anchor)

        for score in rescue_pool:
            if score and score not in preserve_scores:
                preserve_scores.append(score)

        return preserve_scores[:2]

    @staticmethod
    def _normalize_scores(
        top_scores: List[Tuple[str, float]],
    ) -> List[Tuple[str, float]]:
        out: List[Tuple[str, float]] = []
        seen = set()
        for score, prob in top_scores or []:
            name = str(score).strip()
            if not name or name in seen:
                continue
            out.append((name, float(prob or 0.0)))
            seen.add(name)
        return out

    @staticmethod
    def _rescale_and_sort(
        scores: List[Tuple[str, float]],
    ) -> List[Tuple[str, float]]:
        total = sum(max(0.0, float(prob or 0.0)) for _score, prob in scores)
        if total > 0:
            scores = [(score, float(prob or 0.0) / total) for score, prob in scores]
        return sorted(scores, key=lambda item: item[1], reverse=True)

    @staticmethod
    def _resolve_bucket_label(context) -> str:
        odds = context.current_odds if isinstance(context.current_odds, dict) else {}
        asian = odds.get("亚值") if isinstance(odds.get("亚值"), dict) else {}
        final = asian.get("final") if isinstance(asian.get("final"), dict) else {}
        raw = (
            final.get("handicap_value")
            if "handicap_value" in final
            else final.get("handicap")
            if "handicap" in final
            else final.get("盘口值")
        )
        return format_handicap_bucket_label(raw)
