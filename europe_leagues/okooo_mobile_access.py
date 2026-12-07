#!/usr/bin/env python3
"""Shared mobile-access profile for `https://m.okooo.com/` requests."""

from __future__ import annotations

import random
import os
import uuid
from dataclasses import dataclass
from time import time
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit


OKOOO_MOBILE_BASE = "https://m.okooo.com/"


@dataclass(frozen=True)
class OkoooMobileProfile:
    profile_id: str
    device_pool_id: str
    device_name: str
    user_agent: str
    viewport: dict[str, int]
    device_scale_factor: int
    accept_language: str
    cache_control: str
    pragma: str
    cache_key: str
    ts_key: str
    nonce_key: str
    nonce_prefix: str


def _build_profiles() -> tuple[OkoooMobileProfile, ...]:
    # The pool is intentionally iPhone-Safari ONLY. iOS Safari does not emit
    # `Sec-CH-UA` client-hints, so a spoofed iPhone UA stays self-consistent
    # under CDP (no UA-string-vs-client-hints mismatch). Android Chrome, by
    # contrast, DOES send client-hints, and overriding only the UA string
    # leaks the real local Chrome/macOS build — a textbook automation tell that
    # tripped verification walls. We therefore drop Android entirely and get
    # fingerprint diversity from a wide range of iPhone models and iOS versions.
    profiles: list[OkoooMobileProfile] = []
    profiles.extend(_build_ios_profiles())
    return tuple(profiles)


