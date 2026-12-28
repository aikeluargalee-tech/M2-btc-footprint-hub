# M2 — BTC Footprint Hub Blueprint (V1.1 — Home Footprint Platform)

- **Role:** Fast, neutral, real-time executed order-flow Footprint platform complementing `M1` (slow hourly structure/macro backbone).
- **Single-Source Rollup Architecture:** Consumes one `btcusdt@aggTrade` stream and records closed **`1m` `$5`-resolution buckets** (`data/footprint_1m/YYYY-MM-DD.jsonl`), rolling up additively in milliseconds to **`1m ($5)`**, **`5m ($10)`**, **`15m ($25)`**, **`30m ($25)`**, and **`1H ($50)`**.
- **Timeframe Semantics:**
  - `1m`/`5m`/`15m`: `diagonal_imbalance_scope = "primary"` (`>= 3:1` diagonal & stacked imbalances active).
  - `30m`/`1H`: `diagonal_imbalance_scope = "attenuated_two_way"` (prioritize **`bPOC`**, **net delta per level**, **bar Value Area**, and **Delta Finish**).
- **V1.1 Footprint Metrics:** Exact OHLC, `minutes_covered`/`expected_minutes` (`COMPLETE` | `PARTIAL`), intrabar `delta_min_btc`/`delta_max_btc`/`delta_finish_ratio`, `bpoc_shift_usd`/`bpoc_shift_bins`, `bpoc_concentration_pct`, `thin_bins_count`, `unfinished_high`/`unfinished_low`, plus dual UI views (`Bid × Ask` and `Net Delta | Vol`) and historical UTC date replay.
- **Strict Neutrality & Time Standard:** Zero judgement words (`neutrality.py` enforced in CI). All timestamps strictly **`UTC` and `SGT (UTC+8)`**.
