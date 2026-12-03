"""Audio helpers: PCM16 conversion, energy-based VAD, and a keyless stub TTS.

The stub TTS does NOT produce speech. It produces a speech-shaped tone (one soft "syllable" pulse
per ~3 characters) so the real-time pipeline (streaming, waveform, playback, barge-in) can be
exercised and demoed without an API key. Real speech comes from Gemini Live when a key is set.
"""
from collections.abc import Iterator
from dataclasses import dataclass

import numpy as np

IN_RATE = 16_000   # mic audio the browser sends (PCM16 mono)
OUT_RATE = 24_000  # audio the server sends back (PCM16 mono), matches Gemini Live output


def pcm16_to_float(b: bytes) -> np.ndarray:
    return np.frombuffer(b, dtype="<i2").astype(np.float32) / 32768.0


def float_to_pcm16(x: np.ndarray) -> bytes:
    return bytes((np.clip(x, -1, 1) * 32767).astype("<i2").tobytes())


@dataclass
class VADEvent:
    kind: str  # "speech_start" | "speech_end"
    duration_s: float = 0.0


class EnergyVAD:
    """RMS-energy voice activity detector over 20 ms frames with start/hangover hysteresis."""

    def __init__(self, rate: int = IN_RATE, threshold: float = 0.02, start_ms: int = 60,
                 hang_ms: int = 600) -> None:
        self.frame = rate // 50
        self.threshold = threshold
        self.start_frames, self.hang_frames = start_ms // 20, hang_ms // 20
        self.buf = np.zeros(0, dtype=np.float32)
        self.loud = self.quiet = 0
        self.speaking = False
        self.speech_frames = 0

    def feed(self, pcm: bytes) -> list[VADEvent]:
        self.buf = np.concatenate([self.buf, pcm16_to_float(pcm)])
        events: list[VADEvent] = []
        while len(self.buf) >= self.frame:
            f, self.buf = self.buf[: self.frame], self.buf[self.frame:]
            loud = float(np.sqrt(np.mean(f * f))) >= self.threshold
            if loud:
                self.loud, self.quiet = self.loud + 1, 0
            else:
                self.quiet, self.loud = self.quiet + 1, 0
            if self.speaking:
                self.speech_frames += 1
                if self.quiet >= self.hang_frames:
                    self.speaking = False
                    events.append(VADEvent("speech_end", (self.speech_frames - self.quiet) * 0.02))
            elif self.loud >= self.start_frames:
                self.speaking, self.speech_frames = True, self.loud
                events.append(VADEvent("speech_start"))
        return events


def stub_tts(text: str, chunk_ms: int = 100) -> Iterator[bytes]:
    """Yield PCM16 @24 kHz chunks of a syllable-modulated tone; ~60 ms per 3 characters."""
    syllables = max(1, len(text) // 3)
    syl = int(OUT_RATE * 0.06)
    t = np.arange(syl) / OUT_RATE
    env = np.sin(np.pi * t / t[-1]) ** 2
    rng = np.random.default_rng(len(text))
    parts = []
    for _ in range(syllables):
        f0 = 140 + 40 * rng.random()
        parts.append(0.25 * env * np.sin(2 * np.pi * f0 * t))
    audio = np.concatenate(parts)
    step = OUT_RATE * chunk_ms // 1000
    for i in range(0, len(audio), step):
        yield float_to_pcm16(audio[i:i + step])
