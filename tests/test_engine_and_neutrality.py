import pytest

from btc_m2_footprint.engine import (
    aggregate_footprint_bars,
    build_base_minute_buckets,
    rollup_footprint_bars,
)
from btc_m2_footprint.models import AggTrade, DualTimestamp, FootprintEnvelope, HealthStatus
from btc_m2_footprint.neutrality import scan_neutrality
from btc_m2_footprint.packet import render_footprint_packet


def test_diagonal_imbalances_stacked_bpoc_and_unfinished():
    base_ms = 1798761600000  # 2027-01-01 00:00:00 UTC
    trades = [
        AggTrade(agg_id=1, price=50002.0, qty_btc=0.20, ts_ms=base_ms + 1000, maker_is_bid=True),
        AggTrade(agg_id=2, price=50005.0, qty_btc=0.10, ts_ms=base_ms + 2000, maker_is_bid=False),
        AggTrade(agg_id=3, price=50015.0, qty_btc=1.20, ts_ms=base_ms + 3000, maker_is_bid=False),
        AggTrade(agg_id=4, price=50012.0, qty_btc=0.10, ts_ms=base_ms + 4000, maker_is_bid=True),
        AggTrade(agg_id=5, price=50025.0, qty_btc=1.50, ts_ms=base_ms + 5000, maker_is_bid=False),
        AggTrade(agg_id=6, price=50022.0, qty_btc=0.10, ts_ms=base_ms + 6000, maker_is_bid=True),
        AggTrade(agg_id=7, price=50035.0, qty_btc=1.80, ts_ms=base_ms + 7000, maker_is_bid=False),
    ]
    bars = aggregate_footprint_bars(
        trades, timeframe="5m", tick_width_usd=10.0, bars_limit=6,
        imbalance_ratio=3.0, min_level_btc=0.25, stack_min_levels=3,
        now_ms=base_ms + 400_000,
    )
    assert len(bars) == 1
    b = bars[0]
    assert b.bar_state == "CLOSED"
    assert b.minutes_covered == 1 and b.expected_minutes == 5
    assert b.bar_coverage_state == "PARTIAL"
    assert b.diagonal_imbalance_scope == "primary"
    assert b.ask_imbalance_count >= 3
    assert b.max_ask_stack >= 3
    assert b.bpoc_usd == 50035.0
    assert b.unfinished_low is True
    assert b.unfinished_high is False
    assert b.bpoc_concentration_pct > 0.0
    assert b.delta_max_btc >= b.delta_btc >= b.delta_min_btc
    assert 0.0 <= b.delta_finish_ratio <= 1.0


def test_1m_rollup_to_5m_15m_30m_1h_exact_ohlc_and_shift():
    base_ms = 1798761600000  # 2027-01-01 00:00:00 UTC
    trades: list[AggTrade] = []
    aid = 1
    for m in range(60):
        ts = base_ms + m * 60_000
        px = 50000.0 + (m * 5.0)
        # First half pushes slightly down intrabar, then lifts higher
        trades.append(AggTrade(agg_id=aid, price=px - 2.0, qty_btc=0.4, ts_ms=ts + 1000, maker_is_bid=True))
        aid += 1
        trades.append(AggTrade(agg_id=aid, price=px + 2.0, qty_btc=0.6, ts_ms=ts + 2000, maker_is_bid=False))
        aid += 1

    base_mins = build_base_minute_buckets(trades, base_tick_usd=5.0)
    assert len(base_mins) == 60

    bars_5m = rollup_footprint_bars(base_mins, timeframe="5m", tick_width_usd=10.0, bars_limit=12, now_ms=base_ms + 3_700_000)
    assert len(bars_5m) == 12
    assert bars_5m[0].bar_coverage_state == "COMPLETE"
    assert bars_5m[1].bpoc_shift_usd is not None and bars_5m[1].bpoc_shift_usd > 0

    bars_1h = rollup_footprint_bars(base_mins, timeframe="1h", tick_width_usd=50.0, bars_limit=4, now_ms=base_ms + 3_700_000)
    assert len(bars_1h) == 1
    h = bars_1h[0]
    assert h.minutes_covered == 60 and h.expected_minutes == 60
    assert h.bar_coverage_state == "COMPLETE"
    assert h.diagonal_imbalance_scope == "attenuated_two_way"
    assert h.open_usd == 49998.0
    assert h.close_usd == 50297.0
    assert abs(h.total_btc - 60.0) < 1e-4

    # Non-multiple of $5 tick rejected
    with pytest.raises(ValueError):
        rollup_footprint_bars(base_mins, timeframe="5m", tick_width_usd=12.0)


