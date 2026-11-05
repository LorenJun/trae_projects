"""模块说明：统一管理运行时目录、快照、归档与 MEMORY 文件路径。"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Optional, Union


PathLike = Union[str, Path]

# 五大联赛默认赛季。可用环境变量 SEASON 覆盖（如回测历史赛季时 SEASON=2025-26）。
DEFAULT_SEASON = '2026-27'

# 特定联赛/赛事使用固定文件名，不随 SEASON 切换（如世界杯）。
TEAMS_FILENAME_BY_LEAGUE = {
    'world_cup': 'teams_2026.md',
}


def current_season() -> str:
    """返回当前生效赛季：优先环境变量 SEASON，否则用 DEFAULT_SEASON。"""
    return (os.environ.get('SEASON') or '').strip() or DEFAULT_SEASON


def previous_season(season: Optional[str] = None) -> Optional[str]:
    """由赛季串（形如 '2026-27'）推导上一个赛季（'2025-26'）。

    赛季初当前赛季 teams md 已完赛极少，跨赛季回溯近期战绩需要上赛季文件名。
    仅支持标准 '{起始年}-{结束年后两位}' 格式；无法解析时返回 None（调用方回退当前赛季）。
    """
    season = (season or current_season()).strip()
    m = re.match(r'^(\d{4})-(\d{2})$', season)
    if not m:
        return None
    start = int(m.group(1))
    prev_start = start - 1
    prev_end = (prev_start + 1) % 100
    return f'{prev_start}-{prev_end:02d}'


@dataclass(frozen=True)
class EuropeLeaguesPaths:
    base_dir: Path
    project_root: Path

    @classmethod
    def from_base_dir(cls, base_dir: Optional[PathLike] = None) -> "EuropeLeaguesPaths":
        resolved_base = Path(base_dir).resolve() if base_dir else Path(__file__).resolve().parents[1]
        return cls(base_dir=resolved_base, project_root=resolved_base.parent)

    @property
    def runtime_dir(self) -> Path:
        return self.base_dir / '.okooo-scraper' / 'runtime'

    @property
    def snapshots_dir(self) -> Path:
        return self.base_dir / '.okooo-scraper' / 'snapshots'

    @property
    def schedules_dir(self) -> Path:
        return self.base_dir / '.okooo-scraper' / 'schedules'

    @property
    def alias_map_path(self) -> Path:
        return self.base_dir / 'okooo_team_aliases.json'

    @property
    def memory_file(self) -> Path:
        return self.project_root / 'MEMORY.md'

    def ensure_runtime_dir(self) -> Path:
        self.runtime_dir.mkdir(parents=True, exist_ok=True)
        return self.runtime_dir

    def teams_file(self, league_code: str) -> Path:
        from storage.frozen_inputs import exists
        # 世界杯等固定赛事用专属文件名；其余联赛按当前赛季拼接 teams_{SEASON}.md。
        fixed = TEAMS_FILENAME_BY_LEAGUE.get(league_code)
        if fixed:
            return self.base_dir / league_code / fixed
        season_path = self.base_dir / league_code / f'teams_{current_season()}.md'
        # 安全回退：目标赛季文件缺失但历史赛季存在时，回退到 2025-26，避免读到空路径。
        if not exists(season_path):
            legacy = self.base_dir / league_code / 'teams_2025-26.md'
            if exists(legacy):
                return legacy
        return season_path

    def teams_file_for_season(self, league_code: str, season: str) -> Optional[Path]:
        """返回指定赛季的 teams md 路径（存在才返回）；固定文件名赛事无历史赛季概念返回 None。

        用于跨赛季回溯：赛季初当前赛季已完赛过少时，读取上赛季文件补足近期战绩。
        """
        if league_code in TEAMS_FILENAME_BY_LEAGUE or not season:
            return None
        path = self.base_dir / league_code / f'teams_{season}.md'
        from storage.frozen_inputs import exists
        return path if exists(path) else None

    def runtime_file(self, filename: str) -> Path:
        self.ensure_runtime_dir()
        return self.runtime_dir / filename

    def snapshot_dir(self, league_code: Optional[str] = None) -> Path:
        base = self.snapshots_dir
        if league_code:
            return base / league_code
        return base


def get_default_paths(base_dir: Optional[PathLike] = None) -> EuropeLeaguesPaths:
    return EuropeLeaguesPaths.from_base_dir(base_dir)
