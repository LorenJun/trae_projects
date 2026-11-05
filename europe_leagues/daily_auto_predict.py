#!/usr/bin/env python3
"""五大联赛自动预测调度器（定时任务用）。

两种模式：
  --mode nightly   每晚触发（周末 18:00 / 工作日 20:00）：先同步已延期比赛（把改期比赛
                   日期回写 md 并打标记），再预测 [触发时刻-左界回溯, 隔日 06:00) 固定边界
                   窗口内（今晚剩余 + 次日凌晨场）所有五大联赛未开赛比赛，按联赛各发一张
                   飞书卡片。周末提前到 18:00 触发，是为覆盖部分五大联赛 18:30/19:30 的早场
                   （触发须早于最早开球才能提前预测）；左界回溯（nightly_left_grace_minutes，
                   默认 20 分钟）吸收"开球正好压在触发时刻"的边界碰撞。隔天 06:00 之后开赛的
                   比赛不提前预测，留到它自己那天再算（窗口右界由 nightly_cutoff_hour 控制，默认 6）。
  --mode prematch  临场（建议每 10 分钟轮询一次）：找"距开赛约 1 小时"的比赛，
                   重新联网抓最新盘口做临场预测，单独发临场卡片。用 state 文件去重，
                   每场比赛的临场预测只发一次。

时区约定：赛程表"时间"列为北京时间（东八区，Asia/Shanghai），本脚本全程按北京时间判断。
无符合条件的比赛则直接跳过，不发任何消息。

预测调用复用 `prediction_system.py predict-match --json`（联网抓最新澳客盘口），
结果字段与 feishu_enhanced_cards 卡片构建器天然对齐。

可观测性：每轮结束发一张"运行汇总卡片"（成功/被拦截/抓取失败逐场明细 + loop_status），
让被跳过的比赛与闭环告警对用户可见；纯 print 已迁移到 logging（带时间戳/级别）。

配置化：窗口/超时/重试/webhook 等阈值集中在 config/scheduler_policy.json，
可用 SCHED_* 环境变量逐项覆盖（见 _ENV_OVERRIDES）。
"""

from __future__ import annotations

import argparse
import fcntl
import json
import logging
import os
import subprocess
import sys
import time
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Dict, Iterator, List, NamedTuple, Optional, Tuple

BASE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE_DIR))

from feishu_enhanced_cards import FeishuEnhancedCardBuilder, FeishuEnhancedSender
from feishu_image_sender import send_html_screenshot
from result_manager import LEAGUE_NAMES, ResultManager

logger = logging.getLogger("daily_auto_predict")
_scheduled_batch = ContextVar("scheduled_batch", default=None)

# 北京时间（东八区）。赛程表时间列即北京时间。
BEIJING_TZ = timezone(timedelta(hours=8))

# 赛日清单文件（北京日期，每行一个 YYYY-MM-DD）。nightly 每晚刷新；
# prematch 的 wrapper 用 --check-matchday 读它做"赛日闸门"，非赛日直接不启动预测轮询。
MATCHDAYS_FILE = BASE_DIR / "runtime" / "upcoming_match_days.txt"

# 临场去重 state 文件（记录已发过临场预测的 match_id）。
PREMATCH_STATE_FILE = BASE_DIR / "runtime" / "prematch_sent_state.json"
PREMATCH_RETRY_FILE = BASE_DIR / "runtime" / "prematch_pending_retries.json"

# nightly 与 prematch 共用的跨进程互斥锁。锁覆盖整轮预测、归档、统计与发送，
# 防止两个独立 launchd 任务同时执行 read-modify-write 而丢失归档更新。
AUTO_PREDICT_LOCK_FILE = BASE_DIR / "runtime" / "auto_predict.lock"

# 调度器策略配置文件（相对 BASE_DIR）。
SCHEDULER_CONFIG_FILE = BASE_DIR / "config" / "scheduler_policy.json"


# ----------------------------- 配置加载 -----------------------------

@dataclass
class SchedulerConfig:
    """调度器运行参数。默认值来自 config/scheduler_policy.json，可被 SCHED_* 环境变量覆盖。"""

    prematch_min_minutes: int = 50
    prematch_max_minutes: int = 60
    # nightly 预测窗口右界的小时数（北京时间）：窗口 = [触发时刻, 下一个该点)。
    # 默认 6 => "隔日 06:00" 截止，只预测今晚+次日凌晨场，隔天场次不提前预测。
    nightly_cutoff_hour: int = 6
    # nightly 窗口左界回溯的分钟数：窗口左界 = 触发时刻 - 该分钟数（北京时间）。
    # 用途：兜底吸收"开球时间正好压在触发时刻"的边界碰撞——周末部分五大联赛 18:30/19:30
    # 就开踢，即便 launchd 已提前到 18:00 触发，仍可能因触发/启动延迟使 now 越过某场开球，
    # 让 now<=kickoff 判假而把这场静默漏掉。左界回溯一小段（默认 20 分钟）可根治此类边界
    # 漏检，同时不会把"早已开踢很久"的比赛卷进来（回溯窗很短）。
    nightly_left_grace_minutes: int = 20
    prematch_state_ttl_days: int = 2
    predict_timeout_seconds: int = 360
    predict_retries: int = 1
    predict_retry_backoff_seconds: float = 8.0
    prematch_retry_polls: int = 2
    leagues: List[str] = field(
        default_factory=lambda: ["premier_league", "la_liga", "serie_a", "bundesliga", "ligue_1"]
    )
    # 默认置空：webhook 属机密，不入库。由 FEISHU_WEBHOOK_URL 环境变量注入
    # （本地私密 feishu_credentials.sh 里 export，wrapper 脚本自动 source）。
    # 未配置时预测照常跑并归档，仅跳过飞书推送并告警一次（见 _resolve_webhook）。
    default_webhook: str = ""
    send_summary_card: bool = True
    summary_card_on_healthy: bool = True
    # 每个联赛 analysis/predictions/ 下 *_prematch.html 与 *_predictions.html 各自保留的最近份数
    # （按 mtime 倒序）。<=0 表示不清理。避免临场单场网页无限累积。
    keep_prediction_html: int = 30


# 环境变量 -> 配置字段 + 类型转换器。集中声明便于运维改参不动代码。
_ENV_OVERRIDES: Dict[str, Tuple[str, str]] = {
    "SCHED_PREMATCH_MIN_MINUTES": ("prematch_min_minutes", "int"),
    "SCHED_PREMATCH_MAX_MINUTES": ("prematch_max_minutes", "int"),
    "SCHED_NIGHTLY_CUTOFF_HOUR": ("nightly_cutoff_hour", "int"),
    "SCHED_NIGHTLY_LEFT_GRACE_MINUTES": ("nightly_left_grace_minutes", "int"),
    "SCHED_PREMATCH_STATE_TTL_DAYS": ("prematch_state_ttl_days", "int"),
    "SCHED_PREDICT_TIMEOUT_SECONDS": ("predict_timeout_seconds", "int"),
    "SCHED_PREDICT_RETRIES": ("predict_retries", "int"),
    "SCHED_PREDICT_RETRY_BACKOFF_SECONDS": ("predict_retry_backoff_seconds", "float"),
    "SCHED_PREMATCH_RETRY_POLLS": ("prematch_retry_polls", "int"),
    "SCHED_SEND_SUMMARY_CARD": ("send_summary_card", "bool"),
    "SCHED_SUMMARY_CARD_ON_HEALTHY": ("summary_card_on_healthy", "bool"),
    "SCHED_KEEP_PREDICTION_HTML": ("keep_prediction_html", "int"),
    "FEISHU_WEBHOOK_URL": ("default_webhook", "str"),
}


