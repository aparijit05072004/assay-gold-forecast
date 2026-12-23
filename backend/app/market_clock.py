"""COMEX session clock. Every "is this day finished?" question is answered here.

Gold futures trade Sunday 18:00 to Friday 17:00 New York time, with a daily
17:00-18:00 break. Working in New York time keeps the answer right on both
sides of a daylight-saving change.
"""
from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

NEW_YORK = ZoneInfo("America/New_York")
SESSION_CLOSE = time(17, 0)
SESSION_OPEN = time(18, 0)


def _ny(now: datetime | None) -> datetime:
    return (now or datetime.now(timezone.utc)).astimezone(NEW_YORK)


def market_open(now: datetime | None = None) -> bool:
    n = _ny(now)
    wd, t = n.weekday(), n.time()
    if wd == 5 or (wd == 6 and t < SESSION_OPEN) or (wd == 4 and t >= SESSION_CLOSE):
        return False
    return not (SESSION_CLOSE <= t < SESSION_OPEN)


def session_date(now: datetime | None = None) -> date:
    """Trading day the given moment belongs to (Sunday evening counts as Monday)."""
    n = _ny(now)
    d = n.date() + timedelta(days=1) if n.time() >= SESSION_OPEN else n.date()
    while d.weekday() >= 5:
        d += timedelta(days=1)
    return d


def last_settled_session(now: datetime | None = None) -> date:
    """Latest weekday whose session has closed. Later daily bars are still moving."""
    n = _ny(now)
    d = n.date() if n.time() >= SESSION_CLOSE else n.date() - timedelta(days=1)
    while d.weekday() >= 5:
        d -= timedelta(days=1)
    return d
