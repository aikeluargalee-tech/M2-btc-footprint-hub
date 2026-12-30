import pytest

from btc_m2_footprint.engine import (
    aggregate_footprint_bars,
    build_base_minute_buckets,
    rollup_footprint_bars,
    rollup_footprint_session,
)
from btc_m2_footprint.models import AggTrade, BaseMinuteBucket, DualTimestamp, FootprintEnvelope, HealthStatus, SessionStackedZone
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
    assert b.unfinished_low is False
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


def test_dual_simultaneous_imbalances_do_not_cancel_and_preserve_stacks():
    base_ms = 1798761600000  # 2027-01-01 00:00:00 UTC
    trades = [
        AggTrade(agg_id=1, price=50002.0, qty_btc=0.4, ts_ms=base_ms + 1000, maker_is_bid=True),
        AggTrade(agg_id=2, price=50005.0, qty_btc=0.1, ts_ms=base_ms + 1100, maker_is_bid=False),
        # bin 1 ($50,010): ask=2.0 (>= 0.4*3=1.2), bid=10.0 (>= next_ask 2.0*3=6.0) -> BOTH flags!
        AggTrade(agg_id=3, price=50012.0, qty_btc=10.0, ts_ms=base_ms + 2000, maker_is_bid=True),
        AggTrade(agg_id=4, price=50015.0, qty_btc=2.0, ts_ms=base_ms + 2100, maker_is_bid=False),
        # bin 2 ($50,020): ask=2.0 (keeps bin 1 bid_imb true vs next_ask=2.0)
        AggTrade(agg_id=5, price=50022.0, qty_btc=0.5, ts_ms=base_ms + 3000, maker_is_bid=True),
        AggTrade(agg_id=6, price=50025.0, qty_btc=2.0, ts_ms=base_ms + 3100, maker_is_bid=False),
        # bin 3 ($50,030): ask=2.5 (>= 0.5*3=1.5), bid=0.5
        AggTrade(agg_id=7, price=50032.0, qty_btc=0.5, ts_ms=base_ms + 4000, maker_is_bid=True),
        AggTrade(agg_id=8, price=50035.0, qty_btc=2.5, ts_ms=base_ms + 4100, maker_is_bid=False),
        # bin 4 ($50,040): ask=2.5 (>= 0.5*3=1.5), bid=0.5
        AggTrade(agg_id=9, price=50042.0, qty_btc=0.5, ts_ms=base_ms + 5000, maker_is_bid=True),
        AggTrade(agg_id=10, price=50045.0, qty_btc=2.5, ts_ms=base_ms + 5100, maker_is_bid=False),
    ]
    bars = aggregate_footprint_bars(
        trades, timeframe="5m", tick_width_usd=10.0, imbalance_ratio=3.0, min_imb_btc=1.5, stack_min_levels=3, now_ms=base_ms + 400_000
    )
    b = bars[0]
    by_lo = {row.bin_lo: row for row in b.levels}
    # $50,010 is BOTH ask_imb (2.0 >= 0.4*3) AND bid_imb (10.0 >= 2.0*3) -> dual_dominant!
    assert by_lo[50010.0].ask_imb is True
    assert by_lo[50010.0].bid_imb is True
    assert by_lo[50010.0].imbalance_flag == "dual_dominant"
    assert b.ask_imbalance_count >= 3
    assert b.bid_imbalance_count >= 1


def test_min_imb_btc_volume_floor_blocks_dust():
    base_ms = 1798761600000
    trades = [
        AggTrade(agg_id=1, price=50002.0, qty_btc=0.01, ts_ms=base_ms + 1000, maker_is_bid=True),
        AggTrade(agg_id=2, price=50015.0, qty_btc=0.04, ts_ms=base_ms + 2000, maker_is_bid=False),  # 4x ratio, but dust!
        AggTrade(agg_id=3, price=50022.0, qty_btc=0.04, ts_ms=base_ms + 3000, maker_is_bid=True),
        AggTrade(agg_id=4, price=50035.0, qty_btc=0.50, ts_ms=base_ms + 4000, maker_is_bid=False),  # 12.5x ratio, < 1.5 BTC floor
    ]
    bars = aggregate_footprint_bars(
        trades, timeframe="5m", tick_width_usd=10.0, imbalance_ratio=3.0, min_imb_btc=1.5, now_ms=base_ms + 400_000
    )
    b = bars[0]
    assert b.ask_imbalance_count == 0
    assert b.bid_imbalance_count == 0
    assert all(not r.ask_imb and not r.bid_imb for r in b.levels)