def _coerce(raw: str, kind: str):
    if kind == "int":
        return int(raw)
    if kind == "float":
        return float(raw)
    if kind == "bool":
        return str(raw).strip().lower() in {"1", "true", "yes", "on"}
    return raw


def load_scheduler_config(
    config_path: Optional[Path] = None, env: Optional[Dict[str, str]] = None
) -> SchedulerConfig:
    """加载调度器配置：文件默认值 <- 环境变量覆盖。文件缺失/损坏时回退代码默认。"""
    config_path = config_path or SCHEDULER_CONFIG_FILE
    env = os.environ if env is None else env
    cfg = SchedulerConfig()

    if config_path.exists():
        try:
            payload = json.loads(config_path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError) as exc:
            logger.warning("调度器配置解析失败，回退默认：%s", exc)
            payload = {}
        if isinstance(payload, dict):
            for key, value in payload.items():
                if key.startswith("_") or not hasattr(cfg, key):
                    continue
                setattr(cfg, key, value)

    for env_key, (attr, kind) in _ENV_OVERRIDES.items():
        raw = env.get(env_key)
        if raw is None or raw == "":
            continue
        try:
            setattr(cfg, attr, _coerce(raw, kind))
        except (ValueError, TypeError) as exc:
            logger.warning("环境变量 %s 值非法（忽略）：%s", env_key, exc)

    return cfg


# 全局配置：模块加载时读取一次；测试可直接构造并传入各函数。
CONFIG = load_scheduler_config()


def _ensure_logging() -> None:
    """确保有一个输出到 stdout 的 handler（带时间戳/级别），供 wrapper 重定向到日志文件。

    幂等：重复调用不会叠加 handler。测试中不调用也可正常工作（logger 传播到 root）。
    """
    if logger.handlers:
        return
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s", "%Y-%m-%d %H:%M:%S"))
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    logger.propagate = False


def now_beijing() -> datetime:
    return datetime.now(BEIJING_TZ)


@contextmanager
def scheduler_run_lock(mode: str, lock_path: Optional[Path] = None) -> Iterator[bool]:
    """非阻塞获取 nightly/prematch 共享进程锁。

    获取成功时 yield True，并在退出上下文时可靠释放；锁已被另一进程持有时
    yield False。锁文件保留最近持有者的 PID、模式和获取时间，便于日志诊断。
    其它 I/O 错误向上抛出，由 main fail-closed，绝不在无法确认互斥时继续写归档。
    """
    path = lock_path or AUTO_PREDICT_LOCK_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    lock_file = path.open("a+", encoding="utf-8")
    acquired = False
    try:
        try:
            fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            acquired = True
        except BlockingIOError:
            lock_file.seek(0)
            holder = lock_file.read().strip() or "持有者信息不可用"
            logger.warning("[%s] 检测到另一轮预测仍在运行，本轮跳过。锁持有者：%s", mode, holder)
            yield False
            return

        metadata = {
            "pid": os.getpid(),
            "mode": mode,
            "acquired_at": now_beijing().isoformat(),
        }
        lock_file.seek(0)
        lock_file.truncate()
        json.dump(metadata, lock_file, ensure_ascii=False)
        lock_file.flush()
        os.fsync(lock_file.fileno())
        yield True
    finally:
        if acquired:
            fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)
        lock_file.close()


def nightly_window_end(now: datetime, cutoff_hour: int = 6) -> datetime:
    """nightly 预测窗口右界：触发时刻之后最近的一个 cutoff_hour:00（北京时间）。

    nightly 于每晚 18:00(周末)/20:00(工作日) 触发，据此右界落在"隔日 06:00"，使预测只覆盖
    "今晚剩余 + 次日凌晨（00:00~cutoff）"的比赛；次日 06:00 之后开赛的比赛不提前
    预测，留到它自己那天的 nightly 运行时再算（用户要求：隔天场次不提前预测）。

    用固定边界（下一个 06:00）而非"未来 N 小时"滚动窗，避免把次日白天/晚间的
    隔天场次卷进当晚预测。now 若恰好早于当日 cutoff_hour（异常提前触发），右界取
    当日 06:00；否则取次日 06:00。
    """
    candidate = now.replace(hour=cutoff_hour, minute=0, second=0, microsecond=0)
    if candidate <= now:
        candidate += timedelta(days=1)
    return candidate


def nightly_window_start(now: datetime, left_grace_minutes: int = 0) -> datetime:
    """nightly 预测窗口左界：触发时刻回溯 left_grace_minutes（北京时间）。

    动机：窗口左界原本硬等于触发时刻，任何"开球正好压在触发时刻"的比赛都会因
    `触发时刻 <= kickoff` 判假被静默漏掉。周末尤其明显：部分五大联赛 18:30/19:30 就
    开踢，即便 launchd 已提前到 18:00 触发，仍可能遇到 launchd 触发延迟、进程启动/
    抓取耗时，使 now 略晚于整点、恰好越过某场开球时刻。左界回溯一小段（默认 20 分钟）
    作为兜底安全网，吸收这种边界碰撞，让压线开球的比赛稳定进窗。回溯窗很短，不会把
    早已开踢很久的比赛卷进来。

    left_grace_minutes<=0 时退化为原行为（左界=触发时刻），保持零回归。
    """
    grace = max(0, int(left_grace_minutes or 0))
    return now - timedelta(minutes=grace)


def parse_kickoff(match_date: str, match_time: str) -> Optional[datetime]:
    """把赛程行的 日期 + 时间 拼成北京时间 datetime。无法解析返回 None。"""
    match_time = (match_time or "").strip()
    match_date = (match_date or "").strip()
    if not match_date or not match_time or match_time in ("-", "--:--"):
        return None
    try:
        naive = datetime.strptime(f"{match_date} {match_time}", "%Y-%m-%d %H:%M")
        return naive.replace(tzinfo=BEIJING_TZ)
    except ValueError:
        return None


def iter_upcoming_matches(manager: ResultManager, leagues: Optional[List[str]] = None) -> List[Dict]:
    """遍历五大联赛 SoT，返回所有"未开赛且可解析开赛时间"的比赛。

    每项含：league, league_name, match_date, match_time, home_team, away_team,
    kickoff(datetime), match_id。
    """
    leagues = leagues if leagues is not None else CONFIG.leagues
    out: List[Dict] = []
    from storage.fixtures import FixtureRepository
    fixtures = FixtureRepository(getattr(manager, "base_dir", BASE_DIR))
    as_of = now_beijing().isoformat()
    for row in manager._iter_teams_rows():
        if row.get("league") not in leagues:
            continue
        score = (row.get("score_text") or "").strip()
        # 已有比分（如 2-1）说明已完赛/进行中，跳过；未开赛为 '-' 或空。
        if score and score not in ("-", ""):
            continue
        kickoff = parse_kickoff(row.get("match_date", ""), row.get("match_time", ""))
        if kickoff is None:
            continue
        mapping = fixtures.resolve("okooo", row.get("external_match_id"), as_of=as_of) \
            if row.get("external_match_id") else None
        out.append({
            "league": row["league"],
            "league_name": row.get("league_name") or LEAGUE_NAMES.get(row["league"], row["league"]),
            "match_date": row["match_date"],
            "match_time": row["match_time"],
            "home_team": row["home_team"],
            "away_team": row["away_team"],
            "kickoff": kickoff,
            # 与 result_manager 的 match_id 规则一致：{league}_{date无横线}_{home}_{away}
            "match_id": f"{row['league']}_{row['match_date'].replace('-', '')}_{row['home_team']}_{row['away_team']}",
            "fixture_id": (mapping or {}).get("fixture_id"),
        })
    return out


