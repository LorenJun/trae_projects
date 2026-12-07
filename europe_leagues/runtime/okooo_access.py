from __future__ import annotations

import json
import time
import re
import math
import os
from contextlib import contextmanager
from uuid import uuid4
from pathlib import Path
from typing import Any, Dict, Tuple
from storage._jsonio import atomic_write_json, json_transaction


_TEXT_MARKERS = (
    "访问被阻断",
    "安全威胁",
    "您的访问被阻断",
    "sorry, your request has been blocked",
    "<title>405</title>",
    "请进行验证",
    "滑动到最右边",
    "拖动滑块",
    "请按住滑块",
    "验证码",
)

_HTML_MARKERS = (
    "captcha",
    "verify",
    "verification",
    "slider",
    "geetest",
    "aliyun",
    "nc_",
    "vcode",
)

_BREAKER_TTL_SECONDS = 600
_THROTTLE_MIN_INTERVAL_SECONDS = 1.0
_BREAKER_FILE_NAME = "okooo_verification_breaker.json"
_THROTTLE_FILE_NAME = "okooo_market_throttle.json"
_SITE_BREAKER_KEY = "__site__::m.okooo.com"


class OkoooAccessBlocked(RuntimeError):
    """A local pause caused by observed denial, never proof of an IP ban."""
    def __init__(self, state: Dict[str, Any]):
        self.state = state
        super().__init__(
            f"okooo_site_access_blocked: reason={state.get('reason')}, "
            f"retry_at={state.get('expires_at')}; verification_required"
        )


def _positive_setting(name: str, default: float) -> float:
    value = float(os.environ.get(name, str(default)))
    if not math.isfinite(value) or value <= 0:
        raise ValueError(f"{name} must be finite and positive")
    return value


def _runtime_dir(base_dir: str) -> Path:
    return Path(base_dir).resolve() / ".okooo-scraper" / "runtime"


def _runtime_file(base_dir: str, name: str) -> Path:
    path = _runtime_dir(base_dir) / name
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def _load_runtime_json(path: Path) -> Dict[str, Any]:
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise RuntimeError(f"okooo_access_state_invalid: {path}") from exc
    if not isinstance(payload, dict):
        raise RuntimeError(f"okooo_access_state_invalid: {path}")
    return payload


def _save_runtime_json(path: Path, payload: Dict[str, Any]) -> None:
    try:
        atomic_write_json(path, payload)
    except OSError as exc:
        raise RuntimeError(f"okooo_access_state_write_failed: {path}") from exc


def _breaker_key(match_id: str, market_family: str) -> str:
    return f"{str(match_id or '').strip()}::{str(market_family or '').strip()}"


def read_okooo_verification_breaker(base_dir: str, match_id: str, market_family: str) -> Dict[str, Any]:
    key = _breaker_key(match_id, market_family)
    path = _runtime_file(base_dir, _BREAKER_FILE_NAME)
    with json_transaction(path):
        payload = _load_runtime_json(path)
        item = payload.get(key)
        if not isinstance(item, dict):
            return {"open": False}
        expires_at = float(item.get("expires_at") or 0.0)
        if expires_at <= time.time():
            return {"open": False}
        return {**item, "open": True}


def read_okooo_site_breaker(base_dir: str) -> Dict[str, Any]:
    return read_okooo_verification_breaker(base_dir, "__site__", "m.okooo.com")


def assert_okooo_access_allowed(base_dir: str) -> None:
    state = read_okooo_site_breaker(base_dir)
    if state.get("open"):
        raise OkoooAccessBlocked(state)


def prune_expired_okooo_breakers(base_dir: str, match_ids: list[str]) -> int:
    """Legacy batches may prune expired match entries, never active/site pauses."""
    path = _runtime_file(base_dir, _BREAKER_FILE_NAME)
    with json_transaction(path):
        payload = _load_runtime_json(path)
        wanted = set(map(str, match_ids))
        now = time.time()
        expired = [key for key, item in payload.items()
                   if key != _SITE_BREAKER_KEY and key.split("::", 1)[0] in wanted
                   and isinstance(item, dict) and float(item.get("expires_at") or 0) <= now]
        for key in expired:
            payload.pop(key)
        if expired:
            _save_runtime_json(path, payload)
        return len(expired)


def open_okooo_site_breaker(base_dir: str, *, reason: str,
                            details: Dict[str, Any] | None = None) -> Dict[str, Any]:
    """Pause all local collection entrances after an actual denial/challenge."""
    path = _runtime_file(base_dir, _BREAKER_FILE_NAME)
    with json_transaction(path):
        payload = _load_runtime_json(path)
        now = time.time()
        previous = payload.get(_SITE_BREAKER_KEY) or {}
        expires_at = max(now + _positive_setting("OKOOO_ACCESS_COOLDOWN_SECONDS", 1800),
                         float(previous.get("expires_at") or 0))
        item = {"match_id": "__site__", "market_family": "m.okooo.com",
                "scope": "site", "opened_at": now, "expires_at": expires_at,
                "reason": reason, "details": details or {}}
        payload[_SITE_BREAKER_KEY] = item
        _save_runtime_json(path, payload)
        return {**item, "open": True}


