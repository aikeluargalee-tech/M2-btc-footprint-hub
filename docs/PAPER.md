# M2: BTC Footprint Hub — Architecture & Protocol Paper (`m2_btc_footprint_v1` v1.3 · v1.3.1)

## Abstract

**M2: BTC Footprint Hub** (`btc-m2-footprint-hub` v`1.3.1`, repository `M2-btc-footprint-hub`) is a standalone, zero-API-key, strictly neutral real-time **Binance Spot `BTCUSDT` Footprint platform**. It solves the fundamental cadence mismatch between slow hourly market-structure hubs (such as `M1`) and fast executed order-flow Footprints by consuming a single live `btcusdt@aggTrade` WebSocket stream, recording completed **`1m` `$5`-resolution base buckets** in UTC-partitioned JSONL (`data/footprint_1m/YYYY-MM-DD.jsonl`), and rolling them up additively in milliseconds into **`1m ($5)`**, **`5m ($10)`**, **`15m ($25)`**, **`30m ($25)`**, and **`1h ($50)`**. All telemetry enforces strict lexical neutrality (`neutrality.py`) and dual **`UTC` / `SGT (UTC+8)`** timestamp pinning (`time_utils.py`).

---

## 1. Purpose & Non-Negotiable Architectural Constraints

1. **Strict Separation from M1:** `M1` (`M1-btc-master-data-packet-hub`) owns slow hourly REST telemetry (macro, options, ETF flows, on-chain, S/R, Volume Profiles, news). `M2` is the sole canonical owner of fast tick-aggregated Footprint telemetry so neither codebase compromises its cadence or reliability.
2. **Single-Source Additive Rollup (`1m` `$5` Base):** Rather than opening five parallel feeds or storing redundant bars per timeframe, M2 aggregates raw `AggTrade` events once into `BaseMinuteBucket` records at `$5` tick width. Because executed volume at price is strictly additive, any higher timeframe (`5m`, `15m`, `30m`, `1h`) and any exact multiple of `$5` tick width can be computed deterministically on demand.
3. **Zero-API-Key Public Primary Feeds:** Streams `wss://data-stream.binance.vision/ws/btcusdt@aggTrade` (fallback `wss://stream.binance.com:9443/ws/btcusdt@aggTrade`) and polls/backfills REST from `https://data-api.binance.vision` (fallback `https://api.binance.com`).
4. **Fail-Closed Honesty & Fast Cold Start:** Cold-start REST backfill is intentionally capped at `backfill_minutes: 35` and `max_rest_pages: 25` to keep startup fast (seconds, not minutes). Missing minutes are never silently interpolated; every bar explicitly reports `minutes_covered`, `expected_minutes`, and `bar_coverage_state` (`COMPLETE` vs `PARTIAL`).
5. **Strict Neutrality Contract:** Executed order flow is labeled solely by resting-side mechanics: `bid_exec_btc` (`maker_is_bid=true`) and `ask_exec_btc` (`maker_is_bid=false`), with dominance flags `ask_dominant` / `bid_dominant`. `neutrality.py` enforces zero standalone judgement words across JSON keys, enum values, and Markdown packets.
6. **Mandatory Dual `UTC` and `SGT (UTC+8)` Timezone Pinning:** Internal clocks, bar boundaries, and archive partitions use `UTC`. Every machine and human timestamp emitted by `time_utils.py` explicitly pairs `UTC` and `SGT` (`UTC+08:00`).

---

## 2. System Architecture & Data Pipeline

```text
Binance Vision WS (btcusdt@aggTrade) + REST Fallback (data-api.binance.vision)
                                  │
                                  ▼
                FootprintCollector (collector.py)
        ├── Cold-start REST backfill (capped: 35m / 25 pages)
        ├── Live AggTrade dedup buffer (90m retention, by agg_id)
        └── Preloads today/yesterday UTC JSONL archive on startup
                                  │
                                  ▼
      build_base_minute_buckets() → BaseMinuteBucket (1m, $5 bins)
         ├── CLOSED minutes persisted to data/footprint_1m/YYYY-MM-DD.jsonl
         └── Deduplicated append-only by open_ms (archive.py)
                                  │
                                  ▼
            rollup_footprint_bars() (engine.py)
      1m ($5) │ 5m ($10) │ 15m ($25) │ 30m ($25) │ 1h ($50)
                                  │
         ┌────────────────────────┼────────────────────────┐
         ▼                        ▼                        ▼
  FastAPI + WS Server     Static Pages Builder      Importable Library
  (127.0.0.1:8028)        (pages.yml :14,:44 UTC)   (btc_m2_footprint)
```

