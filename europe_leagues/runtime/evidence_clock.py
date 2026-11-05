"""证据时钟共享契约：无时区输入按北京时间解释，不授予赛前资格。"""
from datetime import datetime, timedelta, timezone

BEIJING = timezone(timedelta(hours=8))


def parse_time(value):
    try:
        parsed = datetime.fromisoformat(str(value))
        return parsed.replace(tzinfo=BEIJING) if parsed.tzinfo is None else parsed
    except (ValueError, TypeError):
        return None