def _build_ios_profiles() -> list[OkoooMobileProfile]:
    device_pools = [
        {"pool_id": "iphone_se_2", "device_name": "iPhone SE (2nd gen)", "viewport": {"width": 375, "height": 667}, "device_scale_factor": 2},
        {"pool_id": "iphone_se_3", "device_name": "iPhone SE (3rd gen)", "viewport": {"width": 375, "height": 667}, "device_scale_factor": 2},
        {"pool_id": "iphone_x", "device_name": "iPhone X", "viewport": {"width": 375, "height": 812}, "device_scale_factor": 3},
        {"pool_id": "iphone_xr", "device_name": "iPhone XR", "viewport": {"width": 414, "height": 896}, "device_scale_factor": 2},
        {"pool_id": "iphone_xs_max", "device_name": "iPhone XS Max", "viewport": {"width": 414, "height": 896}, "device_scale_factor": 3},
        {"pool_id": "iphone_11", "device_name": "iPhone 11", "viewport": {"width": 414, "height": 896}, "device_scale_factor": 2},
        {"pool_id": "iphone_11_pro", "device_name": "iPhone 11 Pro", "viewport": {"width": 375, "height": 812}, "device_scale_factor": 3},
        {"pool_id": "iphone_11_pro_max", "device_name": "iPhone 11 Pro Max", "viewport": {"width": 414, "height": 896}, "device_scale_factor": 3},
        {"pool_id": "iphone_12_mini", "device_name": "iPhone 12 mini", "viewport": {"width": 360, "height": 780}, "device_scale_factor": 3},
        {"pool_id": "iphone_12", "device_name": "iPhone 12", "viewport": {"width": 390, "height": 844}, "device_scale_factor": 3},
        {"pool_id": "iphone_12_pro", "device_name": "iPhone 12 Pro", "viewport": {"width": 390, "height": 844}, "device_scale_factor": 3},
        {"pool_id": "iphone_12_pro_max", "device_name": "iPhone 12 Pro Max", "viewport": {"width": 428, "height": 926}, "device_scale_factor": 3},
        {"pool_id": "iphone_13_mini", "device_name": "iPhone 13 mini", "viewport": {"width": 375, "height": 812}, "device_scale_factor": 3},
        {"pool_id": "iphone_13", "device_name": "iPhone 13", "viewport": {"width": 390, "height": 844}, "device_scale_factor": 3},
        {"pool_id": "iphone_13_pro", "device_name": "iPhone 13 Pro", "viewport": {"width": 390, "height": 844}, "device_scale_factor": 3},
        {"pool_id": "iphone_13_pro_max", "device_name": "iPhone 13 Pro Max", "viewport": {"width": 428, "height": 926}, "device_scale_factor": 3},
        {"pool_id": "iphone_14", "device_name": "iPhone 14", "viewport": {"width": 390, "height": 844}, "device_scale_factor": 3},
        {"pool_id": "iphone_14_plus", "device_name": "iPhone 14 Plus", "viewport": {"width": 428, "height": 926}, "device_scale_factor": 3},
        {"pool_id": "iphone_14_pro", "device_name": "iPhone 14 Pro", "viewport": {"width": 393, "height": 852}, "device_scale_factor": 3},
        {"pool_id": "iphone_14_pro_max", "device_name": "iPhone 14 Pro Max", "viewport": {"width": 430, "height": 932}, "device_scale_factor": 3},
        {"pool_id": "iphone_15", "device_name": "iPhone 15", "viewport": {"width": 393, "height": 852}, "device_scale_factor": 3},
        {"pool_id": "iphone_15_plus", "device_name": "iPhone 15 Plus", "viewport": {"width": 430, "height": 932}, "device_scale_factor": 3},
        {"pool_id": "iphone_15_pro", "device_name": "iPhone 15 Pro", "viewport": {"width": 393, "height": 852}, "device_scale_factor": 3},
        {"pool_id": "iphone_15_pro_max", "device_name": "iPhone 15 Pro Max", "viewport": {"width": 430, "height": 932}, "device_scale_factor": 3},
        {"pool_id": "iphone_16", "device_name": "iPhone 16", "viewport": {"width": 393, "height": 852}, "device_scale_factor": 3},
        {"pool_id": "iphone_16_plus", "device_name": "iPhone 16 Plus", "viewport": {"width": 430, "height": 932}, "device_scale_factor": 3},
        {"pool_id": "iphone_16_pro", "device_name": "iPhone 16 Pro", "viewport": {"width": 402, "height": 874}, "device_scale_factor": 3},
        {"pool_id": "iphone_16_pro_max", "device_name": "iPhone 16 Pro Max", "viewport": {"width": 440, "height": 956}, "device_scale_factor": 3},
    ]
    # Curated, realistic iOS release strings (Safari UA reports these verbatim).
    # Implausible values like "9_9" would themselves be a fingerprint red flag,
    # so we only use versions Apple actually shipped, spanning iOS 14 -> 18.
    version_specs = [
        "14_6", "14_7", "14_7_1", "14_8", "14_8_1",
        "15_1", "15_2", "15_3", "15_4", "15_5", "15_6", "15_6_1", "15_7", "15_7_1", "15_8", "15_8_2",
        "16_0", "16_1", "16_2", "16_3", "16_3_1", "16_4", "16_5", "16_6", "16_6_1", "16_7", "16_7_2",
        "17_0", "17_0_3", "17_1", "17_1_2", "17_2", "17_2_1", "17_3", "17_3_1", "17_4", "17_4_1",
        "17_5", "17_5_1", "17_6", "17_6_1", "17_7",
        "18_0", "18_0_1", "18_1", "18_1_1", "18_2", "18_2_1", "18_3", "18_3_1", "18_4", "18_5",
    ]
    language_cycle = [
        "zh-CN,zh;q=0.9,en;q=0.8",
        "zh-CN,zh;q=0.95,en-US;q=0.8,en;q=0.7",
        "zh-CN,zh;q=0.9,en;q=0.75",
        "zh-Hans-CN,zh;q=0.9,en;q=0.8",
    ]
    cache_cycle = [
        "no-cache",
        "max-age=0, no-cache",
        "no-store, max-age=0",
        "no-cache, no-store, max-age=0",
    ]
    param_cycle = [
        ("_agent_mobile", "_ts", "_nonce", "m"),
        ("_mreq", "_t", "_r", "mr"),
        ("_touch", "_mt", "_id", "touch"),
        ("_ios", "_stamp", "_req", "ios"),
    ]
    profiles: list[OkoooMobileProfile] = []
    for device_index, device in enumerate(device_pools):
        for version_index, version in enumerate(version_specs):
            idx = device_index * len(version_specs) + version_index
            cache_key, ts_key, nonce_key, nonce_prefix = param_cycle[idx % len(param_cycle)]
            profile_id = f"{device['pool_id']}_{version}"
            ua = (
                "Mozilla/5.0 (iPhone; CPU iPhone OS "
                f"{version} like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) "
                f"Version/{version.replace('_', '.')} Mobile/15E148 Safari/604.1"
            )
            profiles.append(
                OkoooMobileProfile(
                    profile_id=profile_id,
                    device_pool_id=str(device["pool_id"]),
                    device_name=str(device["device_name"]),
                    user_agent=ua,
                    viewport=dict(device["viewport"]),
                    device_scale_factor=int(device["device_scale_factor"]),
                    accept_language=language_cycle[idx % len(language_cycle)],
                    cache_control=cache_cycle[idx % len(cache_cycle)],
                    pragma="no-cache",
                    cache_key=cache_key,
                    ts_key=ts_key,
                    nonce_key=nonce_key,
                    nonce_prefix=f"{nonce_prefix}{idx + 1:03d}",
                )
            )
    return profiles