- **Pure Python Stdlib Archive:** Unlike `pyarrow`/Parquet stacks that can hit OS application-control DLL blocks on Windows, `FootprintArchive` writes append-only UTF-8 JSONL partitioned strictly by UTC date (`YYYY-MM-DD.jsonl`), ensuring zero native DLL issues and trivial inspection/replay.
- **No Forming-Bar Archival:** `append_closed_minutes()` strictly skips any minute where `close_ms > ref`, guaranteeing persisted archive lines represent finalized closed `1m` buckets only.

---

## 3. Multi-Timeframe Rollup Math & Footprint Metrics

### 3.1 Re-Binning & Validation
- `validate_tick_multiple(tick_width_usd, base_tick_usd=5.0)` rejects any tick width `< 5.0` or non-integer multiple of `base_tick_usd` (raising `ValueError` / HTTP `400`).
- Price-bucket mapping: `src_idx = int(math.floor(price / base_tick_usd))`, rolled up via `dst_idx = int(math.floor((src_idx * m_base + 1e-9) / tick_width_usd))`.
- Exact bar OHLC is derived from the ordered `BaseMinuteBucket` sequence (`open_usd = mins[0].open_usd`, `close_usd = mins[-1].close_usd`, `high_usd = max(high)`, `low_usd = min(low)`).

### 3.2 Intrabar Delta & Finish Ratio
- Cumulative intrabar delta tracks running `delta_min_btc` and `delta_max_btc` across ordered `AggTrade` events within each `1m` bucket, then shifts cumulatively (`cum_d + m.delta_min_btc`, `cum_d + m.delta_max_btc`) during multi-minute rollups.
- `delta_finish_ratio = (delta_btc - delta_min_btc) / (delta_max_btc - delta_min_btc)` (defaults to `0.5` when span is `<= 1e-9`).

### 3.3 Diagonal Imbalances, Edge-Bin Bounds & Scope
Default parameters (`config/m2.yaml`): `imbalance_ratio: 3.0`, `min_level_btc: 0.25`, `stack_min_levels: 3`, `thin_bin_max_btc: 0.05`.

For each sorted price bin `idx` within `[min_i, max_i]`, comparing against diagonal neighbors `prev_bid = bins[idx - 1][0]` and `next_ask = bins[idx + 1][1]`:

- **`ask_imb` (bool):** requires `idx > min_i`, `ask_v >= min_imb_btc`, AND either `(prev_bid == 0.0 and ask_v > bid_v)` or `(prev_bid > 0.0 and ask_v >= prev_bid * imbalance_ratio)`.
- **`bid_imb` (bool):** requires `idx < max_i`, `bid_v >= min_imb_btc`, AND either `(next_ask == 0.0 and bid_v > ask_v)` or `(next_ask > 0.0 and bid_v >= next_ask * imbalance_ratio)`.
- **Independent Side Flags & Per-TF Floor (v1.2):** `bid_imb` and `ask_imb` evaluate independently so thick bins exceeding `3.0x` on both diagonals emit `bid_imb=True, ask_imb=True` (derived `imbalance_flag="dual_dominant"`) without canceling contiguous stacks. Default `min_imb_btc_by_tf`: `1m=0.5`, `5m=1.5`, `15m=2.5`, `30m=3.0`, `1h=5.0 BTC`.
- **Edge-Bin Safety:** Requiring `idx > min_i` / `idx < max_i` prevents top and bottom boundary bins from firing false diagonal imbalances against non-existent out-of-bar bins; requiring `ask_v > bid_v` / `bid_v > ask_v` guards zero-volume interior neighbors.
- **Persistent Mitigation-Aware Stacked Zones (v1.2):** `rollup_footprint_session()` scans contiguous `>= 3`-bin runs across the full in-RAM/archived session (not just the visible `bars_limit` viewport), excludes `PARTIAL` and `FORMING` bars by default, and transitions `ACTIVE` → `MITIGATED` once a subsequent bar trades fully through (`ask_dominant`: `low_usd <= lo_usd`; `bid_dominant`: `high_usd >= hi_usd`).
- **Timeframe Scope (`imbalance_scope_for_tf`):** `"primary"` for `1m`, `5m`, `15m`; `"attenuated_two_way"` for `30m`, `1h` (because two-way rotation over 30–60 minutes fills both sides repeatedly and washes out 3:1 diagonal ratios).

