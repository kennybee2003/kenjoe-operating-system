from file_feeder import run_file_feeder_loop

# Inside lifespan(...):
audio_mode = os.getenv("WHACKER_AUDIO_MODE", "synth").lower()
audio_file = os.getenv("WHACKER_AUDIO_FILE", "")
audio_loop = os.getenv("WHACKER_AUDIO_LOOP", "true").lower() in ("1", "true", "yes")

if audio_mode == "file":
    if not audio_file:
        raise RuntimeError("WHACKER_AUDIO_MODE=file requires WHACKER_AUDIO_FILE=/path/to/track.wav")
    tasks.append(
        asyncio.create_task(
            run_file_feeder_loop(
                engine,
                audio_path=Path(audio_file),
                sample_rate=analyzer.sample_rate,
                block_size=analyzer.block_size,
                loop=audio_loop,
            )
        )
    )
elif audio_mode == "synth":
    synth_bpm = float(os.getenv("WHACKER_SYNTH_BPM", "124.0"))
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
    analyzer.start_input_stream()