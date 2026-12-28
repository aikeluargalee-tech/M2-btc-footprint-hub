"""Live WebSocket + REST backfill Footprint collector and standalone library API."""

from __future__ import annotations

import asyncio
import contextlib
import json
import math
from pathlib import Path
from typing import Any

import httpx
import websockets

from btc_m2_footprint.archive import FootprintArchive
from btc_m2_footprint.config_loader import M2Config, load_config
from btc_m2_footprint.engine import aggregate_footprint_bars
from btc_m2_footprint.models import (
    AggTrade,
    DualTimestamp,
    FootprintEnvelope,
    HealthStatus,
    TimeframeType,
    TransportState,
)
from btc_m2_footprint.time_utils import dual_timestamp, to_iso_sgt, to_iso_utc, utc_date_partition, utc_now_ms


def _parse_binance_rest_trade(raw: dict[str, Any]) -> AggTrade | None:
    try:
        return AggTrade(
            agg_id=int(raw["a"]),
            price=float(raw["p"]),
            qty_btc=float(raw["q"]),
            ts_ms=int(raw["T"]),
            maker_is_bid=bool(raw["m"]),
        )
    except (KeyError, TypeError, ValueError):
        return None


def _parse_binance_ws_trade(raw: dict[str, Any]) -> AggTrade | None:
    try:
        return AggTrade(
            agg_id=int(raw["a"]),
            price=float(raw["p"]),
            qty_btc=float(raw["q"]),
            ts_ms=int(raw["T"]),
            maker_is_bid=bool(raw["m"]),
        )
    except (KeyError, TypeError, ValueError):
        return None


def generate_synthetic_trades(anchor_price: float = 49000.0, minutes: int = 35, now_ms: int | None = None) -> list[AggTrade]:
    """Deterministic synthetic aggTrades for offline tests and demos."""
    ref_ms = utc_now_ms() if now_ms is None else now_ms
    start_ms = ref_ms - minutes * 60 * 1000
    trades: list[AggTrade] = []
    agg_id = 1
    step_ms = 2000
    ts = start_ms
    while ts <= ref_ms:
        phase = (ts - start_ms) / 1000.0
        px = round(anchor_price + math.sin(phase / 90.0) * 60.0 + math.cos(phase / 35.0) * 20.0, 2)
        qty = round(0.15 + abs(math.sin(phase / 17.0)) * 0.45, 5)
        maker_is_bid = (int(phase) % 5) in (0, 2)
        trades.append(AggTrade(agg_id=agg_id, price=px, qty_btc=qty, ts_ms=ts, maker_is_bid=maker_is_bid))
        agg_id += 1
        ts += step_ms
    return trades


