#!/usr/bin/env python3
"""飞书网页截图发送器。

把本地生成的预测网页（每日卡片页 <date>_predictions.html）用无头 Chromium 截成
整页 PNG，上传飞书拿 image_key，再通过自定义机器人 webhook 发 msg_type=image 消息。

为什么需要 App 凭证：
    飞书自定义机器人 webhook 只能发送文本/富文本/交互卡片/图片消息，其中「图片消息」
    必须携带 image_key；而 image_key 只能通过 `im/v1/images` 上传接口获取，该接口要求
    tenant_access_token（由 app_id/app_secret 换取）。webhook 本身不携带任何凭证，
    因此发图必须额外配置一个飞书自建应用的 app_id/app_secret，并开通「上传图片」权限。

凭证来源（按优先级，均为环境变量）：
    FEISHU_APP_ID / FEISHU_APP_SECRET
    可选 FEISHU_OPEN_BASE（默认 https://open.larkoffice.com，与 webhook 域名保持一致）。
    未配置凭证时，send_html_screenshot 返回 (False, "missing_credentials")，
    调用方可据此优雅降级（例如仍发文本卡片）。

依赖：playwright（已随项目 .venv 安装，chromium 已下载）。
"""

from __future__ import annotations

import os
import tempfile
import time
from pathlib import Path
from typing import Optional, Tuple

import requests

DEFAULT_OPEN_BASE = "https://open.larkoffice.com"

# tenant_access_token 进程内缓存（(token, 过期时刻)），避免每次发图都换 token。
_TOKEN_CACHE: dict[str, Tuple[str, float]] = {}


def _open_base() -> str:
    return (os.environ.get("FEISHU_OPEN_BASE") or DEFAULT_OPEN_BASE).rstrip("/")


def get_tenant_access_token(app_id: str, app_secret: str) -> Optional[str]:
    """用 app_id/app_secret 换 tenant_access_token（带进程内缓存与提前过期）。"""
    cache_key = f"{_open_base()}::{app_id}"
    cached = _TOKEN_CACHE.get(cache_key)
    if cached and cached[1] > time.time():
        return cached[0]
    url = f"{_open_base()}/open-apis/auth/v3/tenant_access_token/internal"
    try:
        resp = requests.post(
            url,
            json={"app_id": app_id, "app_secret": app_secret},
            timeout=15,
        )
        resp.raise_for_status()
        payload = resp.json()
    except Exception as exc:  # noqa: BLE001
        print(f"❌ 获取 tenant_access_token 异常: {type(exc).__name__}")
        return None
    if payload.get("code") != 0:
        print("❌ 获取 tenant_access_token 失败")
        return None
    token = payload.get("tenant_access_token")
    expire = float(payload.get("expire") or 7200)
    # 提前 5 分钟过期，避免边界失效。
    _TOKEN_CACHE[cache_key] = (token, time.time() + max(60.0, expire - 300))
    return token


def screenshot_html(html_path: str | Path, png_path: str | Path,
                    *, width: int = 1000, timeout_ms: int = 60000) -> bool:
    """用无头 Chromium 把本地 HTML 渲染成整页 PNG。成功返回 True。"""
    html_path = Path(html_path).resolve()
    png_path = Path(png_path)
    if not html_path.exists():
        print(f"❌ 截图失败：HTML 不存在 {html_path}")
        return False
    try:
        from playwright.sync_api import sync_playwright
    except Exception as exc:  # noqa: BLE001
        print(f"❌ 截图失败：playwright 不可用 -> {exc}")
        return False

    png_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(args=["--no-sandbox", "--disable-dev-shm-usage"])
            page = browser.new_page(viewport={"width": width, "height": 1400},
                                    device_scale_factor=2)
            page.goto(html_path.as_uri(), wait_until="networkidle", timeout=timeout_ms)
            page.screenshot(path=str(png_path), full_page=True)
            browser.close()
        return png_path.exists() and png_path.stat().st_size > 0
    except Exception as exc:  # noqa: BLE001
        print(f"❌ 截图渲染异常: {exc}")
        return False


