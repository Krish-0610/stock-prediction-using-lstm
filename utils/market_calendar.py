"""NSE session dates and market timing in Asia/Kolkata.

Calendar exceptions must be reviewed when NSE publishes each new year's
capital-market circular or changes the current year's schedule.
"""

import csv
from datetime import date, datetime, time, timedelta
from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo


IST = ZoneInfo("Asia/Kolkata")
OPEN_TIME = time(9, 15)
CLOSE_TIME = time(15, 30)
CALENDAR_DIR = Path(__file__).resolve().parent.parent / "data" / "calendar"


class CalendarUnavailableError(RuntimeError):
    pass


@lru_cache(maxsize=None)
def _exceptions(year):
    path = CALENDAR_DIR / f"nse_sessions_{year}.csv"
    if not path.is_file():
        raise CalendarUnavailableError(f"NSE trading calendar for {year} is unavailable")
    with path.open(newline="", encoding="utf-8") as source:
        rows = {date.fromisoformat(row["date"]): row["status"] for row in csv.DictReader(source)}
    if not all(status in {"closed", "special"} for status in rows.values()):
        raise ValueError(f"Invalid trading calendar: {path}")
    return rows


def is_trading_session(day):
    day = day.date() if isinstance(day, datetime) else day
    status = _exceptions(day.year).get(day)
    return status == "special" or (status != "closed" and day.weekday() < 5)


def next_trading_session(after_day):
    day = after_day.date() if isinstance(after_day, datetime) else after_day
    for offset in range(1, 367):
        candidate = day + timedelta(days=offset)
        if is_trading_session(candidate):
            return candidate
    raise CalendarUnavailableError("No upcoming NSE session found")


def _local_now(now=None):
    now = now or datetime.now(IST)
    if now.tzinfo is None:
        raise ValueError("Current time must include a timezone")
    return now.astimezone(IST)


def latest_completed_session(now=None):
    now = _local_now(now)
    today = now.date()
    # The one-off Muhurat session has special hours. Until they are entered,
    # never treat it as a normal 15:30 close on the same day.
    if (
        is_trading_session(today)
        and _exceptions(today.year).get(today) != "special"
        and now.time() >= CLOSE_TIME
    ):
        return today
    for offset in range(1, 367):
        candidate = today - timedelta(days=offset)
        if is_trading_session(candidate):
            return candidate
    raise CalendarUnavailableError("No completed NSE session found")


def market_is_open(now=None):
    now = _local_now(now)
    today = now.date()
    return (
        is_trading_session(today)
        and _exceptions(today.year).get(today) != "special"
        and OPEN_TIME <= now.time() < CLOSE_TIME
    )


def market_status(now=None):
    now = _local_now(now)
    if _exceptions(now.year).get(now.date()) == "special":
        return "special_session_schedule_unavailable"
    return "open" if market_is_open(now) else "closed"