class FootprintCollector:
    """Maintains a deduplicated rolling aggTrade buffer via WS + REST backfill/fallback."""

    def __init__(self, cfg: M2Config, offline: bool = False) -> None:
        self.cfg = cfg
        self.offline = offline
        self.archive = FootprintArchive(cfg.archive_abs_dir)
        self._trades: dict[int, AggTrade] = {}
        self._ws_connected: bool = False
        self._ws_url_active: str | None = None
        self._rest_base_active: str | None = None
        self._backfill_status: str = "offline" if offline else "pending"
        self._backfill_pages_used: int = 0
        self._last_trade_ms: int | None = None
        self._pack_counter: int = 0
        self._stop_event = asyncio.Event()
        self._tasks: list[asyncio.Task[None]] = []

    def _ingest_trades(self, items: list[AggTrade]) -> int:
        added = 0
        for tr in items:
            if tr.agg_id not in self._trades:
                self._trades[tr.agg_id] = tr
                added += 1
            if self._last_trade_ms is None or tr.ts_ms > self._last_trade_ms:
                self._last_trade_ms = tr.ts_ms
        return added

    def _prune_buffer(self, now_ms: int | None = None) -> None:
        ref = utc_now_ms() if now_ms is None else now_ms
        cutoff = ref - self.cfg.feeds.buffer_retention_minutes * 60 * 1000
        if len(self._trades) > 1000:
            self._trades = {aid: t for aid, t in self._trades.items() if t.ts_ms >= cutoff}

    async def backfill_rest(self, minutes: int | None = None, max_pages: int | None = None) -> str:
        """Walk backward from latest Binance Vision aggTrades up to max_pages."""
        if self.offline:
            synth = generate_synthetic_trades(minutes=minutes or self.cfg.feeds.backfill_minutes)
            self._ingest_trades(synth)
            self._backfill_status = "offline_synthetic"
            self._backfill_pages_used = 0
            self.flush_closed_5m_archive()
            return self._backfill_status

        target_min = minutes or self.cfg.feeds.backfill_minutes
        cap_pages = max_pages or self.cfg.feeds.max_rest_pages
        now_ms = utc_now_ms()
        start_target_ms = now_ms - target_min * 60 * 1000
        pages = 0
        active_base: str | None = None
        status = "failed"

        async with httpx.AsyncClient(timeout=self.cfg.feeds.http_timeout_seconds) as client:
            for base in self.cfg.feeds.rest_bases:
                try:
                    r = await client.get(f"{base}/api/v3/aggTrades", params={"symbol": self.cfg.service.symbol, "limit": 1000})
                    if r.status_code != 200:
                        continue
                    batch_raw = r.json()
                    if not isinstance(batch_raw, list) or not batch_raw:
                        continue
                    active_base = base
                    self._rest_base_active = base
                    batch = [t for item in batch_raw if (t := _parse_binance_rest_trade(item)) is not None]
                    self._ingest_trades(batch)
                    pages = 1
                    oldest_id = min(t.agg_id for t in batch)
                    oldest_ms = min(t.ts_ms for t in batch)
                    status = "complete"

                    while oldest_ms > start_target_ms and pages < cap_pages:
                        from_id = max(0, oldest_id - 1000)
                        if from_id == oldest_id:
                            break
                        rp = await client.get(
                            f"{base}/api/v3/aggTrades",
                            params={"symbol": self.cfg.service.symbol, "fromId": from_id, "limit": 1000},
                        )
                        pages += 1
                        if rp.status_code != 200:
                            status = "partial_http_error"
                            break
                        praw = rp.json()
                        if not isinstance(praw, list) or not praw:
                            break
                        pbatch = [t for item in praw if (t := _parse_binance_rest_trade(item)) is not None]
                        if not pbatch:
                            break
                        self._ingest_trades(pbatch)
                        new_oldest_id = min(t.agg_id for t in pbatch)
                        new_oldest_ms = min(t.ts_ms for t in pbatch)
                        if new_oldest_id >= oldest_id:
                            break
                        oldest_id = new_oldest_id
                        oldest_ms = new_oldest_ms

                    if oldest_ms > start_target_ms and pages >= cap_pages:
                        status = "partial_capped"
                    break
                except (httpx.HTTPError, ValueError):
                    continue

        self._backfill_status = status
        self._backfill_pages_used = pages
        if active_base:
            self.flush_closed_5m_archive()
        return status

    async def _ws_loop(self) -> None:
        while not self._stop_event.is_set():
            connected_once = False
            for url in self.cfg.feeds.ws_urls:
                if self._stop_event.is_set():
                    break
                try:
                    async with websockets.connect(url, open_timeout=8, ping_interval=20, ping_timeout=20) as ws:
                        self._ws_connected = True
                        self._ws_url_active = url
                        connected_once = True
                        while not self._stop_event.is_set():
                            try:
                                raw_msg = await asyncio.wait_for(ws.recv(), timeout=10.0)
                            except asyncio.TimeoutError:
                                continue
                            data = json.loads(raw_msg)
                            tr = _parse_binance_ws_trade(data)
                            if tr is not None:
                                self._ingest_trades([tr])
                except Exception:
                    self._ws_connected = False
                    self._ws_url_active = None
                    if self._stop_event.is_set():
                        break
            if not connected_once:
                await asyncio.sleep(3.0)

    async def _rest_fallback_loop(self) -> None:
        while not self._stop_event.is_set():
            await asyncio.sleep(self.cfg.feeds.rest_poll_seconds)
            if self._stop_event.is_set() or self._ws_connected:
                continue
            base = self._rest_base_active or self.cfg.feeds.rest_bases[0]
            try:
                async with httpx.AsyncClient(timeout=self.cfg.feeds.http_timeout_seconds) as client:
                    r = await client.get(
                        f"{base}/api/v3/aggTrades",
                        params={"symbol": self.cfg.service.symbol, "limit": 1000},
                    )
                if r.status_code == 200:
                    self._rest_base_active = base
                    batch = [t for item in r.json() if (t := _parse_binance_rest_trade(item)) is not None]
                    self._ingest_trades(batch)
            except (httpx.HTTPError, ValueError):
                pass

    async def _maintenance_loop(self) -> None:
        while not self._stop_event.is_set():
            await asyncio.sleep(5.0)
            if self._stop_event.is_set():
                break
            self._prune_buffer()
            self.flush_closed_5m_archive()

    def flush_closed_5m_archive(self, now_ms: int | None = None) -> int:
        if not self._trades:
            return 0
        bars_5m = aggregate_footprint_bars(
            list(self._trades.values()),
            timeframe="5m",
            tick_width_usd=float(self.cfg.footprint.default_ticks.get("5m", 10.0)),
            bars_limit=24,
            imbalance_ratio=self.cfg.footprint.imbalance_ratio,
            min_level_btc=self.cfg.footprint.min_level_btc,
            stack_min_levels=self.cfg.footprint.stack_min_levels,
            now_ms=now_ms,
        )
        return self.archive.append_closed_bars(bars_5m)

    async def start(self) -> None:
        self._stop_event.clear()
        await self.backfill_rest()
        if not self.offline:
            self._tasks = [
                asyncio.create_task(self._ws_loop()),
                asyncio.create_task(self._rest_fallback_loop()),
                asyncio.create_task(self._maintenance_loop()),
            ]

    async def stop(self) -> None:
        self._stop_event.set()
        for task in self._tasks:
            task.cancel()
        for task in self._tasks:
            with contextlib.suppress(asyncio.CancelledError):
                await task
        self._tasks.clear()
        self._ws_connected = False

    def transport_state(self, now_ms: int | None = None) -> TransportState:
        if self.offline:
            return "OFFLINE"
        if self._backfill_status == "partial_capped" and not self._ws_connected:
            return "PARTIAL_CAPPED"
        if self._ws_connected:
            return "LIVE_WS"
        ref = utc_now_ms() if now_ms is None else now_ms
        if self._last_trade_ms is not None and (ref - self._last_trade_ms) <= 15_000:
            return "REST_POLL"
        if self._trades:
            return "RECONNECTING"
        return "STALE"

    def snapshot_envelope(
        self,
        timeframe: TimeframeType = "5m",
        bars_limit: int = 12,
        tick_width_usd: float | None = None,
        increment_pack: bool = False,
        now_ms: int | None = None,
    ) -> FootprintEnvelope:
        ref = utc_now_ms() if now_ms is None else now_ms
        if increment_pack or self._pack_counter == 0:
            self._pack_counter += 1
        tick = float(tick_width_usd or self.cfg.footprint.default_ticks.get(timeframe, 10.0))
        trades_list = list(self._trades.values())
        bars = aggregate_footprint_bars(
            trades_list,
            timeframe=timeframe,
            tick_width_usd=tick,
            bars_limit=bars_limit,
            imbalance_ratio=self.cfg.footprint.imbalance_ratio,
            min_level_btc=self.cfg.footprint.min_level_btc,
            stack_min_levels=self.cfg.footprint.stack_min_levels,
            now_ms=ref,
        )
        cov = self._backfill_status if bars else "empty"
        return FootprintEnvelope(
            pack_no=self._pack_counter,
            symbol=self.cfg.service.symbol,
            vendor=self.cfg.service.vendor,
            transport_state=self.transport_state(ref),
            timeframe=timeframe,
            tick_width_usd=tick,
            imbalance_ratio=self.cfg.footprint.imbalance_ratio,
            min_level_btc=self.cfg.footprint.min_level_btc,
            stack_min_levels=self.cfg.footprint.stack_min_levels,
            coverage_status=cov,
            trades_in_window=len(trades_list),
            bar_count=len(bars),
            generated_at=DualTimestamp.model_validate(dual_timestamp(ref)),
            bars=bars,
        )

    def health(self, now_ms: int | None = None) -> HealthStatus:
        ref = utc_now_ms() if now_ms is None else now_ms
        age_sec = max(0.0, (ref - self._last_trade_ms) / 1000.0) if self._last_trade_ms is not None else None
        tstate = self.transport_state(ref)
        status = "OFFLINE" if self.offline else ("OK" if tstate in ("LIVE_WS", "REST_POLL") else ("DEGRADED" if tstate in ("RECONNECTING", "PARTIAL_CAPPED") else "STALE"))
        today = utc_date_partition(ref)
        return HealthStatus(
            service=self.cfg.service.name,
            version=self.cfg.service.version,
            status=status,  # type: ignore[arg-type]
            symbol=self.cfg.service.symbol,
            vendor=self.cfg.service.vendor,
            transport_state=tstate,
            ws_connected=self._ws_connected,
            ws_url_active=self._ws_url_active,
            rest_base_active=self._rest_base_active,
            backfill_status=self._backfill_status,
            backfill_pages_used=self._backfill_pages_used,
            buffered_trades=len(self._trades),
            last_trade_age_seconds=round(age_sec, 2) if age_sec is not None else None,
            last_trade_utc=to_iso_utc(self._last_trade_ms) if self._last_trade_ms else None,
            last_trade_sgt=to_iso_sgt(self._last_trade_ms) if self._last_trade_ms else None,
            archived_5m_bars_today=self.archive.count_bars_for_date(today),
            archive_file_today=str(self.archive.file_for_date(today)),
            checked_at=DualTimestamp.model_validate(dual_timestamp(ref)),
        )