def test_forming_bar_coverage_and_native_tick_unfinished_fail_closed():
    base_ms = 1798761600000  # 2027-01-01 00:00:00 UTC
    trades: list[AggTrade] = []
    aid = 1
    # Populate all 5 minutes of 00:00-00:04 UTC
    for m in range(5):
        ts = base_ms + m * 60_000 + 10_000
        trades.append(AggTrade(agg_id=aid, price=50000.0, qty_btc=1.0, ts_ms=ts, maker_is_bid=True))
        aid += 1
        trades.append(AggTrade(agg_id=aid, price=50008.0, qty_btc=1.0, ts_ms=ts + 1000, maker_is_bid=False))
        aid += 1
    # Now check while minute 5 (00:04) is STILL OPEN (ref = base_ms + 4m30s)
    mins = build_base_minute_buckets(trades, base_tick_usd=5.0)
    bars_forming = rollup_footprint_bars(mins, timeframe="5m", tick_width_usd=10.0, now_ms=base_ms + 270_000)
    bf = bars_forming[0]
    assert bf.bar_state == "FORMING"
    assert bf.closed_minutes == 4
    assert bf.live_minutes == 1
    assert bf.bar_coverage_state == "PARTIAL"
    assert bf.coverage_label == "4/5 CLOSED + 1 LIVE"
    # Native tick $50,008 only had ask_exec (no bid_exec at exact 50008.0) -> finished high (False)
    # Native tick $50,000 only had bid_exec (no ask_exec at exact 50000.0) -> finished low (False)
    assert bf.unfinished_high is False
    assert bf.unfinished_low is False

    # Legacy bucket without native extreme fields must fail closed to None
    legacy_min = BaseMinuteBucket(
        open_ms=base_ms,
        close_ms=base_ms + 59_999,
        open_utc="2027-01-01T00:00:00Z",
        open_sgt="2027-01-01T08:00:00+08:00",
        open_usd=50000.0,
        high_usd=50010.0,
        low_usd=49990.0,
        close_usd=50005.0,
        trade_count=2,
        bid_exec_btc=1.0,
        ask_exec_btc=1.0,
        delta_btc=0.0,
        delta_min_btc=-1.0,
        delta_max_btc=1.0,
        bins={"10000": [1.0, 1.0]},
    )
    legacy_bar = rollup_footprint_bars([legacy_min], timeframe="5m", tick_width_usd=10.0, now_ms=base_ms + 400_000)[0]
    assert legacy_bar.unfinished_high is None
    assert legacy_bar.unfinished_low is None


