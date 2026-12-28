"""FastAPI HTTP/WebSocket server for M2 BTC Footprint Hub."""

from __future__ import annotations

import asyncio
import contextlib
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Query, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, HTMLResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles

from btc_m2_footprint.collector import FootprintCollector
from btc_m2_footprint.config_loader import M2Config, load_config
from btc_m2_footprint.models import FootprintEnvelope, HealthStatus, TimeframeType
from btc_m2_footprint.packet import render_footprint_packet


def create_app(cfg: M2Config | None = None, offline: bool = False, start_collector: bool = True) -> FastAPI:
    m2_cfg = cfg or load_config()
    collector = FootprintCollector(m2_cfg, offline=offline)
    web_dir = Path(__file__).resolve().parent / "web"
    ws_clients: set[WebSocket] = set()

    @contextlib.asynccontextmanager
    async def lifespan(_app: FastAPI):
        bcast_task: asyncio.Task[None] | None = None
        if start_collector:
            await collector.start()

            async def _broadcast_loop() -> None:
                while True:
                    await asyncio.sleep(1.0)
                    if not ws_clients:
                        continue
                    payload = collector.snapshot_envelope(timeframe="5m", bars_limit=6, increment_pack=False).model_dump_json()
                    dead: list[WebSocket] = []
                    for ws in list(ws_clients):
                        try:
                            await ws.send_text(payload)
                        except Exception:
                            dead.append(ws)
                    for ws in dead:
                        ws_clients.discard(ws)

            bcast_task = asyncio.create_task(_broadcast_loop())
        yield
        if bcast_task is not None:
            bcast_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await bcast_task
        if start_collector:
            await collector.stop()

    app = FastAPI(title="M2 BTC Footprint Hub", version="1.0.0", lifespan=lifespan)
    app.state.collector = collector

    if web_dir.exists():
        app.mount("/static", StaticFiles(directory=str(web_dir)), name="static")

    @app.get("/", response_class=HTMLResponse)
    async def index() -> Any:
        f = web_dir / "index.html"
        return FileResponse(str(f)) if f.exists() else HTMLResponse("<h1>M2 BTC Footprint Hub</h1>")

    @app.get("/api/health", response_model=HealthStatus)
    async def get_health() -> HealthStatus:
        return collector.health()

    @app.get("/api/footprint", response_model=FootprintEnvelope)
    async def get_footprint(
        tf: TimeframeType = Query("5m"),
        bars: int = Query(12, ge=1, le=60),
        tick: float | None = Query(None, gt=0.0, le=500.0),
    ) -> FootprintEnvelope:
        return collector.snapshot_envelope(timeframe=tf, bars_limit=bars, tick_width_usd=tick, increment_pack=False)

    @app.get("/api/packet")
    async def get_packet(
        tf: TimeframeType = Query("5m"),
        bars: int = Query(6, ge=1, le=24),
        tick: float | None = Query(None, gt=0.0, le=500.0),
        format: str = Query("md", pattern="^(md|json)$"),
    ) -> Any:
        env = collector.snapshot_envelope(timeframe=tf, bars_limit=bars, tick_width_usd=tick, increment_pack=True)
        hlth = collector.health()
        md = render_footprint_packet(env, hlth)
        if format == "json":
            return {"pack_no": env.pack_no, "markdown": md, "envelope": env.model_dump(), "health": hlth.model_dump()}
        return PlainTextResponse(md, media_type="text/markdown; charset=utf-8")

    @app.websocket("/ws/footprint")
    async def ws_footprint(websocket: WebSocket) -> None:
        await websocket.accept()
        ws_clients.add(websocket)
        try:
            env = collector.snapshot_envelope(timeframe="5m", bars_limit=6, increment_pack=False)
            await websocket.send_text(env.model_dump_json())
            while True:
                await websocket.receive_text()
        except (WebSocketDisconnect, Exception):
            ws_clients.discard(websocket)

    return app
