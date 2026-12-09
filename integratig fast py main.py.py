import telemetry_native

# Initialize global ring buffer instance (capacity 4096)
ring_buffer = telemetry_native.TelemetryRingBuffer()

# Inside your FastAPI WebSocket ingestion handler:
async def ingest_telemetry_frame(timestamp_ms: float, event_type: int, val_a: float, val_b: float):
    chunk = telemetry_native.TelemetryChunk()
    chunk.timestamp_ms = int(timestamp_ms)
    chunk.event_type = event_type
    chunk.metric_value_a = val_a
    chunk.metric_value_b = val_b
    
    # Push into C++ lock-free memory buffer (zero-blocking)
    success = ring_buffer.push(chunk)
    if not success:
        # Handle ring buffer backpressure (drop oldest or flush)
        pass