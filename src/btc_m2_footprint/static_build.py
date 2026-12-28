"""Static GitHub Pages snapshot builder for M2 BTC Footprint Hub V1.1.

Exports 1m / 5m / 15m / 30m / 1h JSON envelopes + health.json + packet_5m.md + packet_1h.md
without touching local data/footprint_1m/. Fails loudly on any neutrality violation.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import shutil
import tempfile
from pathlib import Path
from typing import Any

from btc_m2_footprint.collector import FootprintCollector
from btc_m2_footprint.config_loader import M2Config, load_config
from btc_m2_footprint.neutrality import scan_neutrality
from btc_m2_footprint.packet import render_footprint_packet


def _assert_neutral(obj: Any, label: str) -> None:
    violations = scan_neutrality(obj)
    if violations:
        raise ValueError(f"Neutrality violation in {label}: {violations}")


async def build_static_site(
    out_dir: Path,
    cfg: M2Config | None = None,
    offline: bool = False,
    pack_no_override: int | None = None,
) -> dict[str, Any]:
    base_cfg = (cfg or load_config()).model_copy(deep=True)
    web_dir = Path(__file__).resolve().parent / "web"
    data_dir = out_dir / "data"
    out_dir.mkdir(parents=True, exist_ok=True)
    data_dir.mkdir(parents=True, exist_ok=True)

    if pack_no_override is not None:
        pack_no = int(pack_no_override)
    else:
        env_run = os.getenv("GITHUB_RUN_NUMBER", "").strip()
        pack_no = int(env_run) if env_run.isdigit() else 1

    with tempfile.TemporaryDirectory() as td:
        base_cfg.storage.archive_dir = str(Path(td) / "pages_fp_1m")
        collector = FootprintCollector(base_cfg, offline=offline)
        await collector.backfill_rest()

        hlth = collector.health()
        hlth.transport_state = "STATIC_SNAPSHOT"
        hlth.status = "OK" if hlth.buffered_trades > 0 else "STALE"
        _assert_neutral(hlth.model_dump(), "health.json")
        (data_dir / "health.json").write_text(hlth.model_dump_json(indent=2), encoding="utf-8")

        specs = (
            ("1m", 12, float(base_cfg.footprint.default_ticks.get("1m", 5.0))),
            ("5m", 12, float(base_cfg.footprint.default_ticks.get("5m", 10.0))),
            ("15m", 8, float(base_cfg.footprint.default_ticks.get("15m", 25.0))),
            ("30m", 6, float(base_cfg.footprint.default_ticks.get("30m", 25.0))),
            ("1h", 4, float(base_cfg.footprint.default_ticks.get("1h", 50.0))),
        )
        envs = {}
        for tf, bars_lim, tick in specs:
            env = collector.snapshot_envelope(
                timeframe=tf,  # type: ignore[arg-type]
                bars_limit=bars_lim,
                tick_width_usd=tick,
                increment_pack=False,
            )
            env.pack_no = pack_no
            env.transport_state = "STATIC_SNAPSHOT"
            _assert_neutral(env.model_dump(), f"footprint_{tf}.json")
            (data_dir / f"footprint_{tf}.json").write_text(env.model_dump_json(indent=2), encoding="utf-8")
            envs[tf] = env

        for tf in ("5m", "1h"):
            packet_md = render_footprint_packet(envs[tf], hlth)
            _assert_neutral(packet_md, f"packet_{tf}.md")
            (data_dir / f"packet_{tf}.md").write_text(packet_md, encoding="utf-8")

    (out_dir / ".nojekyll").write_text("", encoding="utf-8")
    shutil.copy2(web_dir / "styles.css", out_dir / "styles.css")
    shutil.copy2(web_dir / "app.js", out_dir / "app.js")
    html = (web_dir / "index.html").read_text(encoding="utf-8")
    html = html.replace('href="/static/styles.css"', 'href="./styles.css"')
    html = html.replace(
        '<script src="/static/app.js"></script>',
        '<script>window.M2_STATIC_MODE = true;</script>\n  <script src="./app.js"></script>',
    )
    (out_dir / "index.html").write_text(html, encoding="utf-8")

    env_5m = envs["5m"]
    return {
        "pack_no": pack_no,
        "generated_at_utc": env_5m.generated_at.utc,
        "generated_at_sgt": env_5m.generated_at.sgt,
        "transport_state": env_5m.transport_state,
        "coverage_status": env_5m.coverage_status,
        "minutes_in_memory": env_5m.minutes_in_memory,
        "buffered_trades": hlth.buffered_trades,
        "bars_5m": env_5m.bar_count,
        "bars_1h": envs["1h"].bar_count,
        "out_dir": str(out_dir),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Build static GitHub Pages snapshot for M2 BTC Footprint Hub V1.1")
    parser.add_argument("--out-dir", default="site")
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--pack-no", type=int, default=None)
    args = parser.parse_args()
    summary = asyncio.run(build_static_site(Path(args.out_dir), offline=args.offline, pack_no_override=args.pack_no))
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
