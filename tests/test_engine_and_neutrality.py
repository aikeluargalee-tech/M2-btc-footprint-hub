from btc_m2_footprint.engine import aggregate_footprint_bars
from btc_m2_footprint.models import AggTrade, DualTimestamp, FootprintEnvelope, HealthStatus
from btc_m2_footprint.neutrality import scan_neutrality
from btc_m2_footprint.packet import render_footprint_packet


def test_diagonal_imbalances_stacked_bpoc_and_unfinished():
    base_ms = 1798761600000  # 2027-01-01 00:00:00 UTC
    trades = [
        # Low bin 50000-50010: bid & ask both traded -> unfinished_low=True
        AggTrade(agg_id=1, price=50002.0, qty_btc=0.20, ts_ms=base_ms + 1000, maker_is_bid=True),
        AggTrade(agg_id=2, price=50005.0, qty_btc=0.10, ts_ms=base_ms + 2000, maker_is_bid=False),
        # Stacked ask_dominant across 50010, 50020, 50030 (>= 3x prev bid and >= 0.25 BTC)
        AggTrade(agg_id=3, price=50015.0, qty_btc=1.20, ts_ms=base_ms + 3000, maker_is_bid=False),
        AggTrade(agg_id=4, price=50012.0, qty_btc=0.10, ts_ms=base_ms + 4000, maker_is_bid=True),
        AggTrade(agg_id=5, price=50025.0, qty_btc=1.50, ts_ms=base_ms + 5000, maker_is_bid=False),
        AggTrade(agg_id=6, price=50022.0, qty_btc=0.10, ts_ms=base_ms + 6000, maker_is_bid=True),
        AggTrade(agg_id=7, price=50035.0, qty_btc=1.80, ts_ms=base_ms + 7000, maker_is_bid=False),
        # High bin 50030-50040: only ask -> unfinished_high=False
    ]
    bars = aggregate_footprint_bars(
        trades, timeframe="5m", tick_width_usd=10.0, bars_limit=6,
        imbalance_ratio=3.0, min_level_btc=0.25, stack_min_levels=3,
        now_ms=base_ms + 400_000,
    )
    assert len(bars) == 1
    b = bars[0]
    assert b.bar_state == "CLOSED"
    assert b.ask_imbalance_count >= 3
    assert b.max_ask_stack >= 3
    assert any(st.side == "ask_dominant" and st.stack_len >= 3 for st in b.stacked_imbalances)
    assert b.bpoc_usd == 50035.0  # highest volume bin 50030-50040
    assert b.unfinished_low is True
    assert b.unfinished_high is False
    assert 0.0 <= b.bpoc_rel_pos <= 1.0


def test_strict_neutrality_json_and_markdown():
    base_ms = 1798761600000
    trades = [
        AggTrade(agg_id=1, price=50005.0, qty_btc=0.5, ts_ms=base_ms + 1000, maker_is_bid=True),
        AggTrade(agg_id=2, price=50015.0, qty_btc=1.5, ts_ms=base_ms + 2000, maker_is_bid=False),
    ]
    bars = aggregate_footprint_bars(trades, timeframe="5m", tick_width_usd=10.0, now_ms=base_ms + 400_000)
    ts = DualTimestamp(utc="2027-01-01T00:06:40Z", sgt="2027-01-01T08:06:40+08:00", epoch_ms=base_ms + 400_000, display="2027-01-01 00:06:40 UTC | 2027-01-01 08:06:40 SGT")
    env = FootprintEnvelope(pack_no=1, transport_state="OFFLINE", coverage_status="ok", trades_in_window=2, bar_count=1, generated_at=ts, bars=bars)
    hlth = HealthStatus(status="OFFLINE", transport_state="OFFLINE", buffered_trades=2, archived_5m_bars_today=1, checked_at=ts)

    assert scan_neutrality(env.model_dump()) == []
    assert scan_neutrality(hlth.model_dump()) == []
    md = render_footprint_packet(env, hlth)
    assert scan_neutrality(md) == []
    assert "UTC" in md and "SGT (UTC+8)" in md
    assert "bid_exec_btc" in md and "ask_exec_btc" in md
