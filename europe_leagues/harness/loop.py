"""模块说明：Loop-Engineering 编排层——把 SYNC/REVIEW/GATE 串成可循环执行的闭环，
并产出可审计的 LoopReport（闭环体检单）。

设计原则：
- 复用 harness/core.py 的 HarnessPipeline，沿用其阶段化执行、失败隔离与 StageRecord 审计；
  三阶段均 continue_on_failure=True，任一阶段异常不阻断其余阶段，且被落审计。
- 编排 + 观测 + 自愈：默认策略 enforce=False（仅计算并记录 convergence/drift/coverage 结论），
  但仓库内 config/loop_policy.json 当前 enforce=true，已启用 Phase 3 自愈——对已收敛联赛保存
  learning_multipliers 快照，对漂移超阈值联赛回退到上一个收敛快照（落 runtime 覆盖，下一轮预测生效）。
- 零回归：不改动 predict/review/adjust 业务逻辑；enforce=false 时不写任何运行期状态，
  行为与纯观测态完全一致。实际 enforce 取值以 config/loop_policy.json 为准。
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from runtime.paths import get_default_paths
from .core import HarnessContext, HarnessPipeline, PipelineStage


logger = logging.getLogger("harness.loop")

LOOP_PIPELINE = "prediction_loop"

# 代码内默认策略。config/loop_policy.json 存在时按段覆盖；字段非法时回退到此处。
DEFAULT_POLICY: Dict[str, Any] = {
    "convergence": {
        "min_samples_per_league": 8,
        "multiplier_step_cap": 0.05,
        "ema_alpha": 0.3,
        "converged_step_ratio": 0.5,
    },
    "safety_gates": {
        "enforce": False,
        "freeze_if_coverage_below": 0.6,
        "circuit_break_drift_above": 0.15,
    },
    "observability": {
        "report_dir": "loop_reports",
        "keep_reports": 60,
        "review_days": 30,
        "review_sample_limit": 12,
    },
}


def _load_policy(base_dir: Optional[str]) -> Dict[str, Any]:
    """从 config/loop_policy.json 读取策略；缺失/损坏时返回空 dict（由 _merge_policy 兜底）。"""
    paths = get_default_paths(base_dir)
    policy_path = paths.base_dir / "config" / "loop_policy.json"
    if not policy_path.exists():
        return {}
    try:
        payload = json.loads(policy_path.read_text(encoding="utf-8"))
    except Exception as exc:
        logger.warning("加载 loop_policy.json 失败，回退默认策略：%s", exc)
        return {}
    return payload if isinstance(payload, dict) else {}


def _merge_policy(overrides: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """按段合并默认策略与覆盖项（浅合并每个顶层段落，缺失字段回退默认）。"""
    merged: Dict[str, Any] = {section: dict(values) for section, values in DEFAULT_POLICY.items()}
    if isinstance(overrides, dict):
        for section, values in overrides.items():
            if section.startswith("_"):
                continue
            if section in merged and isinstance(values, dict):
                for key, value in values.items():
                    if key.startswith("_"):
                        continue
                    merged[section][key] = value
    return merged


def _safe_float(value: Any, default: float = 1.0) -> float:
    try:
        return float(value)
    except Exception:
        return float(default)


def _extract_league_multipliers(summary: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    """从复盘 summary 提炼各联赛的 learning_multipliers 与完赛样本量，供收敛/漂移判定用。"""
    learning_context = summary.get("learning_context") if isinstance(summary.get("learning_context"), dict) else {}
    by_league = learning_context.get("by_league") if isinstance(learning_context.get("by_league"), dict) else {}
    overview = summary.get("league_overview") if isinstance(summary.get("league_overview"), dict) else {}
    out: Dict[str, Dict[str, Any]] = {}
    for league_code, bucket in by_league.items():
        if not isinstance(bucket, dict):
            continue
        mult = bucket.get("learning_multipliers") if isinstance(bucket.get("learning_multipliers"), dict) else {}
        league_overview = overview.get(league_code) if isinstance(overview.get(league_code), dict) else {}
        samples = league_overview.get("completed_count")
        if samples in (None, ""):
            samples = bucket.get("reviewed_sample_count", 0)
        out[str(league_code)] = {
            "draw_multiplier": _safe_float(mult.get("draw_multiplier"), 1.0),
            "upset_multiplier": _safe_float(mult.get("upset_multiplier"), 1.0),
            "samples": int(samples or 0),
        }
    return out


# --------------------------------------------------------------------------- #
# 默认阶段实现（可通过 LoopController 注入替换，便于离线测试）
# --------------------------------------------------------------------------- #

def _default_sync(base_dir: Optional[str], *, now: Optional[datetime], limit: int) -> Dict[str, Any]:
    from runtime.result_sync import sync_due_prediction_results

    return sync_due_prediction_results(base_dir, now=now, limit=limit)


def _default_review(base_dir: Optional[str], *, days: int, sample_limit: int) -> Dict[str, Any]:
    from domain.review_learning import PredictionReviewLearningService

    return PredictionReviewLearningService(base_dir).refresh_summary(days=days, sample_limit=sample_limit)


# --------------------------------------------------------------------------- #
# 阶段 handler：从 HarnessContext 取输入，返回可序列化 dict artifact
# --------------------------------------------------------------------------- #

def _stage_sync(context: HarnessContext) -> Dict[str, Any]:
    sync_fn: Callable = context.get("sync_fn")
    result = sync_fn(context.get("base_dir"), now=context.get("now"), limit=int(context.get("sync_limit", 20)))
    if not isinstance(result, dict):
        result = {}
    return {
        "backfilled": int(result.get("updated_count", 0) or 0),
        "due": int(result.get("due_count", 0) or 0),
        "pending": int(result.get("pending_count", 0) or 0),
        "checked_at": result.get("checked_at"),
    }


def _stage_review(context: HarnessContext) -> Dict[str, Any]:
    review_fn: Callable = context.get("review_fn")
    obs = context.get("policy")["observability"]
    summary = review_fn(
        context.get("base_dir"),
        days=int(obs.get("review_days", 30)),
        sample_limit=int(obs.get("review_sample_limit", 12)),
    )
    if not isinstance(summary, dict):
        summary = {}
    convergence = summary.get("convergence") if isinstance(summary.get("convergence"), dict) else {}
    return {
        "completed_samples": int(summary.get("completed_sample_count", 0) or 0),
        "reviewed_samples": int(summary.get("reviewed_sample_count", 0) or 0),
        "summary_updated_at": summary.get("updated_at"),
        "convergence": convergence,
        "over_under_coverage": _extract_ou_coverage(summary),
        "by_league": _extract_league_multipliers(summary),
    }


def _extract_ou_coverage(summary: Dict[str, Any]) -> Dict[str, Any]:
    """从复盘 summary 抽出大小球「零弃权」审计口径，供 LoopReport 留痕。

    coverage_rate 越接近 1 越好；abstained 只应由归档缺真实盘口/概率导致（合理弃权）。
    zero_abstention 便于一眼判断本轮复盘是否达成完全覆盖。
    """
    review = summary.get("over_under_review") if isinstance(summary.get("over_under_review"), dict) else {}
    with_actual = int(review.get("with_actual_count", 0) or 0)
    abstained = int(review.get("abstained_count", 0) or 0)
    return {
        "sample_count": int(review.get("sample_count", 0) or 0),
        "with_actual_count": with_actual,
        "abstained_count": abstained,
        "coverage_rate": _safe_float(review.get("coverage_rate"), 0.0),
        "zero_abstention": with_actual > 0 and abstained == 0,
    }


def _stage_gate(context: HarnessContext) -> Dict[str, Any]:
    policy = context.get("policy")
    conv = policy["convergence"]
    gates = policy["safety_gates"]
    review = context.get("review") if isinstance(context.get("review"), dict) else {}
    sync = context.get("sync") if isinstance(context.get("sync"), dict) else {}
    previous_leagues = context.get("previous_leagues") if isinstance(context.get("previous_leagues"), dict) else {}

    current_leagues = review.get("by_league") if isinstance(review.get("by_league"), dict) else {}
    min_samples = int(conv.get("min_samples_per_league", 8))
    step_cap = _safe_float(conv.get("multiplier_step_cap"), 0.05)
    converged_step = step_cap * _safe_float(conv.get("converged_step_ratio"), 0.5)

    converged: List[str] = []
    insufficient: List[str] = []
    capped: List[str] = []
    drift_by_league: Dict[str, float] = {}
    max_step = 0.0
    for league_code, bucket in current_leagues.items():
        samples = int(bucket.get("samples", 0) or 0)
        prev = previous_leagues.get(league_code) if isinstance(previous_leagues.get(league_code), dict) else {}
        step = max(
            abs(_safe_float(bucket.get("draw_multiplier")) - _safe_float(prev.get("draw_multiplier"))),
            abs(_safe_float(bucket.get("upset_multiplier")) - _safe_float(prev.get("upset_multiplier"))),
        )
        drift_by_league[league_code] = step
        max_step = max(max_step, step)
        if samples < min_samples:
            insufficient.append(league_code)
            continue
        if step > step_cap:
            capped.append(league_code)
        elif step <= converged_step:
            converged.append(league_code)

    due = int(sync.get("due", 0) or 0)
    pending = int(sync.get("pending", 0) or 0)
    coverage = 1.0 if due <= 0 else round(max(0.0, (due - pending)) / due, 4)
    coverage_floor = _safe_float(gates.get("freeze_if_coverage_below"), 0.6)
    enforce = bool(gates.get("enforce", False))
    drift_above = _safe_float(gates.get("circuit_break_drift_above"), 0.15)

    # 护栏决策清单（与 enforce 无关，始终产出，便于观测「若启用会怎样」）。
    would_freeze = sorted(insufficient) if coverage < coverage_floor else []
    would_break = sorted(lc for lc, step in drift_by_league.items() if step > drift_above)

    # Phase 3 自愈：enforce=true 时对已收敛联赛保存快照（作为回退目标），
    # 对漂移超阈值的联赛回退 learning_multipliers 到上一个收敛快照。
    # enforce=false 时保持 Phase 1/2 行为完全一致——只记录，不写任何运行期状态。
    rolled_back: Dict[str, Dict[str, float]] = {}
    snapshotted: List[str] = []
    self_heal_errors: List[Dict[str, str]] = []
    if enforce:
        service = _resolve_review_bias_service(context)
        if service is None:
            logger.warning("[gate] enforce=true 但 ReviewBiasService 不可用，跳过快照/回滚自愈")
            self_heal_errors.append({"scope": "service", "error": "review_bias_service_unavailable"})
        else:
            for league_code in converged:
                try:
                    if service.snapshot(league_code):
                        snapshotted.append(league_code)
                except Exception as exc:
                    logger.warning("[gate] 快照失败 league=%s：%s", league_code, exc)
                    self_heal_errors.append({"scope": "snapshot", "league": league_code, "error": str(exc)})
            for league_code in would_break:
                try:
                    restored = service.rollback_league(league_code)
                except Exception as exc:
                    logger.warning("[gate] 回滚失败 league=%s：%s", league_code, exc)
                    self_heal_errors.append({"scope": "rollback", "league": league_code, "error": str(exc)})
                    restored = {}
                if restored:
                    rolled_back[league_code] = restored

    return {
        "enforce": enforce,
        "converged_leagues": sorted(converged),
        "insufficient_sample_leagues": sorted(insufficient),
        "capped_leagues": sorted(capped),
        "coverage": coverage,
        "coverage_ok": coverage >= coverage_floor,
        "drift_score": round(max_step, 4),
        "frozen_leagues": would_freeze if enforce else [],
        "circuit_broken_leagues": would_break if enforce else [],
        "snapshotted_leagues": sorted(snapshotted),
        "rolled_back_leagues": {k: rolled_back[k] for k in sorted(rolled_back)},
        "self_heal_errors": self_heal_errors,
        "would_freeze_leagues": would_freeze,
        "would_circuit_break_leagues": would_break,
    }


def _resolve_review_bias_service(context: HarnessContext):
    """取护栏用的 ReviewBiasService：优先用注入实例（便于测试），否则按 base_dir 构造。"""
    injected = context.get("review_bias_service")
    if injected is not None:
        return injected
    try:
        from domain.review_bias import ReviewBiasService

        return ReviewBiasService({}, context.get("base_dir"))
    except Exception:
        return None



def build_loop_pipeline() -> HarnessPipeline:
    """构建 prediction_loop pipeline：SYNC -> REVIEW -> GATE（PREDICT 由 nightly 承接后回填）。"""
    return HarnessPipeline(
        name=LOOP_PIPELINE,
        intent="足球预测系统自反馈闭环：回填赛果、复盘学习、护栏体检",
        description="按 Loop 阶段执行 sync -> review -> gate，产出可审计的 LoopReport 闭环体检单。",
        stages=[
            PipelineStage(
                name="sync",
                description="回填窗口内已完赛比赛的真实比分，收口数据可信度",
                handler=_stage_sync,
                artifact_key="sync",
                continue_on_failure=True,
            ),
            PipelineStage(
                name="review",
                description="基于最新样本重算复盘学习摘要，提炼各联赛 learning_multipliers",
                handler=_stage_review,
                artifact_key="review",
                continue_on_failure=True,
            ),
            PipelineStage(
                name="gate",
                description="护栏体检：收敛判定、覆盖率、漂移评分与自愈（enforce=true 时执行快照/回滚）",
                handler=_stage_gate,
                artifact_key="gate",
                continue_on_failure=True,
            ),
        ],
    )


class LoopCycle:
    """一次闭环执行的载体：SYNC/REVIEW/GATE 已跑完，允许 nightly 回填 PREDICT 统计后再 EMIT。"""

    def __init__(
        self,
        controller: "LoopController",
        *,
        cycle_id: str,
        window: Dict[str, Optional[str]],
        pipeline_result: Dict[str, Any],
        previous_leagues: Dict[str, Any],
    ) -> None:
        self._controller = controller
        self.cycle_id = cycle_id
        self.window = window
        self.pipeline_result = pipeline_result
        self._previous_leagues = previous_leagues
        artifacts = pipeline_result.get("artifacts", {}) if isinstance(pipeline_result, dict) else {}
        self.sync = artifacts.get("sync", {}) if isinstance(artifacts.get("sync"), dict) else {}
        self.review = artifacts.get("review", {}) if isinstance(artifacts.get("review"), dict) else {}
        self.gate = artifacts.get("gate", {}) if isinstance(artifacts.get("gate"), dict) else {}
        self.predict: Dict[str, Any] = {"recorded": False, "predicted": 0, "blocked_missing_line": 0}

    def record_predict(self, *, predicted: int = 0, blocked_missing_line: int = 0, **extra: Any) -> "LoopCycle":
        """由 nightly 在完成本轮预测后回填 PREDICT 阶段统计（覆盖率/被拦截场次等）。"""
        self.predict = {
            "recorded": True,
            "predicted": int(predicted or 0),
            "blocked_missing_line": int(blocked_missing_line or 0),
        }
        for key, value in extra.items():
            self.predict[key] = value
        return self

    def _multiplier_deltas(self) -> Dict[str, Dict[str, Any]]:
        current = self.review.get("by_league") if isinstance(self.review.get("by_league"), dict) else {}
        step_cap = _safe_float(self._controller.policy["convergence"].get("multiplier_step_cap"), 0.05)
        deltas: Dict[str, Dict[str, Any]] = {}
        for league_code, bucket in current.items():
            prev = self._previous_leagues.get(league_code) if isinstance(self._previous_leagues.get(league_code), dict) else {}
            draw_delta = _safe_float(bucket.get("draw_multiplier")) - _safe_float(prev.get("draw_multiplier"))
            upset_delta = _safe_float(bucket.get("upset_multiplier")) - _safe_float(prev.get("upset_multiplier"))
            step = max(abs(draw_delta), abs(upset_delta))
            deltas[league_code] = {
                "draw": round(draw_delta, 4),
                "upset": round(upset_delta, 4),
                "step": round(step, 4),
                "capped": step > step_cap,
                "samples": int(bucket.get("samples", 0) or 0),
            }
        return deltas

    def _health(self) -> Dict[str, Any]:
        stage_failures = [
            record.get("stage")
            for record in (self.pipeline_result.get("stages") or [])
            if record.get("status") == "failed"
        ]
        drift_score = _safe_float(self.gate.get("drift_score"), 0.0)
        circuit_broken = list(self.gate.get("circuit_broken_leagues") or [])
        rolled_back = dict(self.gate.get("rolled_back_leagues") or {})
        self_heal_errors = list(self.gate.get("self_heal_errors") or [])
        if stage_failures or self_heal_errors:
            # 阶段执行失败或自愈（快照/回滚）出错都视为 degraded，确保异常不再被静默吞掉。
            status = "degraded"
        elif circuit_broken or not self.gate.get("coverage_ok", True):
            # 触发漂移熔断或覆盖率不足：闭环进入「观察」态，提示人工留意。
            status = "watch"
        else:
            status = "healthy"
        return {
            "loop_status": status,
            "drift_score": drift_score,
            "stage_failures": stage_failures,
            "circuit_broken_leagues": sorted(circuit_broken),
            "rolled_back_leagues": sorted(rolled_back),
            "self_heal_errors": self_heal_errors,
        }

    def to_report(self) -> Dict[str, Any]:
        return {
            "cycle_id": self.cycle_id,
            "generated_at": datetime.now().isoformat(),
            "window": self.window,
            "policy_digest": {
                "min_samples_per_league": self._controller.policy["convergence"].get("min_samples_per_league"),
                "multiplier_step_cap": self._controller.policy["convergence"].get("multiplier_step_cap"),
                "enforce": self._controller.policy["safety_gates"].get("enforce"),
            },
            "stages": {
                "sync": self.sync,
                "review": {k: v for k, v in self.review.items() if k != "by_league"},
                "gate": self.gate,
                "predict": self.predict,
            },
            "league_multipliers": self.review.get("by_league", {}),
            "multiplier_deltas": self._multiplier_deltas(),
            "health": self._health(),
            "harness": {
                "request_id": self.pipeline_result.get("request_id"),
                "success": self.pipeline_result.get("success"),
                "stages": self.pipeline_result.get("stages", []),
            },
        }

    def emit(self) -> Dict[str, Any]:
        """产出 LoopReport 并落盘到 runtime/loop_reports/<cycle_id>.json，返回报告 dict。"""
        report = self.to_report()
        self._controller._write_report(self.cycle_id, report)
        return report


class LoopController:
    """闭环编排器：加载策略、执行 SYNC/REVIEW/GATE，并管理 LoopReport 落盘与滚动清理。"""

    def __init__(
        self,
        base_dir: Optional[str] = None,
        *,
        policy: Optional[Dict[str, Any]] = None,
        sync_fn: Optional[Callable] = None,
        review_fn: Optional[Callable] = None,
        clock: Optional[Callable[[], datetime]] = None,
        review_bias_service: Optional[Any] = None,
    ) -> None:
        self.base_dir = base_dir
        self.paths = get_default_paths(base_dir)
        self.policy = _merge_policy(policy if policy is not None else _load_policy(base_dir))
        self._sync_fn = sync_fn or _default_sync
        self._review_fn = review_fn or _default_review
        self._clock = clock or datetime.now
        self._review_bias_service = review_bias_service

    def report_dir(self) -> Path:
        report_dir = self.policy["observability"].get("report_dir", "loop_reports")
        target = self.paths.runtime_file(str(report_dir))
        target.mkdir(parents=True, exist_ok=True)
        return target

    def _previous_report(self, exclude_cycle_id: str) -> Dict[str, Any]:
        """读取上一份 LoopReport（按 mtime 取最新，排除当前 cycle），供漂移/delta 对比。"""
        try:
            candidates = sorted(
                (p for p in self.report_dir().glob("*.json") if p.stem != exclude_cycle_id),
                key=lambda p: p.stat().st_mtime,
                reverse=True,
            )
        except Exception:
            return {}
        for path in candidates:
            try:
                payload = json.loads(path.read_text(encoding="utf-8"))
            except Exception:
                continue
            if isinstance(payload, dict):
                return payload
        return {}

    def _write_report(self, cycle_id: str, report: Dict[str, Any]) -> Path:
        report_dir = self.report_dir()
        target = report_dir / f"{cycle_id}.json"
        target.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        self._prune_reports(report_dir)
        return target

    def _prune_reports(self, report_dir: Path) -> None:
        keep = int(self.policy["observability"].get("keep_reports", 0) or 0)
        if keep <= 0:
            return
        try:
            reports = sorted(report_dir.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
        except Exception:
            return
        for stale in reports[keep:]:
            try:
                stale.unlink()
            except OSError:
                continue

    def start_cycle(
        self,
        *,
        cycle_id: Optional[str] = None,
        window: Optional[Dict[str, Optional[str]]] = None,
        sync_limit: int = 20,
    ) -> LoopCycle:
        """执行一轮 SYNC/REVIEW/GATE 并返回 LoopCycle（等待 nightly 回填 PREDICT 后 emit）。"""
        now = self._clock()
        resolved_cycle_id = cycle_id or now.strftime("%Y%m%d-%H%M%S")
        resolved_window = window or {
            "from": now.strftime("%Y-%m-%d"),
            "to": (now + timedelta(days=1)).strftime("%Y-%m-%d"),
        }
        previous_report = self._previous_report(resolved_cycle_id)
        previous_leagues = previous_report.get("league_multipliers") if isinstance(previous_report.get("league_multipliers"), dict) else {}

        pipeline = build_loop_pipeline()
        pipeline_result = pipeline.execute(
            {
                "base_dir": self.base_dir,
                "now": now,
                "policy": self.policy,
                "sync_fn": self._sync_fn,
                "review_fn": self._review_fn,
                "sync_limit": sync_limit,
                "previous_leagues": previous_leagues,
                "review_bias_service": self._review_bias_service,
            }
        )
        return LoopCycle(
            self,
            cycle_id=resolved_cycle_id,
            window=resolved_window,
            pipeline_result=pipeline_result,
            previous_leagues=previous_leagues,
        )

    def run_cycle(
        self,
        *,
        cycle_id: Optional[str] = None,
        window: Optional[Dict[str, Optional[str]]] = None,
        sync_limit: int = 20,
        predict_stats: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """一站式执行闭环并直接 emit（不需要外部回填 PREDICT 时使用，如离线体检/测试）。"""
        cycle = self.start_cycle(cycle_id=cycle_id, window=window, sync_limit=sync_limit)
        if predict_stats:
            cycle.record_predict(**predict_stats)
        return cycle.emit()