def test_strict_neutrality_json_and_markdown():
    base_ms = 1798761600000
    trades = [
        AggTrade(agg_id=1, price=50005.0, qty_btc=0.5, ts_ms=base_ms + 1000, maker_is_bid=True),
        AggTrade(agg_id=2, price=50015.0, qty_btc=1.5, ts_ms=base_ms + 2000, maker_is_bid=False),
    ]
    bars = aggregate_footprint_bars(trades, timeframe="1h", tick_width_usd=50.0, now_ms=base_ms + 4_000_000)
    ts = DualTimestamp(utc="2027-01-01T01:06:40Z", sgt="2027-01-01T09:06:40+08:00", epoch_ms=base_ms + 4_000_000, display="2027-01-01 01:06:40 UTC | 2027-01-01 09:06:40 SGT")
    env = FootprintEnvelope(
        pack_no=1, transport_state="OFFLINE", timeframe="1h",
        diagonal_imbalance_scope="attenuated_two_way", tick_width_usd=50.0,
        coverage_status="ok", minutes_in_memory=1, trades_in_window=2, bar_count=1, generated_at=ts, bars=bars,
    )
    hlth = HealthStatus(status="OFFLINE", transport_state="OFFLINE", buffered_trades=2, archived_1m_bars_today=1, checked_at=ts)

    assert scan_neutrality(env.model_dump()) == []
    assert scan_neutrality(hlth.model_dump()) == []
    md = render_footprint_packet(env, hlth)
    assert scan_neutrality(md) == []
    assert "attenuated_two_way" in md
    assert "UTC" in md and "SGT (UTC+8)" in md


def test_edge_bins_never_trigger_false_diagonal_imbalance():
    base_ms = 1798761600000  # 2027-01-01 00:00:00 UTC
    trades = [
        # Bottom edge bin ($48,450–$48,500): heavy bid & ask, no bin below
        AggTrade(agg_id=1, price=48470.0, qty_btc=37.19, ts_ms=base_ms + 1000, maker_is_bid=True),
        AggTrade(agg_id=2, price=48480.0, qty_btc=33.48, ts_ms=base_ms + 2000, maker_is_bid=False),
        # Interior bin ($48,750–$48,800) with zero diagonal neighbors ($48,700 and $48,800 absent)
        AggTrade(agg_id=3, price=48770.0, qty_btc=10.00, ts_ms=base_ms + 3000, maker_is_bid=True),
        AggTrade(agg_id=4, price=48780.0, qty_btc=12.00, ts_ms=base_ms + 4000, maker_is_bid=False),
        # Top edge bin ($49,050–$49,100): heavy bid & ask, no bin above
        AggTrade(agg_id=5, price=49070.0, qty_btc=23.96, ts_ms=base_ms + 5000, maker_is_bid=True),
        AggTrade(agg_id=6, price=49080.0, qty_btc=33.72, ts_ms=base_ms + 6000, maker_is_bid=False),
    ]
    base_mins = build_base_minute_buckets(trades, base_tick_usd=5.0)
    bars = rollup_footprint_bars(
        base_mins,
        timeframe="1h",
        tick_width_usd=50.0,
        bars_limit=2,
        imbalance_ratio=3.0,
        min_level_btc=0.25,
        now_ms=base_ms + 4_000_000,
    )
    assert len(bars) == 1
    levels = bars[0].levels
    # levels are sorted descending (high to low)
    top_lvl = levels[0]
    mid_lvl = levels[1]
    bot_lvl = levels[-1]
    assert top_lvl.bin_lo == 49050.0 and top_lvl.imbalance_flag != "bid_dominant"
    assert bot_lvl.bin_lo == 48450.0 and bot_lvl.imbalance_flag != "ask_dominant"
    # Interior bin with zero diagonal neighbors: ask_v (12) > bid_v (10) -> ask_dominant, never bid_dominant
    assert mid_lvl.bin_lo == 48750.0 and mid_lvl.imbalance_flag == "ask_dominant"
