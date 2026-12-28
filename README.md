# M2 — BTC Footprint Hub (`btc-m2-footprint-hub`)

Standalone, zero-API-key, strictly neutral real-time **Binance Spot `BTCUSDT` Footprint** telemetry hub designed to complement `M1` (slow hourly structure/macro hub).

## Quick Start

```powershell
python -m pip install -e ".[dev]"
python run.py --host 127.0.0.1 --port 8028
```

Open **`http://127.0.0.1:8028`** to inspect the live multi-bar `Bid × Ask` Footprint ladder viewer.

## Endpoints

| Endpoint | Purpose |
| :--- | :--- |
| `GET /api/footprint?tf=5m&bars=12&tick=10` | Neutral Footprint bars, `bPOC`, diagonal/stacked imbalances, unfinished auctions, full ladders |
| `GET /api/health` | Transport (`LIVE_WS` / `REST_POLL` / `RECONNECTING` / `STALE`), trade age, archive count |
| `GET /api/packet?tf=5m&bars=6&tick=10&format=md` | Neutral Markdown/JSON packet with monotonic `pack_no` (`UTC` + `SGT (UTC+8)`) |
| `WS /ws/footprint` | 1-second forming-bar Footprint updates |

## Importable Python Library

```python
from btc_m2_footprint import fetch_recent_footprint_sync

envelope = fetch_recent_footprint_sync(tf="5m", bars=6, tick_width_usd=10.0)
print(envelope.bars[-1].bpoc_usd, envelope.bars[-1].delta_btc)
```

## Hosted GitHub Pages Snapshot (30-min Best-Effort)

- **Viewer:** https://aikeluargalee-tech.github.io/M2-btc-footprint-hub/
- **Public Neutral Feeds:**
  - `https://aikeluargalee-tech.github.io/M2-btc-footprint-hub/data/footprint_5m.json` (`1m` & `15m` also published)
  - `https://aikeluargalee-tech.github.io/M2-btc-footprint-hub/data/health.json`
  - `https://aikeluargalee-tech.github.io/M2-btc-footprint-hub/data/packet_5m.md`
- Rebuilt every **30 minutes (`:14` and `:44` UTC)** via `.github/workflows/pages.yml` (2 minutes ahead of `btc-2027-companion`). Clearly tagged **`STATIC_SNAPSHOT`**; run `python run.py` locally on `127.0.0.1:8028` for real-time `LIVE_WS` streaming.

## Non-Negotiable Standards

- **Strict Neutrality:** Uses `bid_exec_btc` / `ask_exec_btc` and `ask_dominant` / `bid_dominant` — zero judgement words (`neutrality.py` enforced in CI).
- **Timezone Standard:** Strictly **`UTC`** and **`SGT (UTC+8)`**.
- **UTC Closed-Bar Archive:** Persists completed closed 5m bars to `data/footprint_5m/YYYY-MM-DD.jsonl` (gitignored, deduplicated by `open_ms`).

## Tests

```powershell
python -m pytest -v
```
