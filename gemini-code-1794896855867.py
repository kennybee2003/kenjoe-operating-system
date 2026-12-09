from contextlib import asynccontextmanager
from fastapi import FastAPI
import telemetry_native
from telemetry_scorer import TelemetryScorer
from telemetry_worker import TelemetryBackgroundWorker

# Global instances
ring_buffer = telemetry_native.TelemetryRingBuffer()
scorer = TelemetryScorer()
telemetry_worker = TelemetryBackgroundWorker(ring_buffer, scorer, batch_interval_s=2.0)

@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup: Launch background telemetry worker
    await telemetry_worker.start()
    yield
    # Shutdown: Stop background worker gracefully
    await telemetry_worker.stop()

app = FastAPI(title="KenJoe OS Telemetry Gateway", lifespan=lifespan)