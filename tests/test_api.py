from pathlib import Path

from fastapi.testclient import TestClient

from btc_m2_footprint.api import create_app
from btc_m2_footprint.collector import fetch_recent_footprint_sync
from btc_m2_footprint.config_loader import load_config
from btc_m2_footprint.neutrality import scan_neutrality


def test_api_v13_end_to_end_and_archive_replay_offline(tmp_path: Path):
    cfg = load_config().model_copy(deep=True)
    cfg.storage.archive_dir = str(tmp_path / "fp_1m")
    app = create_app(cfg=cfg, offline=True, start_collector=True)

    with TestClient(app) as client:
        r_html = client.get("/")
        assert r_html.status_code == 200
        assert "V1.3.1" in r_html.text
        assert "fp-strip-container" in r_html.text
        assert "inp-ref-levels" in r_html.text
        assert "vp-summary-bar" in r_html.text
        assert "?v=1.3.1" in r_html.text
        assert 'id="chk-show-mitigated" type="checkbox">' in r_html.text
        assert "no-store" in r_html.headers.get("cache-control", "")

        r_js = client.get("/static/app.js?v=1.3.1")
        assert r_js.status_code == 200
        assert "no-store" in r_js.headers.get("cache-control", "")

        r_h = client.get("/api/health")
        assert r_h.status_code == 200
        hj = r_h.json()
        assert hj["version"] == "1.3.1"
        assert hj["staleness_threshold_seconds"] == 120
        assert hj["archived_1m_bars_today"] >= 1
        assert len(hj["archive_dates_available"]) == 1
        assert scan_neutrality(hj) == []

        for tf, tick in (("1m", 5), ("5m", 10), ("15m", 25), ("30m", 25), ("1h", 50)):
            r_fp = client.get(f"/api/footprint?tf={tf}&bars=6&tick={tick}")
            assert r_fp.status_code == 200
            fp = r_fp.json()
            assert fp["schema_version"] == "1.3"
            assert "session_stacked_zones" in fp
            assert "price_delta_relation" in fp["bars"][0]
            assert fp["bar_count"] >= 1
            assert scan_neutrality(fp) == []

        # Non-multiple of $5 tick rejected with 400
        r_bad = client.get("/api/footprint?tf=5m&tick=13")
        assert r_bad.status_code == 400

        # Archive dates & replay endpoint
        r_dates = client.get("/api/archive/dates")
        assert r_dates.status_code == 200
        date_utc = r_dates.json()["dates"][0]
        r_arch = client.get(f"/api/archive?date={date_utc}&tf=1h&tick=50")
        assert r_arch.status_code == 200
        assert r_arch.json()["bar_count"] >= 1
        assert scan_neutrality(r_arch.json()) == []

        r_pkt = client.get("/api/packet?tf=1h&bars=4&tick=50&format=md")
        assert r_pkt.status_code == 200
        assert "Pack #" in r_pkt.text
        assert "v`1.3`" in r_pkt.text
        assert "attenuated_two_way" in r_pkt.text
        assert "Imb (B/A)" in r_pkt.text
        assert "| P/Δ |" in r_pkt.text
        assert scan_neutrality(r_pkt.text) == []


def test_silent_ws_fails_closed_to_stale():
    from btc_m2_footprint.collector import FootprintCollector
    cfg = load_config().model_copy(deep=True)
    col = FootprintCollector(cfg, offline=False)
    col._ws_connected = True
    col._last_trade_ms = 1_000_000
    assert col.transport_state(now_ms=1_000_000 + 30_000) == "LIVE_WS"
    assert col.transport_state(now_ms=1_000_000 + 180_000) == "STALE"


def test_importable_library_helper_offline():
    env = fetch_recent_footprint_sync(tf="30m", bars=2, tick_width_usd=25.0, offline=True)
    assert env.bar_count >= 1
    assert scan_neutrality(env.model_dump()) == []
