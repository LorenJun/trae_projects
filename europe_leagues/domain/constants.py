"""模块说明：集中收口预测系统的魔法数字与派生公式（单一事实来源）。

历史上这些常量散落在 domain/inference.py、result_manager.py、ml_prediction_models.py、
storage/ratings.py 等处，多处硬编码同一份 rho_map / 主场系数 / strength→ELO 派生公式，
极易在调参时漏改某一处导致行为不一致。此模块作为唯一来源，供各调用方引用。

注意：常量值与各历史调用点保持完全一致，确保 SoT 联赛零回归。
"""

from __future__ import annotations

from typing import Dict, Optional, Tuple


# ---------------------------------------------------------------------------
# 赛事身份注册表：统一 CLI、抓盘、归档和赛果同步使用的 code / 中文名 / 澳客入口名。
# ---------------------------------------------------------------------------
COMPETITION_DISPLAY_NAMES: Dict[str, str] = {
    "premier_league": "英超",
    "la_liga": "西甲",
    "serie_a": "意甲",
    "bundesliga": "德甲",
    "ligue_1": "法甲",
    "world_cup": "世界杯",
    "champions_league": "欧冠",
    "europa_league": "欧联",
    "conference_league": "欧协联",
    "uefa_nations_league": "欧国联",
    "international": "国家队赛事",
    "friendly": "友谊赛",
}

COMPETITION_ALIASES: Dict[str, Tuple[str, ...]] = {
    "premier_league": ("premier_league", "premier-league", "epl", "英超", "英超联赛"),
    "la_liga": ("la_liga", "la-liga", "laliga", "西甲", "西甲联赛"),
    "serie_a": ("serie_a", "serie-a", "意甲", "意甲联赛"),
    "bundesliga": ("bundesliga", "德甲", "德甲联赛"),
    "ligue_1": ("ligue_1", "ligue-1", "法甲", "法甲联赛"),
    "world_cup": ("world_cup", "world-cup", "世界杯"),
    "champions_league": ("champions_league", "champions-league", "ucl", "欧冠", "欧冠联赛"),
    "europa_league": ("europa_league", "europa-league", "uel", "欧联", "欧罗巴"),
    "conference_league": ("conference_league", "conference-league", "欧协联"),
    "uefa_nations_league": (
        "uefa_nations_league",
        "uefa-nations-league",
        "nations_league",
        "nations-league",
        "欧国联",
        "欧洲国家联赛",
    ),
    "international": (
        "international",
        "national_team",
        "national-team",
        "国家队",
        "国家队赛事",
        "国际赛",
    ),
    "friendly": ("friendly", "friendlies", "international_friendly", "友谊赛", "国际友谊赛"),
}

COMPETITION_OKOOO_NAMES: Dict[str, str] = {
    code: name for code, name in COMPETITION_DISPLAY_NAMES.items()
}

NATIONAL_TEAM_COMPETITION_CODES = (
    "world_cup",
    "uefa_nations_league",
    "international",
    "friendly",
)


def normalize_competition_code(value: Optional[str]) -> str:
    """把赛事 code、英文别名或中文名统一为稳定 competition code。"""
    raw = str(value or "").strip()
    if not raw:
        return ""
    lowered = raw.lower()
    for code, aliases in COMPETITION_ALIASES.items():
        if raw == code or lowered == code or raw in aliases or lowered in aliases:
            return code
    return raw


def competition_display_name(value: Optional[str]) -> str:
    code = normalize_competition_code(value)
    return COMPETITION_DISPLAY_NAMES.get(code, str(value or "").strip())


def competition_okooo_name(value: Optional[str]) -> str:
    code = normalize_competition_code(value)
    return COMPETITION_OKOOO_NAMES.get(code, str(value or "").strip())

# ---------------------------------------------------------------------------
# Dixon-Coles τ 修正的 ρ（rho）系数：按联赛刻画低比分相关性（ρ<0 抬高 0-0/1-1 平局）
# ---------------------------------------------------------------------------
DEFAULT_RHO = -0.10

