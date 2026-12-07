"""Pure date and team-token helpers for Okooo schedule matching."""
import re
from datetime import datetime, timedelta


def norm_team_tokens(name: str) -> list[str]:
    n = (name or "").strip().replace(" ", "")
    if not n:
        return []
    tokens = {n}
    for suffix in ["足球俱乐部", "俱乐部", "足球", "队", "FC", "fc", "竞技", "竞技队"]:
        if n.endswith(suffix) and len(n) > len(suffix):
            tokens.add(n[:-len(suffix)])
    if len(n) >= 4:
        tokens.add(n[:-1])
    if len(n) >= 5:
        tokens.add(n[:-2])
    return sorted([t for t in tokens if len(t) >= 2], key=len, reverse=True)


def date_tokens(date_yyyy_mm_dd: str) -> list[str]:
    if not date_yyyy_mm_dd:
        return []
    match = re.match(r"^(\d{4})-(\d{2})-(\d{2})$", date_yyyy_mm_dd.strip())
    if not match:
        return []
    mm, dd = match.group(2), match.group(3)
    return [f"{mm}-{dd}", f"{int(mm)}-{int(dd)}"]


def time_tokens(hh_mm: str) -> list[str]:
    if not hh_mm:
        return []
    match = re.match(r"^(\d{1,2}):(\d{2})$", hh_mm.strip())
    if not match:
        return []
    hh, mm = int(match.group(1)), match.group(2)
    tokens = [f"{hh:02d}:{mm}", f"{hh}:{mm}"]
    if hh == 0 and mm == "00":
        tokens.extend(["24:00", "24"])
    return list(dict.fromkeys(tokens))


def candidate_date_hints(date_yyyy_mm_dd: str, hh_mm: str = "", strict_identity: bool = False) -> list[str]:
    """Adjacent days are lookup hints only; strict requests keep the exact date."""
    raw = (date_yyyy_mm_dd or "").strip()
    if not raw:
        return []
    out = [raw]
    if strict_identity:
        return out
    try:
        base = datetime.strptime(raw, "%Y-%m-%d")
    except Exception:
        return out
    match = re.match(r"^(\d{1,2}):(\d{2})$", hh_mm.strip()) if hh_mm else None
    hour = int(match.group(1)) if match else None
    offsets = (1, -1) if hour is not None and hour <= 5 else (-1, 1)
    out.extend((base + timedelta(days=offset)).strftime("%Y-%m-%d") for offset in offsets)
    return list(dict.fromkeys(out))
