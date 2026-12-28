"""M2: Neutral real-time BTCUSDT executed order-flow Footprint hub."""

from btc_m2_footprint.collector import fetch_recent_footprint, fetch_recent_footprint_sync
from btc_m2_footprint.engine import aggregate_footprint_bars
from btc_m2_footprint.neutrality import scan_neutrality

__version__ = "1.0.0"

__all__ = [
    "__version__",
    "aggregate_footprint_bars",
    "fetch_recent_footprint",
    "fetch_recent_footprint_sync",
    "scan_neutrality",
]
