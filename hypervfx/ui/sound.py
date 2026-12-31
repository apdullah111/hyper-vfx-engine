"""Console-style chime, synthesised at runtime so no audio file is shipped."""
from __future__ import annotations

import math
import struct
import sys
import wave
from pathlib import Path

SAMPLE_RATE = 44100


def _tone(freq: float, seconds: float, amplitude: float = 0.35, start: float = 0.0) -> list[float]:
    total = int(SAMPLE_RATE * seconds)
    samples: list[float] = []
    for index in range(total):
        t = index / SAMPLE_RATE
        attack = min(1.0, t / 0.012)
        decay = math.exp(-3.2 * (t / max(seconds, 0.001)))
        wave_value = math.sin(2 * math.pi * freq * t) + 0.35 * math.sin(4 * math.pi * freq * t)
        samples.append(amplitude * attack * decay * wave_value)
    return samples


def build_chime() -> bytes:
    """Two rising notes with a soft click, like a console confirming a launch."""
    frames = _tone(523.25, 0.16)                 # C5
    second = _tone(783.99, 0.42, 0.30)           # G5
    gap = [0.0] * int(SAMPLE_RATE * 0.04)
    tail = [0.0] * int(SAMPLE_RATE * 0.05)
    samples = frames + gap + second + tail
    payload = bytearray()
    for value in samples:
        clipped = max(-1.0, min(1.0, value))
        payload += struct.pack("<h", int(clipped * 32767))
    from io import BytesIO

    buffer = BytesIO()
    with wave.open(buffer, "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(SAMPLE_RATE)
        handle.writeframes(bytes(payload))
    return buffer.getvalue()


def write_chime(cache_dir: Path) -> Path:
    cache_dir.mkdir(parents=True, exist_ok=True)
    path = cache_dir / "chime.wav"
    if not path.exists() or path.stat().st_size < 1024:
        path.write_bytes(build_chime())
    return path


def play(cache_dir: Path, enabled: bool = True) -> None:
    """Play the chime without blocking. Silent where there is no Windows sound API."""
    if not enabled:
        return
    try:
        path = write_chime(cache_dir)
    except OSError:
        return
    if sys.platform == "win32":
        try:
            import winsound

            winsound.PlaySound(str(path), winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
        except Exception:
            pass
