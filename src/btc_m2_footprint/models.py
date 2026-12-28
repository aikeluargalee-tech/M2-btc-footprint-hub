"""Strict Pydantic v2 neutral models for M2 BTC Footprint Hub."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

TransportState = Literal["LIVE_WS", "REST_POLL", "PARTIAL_CAPPED", "RECONNECTING", "STALE", "OFFLINE", "STATIC_SNAPSHOT"]
BarState = Literal["CLOSED", "FORMING"]
DominanceFlag = Literal["none", "ask_dominant", "bid_dominant"]
TimeframeType = Literal["1m", "5m", "15m"]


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


class PriceLevelRow(BaseModel):
    bin_lo: float
    bin_hi: float
    bid_exec_btc: float
    ask_exec_btc: float
    total_btc: float
    delta_btc: float
    imbalance_flag: DominanceFlag = "none"
    is_bpoc: bool = False


class StackedImbalance(BaseModel):
    side: Literal["ask_dominant", "bid_dominant"]
    lo_usd: float
    hi_usd: float
    stack_len: int
    total_btc: float


class FootprintBar(BaseModel):
    timeframe: TimeframeType
    bar_state: BarState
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
    cumulative_delta_btc: float = 0.0
    trade_count: int
    bpoc_usd: float
    bpoc_btc: float
    bpoc_rel_pos: float  # 0.0 at bar low -> 1.0 at bar high
    bar_val_usd: float
    bar_vah_usd: float
    ask_imbalance_count: int
    bid_imbalance_count: int
    max_ask_stack: int
    max_bid_stack: int
    stacked_imbalances: list[StackedImbalance] = Field(default_factory=list)
    unfinished_high: bool
    unfinished_low: bool
    levels: list[PriceLevelRow] = Field(default_factory=list)


class FootprintEnvelope(BaseModel):
    schema_name: str = "m2_btc_footprint_v1"
    schema_version: str = "1.0"
    pack_no: int = 0
    symbol: str = "BTCUSDT"
    vendor: str = "BINANCE_VISION_SPOT"
    transport_state: TransportState = "STALE"
    timeframe: TimeframeType = "5m"
    tick_width_usd: float = 10.0
    imbalance_ratio: float = 3.0
    min_level_btc: float = 0.25
    stack_min_levels: int = 3
    coverage_status: str = "empty"
    trades_in_window: int = 0
    bar_count: int = 0
    generated_at: DualTimestamp = Field(default_factory=DualTimestamp)
    bars: list[FootprintBar] = Field(default_factory=list)


class HealthStatus(BaseModel):
    service: str = "M2 BTC Footprint Hub"
    version: str = "1.0.0"
    status: Literal["OK", "DEGRADED", "STALE", "OFFLINE"] = "STALE"
    symbol: str = "BTCUSDT"
    vendor: str = "BINANCE_VISION_SPOT"
    transport_state: TransportState = "RECONNECTING"
    ws_connected: bool = False
    ws_url_active: str | None = None
    rest_base_active: str | None = None
    backfill_status: str = "pending"
    backfill_pages_used: int = 0
    buffered_trades: int = 0
    last_trade_age_seconds: float | None = None
    last_trade_utc: str | None = None
    last_trade_sgt: str | None = None
    archived_5m_bars_today: int = 0
    archive_file_today: str | None = None
    checked_at: DualTimestamp = Field(default_factory=DualTimestamp)