def test_persistent_session_stacked_zones_mitigation_and_partial_exclusion():
    base_ms = 1798761600000  # 2027-01-01 00:00:00 UTC
    trades: list[AggTrade] = []
    aid = 1

    def add_trade(bar_idx: int, min_off: int, px: float, qty: float, maker_is_bid: bool):
        nonlocal aid
        ts = base_ms + (bar_idx * 5 + min_off) * 60_000 + 5000
        trades.append(AggTrade(agg_id=aid, price=px, qty_btc=qty, ts_ms=ts, maker_is_bid=maker_is_bid))
        aid += 1

    # Bar 0 (COMPLETE 5/5): creates a 3-level ask_dominant stack at $50,010–$50,040
    for m in range(5):
        add_trade(0, m, 50002.0, 0.1, True)
        add_trade(0, m, 50015.0, 1.0, False)
        add_trade(0, m, 50012.0, 0.1, True)
        add_trade(0, m, 50025.0, 1.0, False)
        add_trade(0, m, 50022.0, 0.1, True)
        add_trade(0, m, 50035.0, 1.0, False)

    # Bar 1 (COMPLETE 5/5): stays above $50,040 -> zone stays ACTIVE
    for m in range(5):
        add_trade(1, m, 50060.0, 0.5, False)
        add_trade(1, m, 50055.0, 0.5, True)

    # Bar 2 (COMPLETE 5/5): trades down to $50,005 (<= lo_usd $50,010) -> zone becomes MITIGATED
    for m in range(5):
        add_trade(2, m, 50005.0, 0.5, True)
        add_trade(2, m, 50045.0, 0.5, False)

    # Bar 3 (PARTIAL 2/5): stacked ask imbalance should be EXCLUDED by default
    for m in range(2):
        add_trade(3, m, 50102.0, 0.1, True)
        add_trade(3, m, 50115.0, 2.0, False)
        add_trade(3, m, 50112.0, 0.1, True)
        add_trade(3, m, 50125.0, 2.0, False)
        add_trade(3, m, 50122.0, 0.1, True)
        add_trade(3, m, 50135.0, 2.0, False)

    mins = build_base_minute_buckets(trades, base_tick_usd=5.0)
    # Viewport bars_limit=1 only shows Bar 3, yet session zone from Bar 0 must persist!
    vis_bars, zones = rollup_footprint_session(
        mins, timeframe="5m", tick_width_usd=10.0, bars_limit=1,
        imbalance_ratio=3.0, min_imb_btc=1.5, stack_min_levels=3,
        exclude_partial_stacks=True, now_ms=base_ms + 25 * 60_000,
    )
    assert len(vis_bars) == 1
    assert len(zones) == 1
    z = zones[0]
    assert z.side == "ask_dominant"
    assert z.lo_usd == 50010.0 and z.hi_usd == 50040.0
    assert z.state == "MITIGATED"
    assert z.mitigated_at_ms == base_ms + 10 * 60_000
    assert z.from_partial is False

    # Before Bar 2 (now_ms after Bar 1 closes), zone must be ACTIVE
    _, zones_active = rollup_footprint_session(
        [m for m in mins if m.open_ms < base_ms + 10 * 60_000],
        timeframe="5m", tick_width_usd=10.0, bars_limit=1,
        imbalance_ratio=3.0, min_imb_btc=1.5, stack_min_levels=3,
        exclude_partial_stacks=True, now_ms=base_ms + 10 * 60_000,
    )
    assert len(zones_active) == 1
    assert zones_active[0].state == "ACTIVE"
    assert zones_active[0].mitigated_at_ms is None


def test_price_delta_relation_factual_tags_and_neutrality():
    base_ms = 1798761600000  # 2027-01-01 00:00:00 UTC

    def make_bar(offset_min: int, o: float, c: float, bid_qty: float, ask_qty: float):
        ts = base_ms + offset_min * 60_000 + 1000
        tr = [
            AggTrade(agg_id=offset_min * 10 + 1, price=o, qty_btc=bid_qty, ts_ms=ts, maker_is_bid=True),
            AggTrade(agg_id=offset_min * 10 + 2, price=c, qty_btc=ask_qty, ts_ms=ts + 1000, maker_is_bid=False),
        ]
        return aggregate_footprint_bars(tr, timeframe="5m", tick_width_usd=10.0, now_ms=ts + 400_000)[0]

    b_aligned = make_bar(0, 50000.0, 50020.0, 1.0, 3.0)       # up + positive delta
    b_up_neg = make_bar(5, 50000.0, 50020.0, 3.0, 1.0)        # up + negative delta
    b_dn_pos = make_bar(10, 50020.0, 50000.0, 1.0, 3.0)       # down + positive delta
    b_flat = make_bar(15, 50010.0, 50010.0, 2.0, 2.0)         # flat close / zero delta

    assert b_aligned.price_delta_relation == "aligned"
    assert b_up_neg.price_delta_relation == "up_delta_neg"
    assert b_dn_pos.price_delta_relation == "dn_delta_pos"
    assert b_flat.price_delta_relation == "flat"

    ts = DualTimestamp(
        utc="2027-01-01T00:25:00Z",
        sgt="2027-01-01T08:25:00+08:00",
        epoch_ms=base_ms + 25 * 60_000,
        display="2027-01-01 00:25:00 UTC | 2027-01-01 08:25:00 SGT",
    )
    env = FootprintEnvelope(
        pack_no=1, transport_state="OFFLINE", timeframe="5m",
        tick_width_usd=10.0, bar_count=4, generated_at=ts,
        bars=[b_aligned, b_up_neg, b_dn_pos, b_flat],
    )
    hlth = HealthStatus(status="OFFLINE", transport_state="OFFLINE", checked_at=ts)
    assert scan_neutrality(env.model_dump()) == []
    md = render_footprint_packet(env, hlth)
    assert "`UP/Δ-`" in md and "`DN/Δ+`" in md and "`ALIGN`" in md and "`FLAT`" in md
    assert scan_neutrality(md) == []


