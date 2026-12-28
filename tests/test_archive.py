from pathlib import Path

from btc_m2_footprint.archive import FootprintArchive
from btc_m2_footprint.engine import build_base_minute_buckets
from btc_m2_footprint.models import AggTrade


def test_archive_1m_utc_partition_and_deduplication(tmp_path: Path):
    base_ms = 1798761600000  # 2027-01-01 00:00:00 UTC
    trades = [
        AggTrade(agg_id=1, price=50005.0, qty_btc=0.5, ts_ms=base_ms + 1000, maker_is_bid=True),
        AggTrade(agg_id=2, price=50015.0, qty_btc=0.8, ts_ms=base_ms + 2000, maker_is_bid=False),
        # Forming minute should NOT be archived
        AggTrade(agg_id=3, price=50025.0, qty_btc=0.4, ts_ms=base_ms + 61_000, maker_is_bid=False),
    ]
    buckets = build_base_minute_buckets(trades, base_tick_usd=5.0)
    assert len(buckets) == 2

    arch = FootprintArchive(tmp_path)
    assert arch.append_closed_minutes(buckets, now_ms=base_ms + 90_000) == 1
    assert arch.append_closed_minutes(buckets, now_ms=base_ms + 90_000) == 0  # duplicate ignored
    assert arch.file_for_date("2027-01-01").exists()
    assert arch.count_minutes_for_date("2027-01-01") == 1
    assert arch.list_dates() == ["2027-01-01"]

    arch2 = FootprintArchive(tmp_path)
    assert arch2.append_closed_minutes(buckets, now_ms=base_ms + 90_000) == 0
    read_back = arch2.read_minute_buckets("2027-01-01")
    assert len(read_back) == 1
    assert read_back[0].open_ms == base_ms