async def fetch_recent_footprint(
    tf: TimeframeType = "5m",
    bars: int = 6,
    tick_width_usd: float = 10.0,
    max_pages: int = 20,
    offline: bool = False,
    config_path: Path | None = None,
) -> FootprintEnvelope:
    """Reusable standalone async helper for any downstream Python project."""
    cfg = load_config(config_path)
    collector = FootprintCollector(cfg, offline=offline)
    minutes = max(15, bars * (1 if tf == "1m" else 5 if tf == "5m" else 15) + 5)
    await collector.backfill_rest(minutes=minutes, max_pages=max_pages)
    return collector.snapshot_envelope(timeframe=tf, bars_limit=bars, tick_width_usd=tick_width_usd, increment_pack=True)


def fetch_recent_footprint_sync(
    tf: TimeframeType = "5m",
    bars: int = 6,
    tick_width_usd: float = 10.0,
    max_pages: int = 20,
    offline: bool = False,
    config_path: Path | None = None,
) -> FootprintEnvelope:
    """Synchronous convenience wrapper around fetch_recent_footprint."""
    return asyncio.run(
        fetch_recent_footprint(
            tf=tf,
            bars=bars,
            tick_width_usd=tick_width_usd,
            max_pages=max_pages,
            offline=offline,
            config_path=config_path,
        )
    )
