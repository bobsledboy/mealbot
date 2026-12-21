"""Week arithmetic. Plan weeks run Sunday to Saturday."""

from __future__ import annotations

import datetime as dt

DAY_NAMES = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"]
FULL_DAY_NAMES = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"]


def week_start(day: dt.date) -> dt.date:
    """The Sunday on or before `day`."""
    return day - dt.timedelta(days=(day.weekday() + 1) % 7)


def next_plan_week(today: dt.date) -> dt.date:
    """Default week for /plan week: today if it's Sunday, otherwise the coming Sunday."""
    return today if today.weekday() == 6 else week_start(today) + dt.timedelta(days=7)


def week_days(start: dt.date) -> list[dt.date]:
    return [start + dt.timedelta(days=i) for i in range(7)]


def day_index(day: dt.date) -> int:
    """0 = Sunday ... 6 = Saturday."""
    return (day.weekday() + 1) % 7


def fmt_week(start: dt.date) -> str:
    return f"week of {FULL_DAY_NAMES[day_index(start)][:3]} {start:%b} {start.day}"


def list_name(start: dt.date) -> str:
    return f"Week of {start.isoformat()}"
