import asyncio
import json
from pathlib import Path

from btc_m2_footprint.neutrality import scan_neutrality
from btc_m2_footprint.static_build import build_static_site


def test_static_pages_build_v13_offline_and_neutral(tmp_path: Path):
    out_dir = tmp_path / "site"
    summary = asyncio.run(build_static_site(out_dir=out_dir, offline=True, pack_no_override=9))
    assert summary["pack_no"] == 9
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
        "data/footprint_30m.json",
        "data/footprint_1h.json",
        "data/packet_5m.md",
        "data/packet_1h.md",
    ):
        assert (out_dir / rel).exists(), f"Missing {rel}"

    built_html = (out_dir / "index.html").read_text(encoding="utf-8")
    assert "window.M2_STATIC_MODE = true;" in built_html
    assert "./app.js?v=1.3.1" in built_html
    assert "./styles.css?v=1.3.1" in built_html

    for jf in ("health.json", "footprint_1m.json", "footprint_5m.json", "footprint_15m.json", "footprint_30m.json", "footprint_1h.json"):
        payload = json.loads((out_dir / "data" / jf).read_text(encoding="utf-8"))
        assert payload["transport_state"] == "STATIC_SNAPSHOT"
        if jf.startswith("footprint_"):
            assert payload["schema_version"] == "1.3"
        assert scan_neutrality(payload) == []

    for mf in ("packet_5m.md", "packet_1h.md"):
        md = (out_dir / "data" / mf).read_text(encoding="utf-8")
        assert "Pack #9" in md
        assert "v`1.3`" in md
        assert "**Window VP (" in md
        assert "| P/Δ |" in md
        assert "STATIC_SNAPSHOT" in md
        assert "UTC" in md and "SGT (UTC+8)" in md
        assert scan_neutrality(md) == []