OKOOO_MOBILE_PROFILES = _build_profiles()
OKOOO_CACHE_QUERY_KEYS = frozenset(
    key for profile in OKOOO_MOBILE_PROFILES
    for key in (profile.cache_key, profile.ts_key, profile.nonce_key)
)


def is_okooo_mobile_url(url: str) -> bool:
    return (url or "").startswith(OKOOO_MOBILE_BASE)


def random_mobile_profile() -> OkoooMobileProfile:
    requested = os.environ.get("OKOOO_MOBILE_PROFILE_ID", "").strip()
    if requested:
        for profile in OKOOO_MOBILE_PROFILES:
            if profile.profile_id == requested:
                return profile
        raise ValueError(f"okooo_mobile_profile_unknown: {requested}")
    return random.choice(OKOOO_MOBILE_PROFILES)


def fresh_mobile_profile(current: OkoooMobileProfile | None = None) -> OkoooMobileProfile:
    if os.environ.get("OKOOO_MOBILE_PROFILE_ID", "").strip():
        return random_mobile_profile()
    if current is None:
        return random_mobile_profile()
    # Pool is iPhone-only, so the biggest fingerprint jump after a verification
    # wall is a different device model (SE vs 16 Pro Max: different viewport,
    # DPR, dimensions). Prefer a different device pool first, then any other
    # profile (a different iOS version on the same model).
    cross_pool = [
        profile
        for profile in OKOOO_MOBILE_PROFILES
        if profile.profile_id != current.profile_id and profile.device_pool_id != current.device_pool_id
    ]
    if cross_pool:
        return random.choice(cross_pool)
    rotated = [profile for profile in OKOOO_MOBILE_PROFILES if profile.profile_id != current.profile_id]
    if rotated:
        return random.choice(rotated)
    return current


def available_mobile_profiles() -> tuple[OkoooMobileProfile, ...]:
    return OKOOO_MOBILE_PROFILES


def mobile_pool_summary() -> dict[str, object]:
    """Describe the actual shared pool; metadata is not evidence of access success."""
    profiles = available_mobile_profiles()
    return {
        "schema": "okooo_shared_mobile_pool_v1",
        "profile_count": len(profiles),
        "device_pool_count": len({profile.device_pool_id for profile in profiles}),
        "family": "iPhone Safari",
    }


def mobile_profile_metadata(profile: OkoooMobileProfile | None) -> dict[str, object]:
    if not isinstance(profile, OkoooMobileProfile):
        return {}
    return {
        "profile_id": profile.profile_id,
        "device_pool_id": profile.device_pool_id,
        "device_name": profile.device_name,
        "user_agent": profile.user_agent,
        "viewport": dict(profile.viewport),
        "device_scale_factor": profile.device_scale_factor,
    }


def _resolve_profile(profile: OkoooMobileProfile | None = None) -> OkoooMobileProfile:
    return profile or random_mobile_profile()


def mobile_headers(
    extra: dict[str, str] | None = None,
    profile: OkoooMobileProfile | None = None,
) -> dict[str, str]:
    resolved = _resolve_profile(profile)
    headers = {
        "User-Agent": resolved.user_agent,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
        "Accept-Language": resolved.accept_language,
        "Cache-Control": resolved.cache_control,
        "Pragma": resolved.pragma,
        # `m.okooo.com` is much more likely to serve the real odds page when
        # requests look like in-site mobile navigation instead of a cold direct hit.
        "Referer": OKOOO_MOBILE_BASE,
    }
    if extra:
        headers.update(extra)
    return headers


def cache_busted_okooo_url(
    url: str,
    profile: OkoooMobileProfile | None = None,
) -> str:
    """Append a lightweight timestamp to avoid stale caches for mobile pages."""
    if not is_okooo_mobile_url(url):
        return url
    resolved = _resolve_profile(profile)
    parts = urlsplit(url)
    query = dict(parse_qsl(parts.query, keep_blank_values=True))
    query[resolved.cache_key] = resolved.profile_id
    query[resolved.ts_key] = str(int(time() * 1000))
    query[resolved.nonce_key] = f"{resolved.nonce_prefix}_{uuid.uuid4().hex[:10]}"
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), parts.fragment))


def mobile_context_options(profile: OkoooMobileProfile | None = None) -> dict[str, object]:
    resolved = _resolve_profile(profile)
    return {
        "viewport": resolved.viewport,
        "user_agent": resolved.user_agent,
        "locale": "zh-CN",
        "timezone_id": "Asia/Shanghai",
        "is_mobile": True,
        "has_touch": True,
        "device_scale_factor": resolved.device_scale_factor,
    }