def test_packet_window_vp_parity_and_mitigated_cap():
    base_ms = 1798761600000  # 2027-01-01 00:00:00 UTC
    trades = [
        AggTrade(agg_id=1, price=50000.0, qty_btc=2.0, ts_ms=base_ms + 1000, maker_is_bid=True),
        AggTrade(agg_id=2, price=50015.0, qty_btc=5.0, ts_ms=base_ms + 2000, maker_is_bid=False),
        AggTrade(agg_id=3, price=50025.0, qty_btc=1.0, ts_ms=base_ms + 3000, maker_is_bid=False),
    ]
    bars = aggregate_footprint_bars(trades, timeframe="5m", tick_width_usd=10.0, now_ms=base_ms + 400_000)
    ts = DualTimestamp(
        utc="2027-01-01T00:06:40Z",
        sgt="2027-01-01T08:06:40+08:00",
        epoch_ms=base_ms + 400_000,
        display="2027-01-01 00:06:40 UTC | 2027-01-01 08:06:40 SGT",
    )
    zones = [
        SessionStackedZone(
            side="ask_dominant", lo_usd=49900.0, hi_usd=49930.0, stack_len=3, total_btc=12.0,
            state="ACTIVE", origin_open_ms=base_ms - 300_000,
            origin_open_utc="2026-12-31T23:55:00Z", origin_open_sgt="2027-01-01T07:55:00+08:00",
        )
    ]
    for i in range(8):
        mit_ms = base_ms - (i + 1) * 600_000
        zones.append(
            SessionStackedZone(
                side="bid_dominant", lo_usd=50100.0 + i * 10, hi_usd=50130.0 + i * 10,
                stack_len=3, total_btc=8.0, state="MITIGATED",
                origin_open_ms=mit_ms - 300_000,
                origin_open_utc=f"2026-12-31T22:{50 - i:02d}:00Z",
                origin_open_sgt=f"2027-01-01T06:{50 - i:02d}:00+08:00",
                mitigated_at_ms=mit_ms,
                mitigated_at_utc=f"2026-12-31T23:{50 - i:02d}:00Z",
                mitigated_at_sgt=f"2027-01-01T07:{50 - i:02d}:00+08:00",
            )
        )
    env = FootprintEnvelope(
        pack_no=7, transport_state="LIVE_WS", timeframe="5m", tick_width_usd=10.0,
        bar_count=1, generated_at=ts, bars=bars, session_stacked_zones=zones,
    )
    hlth = HealthStatus(status="OK", transport_state="LIVE_WS", checked_at=ts)
    md = render_footprint_packet(env, hlth)
    assert "- **Window VP (1×5m):** vwPOC=`$50,015`" in md
    assert "Vol=`8.00 BTC`" in md
    assert md.count("**`ACTIVE`**") == 1
    assert md.count("**`MITIGATED`**") == 5
    assert "*(+3 older MITIGATED zones omitted)*" in md
    assert scan_neutrality(md) == []
