"""Strict UTC and SGT (UTC+8) timestamp utilities for M2."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

UTC = timezone.utc
SGT = timezone(timedelta(hours=8), name="SGT")

TF_SECONDS: dict[str, int] = {"1m": 60, "5m": 300, "15m": 900, "30m": 1800, "1h": 3600}
TF_MINUTES: dict[str, int] = {"1m": 1, "5m": 5, "15m": 15, "30m": 30, "1h": 60}


def utc_now() -> datetime:
    return datetime.now(UTC)


def utc_now_ms() -> int:
    return int(utc_now().timestamp() * 1000)


def parse_to_utc(value: datetime | int | float | str | None) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)
    if isinstance(value, (int, float)):
        ts = float(value)
        if abs(ts) > 1e11:
            ts /= 1000.0
        return datetime.fromtimestamp(ts, tz=UTC)
    if isinstance(value, str):
        s = value.strip()
        if not s:
            return None
        if s.endswith("Z"):
            s = s[:-1] + "+00:00"
        try:
            dt = datetime.fromisoformat(s)
        except ValueError:
            return None
        return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)
    return None


def to_iso_utc(value: datetime | int | float | str | None) -> str | None:
    dt = parse_to_utc(value)
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ") if dt is not None else None


def to_iso_sgt(value: datetime | int | float | str | None) -> str | None:
    dt = parse_to_utc(value)
    return dt.astimezone(SGT).strftime("%Y-%m-%dT%H:%M:%S+08:00") if dt is not None else None


def dual_timestamp(value: datetime | int | float | str | None = None) -> dict[str, Any]:
    dt = utc_now() if value is None else parse_to_utc(value)
    if dt is None:
        return {"utc": None, "sgt": None, "epoch_ms": None, "display": "N/A"}
    return {
        "utc": dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "sgt": dt.astimezone(SGT).strftime("%Y-%m-%dT%H:%M:%S+08:00"),
        "epoch_ms": int(dt.timestamp() * 1000),
        "display": f"{dt.strftime('%Y-%m-%d %H:%M:%S UTC')} | {dt.astimezone(SGT).strftime('%Y-%m-%d %H:%M:%S SGT')}",
    }


def utc_date_partition(value: datetime | int | float | str | None = None) -> str:
    dt = utc_now() if value is None else (parse_to_utc(value) or utc_now())
    return dt.strftime("%Y-%m-%d")


def prev_utc_date_partition(value: datetime | int | float | str | None = None) -> str:
    dt = utc_now() if value is None else (parse_to_utc(value) or utc_now())
    return (dt - timedelta(days=1)).strftime("%Y-%m-%d")


def bar_open_ms(ts_ms: int, tf_seconds: int) -> int:
    step_ms = tf_seconds * 1000
    return (int(ts_ms) // step_ms) * step_ms
