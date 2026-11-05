"""模块说明：读取 persona 与各类 Agent 文档，生成项目统一使用的 runtime_profile 与六维身份元数据。"""

from __future__ import annotations

import os
import re
from functools import lru_cache
from typing import Any, Dict, List


PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))

STANDARD_DIMENSIONS = [
    "足球业务分析",
    "赔率与盘口交易分析",
    "概率建模",
    "统计验证与模型评估",
    "风险控制与资金管理",
    "数据工程、流程自动化与策略迭代",
]

PERSONA_DOC = "agents/football_actuary_persona.md"

AGENT_DOCS = {
    "data_collector": "agents/data_collector_agent.md",
    "match_analyzer": "agents/match_analyzer_agent.md",
    "odds_analyzer": "agents/odds_analyzer_agent.md",
    "result_tracker": "agents/result_tracker_agent.md",
}


def _read_markdown(relative_path: str) -> str:
    file_path = os.path.join(PROJECT_ROOT, relative_path)
    with open(file_path, "r", encoding="utf-8") as f:
        return f.read()


def _strip_quotes(value: str) -> str:
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
        return value[1:-1]
    return value


def _is_frontmatter_fence(line: str) -> bool:
    """判断某行是否为 frontmatter 分隔栏。

    规范写法是 `---`，但历史 md 出现过首行误写成 `***`、或结束栏被拉长成一串
    `-`（如 `------`）的情况。这里统一按“整行仅由 - 或 * 组成且长度≥3”识别，
    使解析器对分隔符漂移具备鲁棒性，避免前言（version/purpose 等）被整体丢弃。
    """
    stripped = line.strip()
    if len(stripped) < 3:
        return False
    return set(stripped) <= {"-"} or set(stripped) <= {"*"}


def _parse_frontmatter(markdown: str) -> Dict[str, str]:
    lines = markdown.splitlines()
    if len(lines) < 3 or not _is_frontmatter_fence(lines[0]):
        return {}

    metadata: Dict[str, str] = {}
    for line in lines[1:]:
        if _is_frontmatter_fence(line):
            break
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        # 兼容 markdown 转义（如 `persona\_name`），键里的反斜杠转义一律还原。
        metadata[key.strip().replace("\\", "")] = _strip_quotes(value)
    return metadata


def _extract_bullets_after_anchor(markdown: str, anchor: str, limit: int = 6) -> List[str]:
    lines = markdown.splitlines()
    for index, line in enumerate(lines):
        if anchor not in line:
            continue
        bullets: List[str] = []
        for candidate in lines[index + 1 :]:
            stripped = candidate.strip()
            if not stripped:
                # 锚点后的项目符号之间可能夹着空行（本 md 六大纬度即逐条空行分隔）。
                # 跳过空行继续收集，而不是一遇空行就结束——否则只会抓到第一条。
                continue
            # 兼容两种项目符号：规范的 `- ` 与历史 md 误用的 `* `。
            if stripped.startswith("- ") or stripped.startswith("* "):
                bullets.append(stripped[2:].strip())
                if len(bullets) >= limit:
                    break
                continue
            # 命中锚点后第一处非空、非项目符号的实体行 => bullet 区块结束。
            # 这确保只采纳锚点紧邻的列表，不会跨段误抓到文末提示词里的其它列表。
            break
        return bullets
    return []


def _extract_primary_responsibility(markdown: str) -> str:
    match = re.search(r'主要承担“([^”]+)”职责', markdown)
    return match.group(1).strip() if match else ""


@lru_cache(maxsize=1)
def load_persona_definition() -> Dict[str, Any]:
    markdown = _read_markdown(PERSONA_DOC)
    metadata = _parse_frontmatter(markdown)
    dimensions = _extract_bullets_after_anchor(
        markdown,
        "其本质是把以下几类能力整合成统一分析身份：",
        limit=6,
    )
    if not dimensions:
        dimensions = list(STANDARD_DIMENSIONS)

    return {
        "persona_key": "football_actuary",
        "persona_name": metadata.get("persona_name", "Professional Football Betting Data Actuary"),
        "version": metadata.get("version", "unknown"),
        "purpose": metadata.get("purpose", ""),
        "source_file": PERSONA_DOC,
        "dimension_schema_version": "standard-six-v1",
        "dimensions": dimensions,
    }