def upload_image(png_path: str | Path, token: str) -> Optional[str]:
    """上传 PNG 到飞书，返回 image_key。"""
    png_path = Path(png_path)
    url = f"{_open_base()}/open-apis/im/v1/images"
    try:
        with png_path.open("rb") as fh:
            resp = requests.post(
                url,
                headers={"Authorization": f"Bearer {token}"},
                data={"image_type": "message"},
                files={"image": (png_path.name, fh, "image/png")},
                timeout=30,
            )
        resp.raise_for_status()
        payload = resp.json()
    except Exception as exc:  # noqa: BLE001
        print(f"❌ 上传图片异常: {type(exc).__name__}")
        return None
    if payload.get("code") != 0:
        print("❌ 上传图片失败")
        return None
    return (payload.get("data") or {}).get("image_key")


def send_image_message(webhook: str, image_key: str) -> bool:
    """通过自定义机器人 webhook 发送图片消息。"""
    try:
        resp = requests.post(
            webhook,
            json={"msg_type": "image", "content": {"image_key": image_key}},
            headers={"Content-Type": "application/json"},
            timeout=30,
        )
        resp.raise_for_status()
        payload = resp.json()
    except Exception as exc:  # noqa: BLE001
        print(f"❌ 发送图片消息异常: {type(exc).__name__}")
        return False
    if payload.get("code") == 0:
        print("✅ 网页截图已发送")
        return True
    print("❌ 发送图片消息失败")
    return False


def send_html_screenshot(html_path: str | Path, webhook: str,
                         *, app_id: Optional[str] = None,
                         app_secret: Optional[str] = None,
                         width: int = 1000, publication_guard=None,
                         message_sender=None) -> Tuple[bool, str]:
    """一站式：HTML -> 截图 -> 上传 -> 发图。

    返回 (ok, reason)。reason 在失败时给出可判定的原因：
        missing_credentials / token_failed / screenshot_failed / upload_failed / send_failed
    未配置 app_id/app_secret 时返回 (False, "missing_credentials")，供调用方降级。
    """
    app_id = app_id or os.environ.get("FEISHU_APP_ID")
    app_secret = app_secret or os.environ.get("FEISHU_APP_SECRET")
    if not app_id or not app_secret:
        return False, "missing_credentials"
    if publication_guard is not None and not publication_guard():
        return False, "publication_invalid"

    token = get_tenant_access_token(app_id, app_secret)
    if not token:
        return False, "token_failed"

    with tempfile.TemporaryDirectory() as tmp:
        png_path = Path(tmp) / (Path(html_path).stem + ".png")
        if not screenshot_html(html_path, png_path, width=width):
            return False, "screenshot_failed"
        if publication_guard is not None and not publication_guard():
            return False, "publication_invalid"
        image_key = upload_image(png_path, token)
        if not image_key:
            return False, "upload_failed"
        if publication_guard is not None and not publication_guard():
            return False, "publication_invalid"
        ok = message_sender(image_key) if message_sender is not None else send_image_message(webhook, image_key)
        return (ok, "ok" if ok else "send_failed")


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="把本地预测网页截图发到飞书")
    parser.add_argument("--html", required=True, help="本地 HTML 路径")
    parser.add_argument("--webhook", default=os.environ.get("FEISHU_WEBHOOK_URL"),
                        help="飞书 webhook（默认读 FEISHU_WEBHOOK_URL）")
    parser.add_argument("--width", type=int, default=1000, help="渲染视口宽度")
    parser.add_argument("--png-only", metavar="OUT", help="只截图到指定路径，不发送")
    args = parser.parse_args()

    if args.png_only:
        ok = screenshot_html(args.html, args.png_only, width=args.width)
        raise SystemExit(0 if ok else 1)

    if not args.webhook:
        parser.error("需要 --webhook 或设置 FEISHU_WEBHOOK_URL")
    ok, reason = send_html_screenshot(args.html, args.webhook, width=args.width)
    print(f"结果: ok={ok} reason={reason}")
    raise SystemExit(0 if ok else 1)
