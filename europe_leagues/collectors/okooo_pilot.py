"""Single-market pilot capture; reuse native parsers and owned Chrome resources."""
from copy import deepcopy
from datetime import datetime, timezone
import json
from pathlib import Path
from uuid import uuid4

from domain.market_quality import market_access_requires_verification
from runtime.browser import resolve_chrome_path


def capture_market(base_dir, snapshot, market, *, check_deadline):
    """One navigation/parse attempt, no whole-bundle or verification reentry."""
    import okooo_save_snapshot as browser
    from domain.evidence_records import record_market_capture
    from collectors.okooo import extract_current_odds

    if market not in ("欧赔", "亚值", "大小球"):
        raise ValueError("pilot_unknown_market")
    mid = str(snapshot.get("match_id") or "")
    if not mid.isdigit() or snapshot.get("identity_verified") is not True:
        raise ValueError("pilot_missing_verified_identity")
    root = Path(base_dir)/".okooo-scraper/runtime/prematch_pilot"/uuid4().hex
    root.mkdir(parents=True, exist_ok=True)
    payload = {k: deepcopy(snapshot.get(k)) for k in (
        "match_id", "match_date", "home_team", "away_team", "identity_verified",
        "identity_source", "identity_proof", "league_code", "schedule")}
    path = root/"capture.json"
    check_deadline()
    with browser.local_chrome_batch():
        meta = browser._ensure_local_chrome(0, resolve_chrome_path(), "")
        session = browser.LocalChromeSession(meta["port"], session_name="pilot_"+uuid4().hex)
        session.access_base_dir = str(base_dir)
        session.check_deadline = check_deadline
        try:
            hub = "https://m.okooo.com/match/history.php?MatchID="+mid
            browser._open_ready(session, hub, settle_seconds=browser.HUB_NAV_SETTLE_SECONDS)
            check_deadline()
            if browser._page_blocked_now(session):
                raise ValueError("pilot_market_access_verification_required")
            labels = ["欧值", "欧指", "欧赔"] if market == "欧赔" else ["亚指", "亚盘", "亚值"]
            browser._click_visible_text(session, labels, settle_seconds=browser.HUB_NAV_SETTLE_SECONDS)
            check_deadline()
            if browser._page_blocked_now(session):
                raise ValueError("pilot_market_access_verification_required")
            if market == "大小球":
                browser._click_visible_text(session, ["大小球", "大/小", "总进球"],
                                            settle_seconds=browser.CLICK_SETTLE_SECONDS)
            elif market == "亚值":
                browser._expand_asian_company_view(session, dwell=browser.MARKET_PARSE_DWELL_SECONDS)
            check_deadline()
            if browser._page_blocked_now(session):
                raise ValueError("pilot_market_access_verification_required")
            parser = {"欧赔": browser._parse_europe_on_current_page,
                      "亚值": browser._parse_asian_on_current_page,
                      "大小球": browser._parse_totals_on_current_page}[market]
            block = parser(session)
            block["current_quote_document"] = browser._capture_current_quote_on_current_page(session, market)
            payload[market] = block
            if market_access_requires_verification(block):
                raise ValueError("pilot_market_access_verification_required")
            check_deadline()
        except Exception as exc:
            payload["capture_error"] = str(exc)
            check_deadline()
            if isinstance(exc, (ValueError, OSError, RuntimeError)):
                raise
            raise RuntimeError(str(exc)) from exc
        finally:
            # Capture time is observed here, never copied from the decision or kickoff.
            payload["captured_at"] = datetime.now(timezone.utc).isoformat()
            path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
            session.close()
    payload["evidence_record"] = record_market_capture(base_dir, payload, raw_uri=path)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return extract_current_odds(payload), str(path)
