"""模块说明：提供领域层对外预测外壳，屏蔽内部复杂实现细节。"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from enhanced_prediction_workflow import EnhancedPredictor, LEAGUE_CONFIG


class DomainPredictor:
    """领域层预测外壳，向接口层隐藏超大实现文件。"""

    def __init__(self, base_dir: Optional[str] = None):
        self._predictor = EnhancedPredictor(base_dir=base_dir)

    def predict_match(self, **kwargs) -> Dict[str, Any]:
        import os
        from datetime import datetime
        from runtime.code_version import GUARD, require_current_code
        from runtime.prediction_progress import stage
        from domain.prediction_evidence import BEIJING, parse_time
        from storage.revisions import RevisionRepository, digest
        checkpoint = os.environ.get("PREDICT_CHECKPOINT_ID")
        repository = RevisionRepository(self._predictor.base_dir)
        binding = digest({k: kwargs.get(k) for k in (
            "home_team", "away_team", "league_code", "match_date", "match_time", "match_id")})
        result = None
        if checkpoint:
            require_current_code("predictor:resume")
            rows = repository.history("completed_prediction_checkpoint", checkpoint)
            if rows:
                saved = rows[-1]["payload"]
                when, now = parse_time(saved.get("saved_at")), datetime.now(BEIJING)
                source = saved["result"].get("current_odds") or saved["result"].get("market_snapshot") or {}
                captured = parse_time(source.get("captured_at"))
                if (saved["binding"] == binding and saved["source_hash"] == GUARD.sha256
                        and when is not None and captured is not None
                        and captured <= when <= now and (now - captured).total_seconds() <= 600):
                    from domain.publication import delivery_prediction
                    verified = delivery_prediction(saved["result"], base_dir=self._predictor.base_dir)
                    if verified.get("candidate_delivery_status") == "complete":
                        result = saved["result"]
                        stage("prediction_checkpoint_resumed", checkpoint=checkpoint)
        if result is None:
            result = self._predictor.predict_match(**kwargs)
            if checkpoint and result.get("candidate_execution_status") == "complete":
                require_current_code("predictor:checkpoint")
                repository.append("completed_prediction_checkpoint", checkpoint, {
                    "binding": binding, "source_hash": GUARD.sha256, "result": result,
                    "saved_at": datetime.now(BEIJING).isoformat()})
                stage("prediction_checkpoint_saved", checkpoint=checkpoint)
        from domain.prematch_information import prepare
        stage("prematch_information_start")
        result = prepare(self._predictor.base_dir, result)
        stage("prematch_information_complete")
        return result

    def persist_archive_only_prediction(
        self,
        result: Dict[str, Any],
        league_code: str,
        *,
        cache_params: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        return self._predictor.persistence_service.persist_archive_only_prediction(
            "predict_fourteen_issue",
            cache_params or {},
            result,
            league_code,
        )

    def generate_prediction_report(
        self,
        league_code: str,
        match_date: str,
        matches: Optional[List[Dict[str, Any]]] = None,
        *,
        persist: bool = True,
        write_teams: bool = True,
        league_name_override: str = "",
    ) -> Dict[str, Any]:
        return self._predictor.generate_prediction_report(
            league_code,
            match_date,
            matches=matches,
            persist=persist,
            write_teams=write_teams,
            league_name_override=league_name_override,
        )


__all__ = ["DomainPredictor", "LEAGUE_CONFIG"]
