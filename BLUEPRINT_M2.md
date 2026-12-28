# M2 — BTC Footprint Hub Blueprint (V1.0)

- **Role:** Fast, neutral, real-time executed order-flow telemetry backbone complementing `M1` (slow hourly structure/macro backbone).
- **Venue (V1):** Binance Vision Spot (`BTCUSDT` `aggTrade` stream — zero API keys).
- **Canonical Time:** Internal `UTC` (`...Z` + epoch ms). All UI clocks, packets, and logs display **`UTC` and `SGT (UTC+8)`**.
- **Strict Neutrality Policy:** Zero standalone judgement or direction words. All keys and enums report factual executed measurements (`bid_exec_btc`, `ask_exec_btc`, `ask_dominant`, `bid_dominant`, `unfinished_high`, `unfinished_low`). Enforced automatically by `neutrality.py` + `pytest`.
- **Interfaces:**
  1. `GET /api/footprint?tf=5m&bars=12&tick=10` — canonical JSON envelope
  2. `GET /api/health` — transport, latency, backfill coverage, and archive status
  3. `GET /api/packet?tf=5m&bars=6&tick=10&format=md` — neutral Markdown/JSON packet with monotonic `pack_no`
  4. `WS /ws/footprint` — 1-second live forming-bar ladder stream
  5. Importable Python package `btc_m2_footprint` (`fetch_recent_footprint`, `fetch_recent_footprint_sync`, `aggregate_footprint_bars`)
  6. Closed-bar archive `data/footprint_5m/YYYY-MM-DD.jsonl` (UTC date partitioned, deduplicated by `open_ms`)
