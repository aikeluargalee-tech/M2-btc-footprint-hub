# M2 — BTC Footprint Hub Blueprint (V1.3.1 — Unified Single-Page Footprint Platform)

- **Role:** Fast, neutral, real-time executed order-flow Footprint platform complementing `M1` (slow hourly structure/macro backbone).
- **Single-Source Rollup Architecture:** Consumes one `btcusdt@aggTrade` stream and records closed **`1m` `$5`-resolution buckets** (`data/footprint_1m/YYYY-MM-DD.jsonl`, including native exchange-tick extreme volumes), rolling up additively in milliseconds to **`1m ($5)`**, **`5m ($10)`**, **`15m ($25)`**, **`30m ($25)`**, and **`1H ($50)`**.
- **Timeframe Semantics:**
  - `1m`/`5m`/`15m`: `diagonal_imbalance_scope = "primary"` (`>= 3:1` diagonal & stacked imbalances active with per-TF `min_imb_btc` floor: `0.5 / 1.5 / 2.5 BTC`).
  - `30m`/`1H`: `diagonal_imbalance_scope = "attenuated_two_way"` (prioritize **`bPOC`**, **net delta per level**, **bar Value Area**, and **Delta Finish**; floors `3.0 / 5.0 BTC`).
- **V1.2 Telemetry & UI Upgrades:**
  - Fail-closed live data-age ticking (`now_utc - data_timestamp_utc`), amber/red `STALE` badge (`> 120s` or `STATIC_SNAPSHOT`), silent-WS detection, and explicit `STATIC SNAPSHOT` Source indicator.
  - Independent `bid_imb` / `ask_imb` booleans (plus derived `imbalance_flag` including `"dual_dominant"` so simultaneous diagonal imbalances never cancel out).
  - Persistent, mitigation-aware session stacked zones (`ACTIVE` / `MITIGATED`, `PARTIAL`/`FORMING` bars excluded by default).
  - Explicit forming coverage (`4/5 CLOSED + 1 LIVE`, never `5/5 COMPLETE` while open) and native exchange-tick `Unf H/L` (`N/A` on legacy buckets).
  - Single **shared-Y-axis Footprint strip** with sticky right price rail, active-zone horizontal bands, independent left/right cell highlights, and reserved Phase 3 `session-vp-rail` slot.
- **V1.3 / V1.3.1 Unified `/` Polish (Option B):**
  - Strictly factual `price_delta_relation` (`aligned` | `up_delta_neg` | `dn_delta_pos` | `flat`) in models, engine, footer (`P/Δ`), and Markdown packets (`ALIGN` / `UP/Δ-` / `DN/Δ+` / `FLAT`).
  - Thin OHLC candle spine mapped beside every bar column in the shared-Y-axis strip.
  - Row-aligned Visible-Window Volume Profile rail (`Win VP` in `data-slot="session-vp-rail"`: `vwPOC`, 70% `VAH`/`VAL`, explicit fail-closed coverage badge) mirrored 1:1 in Markdown packets (`Window VP` summary line).
  - Lightweight comma-separated `Ref $` input (`localStorage`) drawing passive horizontal dashed lines without stretching the strip past `MAX_STRIP_ROWS = 160` (off-range prices summarized neutrally above the strip).
  - V1.3.1 ergonomics & packet hygiene: sticky bottom `<tfoot>` footers, `max-height: 84vh` strip, default-off `Show MITIGATED`, prior-day `MM-DD` dates in UI, 5-row `MITIGATED` cap in Markdown packets, and `?v=1.3.1` cache-busting + `Cache-Control: no-store, must-revalidate` middleware.
- **Strict Neutrality & Time Standard:** Zero judgement words (`neutrality.py` enforced in CI). All timestamps strictly **`UTC` and `SGT (UTC+8)`**.
