from datetime import datetime, timezone

from btc_m2_footprint.time_utils import (
    TF_MINUTES,
    TF_SECONDS,
    bar_open_ms,
    dual_timestamp,
    prev_utc_date_partition,
    to_iso_sgt,
    to_iso_utc,
    utc_date_partition,
)


def test_utc_sgt_formatting_and_bar_open():
    dt = datetime(2027, 1, 1, 0, 37, 30, tzinfo=timezone.utc)
    assert to_iso_utc(dt) == "2027-01-01T00:37:30Z"
    assert to_iso_sgt(dt) == "2027-01-01T08:37:30+08:00"
    dual = dual_timestamp(dt)
    assert "UTC" in dual["display"] and "SGT" in dual["display"]
    assert utc_date_partition(dt) == "2027-01-01"
    assert prev_utc_date_partition(dt) == "2026-12-31"
    assert set(TF_SECONDS.keys()) == {"1m", "5m", "15m", "30m", "1h"}
    assert TF_MINUTES["1h"] == 60
    ms = int(dt.timestamp() * 1000)
    assert to_iso_utc(bar_open_ms(ms, 300)) == "2027-01-01T00:35:00Z"
    assert to_iso_utc(bar_open_ms(ms, 1800)) == "2027-01-01T00:30:00Z"
    assert to_iso_utc(bar_open_ms(ms, 3600)) == "2027-01-01T00:00:00Z"