def open_okooo_verification_breaker(base_dir: str, match_id: str, market_family: str, *, ttl_seconds: int = _BREAKER_TTL_SECONDS, details: Dict[str, Any] | None = None) -> Dict[str, Any]:
    """Pause one match/market when evidence comes from extractor diagnostics."""
    key = _breaker_key(match_id, market_family)
    path = _runtime_file(base_dir, _BREAKER_FILE_NAME)
    with json_transaction(path):
        payload = _load_runtime_json(path)
        now = time.time()
        item = {
            "scope": "match_market",
            "match_id": str(match_id or "").strip(),
            "market_family": str(market_family or "").strip(),
            "opened_at": now,
            "expires_at": now + max(1, int(ttl_seconds)),
        }
        if isinstance(details, dict):
            item["details"] = details
        payload[key] = item
        _save_runtime_json(path, payload)
        return item


def is_okooo_document_challenge(title: str, body: str, *, challenge_control: bool = False) -> bool:
    """Portal text can mention verification; require a denial title or an actual control."""
    title = re.sub(r"\s+", " ", str(title or "")).strip()
    body = re.sub(r"\s+", " ", str(body or "")).strip()
    if re.fullmatch(r"(?:HTTP ERROR )?(?:403|405|429)", title, re.IGNORECASE):
        return True
    if re.match(r"^(?:您的)?访问被阻断(?:[。！!：:\s]|$)", body):
        return True
    return bool(challenge_control and any(marker in body for marker in (
        "请进行验证", "请按住滑块", "拖动滑块", "滑动验证", "滑动到最右边")))


def _live_priority_sessions(payload, now):
    live = {}
    for key, item in payload.get("priority_sessions", {}).items():
        if float(item.get("expires_at", 0)) <= now:
            continue
        try:
            os.kill(int(item["pid"]), 0)
        except (ProcessLookupError, ValueError, KeyError):
            continue
        except PermissionError:
            pass
        live[key] = item
    return live


@contextmanager
def prematch_access_priority(base_dir, *, seconds):
    """Bounded parent lease lets prematch children take the next shared slot."""
    path = _runtime_file(base_dir, _THROTTLE_FILE_NAME)
    key = uuid4().hex
    with json_transaction(path):
        payload = _load_runtime_json(path)
        sessions = _live_priority_sessions(payload, time.time())
        sessions[key] = {"pid": os.getpid(), "expires_at": time.time() + max(1, seconds)}
        payload["priority_sessions"] = sessions
        _save_runtime_json(path, payload)
    try:
        yield
    finally:
        with json_transaction(path):
            payload = _load_runtime_json(path)
            payload.setdefault("priority_sessions", {}).pop(key, None)
            _save_runtime_json(path, payload)


def wait_for_okooo_market_slot(base_dir: str, *, min_interval_seconds: float = _THROTTLE_MIN_INTERVAL_SECONDS,
                               check_deadline=None) -> float:
    path = _runtime_file(base_dir, _THROTTLE_FILE_NAME)
    interval = max(float(min_interval_seconds),
                   _positive_setting("OKOOO_SHARED_MIN_REQUEST_INTERVAL", 8.0))
    if not math.isfinite(interval):
        raise ValueError("okooo access interval must be finite")
    waited = 0.0
    started = time.monotonic()
    deadline = float(os.environ.get("PREDICT_DEADLINE_MONOTONIC", started + 900))
    while True:
        remaining = check_deadline() if check_deadline else None
        assert_okooo_access_allowed(base_dir)
        if time.monotonic() >= deadline:
            raise TimeoutError("okooo_market_slot_deadline_exceeded")
        with json_transaction(path):
            payload = _load_runtime_json(path)
            now = time.time()
            last = float(payload.get("last_access_at") or 0.0)
            if not math.isfinite(last) or last > now + 60:
                raise RuntimeError(f"okooo_access_state_invalid: {path}")
            sessions = _live_priority_sessions(payload, now)
            priority_wait = bool(sessions) and os.environ.get("PREDICT_TASK_PRIORITY") != "prematch"
            delay = max(0.0, interval - (now - last)) if last else 0.0
            if not delay and not priority_wait:
                assert_okooo_access_allowed(base_dir)
                payload.update(last_access_at=now, minimum_interval_seconds=interval,
                               priority_sessions=sessions)
                _save_runtime_json(path, payload)
                return waited
        # Never sleep with the shared JSON lock held; urgent callers can register.
        pause = min(1.0, max(0.05, delay), max(0.001, deadline - time.monotonic()))
        if remaining is not None:
            if remaining <= 0:
                raise TimeoutError("okooo_market_slot_deadline_exceeded")
            pause = min(pause, remaining)
        time.sleep(pause)
        waited += pause


def is_okooo_blocked_text(text: str) -> bool:
    raw = str(text or "")
    lowered = raw.lower()
    compact = re.sub(r"\s+", "", lowered)
    if any(marker in raw for marker in _TEXT_MARKERS[:5]):
        return True
    if any(marker in compact for marker in ("请进行验证", "滑动到最右边", "拖动滑块", "请按住滑块", "验证码")):
        return True
    if any(marker in lowered for marker in _TEXT_MARKERS[5:]):
        return True
    if "<canvas" in lowered and any(marker in lowered for marker in _HTML_MARKERS):
        return True
    if "<iframe" in lowered and any(marker in lowered for marker in _HTML_MARKERS):
        return True
    if "<img" in lowered and any(marker in lowered for marker in _HTML_MARKERS):
        return True
    if re.search(r"<img[^>]+(?:width|height)\s*=\s*['\"]?(?:2\d\d|[3-9]\d\d)", lowered):
        if any(marker in lowered for marker in _HTML_MARKERS):
            return True
    if re.search(r"style\s*=\s*['\"][^'\"]*(?:width|height)\s*:\s*(?:2\d\d|[3-9]\d\d)px", lowered):
        if any(marker in lowered for marker in _HTML_MARKERS):
            return True
    return False
