from __future__ import annotations

from typing import Callable, Dict, Any

from .types import (
    InferencePolicyContext,
    InferencePolicyResult,
    OutcomeAdjustmentContext,
    OutcomeAdjustmentPlanResult,
    RetryReviewContext,
    RetryReviewResult,
    ScorePreserveContext,
    ScorePreserveResult,
    ScoreRerankContext,
    ScoreRerankResult,
    StrategyStatus,
)


class LeagueStrategy:
    league_code: str = ""

    def status(self) -> StrategyStatus:
        return StrategyStatus(
            league_code=self.league_code or "default",
            enabled=False,
            status="default",
            score_schema={
                "enabled": False,
                "version": None,
                "state": "disabled",
            },
            note="使用共享默认策略",
        )

    def metadata(self) -> Dict[str, Any]:
        s = self.status()
        return {
            "league_code": s.league_code,
            "enabled": s.enabled,
            "status": s.status,
            "score_schema": dict(s.score_schema or {}),
            "note": s.note,
        }

    def build_inference_policy(
        self,
        context: InferencePolicyContext,
        *,
        fallback: Callable[[InferencePolicyContext], InferencePolicyResult],
    ) -> InferencePolicyResult:
        return fallback(context)

    def build_outcome_adjustment_plan(
        self,
        context: OutcomeAdjustmentContext,
        *,
        fallback: Callable[[OutcomeAdjustmentContext], OutcomeAdjustmentPlanResult],
    ) -> OutcomeAdjustmentPlanResult:
        return fallback(context)

    def resolve_retry_review(
        self,
        context: RetryReviewContext,
        *,
        fallback: Callable[[RetryReviewContext], RetryReviewResult],
    ) -> RetryReviewResult:
        return fallback(context)

    def rerank_scores(
        self,
        context: ScoreRerankContext,
        *,
        fallback: Callable[[ScoreRerankContext], ScoreRerankResult],
    ) -> ScoreRerankResult:
        return fallback(context)

    def resolve_preserve_scores(
        self,
        context: ScorePreserveContext,
        *,
        fallback: Callable[[ScorePreserveContext], ScorePreserveResult],
    ) -> ScorePreserveResult:
        return fallback(context)