RHO_MAP: Dict[str, float] = {
    'premier_league': -0.08,
    'la_liga': -0.10,
    'serie_a': -0.12,
    'bundesliga': -0.06,
    'ligue_1': -0.10,
    'friendly': -0.04,
    'international': -0.04,
    'uefa_nations_league': -0.04,
    'world_cup': -0.03,
    'champions_league': -0.08,
}


def resolve_rho(league_code: str) -> float:
    """返回联赛的 Dixon-Coles ρ；未知联赛回退默认值。"""
    return RHO_MAP.get(league_code, DEFAULT_RHO)


# ---------------------------------------------------------------------------
# 主场优势系数：联赛主客场制 1.12；中立/弱主场赛事（友谊赛、世界杯、洲际杯赛）降低
# ---------------------------------------------------------------------------
DEFAULT_HOME_ADVANTAGE = 1.12

HOME_ADVANTAGE_MAP: Dict[str, float] = {
    # 英超：understat 上赛季 380 场实证主场优势 1.247（主场场均进球/客场场均进球），
    # 远高于默认 1.12。隔离式 HA 扫描（41 场，彻底离线）显示 1.15 为命中拐点：
    # 命中 22->23（+2.4pp，仅改判 2 场），1.18/1.20 收益饱和仅增回归。故单列 1.15。
    # 注：德甲实证亦偏高（1.220），但扫描显示上调 HA 对德甲命中 0 改善（主胜由市场校准
    # 主导、HA 被架空，40% 低分源于联赛固有爆冷 19.3%），故德甲不单列、维持默认。
    'premier_league': 1.15,
    'friendly': 1.03,
    'international': 1.03,
    'uefa_nations_league': 1.03,
    'world_cup': 1.02,
    'champions_league': 1.06,
    'europa_league': 1.06,
    'conference_league': 1.06,
}

# 2026 世界杯由美国/加拿大/墨西哥三国合办：仅当东道主作为主队时享有真实主场优势，
# 其余对阵均在中立场地进行，主场系数取 1.0（中立）。
WORLD_CUP_HOSTS = {'美国', '加拿大', '墨西哥'}
WORLD_CUP_HOST_HOME_ADVANTAGE = 1.08
WORLD_CUP_NEUTRAL_ADVANTAGE = 1.0


def resolve_home_advantage(league_code: str, home_team: str = "") -> float:
    """返回联赛的主场优势系数；未知联赛回退 1.12。

    世界杯为合办赛事：东道主（美/加/墨）作主队按弱主场处理，其余视为中立场地。
    """
    if league_code == 'world_cup':
        if str(home_team or "").strip() in WORLD_CUP_HOSTS:
            return WORLD_CUP_HOST_HOME_ADVANTAGE
        return WORLD_CUP_NEUTRAL_ADVANTAGE
    return HOME_ADVANTAGE_MAP.get(league_code, DEFAULT_HOME_ADVANTAGE)


# ---------------------------------------------------------------------------
# strength → ELO/Glicko 初始播种公式：读取侧回退与赛果回填播种须保持同一口径
# ---------------------------------------------------------------------------
ELO_BASELINE = 1500.0
ELO_STRENGTH_SCALE = 10.0


def strength_to_seed_rating(strength: float) -> float:
    """由球队当前实力派生 ELO/Glicko 初始播种值：strength*10 + 1500。"""
    return strength * ELO_STRENGTH_SCALE + ELO_BASELINE


# ---------------------------------------------------------------------------
# SoT 正式联赛白名单：仅这些联赛（五大联赛 + 世界杯）拥有目录化主归档（teams_*.md），
# 允许写回 teams md / MEMORY / RAG；其余赛事走 archive_only，仅归档与同步赛果。
#
# 历史上此白名单在 app/cli.py、runtime/result_sync.py、domain/lightweight_prediction.py
# 三处各自维护，联赛集合改动时极易漏改，导致 CLI 判 archive_only 与 result_sync 判
# teams_match_id 口径分裂。此处作为唯一来源，三处均从这里导入。
# ---------------------------------------------------------------------------
SOT_BACKED_LEAGUE_CODES = (
    "premier_league",
    "la_liga",
    "serie_a",
    "bundesliga",
    "ligue_1",
    "world_cup",
)
