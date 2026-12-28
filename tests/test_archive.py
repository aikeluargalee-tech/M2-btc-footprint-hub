from pathlib import Path

from btc_m2_footprint.archive import FootprintArchive
from btc_m2_footprint.engine import aggregate_footprint_bars
from btc_m2_footprint.models import AggTrade


def test_archive_utc_partition_and_deduplication(tmp_path: Path):
    base_ms = 1798761600000  # 2027-01-01 00:00:00 UTC
    trades = [
        AggTrade(agg_id=1, price=50005.0, qty_btc=0.5, ts_ms=base_ms + 1000, maker_is_bid=True),
        AggTrade(agg_id=2, price=50015.0, qty_btc=0.8, ts_ms=base_ms + 2000, maker_is_bid=False),
        # Forming bar should NOT be archived
        AggTrade(agg_id=3, price=50025.0, qty_btc=0.4, ts_ms=base_ms + 301_000, maker_is_bid=False),
    ]
    bars = aggregate_footprint_bars(trades, timeframe="5m", tick_width_usd=10.0, now_ms=base_ms + 350_000)
    assert bars[0].bar_state == "CLOSED"
    assert bars[1].bar_state == "FORMING"

    arch = FootprintArchive(tmp_path)
    assert arch.append_closed_bars(bars) == 1
    assert arch.append_closed_bars(bars) == 0  # duplicate open_ms ignored
    assert arch.file_for_date("2027-01-01").exists()
    assert arch.count_bars_for_date("2027-01-01") == 1

    # Reload from disk simulates restart
    arch2 = FootprintArchive(tmp_path)
    assert arch2.append_closed_bars(bars) == 0
    read_back = arch2.read_bars("2027-01-01")
    assert len(read_back) == 1
    assert read_back[0].open_ms == base_ms
