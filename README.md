# M2 — BTC Footprint Hub (`btc-m2-footprint-hub` V1.3.1)

Home Footprint Platform: standalone, zero-API-key, strictly neutral real-time **Binance Spot `BTCUSDT` Footprint** hub built on a single **`1m` `$5`-bucket rollup engine** powering **`1m`, `5m`, `15m`, `30m`, and `1H`**.

- **Architecture Paper:** [docs/PAPER.md](docs/PAPER.md)
- **Owner Notes & Reminders:** [docs/OWNER_NOTES.md](docs/OWNER_NOTES.md)
- **Master AI Prompt (`M1 + M2`):** [docs/M1_M2_AI_SYSTEM_PROMPT.md](docs/M1_M2_AI_SYSTEM_PROMPT.md)

## Quick Start

```powershell
python -m pip install -e ".[dev]"
python run.py --host 127.0.0.1 --port 8028
```

Open **`http://127.0.0.1:8028`** for the live **shared-Y-axis Footprint strip** with thin **OHLC candle spines**, row-aligned **Visible-Window Volume Profile (`Win VP`)**, sticky bottom footers, passive **`Ref $`** dashed lines, neutral **`P/Δ`** relation tags, independent `bid_imb` / `ask_imb` flags, active/mitigated session stacked zones (default-off `Show MITIGATED`, prior-day `MM-DD` dates), fail-closed staleness badges, and UTC date replay.

## Endpoints

| Endpoint | Purpose |
| :--- | :--- |
| `GET /api/footprint?tf=5m&bars=12&tick=10` | Neutral Footprint bars (`tf`: `1m`, `5m`, `15m`, `30m`, `1h`; `tick` multiple of `$5`) |
| `GET /api/archive/dates` | List saved UTC archive dates (`data/footprint_1m/YYYY-MM-DD.jsonl`) |
| `GET /api/archive?date=YYYY-MM-DD&tf=1h&tick=50` | Replay any saved UTC day rolled up to any TF & `$5`-multiple tick |
| `GET /api/health` | Transport (`LIVE_WS` / `REST_POLL` / `RECONNECTING` / `STALE`), RAM minutes, archive count |
| `GET /api/packet?tf=5m&bars=6&tick=10&format=md` | Neutral Markdown/JSON packet with monotonic `pack_no` (`UTC` + `SGT (UTC+8)`) |
| `WS /ws/footprint` | 1-second forming-bar Footprint updates |

## Hosted GitHub Pages Snapshot (30-min Best-Effort)

- **Viewer:** https://aikeluargalee-tech.github.io/M2-btc-footprint-hub/
- **Public Neutral Feeds:** `data/footprint_{1m,5m,15m,30m,1h}.json`, `data/health.json`, `data/packet_5m.md`, `data/packet_1h.md`
- Rebuilt every **30 minutes (`:14` and `:44` UTC)** via `.github/workflows/pages.yml` (`STATIC_SNAPSHOT`). Note that stateless Pages runners backfill ~30m, so `30m`/`1h` truthfully show `PARTIAL` coverage; run locally on `127.0.0.1:8028` for `COMPLETE` 24h+ local memory and live WebSocket streaming.

## Non-Negotiable Standards

- **Strict Neutrality:** Uses `bid_exec_btc` / `ask_exec_btc`, `ask_dominant` / `bid_dominant` — zero judgement words (`neutrality.py` enforced in CI).
- **Timezone Standard:** Strictly **`UTC`** and **`SGT (UTC+8)`**.
- **Tests:** `python -m pytest -v`