def refresh_matchdays(manager: ResultManager) -> List[str]:
    """把所有未开赛比赛的北京日期（去重、升序）写入赛日清单文件。返回日期列表。"""
    days = sorted({m["kickoff"].strftime("%Y-%m-%d") for m in iter_upcoming_matches(manager)})
    _atomic_write_text(MATCHDAYS_FILE, "\n".join(days) + ("\n" if days else ""))
    return days


def sync_postponed_schedules() -> int:
    """同步已延期比赛：把改期比赛的日期/时间回写到当前赛季 md 并打"延期"标记。

    网络抓取（7m/qiumiwu）失败时优雅降级——只打印告警、不中断 nightly 主流程，
    避免因数据源偶发不可用导致整晚预测被跳过。返回改期比赛总数。
    """
    try:
        from update_five_leagues_schedule_times import LEAGUE_CONFIG, sync_postponed_league
    except Exception as exc:  # pragma: no cover - 导入异常极少发生
        logger.warning("[nightly] 延期同步模块加载失败，跳过：%s", exc)
        return 0

    total = 0
    for league_code in CONFIG.leagues:
        if league_code not in LEAGUE_CONFIG:
            continue
        try:
            result = sync_postponed_league(league_code)
        except Exception as exc:
            # 单个联赛数据源抓取失败不影响其它联赛与后续预测。
            logger.warning("[nightly] %s 延期同步失败（忽略）：%s", league_code, exc)
            continue
        for item in result.get("postponed") or []:
            total += 1
            logger.info("[nightly] 延期改期 %s: %s vs %s %s -> %s",
                        league_code, item['home'], item['away'], item['from'], item['to'])
    return total


def sync_upcoming_schedules() -> int:
    """双向校时：把近端未开赛比赛的日期/时间对齐权威源，修正"占位时间"导致的静默漏检。

    背景：md 里整轮比赛的时间可能被回填成统一占位值（如西甲整轮 23:00、英超整轮 22:00），
    而真实开赛时间是错峰的、甚至在次日凌晨。占位时间比真实更晚时，仅延后的 sync_postponed
    通道永远救不了，会导致 nightly 窗口（今晚→隔日 06:00）静默漏掉当晚就开赛的比赛。
    本函数无视方向地把近端未开赛比赛对齐权威源，从根上消除这类漏检。

    与延期同步一样对网络失败优雅降级——只告警、不中断 nightly 主流程。返回校时比赛总数。
    """
    try:
        from update_five_leagues_schedule_times import LEAGUE_CONFIG, sync_upcoming_schedule_league
    except Exception as exc:  # pragma: no cover - 导入异常极少发生
        logger.warning("[nightly] 校时模块加载失败，跳过：%s", exc)
        return 0

    total = 0
    for league_code in CONFIG.leagues:
        if league_code not in LEAGUE_CONFIG:
            continue
        try:
            result = sync_upcoming_schedule_league(league_code)
        except Exception as exc:
            # 单个联赛数据源抓取失败不影响其它联赛与后续预测。
            logger.warning("[nightly] %s 校时失败（忽略）：%s", league_code, exc)
            continue
        for item in result.get("corrected") or []:
            total += 1
            logger.info("[nightly] 校时 %s: %s vs %s %s -> %s",
                        league_code, item['home'], item['away'], item['from'], item['to'])
    return total


def is_match_day_now() -> bool:
    """prematch 闸门：今天或明天（北京日期）是否有五大联赛比赛。

    之所以同时看"明天"：次日凌晨（如 00:30）开赛的比赛，其赛前 1 小时窗口落在前一天
    23:xx，所以前一天也必须放行。清单文件缺失时 fail-open（返回 True），
    避免首次部署或 nightly 尚未跑过时静默失效。
    """
    if not MATCHDAYS_FILE.exists():
        return True
    try:
        days = {line.strip() for line in MATCHDAYS_FILE.read_text(encoding="utf-8").splitlines() if line.strip()}
    except OSError:
        return True
    if not days:
        return False
    today = now_beijing().date()
    return today.isoformat() in days or (today + timedelta(days=1)).isoformat() in days


# ----------------------------- 单场预测（带重试 + 结果分类） -----------------------------

# 单场预测结果分类：
#   ok        - 拿到有效预测（data 非空）
#   blocked   - 预测质量门或开赛状态阻断；不代表比赛没有盘口
#   failed    - predict-match 明确返回 success=False（definitive 错误）
#   transient - 超时/子进程异常/无 JSON/JSON 解析失败（疑似瞬时故障，可重试）
class PredictOutcome(NamedTuple):
    status: str
    data: Optional[Dict]
    reason: str


def _predict_once(match: Dict, timeout: int) -> PredictOutcome:
    """调用一次 predict-match --json，返回分类结果（不重试）。"""
    cmd = [
        sys.executable, "prediction_system.py", "predict-match",
        "--league", match["league"],
        "--home-team", match["home_team"],
        "--away-team", match["away_team"],
        "--date", match["match_date"],
        "--time", match["match_time"],
        "--okooo-driver", "local-chrome",
        "--json",
    ]
    try:
        proc = subprocess.run(
            cmd, capture_output=True, text=True,
            timeout=timeout, cwd=str(BASE_DIR),
        )
    except subprocess.TimeoutExpired:
        return PredictOutcome("transient", None, "预测超时")
    except Exception as exc:  # noqa: BLE001
        return PredictOutcome("transient", None, f"子进程异常: {exc}")

    # 注意：sandbox 下 Chrome 退出可能污染 returncode，但 JSON 仍会正常产出，
    # 故不以 returncode 判定成败，而是解析 stdout 的首个 JSON 对象。
    out = (proc.stdout or "").strip()
    start = out.find("{")
    if start == -1:
        return PredictOutcome("transient", None, f"无 JSON 输出（stderr: {(proc.stderr or '')[:120]}）")
    try:
        result, _ = json.JSONDecoder().raw_decode(out[start:])
    except json.JSONDecodeError as exc:
        return PredictOutcome("transient", None, f"JSON 解析失败: {exc}")

    if not isinstance(result, dict):
        return PredictOutcome("transient", None, "JSON 输出不是对象")
    if not result.get("success"):
        return PredictOutcome("failed", None, str(result.get("error") or "预测未成功"))
    data = result.get("data") or {}
    if not isinstance(data, dict) or not data:
        return PredictOutcome("failed", None, "预测结果 data 为空或格式非法")
    if data.get("prediction_blocked"):
        if data.get("candidate_delivery_status") == "complete" and data.get("candidate_trial_refs"):
            from domain.publication import delivery_prediction
            verified = delivery_prediction(data, base_dir=BASE_DIR)
            if verified.get("candidate_delivery_status") == "complete":
                return PredictOutcome("ok", verified, "候选自动试运行，生产验收待完成")
            data = verified
        failure = data.get("market_fetch_failure") or {}
        reason = str(failure.get("message") or data.get("blocked_reason") or "未获取完整真实盘口，待补抓")
        if reason == "candidate_live_acceptance_pending":
            from domain.league_trial_activation import status
            health = status(BASE_DIR, league=data.get("league_code") or match.get("league"))
            state = health["leagues"].get(data.get("league_code") or match.get("league"), {})
            reason = state.get("error") or "candidate_trial_projection_missing"
        if failure.get("status") == "verification_required":
            return PredictOutcome("failed", None, reason)
        if failure.get("retryable"):
            return PredictOutcome("transient", None, reason)
        return PredictOutcome("blocked", None, reason)
    return PredictOutcome("ok", data, "")


