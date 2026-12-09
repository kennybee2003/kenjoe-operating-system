import asyncio
import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from audio_analyzer import ReactiveFFT32Analyzer
from synth_feeder import run_synthetic_feeder_loop
# Import WhackerAudioEngine, ConnectionHub, watch_wkr_loop, stream_audio_and_beats_loop, parse_wkr_file

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"
WKR_PATH = BASE_DIR / "scenes" / "default.wkr"


@asynccontextmanager
async def lifespan(app: FastAPI):
    hub = ConnectionHub()
    analyzer = ReactiveFFT32Analyzer(sample_rate=48000, block_size=2048)
    engine = WhackerAudioEngine(analyzer)

    if WKR_PATH.exists():
        try:
            initial_wkr = parse_wkr_file(WKR_PATH)
            if isinstance(initial_wkr.get("audio"), dict):
                engine.apply_wkr_audio_config(initial_wkr["audio"])
        except Exception:
            pass

    app.state.hub = hub
    app.state.engine = engine

    audio_mode = os.getenv("WHACKER_AUDIO_MODE", "synth").lower()
    synth_bpm = float(os.getenv("WHACKER_SYNTH_BPM", "124.0"))

    tasks: list[asyncio.Task] = [
        asyncio.create_task(watch_wkr_loop(WKR_PATH, hub, engine)),
        asyncio.create_task(stream_audio_and_beats_loop(hub, engine, fps=60.0)),
    ]

    if audio_mode == "synth":
        tasks.append(
            asyncio.create_task(
                run_synthetic_feeder_loop(
                    engine,
                    bpm=synth_bpm,
                    sample_rate=analyzer.sample_rate,
                    block_size=analyzer.block_size,
                )
            )
        )
    elif audio_mode == "mic":
        # Uses sounddevice callback thread from earlier step
        analyzer.start_input_stream()

    try:
        yield
    finally:
        if audio_mode == "mic":
            analyzer.stop_input_stream()
        for t in tasks:
            t.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


app = FastAPI(title="Whacker 0.1 Server", lifespan=lifespan)


@app.get("/health")
async def health() -> JSONResponse:
    return JSONResponse(
        {
            "status": "ok",
            "audio_mode": os.getenv("WHACKER_AUDIO_MODE", "synth"),
            "clients": len(app.state.hub.clients),
            "bpm": app.state.engine.analyzer.latest_frame.bpm,
        }
    )


@app.websocket("/ws")
async def websocket_endpoint(ws: WebSocket) -> None:
    hub: ConnectionHub = app.state.hub
    await hub.connect(ws)
    try:
        while True:
            await ws.receive_text()
    except (WebSocketDisconnect, Exception):
        await hub.disconnect(ws)


# IMPORTANT: Mount StaticFiles AFTER API and WebSocket routes so /ws is not shadowed
STATIC_DIR.mkdir(parents=True, exist_ok=True)
app.mount("/", StaticFiles(directory=str(STATIC_DIR), html=True), name="static")