### 3.4 bPOC, Value Area, Thin Bins & Unfinished Auctions
- **`bPOC`:** Bin index maximizing `bid_exec_btc + ask_exec_btc`; midpoint `bpoc_usd = (poc_idx + 0.5) * tick_width_usd`. Tracks `bpoc_rel_pos` (`0.0` at low to `1.0` at high), `bpoc_concentration_pct`, and bar-over-bar `bpoc_shift_usd` / `bpoc_shift_bins`.
- **70% Bar Value Area (`_compute_value_area`):** Expands outward from `poc_idx` taking the larger adjacent bin volume until `>= 70%` of `total_btc` is covered (`bar_val_usd`, `bar_vah_usd`).
- **Thin Bins:** Count of bins in `[min_i, max_i]` with total volume `<= thin_bin_max_btc` (`0.05 BTC`).
- **Unfinished High / Low (Native Exchange Tick, v1.2):** `BaseMinuteBucket` stores exact `high_bid_btc` / `high_ask_btc` at `high_usd` and `low_bid_btc` / `low_ask_btc` at `low_usd`. `_native_extreme_unfinished()` returns `True` only when both resting sides executed at the exact extreme price across touching minutes, and fails closed to `None` (`N/A`) on legacy archived rows lacking native fields.
- **Price–Delta Relation (v1.3):** Strictly neutral per-bar factual tag `price_delta_relation` (`aligned` | `up_delta_neg` | `dn_delta_pos` | `flat`) emitted in JSON, sticky footer (`P/Δ`), and Markdown packets (`ALIGN` / `UP/Δ-` / `DN/Δ+` / `FLAT`).

---

## 4. Data Contract, Neutrality & Time Standards

- **Schema:** `m2_btc_footprint_v1` v`1.3` (`src/btc_m2_footprint/models.py`).
- **Core Pydantic v2 Models:** `DualTimestamp`, `AggTrade`, `BaseMinuteBucket` (with optional native extreme volumes), `PriceLevelRow` (`bid_imb`, `ask_imb`, derived `imbalance_flag`), `StackedImbalance`, `SessionStackedZone` (`ACTIVE` | `MITIGATED`), `FootprintBar` (`closed_minutes`, `live_minutes`, `coverage_label`, nullable `unfinished_high`/`unfinished_low`, `price_delta_relation`), `FootprintEnvelope`, `HealthStatus`.
- **Forbidden Neutrality Regex (`neutrality.py`):**
  `\b(buy|sell|bullish|bearish|verdict|signal|long_buildup|short_buildup|accumulate|distribute)\b` (case-insensitive), recursively scanning all dictionary keys, string values, lists, and rendered Markdown.
- **Timezone Module (`time_utils.py`):** Pins `UTC = timezone.utc` and `SGT = timezone(timedelta(hours=8), name="SGT")`. `dual_timestamp()` outputs `utc`, `sgt`, `epoch_ms`, and `display` (`YYYY-MM-DD HH:MM:SS UTC | YYYY-MM-DD HH:MM:SS SGT`).

---

## 5. Operational Surfaces & Downstream Integration

### 5.1 HTTP & WebSocket API (`api.py`, default `http://127.0.0.1:8028`)
| Endpoint | Purpose |
| :--- | :--- |
| `GET /` | Live Footprint web viewer (`Bid × Ask` / `Net Delta | Vol` + UTC archive replay) |
| `GET /api/health` | `HealthStatus` (transport state, WS active, RAM minutes, archive counts, dual timestamps) |
| `GET /api/footprint?tf=5m&bars=12&tick=10` | Live `FootprintEnvelope` (`tf`: `1m/5m/15m/30m/1h`, `bars`: `1–60`, `tick`: `$5` multiple `<= 500`) |
| `GET /api/archive/dates` | List available `YYYY-MM-DD` UTC archive partitions |
| `GET /api/archive?date=YYYY-MM-DD&tf=1h&bars=48&tick=50` | Replay any saved UTC date rolled up to any TF & `$5`-multiple tick |
| `GET /api/packet?tf=5m&bars=6&tick=10&format=md` | Monotonic `pack_no` neutral Markdown (`md`) or combined `json` packet |
| `WS /ws/footprint` | 1-second forming-bar `5m` snapshot push |

### 5.2 GitHub Actions & Static Pages (`ci.yml`, `pages.yml`)
- **`ci.yml`:** Runs `python -m pytest -v` on Python 3.11 for every push/PR to `main`.
- **`pages.yml`:** Runs on cron `14,44 * * * *` (UTC, 2 min ahead of `btc-2027-companion`), `workflow_dispatch`, and pushes to `main`. Executes `pytest`, builds `site/` via `python -m btc_m2_footprint.static_build --out-dir site`, asserts neutrality on every JSON/MD artifact, and deploys to GitHub Pages.
- **Downstream Consumer Pattern (`btc-2027-companion`):** Read `http://127.0.0.1:8028/api/footprint?tf=5m&bars=6` first with automatic fallback to `https://aikeluargalee-tech.github.io/M2-btc-footprint-hub/data/footprint_5m.json`.