def _run_prediction_attempts(match: Dict, config: Optional[SchedulerConfig] = None) -> PredictOutcome:
    """跑单场预测（联网抓最新盘口），对瞬时故障按配置重试。

    对 transient（超时/子进程异常/解析失败/可恢复的盘口获取失败）有界重试。
    访问验证或熔断报 failed，不立即重试；始终保留完整真实盘口质量门。
    """
    config = config or CONFIG
    label = f"{match['home_team']} vs {match['away_team']}"
    attempts = max(1, 1 + int(config.predict_retries))
    outcome = PredictOutcome("transient", None, "未执行")
    for attempt in range(1, attempts + 1):
        kickoff = match.get("kickoff") or parse_kickoff(match["match_date"], match["match_time"])
        if kickoff is None or kickoff <= now_beijing():
            outcome = PredictOutcome("blocked", None, "kickoff_unavailable_or_started: 开球时间无效或已开赛")
            break
        outcome = _predict_once(match, config.predict_timeout_seconds)
        if outcome.status != "transient":
            break
        if attempt < attempts:
            logger.warning("⏱️  抓取失败(第 %d/%d 次): %s -> %s，%.1fs 后重试",
                           attempt, attempts, label, outcome.reason, config.predict_retry_backoff_seconds)
            time.sleep(max(0.0, config.predict_retry_backoff_seconds))

    if outcome.status == "ok":
        logger.info("✅ 预测成功: %s", label)
    elif outcome.status == "blocked":
        logger.info("🚫 预测被拦截: %s -> %s", label, outcome.reason)
    elif outcome.status == "failed":
        logger.error("❌ 预测未成功: %s -> %s", label, outcome.reason)
    else:
        logger.error("❌ 抓取失败(重试 %d 次仍失败): %s -> %s", attempts - 1, label, outcome.reason)
    return outcome


def run_prediction(match: Dict, config: Optional[SchedulerConfig] = None) -> PredictOutcome:
    """正式CLI批次使用持久DAG；直接调用保留单场算法接口。"""
    context = _scheduled_batch.get()
    if context is None:
        return _run_prediction_attempts(match, config)
    from storage.revisions import RevisionRepository, digest
    from storage.run_dag import RunDAG
    from domain.publication import delivery_prediction
    config = config or CONFIG
    kickoff = match.get("kickoff") or parse_kickoff(match["match_date"], match["match_time"])
    if kickoff is None or kickoff <= now_beijing():
        return PredictOutcome("blocked", None, "kickoff_unavailable_or_started")
    records, dag = RevisionRepository(BASE_DIR), RunDAG(BASE_DIR)
    inputs = {name: match.get(name) for name in
              ("league", "home_team", "away_team", "match_date", "match_time", "match_id", "fixture_id")}
    inputs.update(kickoff=kickoff.isoformat(), scheduled_as_of=context["as_of"],
                  mode=context["mode"], checkpoint=context["checkpoint"])
    run_id = digest(["scheduler-v2-delivery", context["task_id"], inputs])
    as_of = context["as_of"]
    dag.create(run_id=run_id, as_of=as_of, deadline=kickoff.isoformat(),
               inputs=inputs, nodes={"schedule": [], "predict": ["schedule"],
                                    "publish": ["predict"], "deliver_workspace": ["publish"]})
    def schedule(fixed, *, idempotency_key):
        if parse_kickoff(fixed["match_date"], fixed["match_time"]) != kickoff:
            raise ValueError("scheduler_identity_mismatch")
        return {"identity_hash": digest(fixed), "kickoff": fixed["kickoff"]}
    checked = dag.execute(run_id, "schedule", schedule, max_attempts=1)
    if checked["status"] != "SUCCEEDED":
        return PredictOutcome("blocked", None, "scheduler_schedule_" + checked["status"])
    def predict(fixed, *, idempotency_key):
        target = {**fixed, "kickoff": parse_kickoff(fixed["match_date"], fixed["match_time"])}
        outcome = _run_prediction_attempts(target, config)
        reference = records.append("scheduler_outcome", run_id, {
            "status": outcome.status, "data": outcome.data, "reason": outcome.reason,
            "task_id": context["task_id"], "checkpoint": context["checkpoint"],
        }, idempotency_key=idempotency_key)
        return {"outcome_record_id": reference["record_id"]}
    # 子进程已有有界采集重试；DAG不额外叠加预算。
    execution = dag.execute(run_id, "predict", predict, max_attempts=1,
                            lease_seconds=max(120, config.predict_timeout_seconds *
                                              (1 + config.predict_retries) + 30))
    if execution["status"] != "SUCCEEDED":
        return PredictOutcome("blocked" if execution["status"] == "CANCELLED" else "failed",
                              None, "scheduler_predict_" + execution["status"])
    result = records.get(execution["output"]["outcome_record_id"])
    if result["status"] == "ok":
        from domain.publisher import Publisher
        from domain.local_delivery import workspace_sender
        publisher = Publisher(BASE_DIR)
        data = result.get("data") or {}
        if data.get("candidate_delivery_status") == "complete":
            def publish_trial(fixed, *, idempotency_key):
                current = delivery_prediction(data, base_dir=BASE_DIR)
                if current.get("candidate_delivery_status") != "complete":
                    raise ValueError("scheduler_candidate_no_longer_valid")
                outbox = publisher.enqueue_aggregate(
                    [{"result": current}], channel="candidate_workspace", key=idempotency_key,
                    metadata={"kind": "candidate_trial"})
                return {"outbox": outbox, "production_qualified": False}
            published = dag.execute(run_id, "publish", publish_trial, max_attempts=1)
            if published["status"] != "SUCCEEDED":
                return PredictOutcome("blocked", None, "scheduler_trial_" + published["status"])
            def deliver_trial(fixed, *, idempotency_key):
                outcome = publisher.deliver(published["output"]["outbox"],
                    workspace_sender(BASE_DIR), authorized_channels={"candidate_workspace"})
                if outcome["status"] != "DELIVERED":
                    raise ValueError("scheduler_trial_local_delivery_" + outcome["status"])
                return outcome
            delivered = dag.execute(run_id, "deliver_workspace", deliver_trial, max_attempts=1)
            if delivered["status"] != "SUCCEEDED":
                return PredictOutcome("blocked", None, "scheduler_trial_delivery_" + delivered["status"])
            return PredictOutcome("ok", data, "候选自动试运行")
        publication = data.get("publication_record") or {}
        if not publication.get("published") and data.get("publication_record_id"):
            publication = {"published": True, "record_id": data["publication_record_id"],
                           "prediction_id": data.get("prediction_id") or data.get("run_id")}
        if not publication.get("published"):
            return PredictOutcome("blocked", None, "scheduler_requires_publication_reference")
        data = delivery_prediction({**data, "publication_record_id": publication.get("record_id"),
                                    "prediction_id": publication.get("prediction_id")}, base_dir=BASE_DIR)
        if data.get("prediction_blocked") or data.get("is_current") is not True:
            return PredictOutcome("blocked", None, data.get("blocked_reason") or "delivery_blocked")
        def publish(fixed, *, idempotency_key):
            # CLI已终审发布；此节点只复检引用，不构造另一个概率版本。
            current = publisher.envelope(publication["prediction_id"], record_id=publication["record_id"])
            if not current or not current.get("is_current") or current.get("prediction_blocked"):
                raise ValueError("scheduler_publication_not_current")
            outboxes = {channel: publisher.enqueue(publication, channel=channel,
                         key=publication["record_id"] + ":" + channel)
                        for channel in ("workspace", "html", "report", "feishu_card", "fourteen_card")}
            return {"publication": publication, "outboxes": outboxes}
        published = dag.execute(run_id, "publish", publish, max_attempts=1)
        if published["status"] != "SUCCEEDED":
            return PredictOutcome("blocked", None, "scheduler_publish_" + published["status"])
        def deliver(fixed, *, idempotency_key):
            outcome = publisher.deliver(published["output"]["outboxes"]["workspace"],
                workspace_sender(BASE_DIR), authorized_channels={"workspace"})
            if outcome["status"] in ("RETRYABLE", "BUSY"):
                raise ConnectionError("workspace_delivery_retryable")
            if outcome["status"] != "DELIVERED":
                raise ValueError("workspace_delivery_unconfirmed")
            return outcome
        delivered = dag.execute(run_id, "deliver_workspace", deliver, max_attempts=2)
        if delivered["status"] != "SUCCEEDED":
            return PredictOutcome("failed", None, "scheduler_delivery_" + delivered["status"])
        return PredictOutcome("ok", data, "")
    return PredictOutcome(result["status"], result.get("data"), result["reason"])


