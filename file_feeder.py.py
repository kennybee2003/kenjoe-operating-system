import asyncio
import time
import wave
from pathlib import Path
import numpy as np

try:
    import soundfile as sf
except ImportError:
    sf = None


def load_audio_mono(path: Path, target_sr: int) -> np.ndarray:
    """Load a WAV (or soundfile-supported audio file) as mono float32 at target_sr."""
    if not path.exists():
        raise FileNotFoundError(f"Audio file not found: {path}")

    if path.suffix.lower() == ".wav":
        with wave.open(str(path), "rb") as wf:
            n_channels = wf.getnchannels()
            sampwidth = wf.getsampwidth()
            src_sr = wf.getframerate()
            n_frames = wf.getnframes()
            raw = wf.readframes(n_frames)

        if sampwidth == 1:
            data = (np.frombuffer(raw, dtype=np.uint8).astype(np.float32) - 128.0) / 128.0
        elif sampwidth == 2:
            data = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
        elif sampwidth == 4:
            data = np.frombuffer(raw, dtype=np.int32).astype(np.float32) / 2147483648.0
        else:
            raise ValueError(f"Unsupported WAV sample width: {sampwidth} bytes")

        if n_channels > 1:
            data = data.reshape(-1, n_channels).mean(axis=1)
    else:
        if sf is None:
            raise RuntimeError(
                f"Format '{path.suffix}' requires soundfile (`pip install soundfile`) or use a PCM .wav."
            )
        data, src_sr = sf.read(str(path), always_2d=True, dtype="float32")
        data = data.mean(axis=1)

    mono = np.asarray(data, dtype=np.float32).reshape(-1)
    if mono.size == 0:
        raise ValueError(f"Audio file is empty: {path}")

    if src_sr != target_sr and mono.size > 1:
        duration = (mono.size - 1) / float(src_sr)
        n_target = max(1, int(round(duration * target_sr)) + 1)
        src_x = np.linspace(0.0, duration, num=mono.size, dtype=np.float64)
        dst_x = np.linspace(0.0, duration, num=n_target, dtype=np.float64)
        mono = np.interp(dst_x, src_x, mono).astype(np.float32)

    return np.clip(mono, -1.0, 1.0)


class AudioFileFeeder:
    def __init__(
        self,
        samples: np.ndarray,
        sample_rate: int = 48000,
        block_size: int = 2048,
        loop: bool = True,
    ) -> None:
        self.samples = samples
        self.sample_rate = sample_rate
        self.block_size = block_size
        self.loop = loop
        self.cursor = 0

    @property
    def finished(self) -> bool:
        return (not self.loop) and (self.cursor >= len(self.samples))

    def next_block(self) -> np.ndarray | None:
        total = len(self.samples)
        if total == 0:
            return None

        if self.cursor >= total:
            if not self.loop:
                return None
            self.cursor = 0

        end = self.cursor + self.block_size
        if end <= total:
            chunk = self.samples[self.cursor : end]
            self.cursor = end
            if chunk.size < self.block_size:
                padded = np.zeros(self.block_size, dtype=np.float32)
                padded[: chunk.size] = chunk
                return padded
            return chunk

        # Wrap around cleanly when looping so beats stay seamless across file boundaries
        first = self.samples[self.cursor :]
        if self.loop:
            rem = self.block_size - first.size
            second = self.samples[:rem]
            self.cursor = rem
            return np.concatenate([first, second]).astype(np.float32)

        self.cursor = total
        padded = np.zeros(self.block_size, dtype=np.float32)
        padded[: first.size] = first
        return padded


async def run_file_feeder_loop(
    engine,
    audio_path: Path,
    sample_rate: int = 48000,
    block_size: int = 2048,
    loop: bool = True,
) -> None:
    samples = load_audio_mono(audio_path, target_sr=sample_rate)
    feeder = AudioFileFeeder(
        samples=samples,
        sample_rate=sample_rate,
        block_size=block_size,
        loop=loop,
    )
    block_duration = block_size / sample_rate
    next_deadline = time.perf_counter()

    while True:
        chunk = feeder.next_block()
        if chunk is None:
            await asyncio.sleep(0.1)
            continue

        engine.push_samples(chunk, now=time.time())

        next_deadline += block_duration
        sleep_for = next_deadline - time.perf_counter()
        if sleep_for > 0:
            await asyncio.sleep(sleep_for)
        else:
            next_deadline = time.perf_counter()