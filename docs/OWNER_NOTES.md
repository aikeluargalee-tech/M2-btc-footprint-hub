# M2 Owner Notes & Reminders

Keep this file handy as a quick, plain-English checklist of how to operate **M2 (`M2-btc-footprint-hub` V1.3.1)** day-to-day and what honest status flags to expect.

## 1. Quick Reference URLs & Paths

- **GitHub Repository:** https://github.com/aikeluargalee-tech/M2-btc-footprint-hub (`main`)
- **Live Pages Viewer (30-min static snapshot):** https://aikeluargalee-tech.github.io/M2-btc-footprint-hub/
- **Public JSON Feeds (GitHub Pages):**
  - `https://aikeluargalee-tech.github.io/M2-btc-footprint-hub/data/footprint_1m.json`
  - `https://aikeluargalee-tech.github.io/M2-btc-footprint-hub/data/footprint_5m.json`
  - `https://aikeluargalee-tech.github.io/M2-btc-footprint-hub/data/footprint_15m.json`
  - `https://aikeluargalee-tech.github.io/M2-btc-footprint-hub/data/footprint_30m.json`
  - `https://aikeluargalee-tech.github.io/M2-btc-footprint-hub/data/footprint_1h.json`
  - `https://aikeluargalee-tech.github.io/M2-btc-footprint-hub/data/health.json`
- **Public Markdown Packets (GitHub Pages):**
  - `https://aikeluargalee-tech.github.io/M2-btc-footprint-hub/data/packet_5m.md`
  - `https://aikeluargalee-tech.github.io/M2-btc-footprint-hub/data/packet_1h.md`
- **Manual Snapshot Refresh (`pages.yml`):** https://github.com/aikeluargalee-tech/M2-btc-footprint-hub/actions/workflows/pages.yml
- **Live Host Dashboard:** `http://127.0.0.1:8028`
- **Live Host Folder:** `C:\Users\aikel\.gemini\antigravity\scratch\M2-btc-footprint-hub`
- **Daily UTC Archive Folder (untracked runtime data):** `data/footprint_1m/YYYY-MM-DD.jsonl`

## 2. Host Live Mode vs. Hosted GitHub Pages Mode

| Aspect | Host Live Mode (`http://127.0.0.1:8028`) | GitHub Pages Mode (`pages.yml`) |
| :--- | :--- | :--- |
| **Feed & Transport** | Live WebSocket (`btcusdt@aggTrade`) + REST fallback (`LIVE_WS` / `REST_POLL`) | Stateless REST backfill snapshot (`STATIC_SNAPSHOT`) |
| **Update Cadence** | 1-second forming-bar WebSocket push | Every 30 min best-effort (`:14, :44 UTC`), plus manual `workflow_dispatch` |
| **1H / 30m Coverage** | **`COMPLETE`** (`60/60m`, `30/30m`) once warmed up or loaded from `data/footprint_1m/` | Truthfully **`PARTIAL`** (~30–35m REST backfill on each fresh runner) |
| **UTC Archive Replay** | Enabled (`/api/archive/dates` & `/api/archive?date=YYYY-MM-DD`) | Not available (stateless runner discards temp archive) |
| **Best Use** | Active chart reading, full 1H delta profiles, historical replay | Away-from-PC quick check & fallback feed for `btc-2027-companion` |

## 3. How to Start, Stop & Refresh Anytime

- **Start live server (Windows PowerShell):**
  ```powershell
  cd C:\Users\aikel\.gemini\antigravity\scratch\M2-btc-footprint-hub
  python run.py --host 127.0.0.1 --port 8028
  ```
- **Stop live server:** Press `Ctrl+C` in the running terminal window.
- **Run full automated verification:** `python -m pytest -v` (checks engine math, edge-bin bounds, neutrality, UTC/SGT formatting, archive deduplication, API, and static build).
- **Refresh GitHub Pages snapshot manually:** Open `actions/workflows/pages.yml` → click **Run workflow** → **Run workflow** (~35–50 seconds).
- **Note on GitHub's free cron:** `pages.yml` schedules `14,44 * * * *` (UTC), intentionally 2 minutes before `btc-2027-companion` (`:16, :46 UTC`), though GitHub may delay or skip scheduled runs under load.

## 4. Reading the 5 Timeframes & UI Views

M2 records **once** at `1m` `$5` base resolution and rolls up additively in milliseconds to all 5 timeframes:

| Timeframe | Default Tick | `diagonal_imbalance_scope` | What to Focus On |
| :--- | :--- | :--- | :--- |
| **`1m`** | `$5` | `primary` | Microscope: instant delta flip, unfinished high/low inside key zones |
| **`5m`** | `$10` | `primary` (default) | Execution sweet spot: `bPOC`, `>= 3:1` diagonal & `>= 3`-bin stacked imbalances, `delta %` |
| **`15m`** | `$25` | `primary` | Session confirmation: `bPOC` migration, bar delta %, stacked imbalances |
| **`30m`** | `$25` | `attenuated_two_way` | Auction rotation: `bar_val`–`bar_vah` shift, `bPOC` migration |
| **`1h`** | `$50` | `attenuated_two_way` | Delta-split mini Volume Profile: **`1H bPOC`**, net delta per level (`ask_exec_btc - bid_exec_btc`), bar VA, and Delta Finish |

