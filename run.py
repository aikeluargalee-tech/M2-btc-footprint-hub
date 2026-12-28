"""Single CLI entrypoint for M2 BTC Footprint Hub."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

import uvicorn  # noqa: E402

from btc_m2_footprint.api import create_app  # noqa: E402
from btc_m2_footprint.config_loader import load_config  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description="M2 BTC Footprint Hub (neutral real-time order-flow server)")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8028)
    parser.add_argument("--offline", action="store_true")
    args = parser.parse_args()

    cfg = load_config(ROOT / "config" / "m2.yaml")
    app = create_app(cfg=cfg, offline=args.offline, start_collector=True)
    print(f"M2 BTC Footprint Hub starting at http://{args.host}:{args.port} (offline={args.offline})")
    uvicorn.run(app, host=args.host, port=args.port, log_level="info")


if __name__ == "__main__":
    main()