---

## 6. Verification Summary & Known Scope Boundaries

- **Automated Tests (`tests/`):** `16 passed` covering diagonal/stacked imbalances, dual simultaneous non-cancellation, `min_imb_btc` dust floor, forming coverage (`4/5 CLOSED + 1 LIVE`), native-tick `Unf H/L` + legacy `N/A`, session zone persistence/mitigation/partial exclusion, `price_delta_relation` factual tags, `Window VP` Markdown parity & 5-row `MITIGATED` cap, silent-WS `STALE` fail-closed, `?v=1.3.1` cache-bust + `no-store` headers, edge-bin bounds, strict JSON/Markdown neutrality, UTC JSONL archive deduplication, dual UTC/SGT formatting, FastAPI endpoints/replay, and offline static Pages build.
- **Known Scope Boundaries (v1.3.1):**
  1. Single-venue Spot (`BINANCE_VISION_SPOT` `BTCUSDT`) — perpetual futures trades are out of scope in v1.3.1.
  2. Cold-start REST backfill caps at 25 pages (~35 minutes); full `1h` bars require live uptime or preloaded `data/footprint_1m/*.jsonl`.
  3. Stateless GitHub Pages runners truthfully show `STATIC_SNAPSHOT` + live ticking `Data Age` and `PARTIAL` coverage on `30m`/`1h` (no multi-day archive replay on Pages).
  4. Strict observational telemetry only — M2 produces zero trade recommendations, entry prices, or directional verdicts.
  5. Visible-Window Volume Profile (`Win VP`) sums visible viewport bars only; 48h session `cPOC`/`pPOC` remain deferred to a future v1.4 evaluation.

---

## Appendix A — Repository Module Inventory

| Path | Responsibility |
| :--- | :--- |
| `config/m2.yaml` | Feeds, backfill caps, default ticks, imbalance/stack/thin-bin thresholds, archive path |
| `run.py` | Uvicorn launcher (`--host 127.0.0.1 --port 8028 --offline`) |
| `src/btc_m2_footprint/models.py` | Strict Pydantic v2 neutral contracts (`m2_btc_footprint_v1` v`1.3`) |
| `src/btc_m2_footprint/time_utils.py` | Explicit `UTC` / `SGT (UTC+8)` formatting, bar open alignment, UTC date partitions |
| `src/btc_m2_footprint/neutrality.py` | Recursive lexical scanner forbidding judgement/direction words |
| `src/btc_m2_footprint/config_loader.py` | YAML configuration schema loader (`M2Config`) |
| `src/btc_m2_footprint/engine.py` | `1m` `$5` base builder + native extremes, `rollup_footprint_session()`, Value Area, independent `bid_imb`/`ask_imb`, `price_delta_relation`, edge-bin guards |
| `src/btc_m2_footprint/archive.py` | Append-only UTC JSONL archive & deduplicated reader (`data/footprint_1m/`) |
| `src/btc_m2_footprint/collector.py` | Live WS `aggTrade` stream, REST backfill/fallback, RAM retention, envelope builder |
| `src/btc_m2_footprint/packet.py` | Neutral Markdown packet renderer (`pack_no`, `Window VP` parity, `P/Δ`, 5-row `MITIGATED` cap, dual `UTC` / `SGT`) |
| `src/btc_m2_footprint/api.py` | FastAPI HTTP + WebSocket server + `no-store` static middleware (`/api/footprint`, `/api/archive`, `/api/health`, `/api/packet`, `/ws/footprint`) |
| `src/btc_m2_footprint/static_build.py` | GitHub Pages static snapshot generator (`footprint_{1m..1h}.json`, `health.json`, `packet_{5m,1h}.md`) |
| `src/btc_m2_footprint/web/*` | Unified shared-Y-axis viewer (`index.html`, `app.js`, `styles.css`: OHLC spines, `Win VP` rail, bounded `Ref $`, sticky footers, live staleness timer) |
| `docs/{PAPER,OWNER_NOTES}.md` | Canonical Markdown paper & owner checklist in repo |
| `.github/workflows/{ci,pages}.yml` | Continuous test suite & 30-min GitHub Pages deployment |
