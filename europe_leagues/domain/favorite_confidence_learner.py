"""热门数据置信度系数：赛果回填后按逐日扩展窗口重算。

先验 = 2025-26 五联赛 1175 场残差充分统计量（全部早于 2026-27，作伪样本）；
增量 = config 种子（2026-27 已认证研究样本 258 场）+ 归档里已认证赛前冻结三盘、
已回填赛果的五联赛场次（同 MatchID 以归档为准；逐场残差写入 runtime）。
取系数时只累加 match_date 早于目标比赛北京日期的行，同日及之后一律排除。
"""

from __future__ import annotations

import fcntl
import hashlib
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, Optional

from storage._jsonio import atomic_write_json, safe_read_json

ROWS_FILE = 'favorite_confidence_rows.json'
SEED_FILE = Path(__file__).resolve().parent.parent / 'config' / 'favorite_confidence_seed_2026.json'
SCHEMA_VERSION = 1
SHRINK_K = 150
FIVE_LEAGUES = ('premier_league', 'la_liga', 'serie_a', 'bundesliga', 'ligue_1')
# 2025-26 先验（截至 2026-05-25）：[样本数, Σ(热门实际胜-热门终赔隐含)]
PRIOR_CUTOFF = '2026-05-25'
PRIOR_STATS = {
    'all': [1175, 44.1343],
    'euro': {'down': [487, 30.5137], 'flat': [76, 1.3380], 'up': [612, 12.2827]},
    'line': {'deepen': [257, 1.5204], 'flat': [686, 42.2630], 'shallow': [232, 0.3509]},
}
BEIJING = timezone(timedelta(hours=8))


def movement_buckets(review: Dict[str, Any], favorite: str, abs_line: float):
    """欧赔热门隐含初→终 与 亚盘让球深度(|终|-|初|) 两个分桶；缺数据返回 None。"""
    fav_delta = ((review.get('euro') or {}).get('implied_delta') or {}).get(favorite)
    initial_line = ((review.get('asian') or {}).get('initial') or {}).get('handicap_value')
    euro_move = line_move = None
    if fav_delta is not None:
        euro_move = 'down' if float(fav_delta) < -0.003 else 'up' if float(fav_delta) > 0.003 else 'flat'
    if initial_line is not None:
        depth_move = abs_line - abs(float(initial_line))
        line_move = 'deepen' if depth_move >= 0.2 else 'shallow' if depth_move <= -0.2 else 'flat'
    return euro_move, line_move


def fit_coefficients(rows=(), *, before_date: Optional[str] = None) -> Dict[str, Any]:
    """先验 + before_date 之前的增量行，残差收缩：桶系数 = Σ(r-g)/(n+K)。"""
    stats = json.loads(json.dumps(PRIOR_STATS))
    used = 0
    for row in rows:
        if before_date and str(row.get('match_date') or '') >= str(before_date)[:10]:
            continue
        residual = float(row['residual'])
        stats['all'][0] += 1
        stats['all'][1] += residual
        for axis in ('euro', 'line'):
            bucket = stats[axis].get(row.get(axis))
            if bucket is not None:
                bucket[0] += 1
                bucket[1] += residual
        used += 1
    base = stats['all'][1] / stats['all'][0]
    shrink = {axis: {key: round((s - n * base) / (n + SHRINK_K), 4) for key, (n, s) in stats[axis].items()}
              for axis in ('euro', 'line')}
    return {'base': round(base, 4), 'euro': shrink['euro'], 'line': shrink['line'],
            'source': 'walk_forward' if used else 'prior', 'prior_samples': PRIOR_STATS['all'][0],
            'walk_forward_samples': used, 'before_date': before_date}


def _seed_rows():
    """2026-27 已认证研究样本（归档同 MatchID 行优先）。"""
    payload = safe_read_json(SEED_FILE, {})
    return list(payload.get('rows') or []) if isinstance(payload, dict) else []


def _rows_path(paths: Any) -> Path:
    return Path(paths.runtime_file(ROWS_FILE))


def coefficients_for(match_date: Optional[str], paths: Any = None) -> Dict[str, Any]:
    """目标比赛用的系数：只用 match_date 之前已回填的行；行文件缺失时退回先验。"""
    try:
        if paths is None:
            from runtime.paths import get_default_paths
            paths = get_default_paths()
        payload = safe_read_json(_rows_path(paths), {})
    except Exception:
        payload = {}
    rows = payload.get('rows') if isinstance(payload, dict) and payload.get('schema_version') == SCHEMA_VERSION else None
    if rows is None:
        rows = _seed_rows()
    if not match_date:
        rows = []
    return fit_coefficients(rows or [], before_date=match_date)