@contextmanager
def scheduled_batch(mode):
    """同一个launchd时间槽崩溃重启复用任务；新的槽强制开启新采集run。"""
    from storage.revisions import RevisionRepository, digest
    clock = now_beijing()
    slot = clock.replace(minute=(clock.minute // 10) * 10, second=0, microsecond=0)
    task_id = digest([mode, slot.isoformat()])
    records = RevisionRepository(BASE_DIR)
    previous = records.history("scheduler_batch", task_id)
    payload = previous[0]["payload"] if previous else {
        "task_id": task_id, "mode": mode, "as_of": clock.isoformat(),
        "checkpoint": "T-1h" if mode == "prematch" else "nightly_window"}
    records.append("scheduler_batch", task_id, payload, idempotency_key=task_id)
    token = _scheduled_batch.set(payload)
    try:
        yield payload
    finally:
        _scheduled_batch.reset(token)


def _resolve_webhook(cli_webhook: Optional[str], config: Optional[SchedulerConfig] = None) -> str:
    """解析实际生效的 webhook：命令行 --webhook > FEISHU_WEBHOOK_URL 环境变量 > 配置 default_webhook。

    三处均可留空——留空即「不推送」模式：预测/归档照常，仅跳过飞书发送。webhook 属机密不入库，
    正常由 wrapper source 的 feishu_credentials.sh 注入 FEISHU_WEBHOOK_URL。
    """
    config = config or CONFIG
    for candidate in (cli_webhook, os.environ.get("FEISHU_WEBHOOK_URL"), config.default_webhook):
        if candidate and str(candidate).strip():
            return str(candidate).strip()
    return ""


_WEBHOOK_MISSING_WARNED = False


def _webhook_ready(webhook: str) -> bool:
    """webhook 是否可用；不可用时只告警一次，避免每场比赛刷屏。"""
    if webhook and webhook.strip():
        return True
    global _WEBHOOK_MISSING_WARNED
    if not _WEBHOOK_MISSING_WARNED:
        logger.warning(
            "未配置飞书 webhook（FEISHU_WEBHOOK_URL 未设置且配置为空），本轮跳过所有推送；"
            "预测与归档不受影响。如需推送请在 feishu_credentials.sh 中 export FEISHU_WEBHOOK_URL。"
        )
        _WEBHOOK_MISSING_WARNED = True
    return False


def send_league_card(league_name: str, match_date: str, matches: List[Dict],
                     webhook: str, title_prefix: str = "") -> bool:
    """按单个联赛构建并发送一张飞书卡片。"""
    if not matches:
        return False
    if not _webhook_ready(webhook):
        return False
    from domain.external_delivery import send_aggregate_card
    return send_aggregate_card(BASE_DIR, webhook, [{"result": match} for match in matches],
                              metadata={"layout": "enhanced", "match_date": match_date,
                                        "league_name": title_prefix + league_name})


def _prune_prediction_html(predictions_dir: Path, config: Optional[SchedulerConfig] = None) -> None:
    """滚动清理 analysis/predictions/ 下的生成网页，避免临场单场页无限累积。

    分两组按 mtime 倒序各保留最近 keep_prediction_html 份：
      - *_prematch.html：临场单场页（增长最快，每场一份）；
      - *_predictions.html：每日聚合页。
    只删这两类脚本产物，不碰 data_scraper.py / *_template.md / upset_warning.py 等目录内其它文件。
    keep<=0 或目录不存在时直接跳过。
    """
    config = config or CONFIG
    keep = int(getattr(config, "keep_prediction_html", 0) or 0)
    if keep <= 0 or not predictions_dir.is_dir():
        return
    for pattern in ("*_prematch.html", "*_predictions.html"):
        try:
            files = sorted(predictions_dir.glob(pattern), key=lambda p: p.stat().st_mtime, reverse=True)
        except OSError:
            continue
        for stale in files[keep:]:
            try:
                stale.unlink()
                logger.info("[cleanup] 清理旧预测网页：%s", stale.name)
            except OSError:
                continue


def build_and_send_web_screenshot(league: str, date: str, predicted: List[Dict],
                                  webhook: str, output_name: Optional[str] = None) -> bool:
    """用已预测的 data 列表生成每日卡片网页，截图后发飞书图片消息。

    - 复用 build_league_daily_html 的 render_delivery_card/render_html。
    - 直接使用已算好的 predicted 与冻结比分审计，避免二次联网预测或归档回灌覆盖。
    - 网页落盘到 <league>/analysis/predictions/<output_name>；默认 <date>_predictions.html
      （与手动生成一致）；prematch 单场用独立文件名，避免覆盖当日聚合页。
    - 发图需要 FEISHU_APP_ID/FEISHU_APP_SECRET；未配置时返回 False 并提示降级。
    """
    if not predicted:
        return False
    try:
        from scripts.build_league_daily_html import (
            render_delivery_card,
            render_html,
        )
        from feishu_prediction_layout import risk_order
    except Exception as exc:  # noqa: BLE001
        logger.warning("⚠️  网页生成模块不可用，跳过截图发送: %s", exc)
        return False

    cards = []
    for idx, d in enumerate(sorted(predicted, key=risk_order, reverse=True), 1):
        cards.append(render_delivery_card(d, idx, len(predicted), base_dir=BASE_DIR))
    if not cards:
        return False

    output = BASE_DIR / league / "analysis" / "predictions" / (output_name or f"{date}_predictions.html")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(render_html(league, date, cards), encoding="utf-8")
    _prune_prediction_html(output.parent)

    # webhook 未配置时仍产出网页（便于本地查看/归档），仅跳过截图推送。
    if not _webhook_ready(webhook):
        return False

    from domain.external_delivery import send_aggregate_card
    ok = send_aggregate_card(BASE_DIR, webhook, [{"result": match} for match in predicted],
                             metadata={"layout": "screenshot", "league": league, "match_date": date})
    reason = "accepted" if ok else "delivery_unconfirmed_or_unqualified"
    if ok:
        logger.info("🖼️  网页截图已被 webhook 接受：%s", output.name)
    elif reason == "missing_credentials":
        logger.warning("⚠️  未配置 FEISHU_APP_ID/FEISHU_APP_SECRET，跳过网页截图发送（仅发卡片）。网页已生成：%s", output)
    else:
        logger.warning("⚠️  网页截图发送失败（%s），网页已生成：%s", reason, output)
    return ok


def _atomic_write_text(path: Path, text: str) -> None:
    """原子写文本：先写同目录临时文件再 os.replace 覆盖，避免进程被杀/磁盘异常时留下半截文件。

    进程可能在 nightly 长跑或 prematch 每 10 分钟轮询中被 launchd 终止；直接 write_text
    会在写一半时崩溃，产出被截断的 JSON，触发下次读取时静默清空（去重表丢失→重复轰炸）。
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def load_prematch_state() -> Dict:
    if not PREMATCH_STATE_FILE.exists():
        return {}
    try:
        return json.loads(PREMATCH_STATE_FILE.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as exc:
        # 损坏不再静默丢弃：留一份 .corrupt 备份便于事后排查，并显式告警。
        # 否则去重表被清空后本轮会把窗口内所有比赛当"未发过"重发一遍，用户侧看到重复卡片却无线索。
        logger.warning("临场去重 state 读取失败，本轮按空去重处理（可能重复发送）：%s", exc)
        try:
            backup = PREMATCH_STATE_FILE.with_suffix(PREMATCH_STATE_FILE.suffix + ".corrupt")
            os.replace(PREMATCH_STATE_FILE, backup)
            logger.warning("已将损坏的 state 备份到 %s", backup.name)
        except OSError:
            pass
        return {}


def save_prematch_state(state: Dict) -> None:
    _atomic_write_text(PREMATCH_STATE_FILE, json.dumps(state, ensure_ascii=False, indent=2))


def load_prematch_retries() -> Dict:
    """失败跨轮询保留；已开赛、身份变化、预算耗尽的条目不再执行。"""
    if not PREMATCH_RETRY_FILE.exists():
        return {}
    try:
        value = json.loads(PREMATCH_RETRY_FILE.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {}
    except (ValueError, OSError) as exc:
        logger.error("临场重试队列读取失败，停止恢复队列：%s", exc)
        return {}


def save_prematch_retries(pending: Dict) -> None:
    _atomic_write_text(PREMATCH_RETRY_FILE, json.dumps(pending, ensure_ascii=False, indent=2))


def prune_prematch_state(state: Dict, ttl_days: Optional[int] = None) -> Dict:
    """清理超过 TTL（默认 2 天）的旧记录，避免 state 无限增长。"""
    ttl_days = CONFIG.prematch_state_ttl_days if ttl_days is None else ttl_days
    cutoff = now_beijing() - timedelta(days=ttl_days)
    kept = {}
    for mid, iso in state.items():
        try:
            ts = datetime.fromisoformat(iso)
        except (ValueError, TypeError):
            continue
        if ts >= cutoff:
            kept[mid] = iso
    return kept


# ----------------------------- 运行汇总（可观测性） -----------------------------

@dataclass
class RunSummary:
    """一轮调度的运行汇总：用于生成"失败/被拦截可见"的飞书汇总卡片。"""

    mode: str
    hit: int = 0
    predicted: int = 0
    blocked: List[Tuple[str, str]] = field(default_factory=list)   # (比赛标签, 原因)
    failed: List[Tuple[str, str]] = field(default_factory=list)    # (比赛标签, 原因)
    cards_sent: int = 0
    cards_failed: int = 0
    loop_status: Optional[str] = None

    def record(self, match: Dict, outcome: PredictOutcome) -> None:
        label = f"[{match.get('league_name', match.get('league', ''))}] {match['home_team']} vs {match['away_team']}"
        if outcome.status == "ok":
            self.predicted += 1
        elif outcome.status == "blocked":
            self.blocked.append((label, outcome.reason))
        else:  # failed / transient
            self.failed.append((label, outcome.reason))

    def status(self) -> str:
        """汇总健康态：优先采纳 loop_status 的 degraded/watch，再叠加本轮抓取/发送故障。"""
        if self.loop_status == "degraded" or self.failed or self.cards_failed:
            return "degraded"
        if self.loop_status == "watch" or self.blocked:
            return "watch"
        return "healthy"


_STATUS_TEMPLATE = {"healthy": "green", "watch": "orange", "degraded": "red"}
_STATUS_ICON = {"healthy": "✅", "watch": "👀", "degraded": "⚠️"}


def build_summary_card(summary: RunSummary, now: datetime, window_desc: str) -> Dict:
    """构建运行汇总飞书卡片（interactive）。让被跳过的比赛与闭环告警对用户可见。"""
    status = summary.status()
    icon = _STATUS_ICON.get(status, "ℹ️")
    mode_name = "Nightly 全量" if summary.mode == "nightly" else "临场"

    lines = [
        f"**命中** {summary.hit} 场　**成功** {summary.predicted}　"
        f"**被拦截** {len(summary.blocked)}　**抓取失败** {len(summary.failed)}",
        f"**卡片** 发送 {summary.cards_sent} 成功 / {summary.cards_failed} 失败",
    ]
    if summary.loop_status:
        lines.append(f"**闭环** loop_status = `{summary.loop_status}`")

    elements: List[Dict] = [
        {"tag": "div", "text": {"tag": "lark_md", "content": f"🕘 {now:%Y-%m-%d %H:%M} 北京时间　窗口 {window_desc}"}},
        {"tag": "div", "text": {"tag": "lark_md", "content": "\n".join(lines)}},
    ]

    def _detail_block(title: str, rows: List[Tuple[str, str]]) -> None:
        if not rows:
            return
        shown = rows[:12]
        body = "\n".join(f"- {label} —— {reason}" for label, reason in shown)
        if len(rows) > len(shown):
            body += f"\n- …… 其余 {len(rows) - len(shown)} 场"
        elements.append({"tag": "hr"})
        elements.append({"tag": "div", "text": {"tag": "lark_md", "content": f"**{title}**\n{body}"}})

    _detail_block("🚫 预测阻断（质量门或开赛状态，需检查原因）", summary.blocked)
    _detail_block("❌ 抓取失败（需关注）", summary.failed)

    return {
        "config": {"wide_screen_mode": True},
        "header": {
            "title": {"tag": "plain_text", "content": f"{icon} {mode_name}预测汇总"},
            "template": _STATUS_TEMPLATE.get(status, "grey"),
        },
        "elements": elements,
    }


def send_summary_card(summary: RunSummary, webhook: str, now: datetime, window_desc: str,
                      config: Optional[SchedulerConfig] = None) -> bool:
    """按配置发送运行汇总卡片。healthy 且未开启 summary_card_on_healthy 时静默跳过。"""
    config = config or CONFIG
    if not config.send_summary_card:
        return False
    status = summary.status()
    if status == "healthy" and not config.summary_card_on_healthy:
        logger.info("[summary] 本轮 healthy 且未开启 healthy 汇总卡片，跳过发送。")
        return False
    if not _webhook_ready(webhook):
        return False
    try:
        card = build_summary_card(summary, now, window_desc)
        ok = FeishuEnhancedSender(webhook).send_card(card)
        logger.info("[summary] 汇总卡片发送 %s（status=%s）", "成功" if ok else "失败", status)
        return ok
    except Exception as exc:  # noqa: BLE001 - 汇总卡片失败不应影响主流程退出码
        logger.error("[summary] 汇总卡片发送异常（忽略）：%s", exc)
        return False


# ----------------------------- 模式实现 -----------------------------

def start_loop_cycle(now: datetime, window_end: datetime):
    """启动 Loop-Engineering 闭环体检（SYNC/REVIEW/GATE），返回 LoopCycle 或 None。

    Phase 1 观测先行：这里只做回填+复盘+护栏体检并留痕，不改动预测/回注逻辑。
    任何异常（模块缺失、数据源不可用等）都被吞掉——闭环观测绝不阻断 nightly 主流程。
    """
    try:
        from harness.loop import LoopController

        cycle_id = f"{now:%Y%m%d}-nightly"
        window = {"from": now.strftime("%Y-%m-%d"), "to": window_end.strftime("%Y-%m-%d")}
        cycle = LoopController(str(BASE_DIR)).start_cycle(cycle_id=cycle_id, window=window)
        gate = cycle.gate if isinstance(cycle.gate, dict) else {}
        ou_cov = cycle.review.get("over_under_coverage", {}) if isinstance(cycle.review, dict) else {}
        logger.info(
            "[nightly] Loop 体检：回填 %s 场 | 复盘样本 %s | 大小球覆盖 %s/%s（零弃权=%s）| 收敛联赛 %s | 漂移 %s",
            cycle.sync.get('backfilled', 0),
            cycle.review.get('completed_samples', 0),
            ou_cov.get('with_actual_count', 0) - ou_cov.get('abstained_count', 0),
            ou_cov.get('with_actual_count', 0),
            '是' if ou_cov.get('zero_abstention') else '否',
            gate.get('converged_leagues', []),
            gate.get('drift_score', 0),
        )
        return cycle
    except Exception as exc:  # pragma: no cover - 观测层异常不影响主流程
        logger.error("[nightly] Loop 体检启动失败（忽略）：%s", exc)
        return None


def emit_loop_report(cycle, *, predicted: int) -> Optional[str]:
    """回填 PREDICT 统计并落 LoopReport；返回 loop_status（cycle 为 None/异常时返回 None）。"""
    if cycle is None:
        return None
    try:
        cycle.record_predict(predicted=predicted)
        report = cycle.emit()
        status = report.get("health", {}).get("loop_status", "unknown")
        logger.info("[nightly] LoopReport 已生成：%s.json（loop_status=%s）", cycle.cycle_id, status)
        return status
    except Exception as exc:  # pragma: no cover - 观测层异常不影响主流程
        logger.error("[nightly] LoopReport 生成失败（忽略）：%s", exc)
        return None


def run_nightly(webhook: str, config: Optional[SchedulerConfig] = None) -> int:
    """每晚触发：预测 [触发时刻, 隔日 cutoff:00) 窗口内所有五大联赛未开赛比赛，按联赛发卡片。

    窗口右界为固定的"下一个 nightly_cutoff_hour:00"（默认次日 06:00），只覆盖今晚剩余
    与次日凌晨场；隔天 06:00 之后的比赛不提前预测（用户要求）。
    """
    config = config or CONFIG
    _ensure_logging()
    manager = ResultManager(str(BASE_DIR))
    now = now_beijing()
    window_start = nightly_window_start(now, config.nightly_left_grace_minutes)
    window_end = nightly_window_end(now, config.nightly_cutoff_hour)
    summary = RunSummary(mode="nightly")

    # 先同步延期比赛：把已改期的比赛日期/时间回写 md，避免赛日清单/临场链
    # 对着旧日期空抓盘口。网络失败时优雅降级，不阻断后续预测。
    postponed_count = sync_postponed_schedules()
    if postponed_count:
        logger.info("[nightly] 已同步 %s 场延期改期。", postponed_count)

    # 再双向校时：把近端未开赛比赛的日期/时间对齐权威源，修正"占位时间"导致的静默漏检
    # （如整轮统一填 23:00、真实却是次日凌晨 03:00，仅延后通道救不了）。同样优雅降级。
    corrected_count = sync_upcoming_schedules()
    if corrected_count:
        logger.info("[nightly] 已校时 %s 场（对齐权威源开赛时间）。", corrected_count)

    # 再刷新赛日清单（供 prematch 闸门用），无论今晚是否有比赛都要更新。
    days = refresh_matchdays(manager)
    logger.info("[nightly] 已刷新赛日清单：%s 个未开赛赛日 -> %s", len(days), MATCHDAYS_FILE.name)

    # Loop-Engineering 闭环体检（Phase 1 观测先行）：先跑 SYNC（回填赛果）+ REVIEW（复盘学习）
    # + GATE（收敛/漂移护栏，只记录不拦截），预测完成后回填 PREDICT 统计并落 LoopReport。
    # 全程 try/except 隔离——任何异常都不阻断 nightly 主流程。
    loop_cycle = start_loop_cycle(now, window_end)

    upcoming = [m for m in iter_upcoming_matches(manager) if window_start <= m["kickoff"] < window_end]
    summary.hit = len(upcoming)
    window_desc = f"[{window_start:%m-%d %H:%M}, {window_end:%m-%d %H:%M})"
    logger.info("[nightly] %s 北京时间 | 窗口 %s 命中 %s 场", f"{now:%Y-%m-%d %H:%M}", window_desc, len(upcoming))

    if not upcoming:
        logger.info("[nightly] 窗口内无五大联赛比赛，跳过。")
        summary.loop_status = emit_loop_report(loop_cycle, predicted=0)
        send_summary_card(summary, webhook, now, window_desc, config)
        return 0

    # 全局按开球时间执行；全部预测完成后再分联赛发送，截图上传不占用早场预测窗口。
    by_league: Dict[str, List[Dict]] = {}
    predicted_by_league: Dict[str, List[Dict]] = {}
    for m in sorted(upcoming, key=lambda x: x["kickoff"]):
        by_league.setdefault(m["league"], []).append(m)
        logger.info("[nightly] %s %s %s vs %s",
                    m["league_name"], m["match_time"], m["home_team"], m["away_team"])
        outcome = run_prediction(m, config)
        summary.record(m, outcome)
        if outcome.status == "ok" and outcome.data:
            data = outcome.data
            data.setdefault("match_time", m["match_time"])
            data.setdefault("match_date", m["match_date"])
            predicted_by_league.setdefault(m["league"], []).append(data)

    for league in config.leagues:
        matches = by_league.get(league)
        if not matches:
            continue
        league_name = matches[0]["league_name"]
        predicted = predicted_by_league.get(league, [])
        if not predicted:
            logger.warning("[nightly] %s: 无有效预测，跳过发送。", league_name)
            continue
        # 用该联赛最早一场的日期作为卡片日期
        card_date = matches[0]["match_date"]
        ok = send_league_card(league_name, card_date, predicted, webhook)
        logger.info("[nightly] %s: 卡片发送 %s（%s 场）", league_name, '成功' if ok else '失败', len(predicted))
        summary.cards_sent += 1 if ok else 0
        summary.cards_failed += 0 if ok else 1
        # 追加：生成每日卡片网页并把整页截图发到飞书（同款精美排版）。
        build_and_send_web_screenshot(league, card_date, predicted, webhook)

    summary.loop_status = emit_loop_report(loop_cycle, predicted=summary.predicted)
    logger.info("[nightly] 完成，共发送 %s 张联赛卡片。", summary.cards_sent)
    send_summary_card(summary, webhook, now, window_desc, config)
    return 0


def run_prematch(webhook: str, config: Optional[SchedulerConfig] = None) -> int:
    """临场（每 10 分钟）：找开赛前约 1 小时的比赛，重抓盘口临场预测，去重发送。"""
    config = config or CONFIG
    _ensure_logging()
    manager = ResultManager(str(BASE_DIR))
    now = now_beijing()
    lo = now + timedelta(minutes=config.prematch_min_minutes)
    hi = now + timedelta(minutes=config.prematch_max_minutes)
    summary = RunSummary(mode="prematch")

    upcoming = iter_upcoming_matches(manager)
    pending = load_prematch_retries()
    state = prune_prematch_state(load_prematch_state(), config.prematch_state_ttl_days)
    identities = {m["match_id"]: m for m in upcoming}
    pending = {
        mid: entry for mid, entry in pending.items()
        if isinstance(entry, dict) and mid in identities and mid not in state
        and identities[mid]["kickoff"] > now
        and entry.get("kickoff") == identities[mid]["kickoff"].isoformat()
        and isinstance(entry.get("remaining"), int) and entry["remaining"] >= 0
    }
    save_prematch_retries(pending)
    due = [m for m in upcoming if m["match_id"] not in state
           and ((m["match_id"] not in pending and lo <= m["kickoff"] <= hi)
                or pending.get(m["match_id"], {}).get("remaining", 0) > 0)]
    summary.hit = len(due)

    window_desc = f"开赛前 {config.prematch_min_minutes}-{config.prematch_max_minutes} 分钟"
    logger.info("[prematch] %s 北京时间 | %s窗口 命中 %s 场（去重后）", f"{now:%Y-%m-%d %H:%M}", window_desc, len(due))

    if not due:
        logger.info("[prematch] 无到点比赛，跳过。")
        return 0

    for m in sorted(due, key=lambda x: x["kickoff"]):
        retry = pending.pop(m["match_id"], None)
        remaining = max(0, (retry["remaining"] - 1) if retry
                        else int(config.prematch_retry_polls))
        # 先扣跨轮预算并落盘，进程崩溃不能无限恢复同一次重试。
        if retry:
            pending[m["match_id"]] = {**retry, "remaining": remaining}
        save_prematch_retries(pending)
        logger.info("[prematch] 临场预测: %s %s %s vs %s",
                    m['league_name'], m['match_time'], m['home_team'], m['away_team'])
        started = now_beijing()
        outcome = run_prediction(m, config)
        summary.record(m, outcome)
        try:
            # 赛前冻结只做赛后复盘与选择性预测台账；被阻断场次同样存档供影子计分。
            from domain.prematch_freeze import freeze_prematch
            frozen = freeze_prematch(BASE_DIR, m, outcome.status, outcome.reason, outcome.data, started)
            logger.info("[prematch] 赛前冻结 %s", frozen or "无本轮新快照，未存档")
        except Exception as exc:  # noqa: BLE001
            logger.error("[prematch] 赛前冻结失败（不影响预测）：%s", exc)
        if outcome.status != "ok" or not outcome.data:
            if outcome.status == "transient" and remaining and m["kickoff"] > now_beijing():
                pending[m["match_id"]] = {"kickoff": m["kickoff"].isoformat(),
                    "remaining": remaining, "reason": outcome.reason}
                logger.info("[prematch] 获取失败已入重试队列，开球前剩余 %d 轮：%s",
                            remaining, outcome.reason)
            else:
                pending[m["match_id"]] = {"kickoff": m["kickoff"].isoformat(),
                    "remaining": 0, "reason": outcome.reason or outcome.status}
                logger.info("[prematch] 本轮未发送，不自动重试（资格/访问阻断或预算耗尽）：%s",
                            outcome.reason or outcome.status)
            save_prematch_retries(pending)
            continue
        data = outcome.data
        data.setdefault("match_time", m["match_time"])
        data.setdefault("match_date", m["match_date"])
        ok = send_league_card(m["league_name"], m["match_date"], [data], webhook, title_prefix="⏰临场·")
        logger.info("[prematch] 卡片发送 %s", '成功' if ok else '失败')
        summary.cards_sent += 1 if ok else 0
        summary.cards_failed += 0 if ok else 1
        # 追加：单场临场网页截图（独立文件名，避免覆盖 nightly 当日聚合页）。
        web_name = f"{m['match_id']}_prematch.html"
        web_ok = build_and_send_web_screenshot(m["league"], m["match_date"], [data], webhook, output_name=web_name)
        if ok or web_ok:
            pending.pop(m["match_id"], None)
            state[m["match_id"]] = now.isoformat()
            try:
                save_prematch_state(state)  # 卡片或网页任一发送成功即落盘去重，避免重复轰炸
            except OSError as exc:
                # 单场落盘失败不拖垮整轮：记 error 并继续下一场（下一轮轮询会重发该场，可容忍）。
                logger.error("[prematch] 去重 state 落盘失败（%s vs %s）：%s", m['home_team'], m['away_team'], exc)
        elif remaining and m["kickoff"] > now_beijing():
            pending[m["match_id"]] = {"kickoff": m["kickoff"].isoformat(),
                "remaining": remaining, "reason": "delivery_failed"}
            logger.warning("[prematch] 卡片和截图均未送达，开球前剩余 %d 轮重抓并重发", remaining)
        else:
            pending[m["match_id"]] = {"kickoff": m["kickoff"].isoformat(),
                "remaining": 0, "reason": "delivery_retry_budget_exhausted"}
        save_prematch_retries(pending)

    # 临场汇总：出现故障（抓取失败/卡片失败）或有被拦截（无盘口）时发一次，
    # 让"无盘口跳过"至少可见一次；正常全 ok 的轮次仍不发，避免刷屏。
    if summary.failed or summary.cards_failed or summary.blocked:
        send_summary_card(summary, webhook, now, window_desc, config)
    return 0


def main() -> int:
    _ensure_logging()
    parser = argparse.ArgumentParser(description="五大联赛自动预测调度器")
    parser.add_argument("--mode", choices=["nightly", "prematch"],
                        help="nightly=每晚全量（周末18:00/工作日20:00）；prematch=临场（每10分钟轮询）")
    parser.add_argument("--webhook", default=None,
                        help="飞书 webhook（留空则用 FEISHU_WEBHOOK_URL 环境变量；均无则跳过推送）")
    parser.add_argument("--dry-run", action="store_true",
                        help="只筛选并打印命中的比赛，不预测、不发送")
    parser.add_argument("--check-matchday", action="store_true",
                        help="赛日闸门：今天或明天有五大联赛比赛则 exit 0，否则 exit 1。供 prematch wrapper 使用")
    args = parser.parse_args()

    if args.check_matchday:
        ok = is_match_day_now()
        logger.info("[check-matchday] %s 北京时间 | 赛日=%s", f"{now_beijing():%Y-%m-%d %H:%M}", '是' if ok else '否')
        return 0 if ok else 1

    if not args.mode:
        parser.error("需要 --mode nightly|prematch（或用 --check-matchday）")

    if args.dry_run:
        manager = ResultManager(str(BASE_DIR))
        now = now_beijing()
        if args.mode == "nightly":
            lo, hi = nightly_window_start(now, CONFIG.nightly_left_grace_minutes), nightly_window_end(now, CONFIG.nightly_cutoff_hour)
            # 与 run_nightly 一致：左界含左界回溯（吸收开球压线的边界碰撞），
            # 右界为开区间（隔日 cutoff:00 不含）。
            hits = [m for m in iter_upcoming_matches(manager) if lo <= m["kickoff"] < hi]
        else:
            lo = now + timedelta(minutes=CONFIG.prematch_min_minutes)
            hi = now + timedelta(minutes=CONFIG.prematch_max_minutes)
            hits = [m for m in iter_upcoming_matches(manager) if lo <= m["kickoff"] <= hi]
        logger.info("[dry-run:%s] 北京时间 %s | 窗口 [%s, %s] 命中 %s 场：",
                    args.mode, f"{now:%Y-%m-%d %H:%M}", f"{lo:%m-%d %H:%M}", f"{hi:%m-%d %H:%M}", len(hits))
        for m in sorted(hits, key=lambda x: x["kickoff"]):
            logger.info("    %s [%s] %s vs %s", f"{m['kickoff']:%m-%d %H:%M}", m['league_name'], m['home_team'], m['away_team'])
        return 0

    webhook = _resolve_webhook(args.webhook)
    try:
        with scheduler_run_lock(args.mode) as acquired:
            if not acquired:
                return 0
            from okooo_save_snapshot import local_chrome_batch
            with scheduled_batch(args.mode), local_chrome_batch():
                if args.mode == "nightly":
                    return run_nightly(webhook)
                return run_prematch(webhook)
    except OSError as exc:
        logger.error("[%s] 无法建立调度互斥锁，已中止本轮以保护归档：%s", args.mode, exc)
        return 1


if __name__ == "__main__":
    sys.exit(main())