@lru_cache(maxsize=None)
def load_agent_definition(agent_key: str) -> Dict[str, Any]:
    if agent_key not in AGENT_DOCS:
        raise KeyError(f"未知 agent_key: {agent_key}")

    relative_path = AGENT_DOCS[agent_key]
    markdown = _read_markdown(relative_path)
    metadata = _parse_frontmatter(markdown)

    return {
        "agent_key": agent_key,
        "agent_name": metadata.get("agent_name", agent_key),
        "version": metadata.get("version", "unknown"),
        "purpose": metadata.get("purpose", ""),
        "source_file": relative_path,
        "primary_responsibility": _extract_primary_responsibility(markdown),
    }


def get_runtime_profile(agent_keys: List[str] | None = None) -> Dict[str, Any]:
    persona = load_persona_definition()
    ordered_keys: List[str] = []
    for key in agent_keys or []:
        if key not in AGENT_DOCS:
            continue
        if key not in ordered_keys:
            ordered_keys.append(key)

    agents = [load_agent_definition(key) for key in ordered_keys]
    return {
        "persona": persona,
        "agent_roles": ordered_keys,
        "agents": agents,
        "dimensions": list(persona["dimensions"]),
        "dimension_schema_version": persona["dimension_schema_version"],
    }


# 默认 Agent 角色集：与预测主链（EnhancedPredictor）一致，供全链路兜底统一使用。
DEFAULT_PREDICTION_AGENT_ROLES = ["data_collector", "match_analyzer", "odds_analyzer"]


def _minimal_persona_profile(agent_keys: List[str] | None = None) -> Dict[str, Any]:
    """persona 文档不可读时的结构合法兜底，绝不抛异常。

    至少满足 result_manager_archive 的结构校验（persona/agent_roles/dimension_schema_version），
    保证取证快照结构一致，永不因元数据加载失败而阻断预测。
    """
    roles = list(agent_keys or DEFAULT_PREDICTION_AGENT_ROLES)
    return {
        "persona": {
            "persona_key": "football_actuary",
            "dimension_schema_version": "standard-six-v1",
            "dimensions": list(STANDARD_DIMENSIONS),
        },
        "agent_roles": roles,
        "agents": [],
        "dimensions": list(STANDARD_DIMENSIONS),
        "dimension_schema_version": "standard-six-v1",
    }


def build_runtime_profile_safe(agent_keys: List[str] | None = None) -> Dict[str, Any]:
    """全链路统一入口：返回一份必带精算师 persona 的 runtime_profile，永不抛异常。

    正常读取 persona/agent 文档；任何异常（文档缺失/解析失败）都回退到结构合法的最小 profile。
    这是「所有比赛都必须带精算师角色」的单一实现，供各预测入口与兜底逻辑复用。
    """
    try:
        profile = get_runtime_profile(agent_keys if agent_keys is not None else DEFAULT_PREDICTION_AGENT_ROLES)
        if isinstance(profile, dict) and isinstance(profile.get("persona"), dict):
            return profile
    except Exception:
        pass
    return _minimal_persona_profile(agent_keys)


def ensure_runtime_profile(
    result: Any,
    agent_keys: List[str] | None = None,
    *,
    preserve_keys: Dict[str, Any] | None = None,
) -> Any:
    """就地保证结果 dict 带一份结构合法、含精算师 persona 的 runtime_profile。

    - 若 result 已有结构完整（含 persona dict）的 runtime_profile，则原样保留，仅零回归补齐缺失键；
    - 否则用 build_runtime_profile_safe 生成并写入，同时保留调用方要求的标记键（如轻量 mode）；
    - result 不是 dict 时原样返回（防御）。
    这是全链路收口的兜底函数：任何预测入口在返回前调用它，即可确保「所有比赛都带精算师角色」。
    """
    if not isinstance(result, dict):
        return result
    existing = result.get("runtime_profile")
    has_persona = isinstance(existing, dict) and isinstance(existing.get("persona"), dict)
    if has_persona:
        # 已带 persona：仅补齐结构键，绝不覆盖既有内容（零回归）。
        existing.setdefault("agent_roles", list(agent_keys or DEFAULT_PREDICTION_AGENT_ROLES))
        existing.setdefault(
            "dimension_schema_version",
            existing["persona"].get("dimension_schema_version", "standard-six-v1"),
        )
        return result
    profile = build_runtime_profile_safe(agent_keys)
    # 保留调用方原 runtime_profile 里的标记键（如轻量链路的 mode），合并进新 profile。
    merged_marker: Dict[str, Any] = {}
    if isinstance(existing, dict):
        merged_marker.update({k: v for k, v in existing.items() if k not in profile})
    if preserve_keys:
        merged_marker.update(preserve_keys)
    if merged_marker:
        profile = {**merged_marker, **profile}
    result["runtime_profile"] = profile
    return result
