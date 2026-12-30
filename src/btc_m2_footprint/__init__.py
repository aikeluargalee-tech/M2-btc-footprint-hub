"""M2: Home Footprint Platform — neutral real-time BTCUSDT 1m $5-bucket rollup hub (V1.3.1)."""

from btc_m2_footprint.collector import fetch_recent_footprint, fetch_recent_footprint_sync
from btc_m2_footprint.engine import (
    aggregate_footprint_bars,
    build_base_minute_buckets,
    rollup_footprint_bars,
    rollup_footprint_session,
)
from btc_m2_footprint.neutrality import scan_neutrality

__version__ = "1.3.1"

__all__ = [
    "__version__",
    "aggregate_footprint_bars",
    "build_base_minute_buckets",
    "fetch_recent_footprint",
    "fetch_recent_footprint_sync",
    "rollup_footprint_bars",
    "rollup_footprint_session",
    "scan_neutrality",
]
