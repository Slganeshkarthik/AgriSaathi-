"""Timestamps used by records displayed in Indian Standard Time."""

from datetime import datetime, timedelta, timezone


IST = timezone(timedelta(hours=5, minutes=30))


def get_current_time():
    now = datetime.now(IST)
    return now.strftime("%d-%m-%Y"), now.strftime("%H:%M:%S")
