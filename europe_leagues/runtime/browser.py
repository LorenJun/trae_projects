#!/usr/bin/env python3
"""统一的抓盘浏览器可执行文件解析。

方案 3：抓盘链路默认改用「独立 Chrome for Testing / Chromium」，而非用户日常的
`/Applications/Google Chrome.app`。独立构建不含 Google Keystone / GoogleUpdater，
因此频繁冷启动抓盘时不会再唤醒 Google 更新器、触发「未打开 GoogleUpdater」的
Gatekeeper 弹窗；也天然更适合自动化（无个人 profile / 扩展 / 登录态污染）。

解析优先级（第一个存在的即采用）：
  1. 环境变量 OKOOO_CHROME_PATH —— 运维显式覆盖，最高优先级。
  2. 项目内 .browser/ 下由 `@puppeteer/browsers` 安装的 Chrome for Testing。
  3. 本机已安装的独立 Chromium / Chrome for Testing（/Applications 常见路径）。
  4. 回退到系统 Google Chrome（保持旧行为，至少能跑）。

用命令行（curl/npx）下载解压的独立浏览器不带 com.apple.quarantine 隔离标记，
故不会触发 Gatekeeper 弹窗——这正是方案 3 能根治弹窗的关键。
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import List, Optional

# 项目根目录（本文件位于 <root>/runtime/browser.py）。
_BASE_DIR = Path(__file__).resolve().parent.parent

# 兜底：系统 Google Chrome（带 Keystone，仅在找不到独立浏览器时使用）。
SYSTEM_CHROME_PATH = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"

# 覆盖用环境变量名。
_ENV_OVERRIDE = "OKOOO_CHROME_PATH"

# 本机独立浏览器常见安装位置（不含 Google 更新器的构建优先）。
_STANDALONE_CANDIDATES = [
    "/Applications/Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing",
    "/Applications/Chromium.app/Contents/MacOS/Chromium",
    str(Path.home() / "Applications/Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing"),
    str(Path.home() / "Applications/Chromium.app/Contents/MacOS/Chromium"),
]


def _discover_puppeteer_chrome() -> Optional[str]:
    """在项目 .browser/ 下查找 @puppeteer/browsers 安装的 Chrome for Testing。

    典型布局：.browser/chrome/mac_arm-<version>/chrome-mac-arm64/
              Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing
    取版本号最大的一份（字符串倒序足够稳定，同一 major 下也单调）。
    """
    root = _BASE_DIR / ".browser" / "chrome"
    if not root.is_dir():
        return None
    matches: List[Path] = sorted(
        root.glob("*/chrome-mac-*/Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing"),
        reverse=True,
    )
    for cand in matches:
        if cand.exists():
            return str(cand)
    return None


def resolve_chrome_path() -> str:
    """按优先级返回抓盘应使用的浏览器可执行文件路径。

    始终返回一个字符串路径（即便最终回退到系统 Chrome），由调用方在启动前用
    os.path.exists 做存在性校验并给出可读报错，保持与旧逻辑一致。
    """
    override = os.environ.get(_ENV_OVERRIDE, "").strip()
    if override:
        return override

    puppeteer = _discover_puppeteer_chrome()
    if puppeteer:
        return puppeteer

    for cand in _STANDALONE_CANDIDATES:
        if cand and os.path.exists(cand):
            return cand

    return SYSTEM_CHROME_PATH


def is_standalone_browser(path: str) -> bool:
    """判断给定路径是否为独立构建（Chrome for Testing / Chromium），而非系统 Chrome。"""
    p = str(path or "")
    return ("Chrome for Testing" in p) or ("Chromium" in p)
