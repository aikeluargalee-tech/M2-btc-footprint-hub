"""Typed YAML configuration loader for M2 BTC Footprint Hub."""

from __future__ import annotations

from pathlib import Path

import yaml
from pydantic import BaseModel, Field


def project_root() -> Path:
    return Path(__file__).resolve().parents[2]


class ServiceCfg(BaseModel):
    name: str = "M2 BTC Footprint Hub"
    version: str = "1.3.0"
    symbol: str = "BTCUSDT"
    vendor: str = "BINANCE_VISION_SPOT"
    timezone_internal: str = "UTC"
    timezone_display: list[str] = Field(default_factory=lambda: ["UTC", "SGT (UTC+8)"])


class FeedsCfg(BaseModel):
    ws_urls: list[str] = Field(
        default_factory=lambda: [
            "wss://data-stream.binance.vision/ws/btcusdt@aggTrade",
            "wss://stream.binance.com:9443/ws/btcusdt@aggTrade",
        ]
    )
    rest_bases: list[str] = Field(
        default_factory=lambda: ["https://data-api.binance.vision", "https://api.binance.com"]
    )
    http_timeout_seconds: float = 8.0
    backfill_minutes: int = 35
    max_rest_pages: int = 25
    rest_poll_seconds: float = 5.0
    buffer_retention_minutes: int = 90
    staleness_threshold_seconds: int = 120


class FootprintCfg(BaseModel):
    base_tick_usd: float = 5.0
    default_ticks: dict[str, float] = Field(
        default_factory=lambda: {"1m": 5.0, "5m": 10.0, "15m": 25.0, "30m": 25.0, "1h": 50.0}
    )
    imbalance_ratio: float = 3.0
    min_level_btc: float = 0.25
    min_imb_btc_by_tf: dict[str, float] = Field(
        default_factory=lambda: {"1m": 0.5, "5m": 1.5, "15m": 2.5, "30m": 3.0, "1h": 5.0}
    )
    stack_min_levels: int = 3
    thin_bin_max_btc: float = 0.05

    def min_imb_for_tf(self, tf: str) -> float:
        return float(self.min_imb_btc_by_tf.get(tf, self.min_level_btc))


class StorageCfg(BaseModel):
    archive_dir: str = "data/footprint_1m"


class M2Config(BaseModel):
    root_dir: Path
    service: ServiceCfg = Field(default_factory=ServiceCfg)
    feeds: FeedsCfg = Field(default_factory=FeedsCfg)
    footprint: FootprintCfg = Field(default_factory=FootprintCfg)
    storage: StorageCfg = Field(default_factory=StorageCfg)

    @property
    def archive_abs_dir(self) -> Path:
        p = Path(self.storage.archive_dir)
        return p if p.is_absolute() else (self.root_dir / p)


def load_config(config_path: Path | None = None) -> M2Config:
    root = project_root()
    path = config_path or (root / "config" / "m2.yaml")
    raw = {}
    if path.exists():
        loaded = yaml.safe_load(path.read_text(encoding="utf-8"))
        if isinstance(loaded, dict):
            raw = loaded
    return M2Config(root_dir=root, **raw)
