"""后验概率与方向仲裁；统一写入账本和执行阶段。"""
from __future__ import annotations
from typing import Any, Dict, Optional
from domain.adjustment_ledger import AdjustmentLedger


class OutcomeArbitrator:
    def __init__(self, service, league_code, policy, ledger, execution_stages):
        self.service = service
        self.league_code = league_code
        self.policy = policy
        self.ledger = ledger
        self.execution_stages = execution_stages

    def apply(self, stage_name: str, candidate: Dict[str, Any], diagnostic: Optional[Dict[str, Any]], *, source_group: str, independent: bool=True, allow_flip: bool=True) -> Dict[str, float]:
        diag_payload = diagnostic if isinstance(diagnostic, dict) else {}
        evidence = list(diag_payload.get('signals') or [])
        reason = str(diag_payload.get('reason') or '').strip()
        if reason:
            evidence.append(reason)
        stage_flip_permissions = self.policy.get('outcome_stage_flip_permissions') if isinstance(self.policy.get('outcome_stage_flip_permissions'), dict) else {}
        strategy_allow_flip = diag_payload.get('strategy_allow_flip', stage_flip_permissions.get(stage_name))
        if isinstance(strategy_allow_flip, bool):
            allow_flip = allow_flip and strategy_allow_flip
            diag_payload['strategy_allow_flip'] = strategy_allow_flip
        elif strategy_allow_flip == 'draw_only':
            candidate_top = AdjustmentLedger._top(AdjustmentLedger._normalize(candidate))
            allow_flip = allow_flip and candidate_top == 'draw'
            diag_payload['strategy_allow_flip'] = 'draw_only'
        if stage_name in {'review_outcome_adjustment', 'review_outcome_adjustment_retry'}:
            league_cross_side_allowed, league_cross_side_diag = self.service._allow_league_review_cross_side_flip(league_code=self.league_code, before_prob=self.ledger.current, candidate_prob=candidate, diagnostic=diag_payload, policy=self.policy)
            if not league_cross_side_allowed:
                allow_flip = False
                diag_payload['league_cross_side_guard'] = league_cross_side_diag
                diag_payload.setdefault('signals', []).append(league_cross_side_diag['reason'])
        accepted, ledger_entry = self.ledger.apply(stage=stage_name, candidate=candidate, source_group=source_group, evidence=evidence, independent=independent, allow_flip=allow_flip, allowed_flip_target='draw' if stage_name == 'draw_market_model' else None)
        if isinstance(diagnostic, dict):
            diagnostic['adjustment_ledger'] = ledger_entry
        self.execution_stages[stage_name] = dict(accepted)
        return accepted

    def decide(self, stage_name: str, candidate_label: str, diagnostic: Optional[Dict[str, Any]], *, source_group: str, independent: bool=True) -> str:
        key_by_label = {'主胜': 'home_win', '平局': 'draw', '客胜': 'away_win'}
        label_by_key = {value: key for key, value in key_by_label.items()}
        selected_key, ledger_entry = self.ledger.arbitrate_decision(stage=stage_name, candidate_top=key_by_label.get(str(candidate_label or '').strip(), ''), source_group=source_group, evidence=list((diagnostic or {}).get('evidence') or []) + ([str((diagnostic or {}).get('reason'))] if (diagnostic or {}).get('reason') else []), independent=independent)
        if isinstance(diagnostic, dict):
            diagnostic['adjustment_ledger'] = ledger_entry
        return label_by_key.get(selected_key, str(candidate_label or '').strip())

