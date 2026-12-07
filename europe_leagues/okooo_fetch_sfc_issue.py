#!/usr/bin/env python3
"""模块说明：从澳客14场胜负彩专页抓取指定期次的固定场次与 MatchID。

Fetch the sporttery 14-match (胜负彩) fixture directly from okooo's dedicated
专页 `https://m.okooo.com/sfc/`.

设计动机 / Why this module exists
---------------------------------
旧链路先读体彩公告拿到"联赛名+对阵"，再用 `okooo_fetch_daily_schedule.py --league <联赛名>`
去澳客热门页点击导航。对没有 URL 映射的杯赛（如意大利杯），热门页文字兜底点击会
"乱跳"到美洲杯等其它赛事页，导致抓错场次。

本模块直接打开 14 场专页，专页每一行就是体彩官方钦定的固定场次，携带稳定 MatchID，
无需任何联赛名导航，从根本上杜绝乱跳。得到 MatchID 后，逐场用显式 MatchID 打开
`history.php?MatchID=...` 抓盘，完全绕开赛程定位。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List
from uuid import uuid4

from okooo_mobile_access import mobile_pool_summary, mobile_profile_metadata
from runtime.browser import resolve_chrome_path


SFC_URL = "https://m.okooo.com/sfc/"

# 专页每行结构（2026-09 实测）：
#   .clearfix.center.listItem
#     ├─ a.liansai            联赛名（英冠/意大利杯/西甲/法甲…）
#     ├─ a.datalink[href*=MatchID=]   "查数据" → 固定 MatchID
#     ├─ em.ctrl_homename     主队（展示名，可能截断为 3 字）
#     └─ em.ctrl_awayname     客队（展示名，可能截断为 3 字）
#   行文本形如："1 英冠 09-02 02:45 查数据 [23]普雷斯 VS 布里斯[12] 胜 2.74 平 3.36 负 2.49 态度"
_EXTRACT_JS = r"""
(() => {
  const compact = (t) => (t || "").replace(/\s+/g, " ").trim();
  const body = document.body ? document.body.innerText : "";
  const im = body.match(/第?(\d{5})期/);
  const tm = document.title.match(/(\d{5})期/);
  const issue = tm ? tm[1] : (im ? im[1] : "");
  const issue_conflict = !!(tm && im && tm[1] !== im[1]);
  const rows = [];
  document.querySelectorAll(".clearfix.center.listItem").forEach(it => {
    let mid = "";
    const a = it.querySelector("a[href*='MatchID='],a[href*='matchid=']");
    if (a) { const mm = (a.href || "").match(/MatchID=(\d+)/i); if (mm) mid = mm[1]; }
    if (!mid) return;
    const league = compact((it.querySelector(".liansai") || {}).innerText || "");
    const home = compact((it.querySelector(".ctrl_homename") || {}).innerText || "");
    const away = compact((it.querySelector(".ctrl_awayname") || {}).innerText || "");
    const full = compact(it.innerText || "");
    const slotM = full.match(/^(\d{1,2})\s/);
    const dateM = full.match(/(\d{1,2})-(\d{1,2})/);
    const timeM = full.match(/(\d{1,2}:\d{2})/);
    rows.push({
      slot: slotM ? parseInt(slotM[1], 10) : null,
      league_name: league,
      home_team: home,
      away_team: away,
      match_id: mid,
      md: dateM ? (String(dateM[1]).padStart(2, '0') + "-" + String(dateM[2]).padStart(2, '0')) : "",
      match_time: timeM ? timeM[1] : "",
      raw_text: full.slice(0, 160),
    });
  });
  rows.sort((a, b) => (a.slot || 99) - (b.slot || 99));
  const verification_required = rows.length === 0 && [
    "请进行验证", "请按住滑块", "拖动滑块", "滑动验证", "验证码", "访问被阻断",
    "HTTP ERROR 403", "HTTP ERROR 405", "HTTP ERROR 429"
  ].some(marker => body.includes(marker) || document.title.includes(marker));
  return JSON.stringify({ issue, issue_conflict, count: rows.length, rows, url: location.href,
    title: document.title, verification_required, body_excerpt: body.slice(0, 2000),
    observed_dom: rows.length === 0 ? document.documentElement.outerHTML : null });
})()
"""


def _record_sfc_failure(base_dir: str, expected_issue: str, data: Dict[str, Any],
                        access: Dict[str, Any], reason: str, *, attempt_count: int = 1) -> Path:
    """Keep current failure evidence separately; never replace the valid fixture cache."""
    from domain.prediction_evidence import BEIJING
    directory = Path(base_dir).resolve() / ".okooo-scraper/sfc/failures"
    directory.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(BEIJING)
    path = directory / f"{expected_issue or 'current'}_{stamp.strftime('%Y%m%d_%H%M%S')}_{uuid4().hex[:8]}.json"
    evidence = {
        "schema": "sfc_mobile_pool_failure_v1", "expected_issue": expected_issue,
        "captured_at": stamp.isoformat(), "error": reason, "source_access": access,
        "page": data, "attempt_count": attempt_count, "retry_after_verification": False,
        "observed_dom_sha256": hashlib.sha256(
            str(data.get("observed_dom") or "").encode()).hexdigest(),
    }
    path.write_text(json.dumps(evidence, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path


def _resolve_full_date(md: str, ref: datetime | None = None) -> str:
    """把专页里的 MM-DD 补成 YYYY-MM-DD。

    专页只显示月-日；用当前日期推断年份：先按当前年拼接，若结果早于参考日 60 天以上，
    视为跨年赛程加一年（覆盖 12 月底出票、次年 1 月开赛的情形）。
    """
    m = re.match(r"^(\d{1,2})-(\d{1,2})$", (md or "").strip())
    if not m:
        return ""
    ref = ref or datetime.now()
    month, day = int(m.group(1)), int(m.group(2))
    # Resolve the year with a leap-safe calendar anchor before validating the
    # final date. February 29 may be valid only in the upcoming year.
    try:
        anchor = datetime(2000, month, day)
        reference = ref.replace(tzinfo=None)
        try:
            current = datetime(reference.year, month, day)
        except ValueError:
            current = None
        difference = ((reference - current).days if current else
                      (datetime(2000, reference.month, reference.day) - anchor).days)
        year = reference.year + int(difference > 60)
        candidate = datetime(year, month, day)
    except ValueError:
        return ""
    return candidate.strftime("%Y-%m-%d")


def _sfc_cache_path(base_dir: str, issue: str) -> Path:
    return Path(base_dir).resolve() / ".okooo-scraper" / "sfc" / f"{issue or 'current'}.json"


def _load_cached_sfc_issue(base_dir: str, issue: str) -> Dict[str, Any] | None:
    normalized_issue = str(issue or "").strip()
    if not normalized_issue:
        return None
    cache_path = _sfc_cache_path(base_dir, normalized_issue)
    try:
        if not cache_path.exists():
            return None
        cached = json.loads(cache_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(cached, dict):
        return None
    matches = cached.get("matches") if isinstance(cached.get("matches"), list) else []
    if str(cached.get("issue") or "").strip() != normalized_issue or len(matches) != 14:
        return None
    cached = dict(cached)
    cached["cache_path"] = str(cache_path)
    return cached


def fetch_sfc_issue(
    *,
    base_dir: str,
    expected_issue: str = "",
    chrome_port: int = 9222,
    chrome_path: str = "",
    chrome_user_data_dir: str = "",
    save_cache: bool = True,
    allow_fixture_cache_fallback: bool = True,
) -> Dict[str, Any]:
    """打开 14 场专页，结构化返回当前期次与 14 场固定场次（含 MatchID）。

    指定期次使用官网 LotteryNo 导航，源页期号不一致时拒绝；
    正式强制刷新禁止使用固定场次缓存补位。
    """
    from okooo_save_snapshot import (
        LocalChromeSession, _ensure_local_chrome, _warm_up_session, WARM_LANDING_URL,
    )
    from runtime.okooo_access import (
        OkoooAccessBlocked, assert_okooo_access_allowed,
    )
    expected_issue = str(expected_issue or "").strip().replace("第", "").replace("期", "")
    if expected_issue and not re.fullmatch(r"\d{5}", expected_issue):
        raise ValueError("sfc_issue_invalid")
    source_url = SFC_URL + ("?LotteryNo=" + expected_issue if expected_issue else "")

    chrome_path = chrome_path or resolve_chrome_path()
    chrome_user_data_dir = chrome_user_data_dir or str(
        Path(base_dir).resolve() / ".okooo-scraper" / "chrome_profile"
    )

    access = {**mobile_pool_summary(), "driver": "local-chrome",
              "retry_after_verification": False}
    try:
        assert_okooo_access_allowed(base_dir)
    except OkoooAccessBlocked as exc:
        access["access_block"] = exc.state
        evidence = _record_sfc_failure(
            base_dir, expected_issue, {"url": source_url, "rows": []}, access,
            "sfc_access_site_cooldown", attempt_count=0)
        raise RuntimeError(f"sfc_access_site_cooldown: evidence={evidence}; {exc}") from exc
    chrome = _ensure_local_chrome(chrome_port, chrome_path, chrome_user_data_dir)
    session = LocalChromeSession(int(chrome["port"]), session_name="sfc_issue")
    session.access_base_dir = base_dir
    access["navigation_flow"] = [WARM_LANDING_URL, source_url]
    access["warm_up"] = {"status": "pending", "url": WARM_LANDING_URL}
    try:
        access["warm_up"] = _warm_up_session(session)
        session.open(source_url)
        access["mobile_profile"] = mobile_profile_metadata(getattr(session, "mobile_profile", None))
        time.sleep(2.5)
        for _ in range(3):
            session.eval_json("(()=>{window.scrollTo(0,document.body.scrollHeight);return JSON.stringify({ok:1});})()")
            time.sleep(0.8)
        session.eval_json("(()=>{window.scrollTo(0,0);return JSON.stringify({ok:1});})()")
        time.sleep(0.4)
        data = session.eval_json(_EXTRACT_JS)
    except OkoooAccessBlocked as exc:
        if access["warm_up"]["status"] == "pending":
            access["warm_up"]["status"] = "blocked"
        access["mobile_profile"] = mobile_profile_metadata(getattr(session, "mobile_profile", None))
        access["access_block"] = exc.state
        count = getattr(session, "access_request_count", 0)
        evidence = _record_sfc_failure(
            base_dir, expected_issue,
            {**(exc.state.get("details") or {}), "url": source_url, "rows": []},
            access, "sfc_access_verification_required",
            attempt_count=int(isinstance(count, int) and count > 0))
        raise RuntimeError(f"sfc_access_verification_required: evidence={evidence}; {exc}") from exc
    finally:
        session.close()

    issue = str(data.get("issue") or "").strip()
    if data.get("verification_required") is True:
        reason = "sfc_access_verification_required"
        # Extractor hints without transport/challenge proof stop this issue only.
        access["verification_scope"] = "issue"
        evidence = _record_sfc_failure(base_dir, expected_issue, data, access, reason)
        raise RuntimeError(f"{reason}: issue={expected_issue}, evidence={evidence}")
    if data.get("issue_conflict") or (expected_issue and issue and issue != expected_issue):
        reason = f"sfc_issue_identity_mismatch: expected={expected_issue}, actual={issue}"
        evidence = _record_sfc_failure(base_dir, expected_issue, data, access, reason)
        raise RuntimeError(f"{reason}, evidence={evidence}")
    raw_rows = data.get("rows") if isinstance(data.get("rows"), list) else []
    matches: List[Dict[str, Any]] = []
    for row in raw_rows:
        if not isinstance(row, dict):
            continue
        match_id = str(row.get("match_id") or "").strip()
        if not match_id:
            continue
        matches.append(
            {
                "issue": issue,
                "slot": row.get("slot"),
                "league_name": str(row.get("league_name") or "").strip(),
                "home_team": str(row.get("home_team") or "").strip(),
                "away_team": str(row.get("away_team") or "").strip(),
                "match_id": match_id,
                "match_date": _resolve_full_date(str(row.get("md") or "")),
                "match_time": str(row.get("match_time") or "").strip(),
                "raw_text": str(row.get("raw_text") or "").strip(),
            }
        )

    warnings: List[str] = []
    if len(matches) != 14:
        reason = f"sfc_live_fixture_table_incomplete: issue={issue}, count={len(matches)}"
        evidence = _record_sfc_failure(base_dir, expected_issue, data, access, reason)
        warnings.append(f"专页解析到 {len(matches)} 场（预期 14），请检查专页是否已出票或结构变更。")
        cached = _load_cached_sfc_issue(base_dir, expected_issue) if allow_fixture_cache_fallback else None
        if cached is not None:
            cached_warnings = list(cached.get("warnings") or [])
            cached_warnings.extend(warnings)
            cached_warnings.append(
                "实时14场专页本次未解析出完整场次，已复用指定期固定场次/MatchID缓存；逐场盘口仍会按正式预测参数重新抓取。"
            )
            cached["warnings"] = cached_warnings
            cached["fixture_cache_fallback"] = True
            cached["failed_refresh_evidence"] = str(evidence)
            return cached
        raise RuntimeError(f"{reason}, evidence={evidence}")
    if (not re.fullmatch(r"\d{5}", issue)
            or {m["slot"] for m in matches} != set(range(1, 15))
            or len({m["match_id"] for m in matches}) != 14):
        raise RuntimeError("sfc_live_fixture_identity_invalid")

    result = {
        "issue": issue,
        "source_url": source_url,
        "match_count": len(matches),
        "matches": matches,
        "warnings": warnings,
        "fetched_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "source_access": access,
    }
    if save_cache:
        cache_path = _sfc_cache_path(base_dir, issue or expected_issue or "current")
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        cache_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        result["cache_path"] = str(cache_path)
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description="抓取澳客14场胜负彩专页固定场次与 MatchID")
    parser.add_argument("--base-dir", default=str(Path(__file__).resolve().parent))
    parser.add_argument("--issue", default="", help="指定期次（官网LotteryNo导航，严格核对期号）")
    parser.add_argument("--chrome-port", type=int, default=9222)
    parser.add_argument("--chrome-path", default=resolve_chrome_path())
    parser.add_argument("--chrome-user-data-dir", default="")
    parser.add_argument("--json", action="store_true", help="以 JSON 输出完整结果")
    args = parser.parse_args()

    result = fetch_sfc_issue(
        base_dir=args.base_dir,
        expected_issue=args.issue,
        chrome_port=args.chrome_port,
        chrome_path=args.chrome_path,
        chrome_user_data_dir=args.chrome_user_data_dir,
    )
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return
    print(f"期次: {result['issue']}  场次: {result['match_count']}  来源: {result['source_url']}")
    for w in result.get("warnings") or []:
        print(f"  [warn] {w}")
    for m in result["matches"]:
        print(
            f"  [{m['slot']:>2}] {m['league_name']:<6} {m['match_date']} {m['match_time']}  "
            f"{m['home_team']} vs {m['away_team']}  mid={m['match_id']}"
        )
    if result.get("cache_path"):
        print(f"缓存: {result['cache_path']}")


if __name__ == "__main__":
    main()
