"""Strict Pydantic v2 neutral models for M2 BTC Footprint Hub V1.3."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

TransportState = Literal["LIVE_WS", "REST_POLL", "PARTIAL_CAPPED", "RECONNECTING", "STALE", "OFFLINE", "STATIC_SNAPSHOT"]
BarState = Literal["CLOSED", "FORMING"]
CoverageState = Literal["COMPLETE", "PARTIAL"]
ImbalanceScope = Literal["primary", "attenuated_two_way"]
DominanceFlag = Literal["none", "ask_dominant", "bid_dominant", "dual_dominant"]
PriceDeltaRelation = Literal["aligned", "up_delta_neg", "dn_delta_pos", "flat"]
ZoneState = Literal["ACTIVE", "MITIGATED"]
TimeframeType = Literal["1m", "5m", "15m", "30m", "1h"]


class DualTimestamp(BaseModel):
    utc: str | None = None
    sgt: str | None = None
    epoch_ms: int | None = None
    display: str = "N/A"


class AggTrade(BaseModel):
    agg_id: int
    price: float
    qty_btc: float
    ts_ms: int
    maker_is_bid: bool  # True -> executed against resting bid (bid_exec_btc); False -> lifted resting ask (ask_exec_btc)


class BaseMinuteBucket(BaseModel):
    """Canonical 1-minute base Footprint record at $5 resolution (additive building block)."""

    open_ms: int
    close_ms: int
    open_utc: str
    open_sgt: str
    base_tick_usd: float = 5.0
    open_usd: float
    high_usd: float
    low_usd: float
    close_usd: float
    trade_count: int
    bid_exec_btc: float
    ask_exec_btc: float
    delta_btc: float
    delta_min_btc: float
    delta_max_btc: float
    # Optional native exchange-tick extreme volumes (None on legacy archived JSONL rows -> fail-closed N/A)
    high_bid_btc: float | None = None
    high_ask_btc: float | None = None
    low_bid_btc: float | None = None
    low_ask_btc: float | None = None
    # Key = str(bin_index), value = [bid_exec_btc, ask_exec_btc]
    bins: dict[str, list[float]] = Field(default_factory=dict)


class PriceLevelRow(BaseModel):
    bin_lo: float
    bin_hi: float
    bid_exec_btc: float
    ask_exec_btc: float
    total_btc: float
    delta_btc: float
    bid_imb: bool = False
    ask_imb: bool = False
    imbalance_flag: DominanceFlag = "none"
    is_bpoc: bool = False


class StackedImbalance(BaseModel):
    side: Literal["ask_dominant", "bid_dominant"]
    lo_usd: float
    hi_usd: float
    stack_len: int
    total_btc: float


class SessionStackedZone(BaseModel):
    side: Literal["ask_dominant", "bid_dominant"]
    lo_usd: float
    hi_usd: float
    stack_len: int
    total_btc: float
    state: ZoneState = "ACTIVE"
    from_partial: bool = False
    origin_open_ms: int
    origin_open_utc: str
    origin_open_sgt: str
    mitigated_at_ms: int | None = None
    mitigated_at_utc: str | None = None
    mitigated_at_sgt: str | None = None


class FootprintBar(BaseModel):
    timeframe: TimeframeType
    bar_state: BarState
    minutes_covered: int = 1
    expected_minutes: int = 1
    closed_minutes: int = 0
    live_minutes: int = 0
    bar_coverage_state: CoverageState = "COMPLETE"
    coverage_label: str = ""
    diagonal_imbalance_scope: ImbalanceScope = "primary"
    open_ms: int
    close_ms: int
    open_utc: str
    open_sgt: str
    close_utc: str
    close_sgt: str
    tick_width_usd: float
    open_usd: float
    high_usd: float
    low_usd: float
    close_usd: float
    total_btc: float
    bid_exec_btc: float
    ask_exec_btc: float
    delta_btc: float
    delta_pct: float
    delta_min_btc: float = 0.0
    delta_max_btc: float = 0.0
    delta_finish_ratio: float = 0.0
    cumulative_delta_btc: float = 0.0
    trade_count: int
    bpoc_usd: float
    bpoc_btc: float
    bpoc_rel_pos: float  # 0.0 at bar low -> 1.0 at bar high
    bpoc_concentration_pct: float = 0.0
    bpoc_shift_usd: float | None = None
    bpoc_shift_bins: int | None = None
    bar_val_usd: float
    bar_vah_usd: float
    ask_imbalance_count: int
    bid_imbalance_count: int
    max_ask_stack: int
    max_bid_stack: int
    thin_bins_count: int = 0
    stacked_imbalances: list[StackedImbalance] = Field(default_factory=list)
    unfinished_high: bool | None = None
    unfinished_low: bool | None = None
    price_delta_relation: PriceDeltaRelation = "flat"
    levels: list[PriceLevelRow] = Field(default_factory=list)


class FootprintEnvelope(BaseModel):
    schema_name: str = "m2_btc_footprint_v1"
    schema_version: str = "1.3"
    pack_no: int = 0
    symbol: str = "BTCUSDT"
    vendor: str = "BINANCE_VISION_SPOT"
    transport_state: TransportState = "STALE"
    timeframe: TimeframeType = "5m"
    diagonal_imbalance_scope: ImbalanceScope = "primary"
    base_tick_usd: float = 5.0
    tick_width_usd: float = 10.0
    imbalance_ratio: float = 3.0
    min_level_btc: float = 0.25
    min_imb_btc: float = 1.5
    stack_min_levels: int = 3
    staleness_threshold_seconds: int = 120
    coverage_status: str = "empty"
    minutes_in_memory: int = 0
    trades_in_window: int = 0
    bar_count: int = 0
    generated_at: DualTimestamp = Field(default_factory=DualTimestamp)
    bars: list[FootprintBar] = Field(default_factory=list)
    session_stacked_zones: list[SessionStackedZone] = Field(default_factory=list)


class HealthStatus(BaseModel):
    service: str = "M2 BTC Footprint Hub"
    version: str = "1.3.1"
    status: Literal["OK", "DEGRADED", "STALE", "OFFLINE"] = "STALE"
    symbol: str = "BTCUSDT"
    vendor: str = "BINANCE_VISION_SPOT"
    transport_state: TransportState = "RECONNECTING"
    staleness_threshold_seconds: int = 120
    ws_connected: bool = False
    ws_url_active: str | None = None
    rest_base_active: str | None = None
    backfill_status: str = "pending"
    backfill_pages_used: int = 0
    buffered_trades: int = 0
    minutes_in_memory: int = 0
    last_trade_age_seconds: float | None = None
    last_trade_utc: str | None = None
    last_trade_sgt: str | None = None
    archived_1m_bars_today: int = 0
    archived_5m_bars_today: int = 0
    archive_file_today: str | None = None
    archive_dates_available: list[str] = Field(default_factory=list)
    checked_at: DualTimestamp = Field(default_factory=DualTimestamp)
