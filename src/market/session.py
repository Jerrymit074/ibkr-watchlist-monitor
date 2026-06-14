"""M4: Market Session Engine - trading day detection and session timing."""
from __future__ import annotations
from datetime import datetime, time, timedelta
from typing import Optional
import pytz
import exchange_calendars as ec

from src.config.loader import get_config
from src.utils.logger import logger


_US_TZ: Optional[object] = None
_XNYS: Optional[object] = None


def _ensure_initialized():
    global _US_TZ, _XNYS
    if _US_TZ is None:
        _US_TZ = pytz.timezone(get_config().markets.us.timezone)
    if _XNYS is None:
        _XNYS = ec.get_calendar("XNYS")
    # exchange_calendars 4.x+ uses zoneinfo internally; ensure our tz is compatible
    # by making dates naive for the calendar call (it applies its own tz)


def is_trading_day(date: Optional[datetime] = None) -> bool:
    """
    Check if the given date (or today in US Eastern) is a NYSE/NASDAQ trading day.
    Excludes weekends and US market holidays.
    Uses naive datetime (date-only) for exchange_calendars compatibility.
    """
    _ensure_initialized()
    if date is None:
        date = current_et_time()
    # exchange_calendars 4.x+ uses zoneinfo internally; pass a naive date for compatibility
    naive_date = date.replace(tzinfo=None) if date.tzinfo else date
    try:
        session = _XNYS.session_open(naive_date)
        return session is not None
    except Exception:
        # Fallback: try passing with tz stripped to date only
        try:
            session = _XNYS.session_open(naive_date.date())
            return session is not None
        except Exception:
            return False


def current_et_time() -> datetime:
    """Return the current time in US Eastern timezone."""
    _ensure_initialized()
    return datetime.now(_US_TZ)


def next_session_time() -> Optional[datetime]:
    """
    Return the next scheduled scan time (10:00 or 16:00 ET on the next trading day).
    Returns None if the market is closed today and tomorrow is not a trading day either.
    """
    _ensure_initialized()
    now = current_et_time()
    cfg = get_config()

    morning_str = cfg.markets.us.sessions.morning  # "10:00"
    afternoon_str = cfg.markets.us.sessions.afternoon  # "16:00"

    morning_h, morning_m = map(int, morning_str.split(":"))
    afternoon_h, afternoon_m = map(int, afternoon_str.split(":"))

    morning_time = time(morning_h, morning_m)
    afternoon_time = time(afternoon_h, afternoon_m)

    # Check today
    if is_trading_day(now):
        if now.time() < morning_time:
            return _US_TZ.localize(datetime.combine(now.date(), morning_time))
        if now.time() < afternoon_time:
            return _US_TZ.localize(datetime.combine(now.date(), afternoon_time))

    # Check upcoming days
    for i in range(1, 30):
        next_date = now.date() + timedelta(days=i)
        candidate = datetime.combine(next_date, morning_time)
        if is_trading_day(candidate):
            return _US_TZ.localize(candidate)

    return None

