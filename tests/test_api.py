from pathlib import Path

from fastapi.testclient import TestClient

from btc_m2_footprint.api import create_app
from btc_m2_footprint.collector import fetch_recent_footprint_sync
from btc_m2_footprint.config_loader import load_config
from btc_m2_footprint.neutrality import scan_neutrality


def test_api_end_to_end_and_neutrality_offline(tmp_path: Path):
    cfg = load_config().model_copy(deep=True)
    cfg.storage.archive_dir = str(tmp_path / "fp_archive")
    app = create_app(cfg=cfg, offline=True, start_collector=True)

    with TestClient(app) as client:
        r_html = client.get("/")
        assert r_html.status_code == 200
        assert "BTC Footprint Hub" in r_html.text

        r_h = client.get("/api/health")
        assert r_h.status_code == 200
        hj = r_h.json()
        assert hj["archived_5m_bars_today"] >= 1
        assert scan_neutrality(hj) == []

        r_fp = client.get("/api/footprint?tf=5m&bars=6&tick=10")
        assert r_fp.status_code == 200
        fp = r_fp.json()
        assert fp["bar_count"] >= 1
        assert scan_neutrality(fp) == []

        r_pkt = client.get("/api/packet?tf=5m&bars=4&tick=10&format=md")
        assert r_pkt.status_code == 200
        assert "Pack #" in r_pkt.text
        assert "UTC" in r_pkt.text and "SGT (UTC+8)" in r_pkt.text
        assert scan_neutrality(r_pkt.text) == []


def test_importable_library_helper_offline():
    env = fetch_recent_footprint_sync(tf="5m", bars=4, tick_width_usd=10.0, offline=True)
    assert env.bar_count >= 1
    assert scan_neutrality(env.model_dump()) == []
