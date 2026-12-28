from datetime import datetime, timezone

from btc_m2_footprint.time_utils import bar_open_ms, dual_timestamp, to_iso_sgt, to_iso_utc, utc_date_partition


def test_utc_sgt_formatting_and_bar_open():
    dt = datetime(2027, 1, 1, 0, 7, 30, tzinfo=timezone.utc)
    assert to_iso_utc(dt) == "2027-01-01T00:07:30Z"
    assert to_iso_sgt(dt) == "2027-01-01T08:07:30+08:00"
    dual = dual_timestamp(dt)
    assert "UTC" in dual["display"] and "SGT" in dual["display"]
    assert utc_date_partition(dt) == "2027-01-01"
    ms = int(dt.timestamp() * 1000)
    assert to_iso_utc(bar_open_ms(ms, 300)) == "2027-01-01T00:05:00Z"
    assert to_iso_sgt(bar_open_ms(ms, 300)) == "2027-01-01T08:05:00+08:00"
