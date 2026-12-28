import asyncio
import json
from pathlib import Path

from btc_m2_footprint.neutrality import scan_neutrality
from btc_m2_footprint.static_build import build_static_site


def test_static_pages_build_offline_and_neutral(tmp_path: Path):
    out_dir = tmp_path / "site"
    summary = asyncio.run(build_static_site(out_dir=out_dir, offline=True, pack_no_override=5))
    assert summary["pack_no"] == 5
    assert summary["transport_state"] == "STATIC_SNAPSHOT"

    for rel in (
        ".nojekyll",
        "index.html",
        "styles.css",
        "app.js",
        "data/health.json",
        "data/footprint_1m.json",
        "data/footprint_5m.json",
        "data/footprint_15m.json",
        "data/packet_5m.md",
    ):
        assert (out_dir / rel).exists(), f"Missing {rel}"

    html = (out_dir / "index.html").read_text(encoding="utf-8")
    assert "window.M2_STATIC_MODE = true;" in html
    assert "./styles.css" in html
    assert "./app.js" in html

    for jf in ("health.json", "footprint_1m.json", "footprint_5m.json", "footprint_15m.json"):
        payload = json.loads((out_dir / "data" / jf).read_text(encoding="utf-8"))
        assert payload["transport_state"] == "STATIC_SNAPSHOT"
        assert scan_neutrality(payload) == []

    fp5 = json.loads((out_dir / "data/footprint_5m.json").read_text(encoding="utf-8"))
    assert fp5["pack_no"] == 5
    assert fp5["bar_count"] >= 1

    md = (out_dir / "data/packet_5m.md").read_text(encoding="utf-8")
    assert "Pack #5" in md
    assert "UTC" in md and "SGT (UTC+8)" in md
    assert scan_neutrality(md) == []