def refresh_favorite_confidence_rows(paths: Any, *, today: Optional[str] = None) -> Dict[str, Any]:
    """赛果回填后重建逐场残差行（按归档 sha256 缓存，原子写入）。"""
    from storage.frozen_inputs import read_bytes, snapshot_state
    output_path = _rows_path(paths)
    if snapshot_state() is not None:
        return {'refreshed': False, 'reason': 'frozen_snapshot_read_only'}
    archive_path = Path(paths.runtime_file('prediction_archive.json'))
    archive_bytes = read_bytes(archive_path) if archive_path.exists() else b'{}'
    archive_hash = hashlib.sha256(archive_bytes).hexdigest()
    cutoff = (datetime.strptime(today, '%Y-%m-%d') if today else datetime.now(BEIJING)).date() + timedelta(days=1)

    def _cached():
        payload = safe_read_json(output_path, {})
        if (isinstance(payload, dict) and payload.get('schema_version') == SCHEMA_VERSION
                and payload.get('archive_hash') == archive_hash and payload.get('cutoff') == cutoff.isoformat()):
            return payload
        return None

    output_path.parent.mkdir(parents=True, exist_ok=True)
    lock_path = output_path.with_suffix(output_path.suffix + '.lock')
    with lock_path.open('a+', encoding='utf-8') as lock_file:
        fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX)
        try:
            cached = _cached()
            if cached is None:
                cached = _rebuild(archive_bytes, archive_hash, cutoff.isoformat())
                atomic_write_json(output_path, cached)
                refreshed = True
            else:
                refreshed = False
        finally:
            fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)
    latest = fit_coefficients(cached['rows'], before_date=cutoff.isoformat())
    return {'refreshed': refreshed, 'path': str(output_path), 'rows': len(cached['rows']),
            'exclusions': cached.get('exclusions', {}), 'coefficients': latest}


def _rebuild(archive_bytes: bytes, archive_hash: str, cutoff: str) -> Dict[str, Any]:
    from collections import Counter
    from domain.market_review import build_market_review_snapshot
    from domain.prediction_evidence import certified_evaluation_entries

    try:
        archive = json.loads(archive_bytes)
    except (ValueError, UnicodeDecodeError):
        archive = {}
    selected, excluded = certified_evaluation_entries(archive if isinstance(archive, dict) else {}, before_date=cutoff)
    exclusions = Counter()
    rows = []
    for entry, version in selected:
        match_date = str(entry.get('match_date') or '')[:10]
        if entry.get('league') not in FIVE_LEAGUES:
            exclusions['other_league'] += 1
            continue
        if match_date <= PRIOR_CUTOFF:
            exclusions['inside_prior_window'] += 1
            continue
        review = build_market_review_snapshot({'market_snapshot': version.get('market_snapshot')})
        implied = (review.get('euro') or {}).get('implied_final') or {} if review.get('available') else {}
        line = ((review.get('asian') or {}).get('final') or {}).get('handicap_value') if review.get('available') else None
        probs = {k: implied.get(k) for k in ('home', 'draw', 'away') if implied.get(k) is not None}
        if len(probs) < 3 or line is None:
            exclusions['market_review_unavailable'] += 1
            continue
        favorite = max(probs, key=probs.get)
        euro_move, line_move = movement_buckets(review, favorite, abs(float(line)))
        rows.append({'match_date': match_date, 'league': entry.get('league'),
                     'match_id': entry.get('external_match_id') or entry.get('match_id'),
                     'favorite': favorite, 'favorite_prob': probs[favorite],
                     'residual': round((entry.get('actual_winner') == favorite) - probs[favorite], 4),
                     'euro': euro_move, 'line': line_move})
    seen = {(row['league'], str(row['match_id'])) for row in rows}
    for row in _seed_rows():
        if row['match_date'] < cutoff and (row['league'], str(row['match_id'])) not in seen:
            rows.append(row)
    rows.sort(key=lambda row: (row['match_date'], str(row['match_id'])))
    return {'schema_version': SCHEMA_VERSION, 'archive_hash': archive_hash, 'cutoff': cutoff,
            'updated_at': datetime.now(BEIJING).isoformat(), 'rows': rows,
            'exclusions': {**dict(excluded), **dict(exclusions)}}
