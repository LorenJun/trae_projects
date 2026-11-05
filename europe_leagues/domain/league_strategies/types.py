from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple


@dataclass
class InferencePolicyContext:
    league_code: str
    analysis_context: Dict[str, Any]
    current_odds: Optional[Dict[str, Any]]
    profile: Dict[str, Any]
    market_context: Dict[str, Any]
    base_recent_form_weight: float


@dataclass
class InferencePolicyResult:
    policy: Dict[str, Any]
    diag: Dict[str, Any] = field(default_factory=dict)


@dataclass
class OutcomeAdjustmentContext:
    league_code: str
    probabilities: Dict[str, float]
    top_key: str
    strength_diff: Any
    current_odds: Optional[Dict[str, Any]]
    asian_handicap: Optional[Dict[str, Any]]
    review_learning: Optional[Dict[str, Any]]
    match_intelligence: Optional[Dict[str, Any]]
    upset_potential: Optional[Dict[str, Any]]
    runtime_context: Dict[str, Any]
    strategy_policy: Optional[Dict[str, Any]]
    call_reason: str = "primary"


@dataclass
class OutcomeAdjustmentPlanResult:
    plan: Dict[str, Any]
    diag: Dict[str, Any] = field(default_factory=dict)


@dataclass
class RetryReviewContext:
    league_code: str
    final_probabilities: Dict[str, float]
    review_outcome_signals: List[str]
    motivation_risk: Dict[str, Any]
    preliminary_upset_potential: Optional[Dict[str, Any]]
    top_label: str
    top_lead: float
    home_prob: float
    draw_prob: float
    away_prob: float


@dataclass
class RetryReviewResult:
    eligible: bool
    retry_upset_signal: Optional[Dict[str, Any]] = None
    diag: Dict[str, Any] = field(default_factory=dict)


@dataclass
class ScoreRerankContext:
    league_code: str
    predicted_outcome_label: str
    ranked_probabilities: List[Tuple[str, float]]
    home_lambda: float
    away_lambda: float
    over_under: Optional[Dict[str, Any]]
    strength_diff: Any
    confidence: float
    current_odds: Optional[Dict[str, Any]]
    review_learning: Optional[Dict[str, Any]]
    match_intelligence: Optional[Dict[str, Any]]
    upset_potential: Optional[Dict[str, Any]]
    runtime_context: Dict[str, Any] = field(default_factory=dict)
    limit: int = 3


@dataclass
class ScoreRerankResult:
    top_scores: List[Tuple[str, float]]
    diag: Dict[str, Any] = field(default_factory=dict)


@dataclass
class ScorePreserveContext:
    league_code: str
    main_prediction: str
    top_scores: List[Tuple[str, float]]
    review_score_diag: Dict[str, Any]
    score_probs: Optional[Dict[str, Any]] = None


@dataclass
class ScorePreserveResult:
    preserve_top_n: int = 1
    lock_preserved_order: bool = False
    preserve_scores: List[str] = field(default_factory=list)
    diag: Dict[str, Any] = field(default_factory=dict)


@dataclass
class StrategyStatus:
    league_code: str
    enabled: bool
    status: str
    score_schema: Dict[str, Any] = field(default_factory=dict)
    note: str = ""