- **Shared-Y-Axis Footprint Strip + OHLC Spine + `Win VP` Rail (V1.3 / V1.3.1):** All visible bars align on one unified right-side price rail (`max_high` → `min_low`, `max-height: 84vh`) with thin OHLC candle spines beside each bar, row-aligned Visible-Window Volume Profile (`vwPOC`, 70% `VAH`/`VAL`, explicit fail-closed coverage badge), passive `Ref $` dashed levels (`localStorage`, never stretching `MAX_STRIP_ROWS = 160`), and sticky bottom footers (`Vol`, `Δ / Δ%`, `P/Δ`, `Δ Min/Max`, `Δ Fin`, `bPOC`, `Conc/Rel`, `CVD`, `Thin/Unf`, `Imb A/B`).
- **Session Stacked Zones Panel (V1.3.1):** `Show MITIGATED` defaults to **unchecked** so active zones stay clean; prior-day UTC/SGT timestamps include `MM-DD` dates.
- **Independent `bid_imb` / `ask_imb` + Per-TF Volume Floor (V1.2):** Both sides of the same row can highlight simultaneously (`B+A` in Markdown, `"dual_dominant"` in derived JSON `imbalance_flag`) instead of canceling to `none`, and thin wick dust is blocked by `min_imb_btc_by_tf` (`1m: 0.5`, `5m: 1.5`, `15m: 2.5`, `30m: 3.0`, `1h: 5.0 BTC`).
- **Forming Coverage & Native-Tick `Unf H/L` (V1.2):** Forming bars display explicit `4/5 CLOSED + 1 LIVE` (never `5/5 COMPLETE` while open). `Unf H/L` evaluates at native exchange tick (`N/A` on legacy archived rows).
- **UI View Toggle:** Switch between **`Bid × Ask`** (classic two-column Footprint ladder) and **`Net Delta | Vol`** (delta-split mini profile per price bin) with heat shading.
- **Copy Packet Button:** Calls `GET /api/packet?tf=...&format=md` (schema `m2_btc_footprint_v1` v`1.3`, monotonic `pack_no`, dual `UTC` & `SGT (UTC+8)` timestamps, `Window VP` summary parity, `| P/Δ |` tags, all `ACTIVE` zones + 5 most recent `MITIGATED` zones with omitted count, and latest bar ladder with `Imb (B/A)`).
- **Cache-Busting & Freshness (V1.3.1):** Static assets use `?v=1.3.1` query strings and `Cache-Control: no-store, must-revalidate` middleware on `/` and `/static/*`.
- **Edge-Bin Safety (fixed in `fa7bfc3`):** Top bin never fires false `bid_dominant` and bottom bin never fires false `ask_dominant`; zero-neighbor interior bins also require dominant side > same-level opposite side.

## 5. Honest Status Flags (Not Errors)

- **`PARTIAL` (`bar_coverage_state`):** Bar has fewer than expected 1m buckets (e.g., `14/60m` after a fresh start or during a forming hour). Never silently padded.
- **`PARTIAL_CAPPED` (`coverage_status`):** Cold-start REST backfill hit `max_rest_pages: 25` (~35 minutes) intentionally to keep startup fast (no slow 12h backfill).
- **`REST_POLL` / `RECONNECTING`:** Live WebSocket dropped and M2 is automatically polling Binance Vision REST while reconnecting.
- **`STALE`:** No recent trade arrived within freshness expectations (check network connectivity).
- **`STATIC_SNAPSHOT`:** Viewing the hosted GitHub Pages export rather than live `127.0.0.1:8028`.

## 6. Core Boundaries & Maintenance Reminders

- **Keep M2 separate from M1:** `M1` is the slow hourly canonical backbone (zero Footprint). `M2` is the sole canonical owner of fast tick-aggregated Footprint telemetry.
- **Strict neutrality contract:** Zero standalone judgement words (`buy`, `sell`, `bullish`, `bearish`, `verdict`, `signal`, `long_buildup`, `short_buildup`, `accumulate`, `distribute`) in any JSON key, enum, or Markdown packet — enforced by `src/btc_m2_footprint/neutrality.py` and `pytest`. Always use `bid_exec_btc` / `ask_exec_btc` and `ask_dominant` / `bid_dominant`.
- **Zero-API-key public endpoints:** Primary host is `data-api.binance.vision` / `wss://data-stream.binance.vision/ws/btcusdt@aggTrade` (no API keys required).
- **Security & Git hygiene:** Never commit `.env`, secrets, `data/footprint_1m/`, `data/footprint_5m/`, `data/*.db*`, or `site/`.
- **Timezone rule:** All timestamps must be displayed and formatted strictly in **`UTC` and `SGT (UTC+8)`** (or `MYT` when referring to Malaysian context).
- **GitHub sync before backup:** Always commit and push changes to `origin/main` and verify `git status -sb` shows zero `[ahead]`/`[behind]` drift before creating any recovery backup ZIP.
