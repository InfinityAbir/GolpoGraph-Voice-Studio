"""PCM helpers: clean-up of model output and WAV encoding (standard library only).

All audio in GolpoGraph Voice Studio is 24 kHz, mono, signed 16-bit little-endian PCM,
which is what the Maya2 server streams back.
"""

from __future__ import annotations

import array
import io
import math
import sys
import wave
from pathlib import Path

SAMPLE_RATE = 24000
SAMPLE_WIDTH = 2  # int16 (s16le)
CHANNELS = 1
BYTES_PER_SECOND = SAMPLE_RATE * SAMPLE_WIDTH * CHANNELS


def pcm_duration(pcm_len_bytes: int) -> float:
    """Duration in seconds of ``pcm_len_bytes`` bytes of 24 kHz mono s16le audio."""
    return pcm_len_bytes / BYTES_PER_SECOND


def silence(ms: int) -> bytes:
    """Return ``ms`` milliseconds of digital silence as PCM bytes."""
    return b"\x00" * (int(SAMPLE_RATE * (max(0, ms) / 1000.0)) * SAMPLE_WIDTH * CHANNELS)


def _block_rms(samples: array.array, hop: int, blocks: int) -> list[float]:
    """Normalised RMS (0..1) for each ``hop``-sized block."""
    norm = 1.0 / (32768.0 * math.sqrt(hop))
    out = [0.0] * blocks
    for b in range(blocks):
        off = b * hop
        out[b] = math.sqrt(sum(v * v for v in samples[off : off + hop])) * norm
    return out


def clean_pcm_chunk(
    pcm: bytes,
    sample_rate: int = SAMPLE_RATE,
    fade_in_ms: float = 10.0,
    fade_out_ms: float = 15.0,
    trim_trailing: bool = True,
    suppress_mid: bool = True,
) -> bytes:
    """Strip trailing post-silence bursts, suppress mid-pause clicks and smooth edges.

    Maya3 occasionally emits a short burst of noise after a long silence at the end
    of a chunk, and isolated pops inside pauses. Both are detected from a 10 ms RMS
    envelope and removed; the chunk edges then get a raised-cosine fade so chunks
    can be concatenated without clicks.
    """
    usable_len = len(pcm) & ~1
    if usable_len < 4:
        return pcm[:usable_len]

    samples = array.array("h")
    samples.frombytes(pcm[:usable_len])
    if sys.byteorder != "little":
        samples.byteswap()

    hop = max(1, int(sample_rate * 0.01))  # 10 ms block
    nb = len(samples) // hop
    if nb >= 12 and (trim_trailing or suppress_mid):
        rms = _block_rms(samples, hop, nb)

        # 1. Remove trailing <=100 ms burst separated by >=40 ms silence (<0.0025 RMS)
        if trim_trailing:
            active_end = nb - 1
            while active_end >= 0 and rms[active_end] < 0.0025:
                active_end -= 1
            burst_start = active_end
            while burst_start >= 0 and rms[burst_start] >= 0.0025:
                burst_start -= 1
            burst_len = active_end - burst_start
            if 1 <= burst_len <= 10 and (nb - 1 - active_end) <= 2:
                sil_start = burst_start
                while sil_start >= 0 and rms[sil_start] < 0.0025:
                    sil_start -= 1
                if (burst_start - sil_start) >= 4:
                    cut_block = min(nb, sil_start + 3)
                    del samples[cut_block * hop :]
                    nb = len(samples) // hop
                    del rms[nb:]

        # 2. Suppress mid-pause isolated <=30 ms pops (>=60 ms silence before and after)
        if suppress_mid:
            fade_len = max(1, int(sample_rate * 0.005))
            i = 6
            while i < nb - 6:
                if rms[i] >= 0.004 and all(rms[k] < 0.002 for k in range(i - 6, i)):
                    j = i
                    while j < nb and rms[j] >= 0.0025:
                        j += 1
                    if (j - i) <= 3 and j + 6 <= nb and all(rms[k] < 0.002 for k in range(j, j + 6)):
                        s0 = max(0, i * hop - fade_len)
                        s1 = min(len(samples), j * hop + fade_len)
                        in_len = min(fade_len, (s1 - s0) // 2)
                        if in_len > 0:
                            for k in range(in_len):
                                g_down = 0.5 * (1.0 + math.cos(math.pi * k / max(1, in_len - 1)))
                                g_up = 0.5 * (1.0 - math.cos(math.pi * k / max(1, in_len - 1)))
                                samples[s0 + k] = int(round(samples[s0 + k] * g_down))
                                samples[s1 - in_len + k] = int(round(samples[s1 - in_len + k] * g_up))
                            for k in range(s0 + in_len, s1 - in_len):
                                samples[k] = 0
                        i = j + 6
                        continue
                i += 1

    n = len(samples)
    if n > 0:
        fade_in = min(int(sample_rate * (fade_in_ms / 1000.0)), n // 4) if fade_in_ms > 0 else 0
        fade_out = min(int(sample_rate * (fade_out_ms / 1000.0)), n // 4) if fade_out_ms > 0 else 0
        for k in range(fade_in):
            gain = 0.5 * (1.0 - math.cos(math.pi * k / max(1, fade_in - 1)))
            samples[k] = int(round(samples[k] * gain))
        for k in range(fade_out):
            gain = 0.5 * (1.0 + math.cos(math.pi * k / max(1, fade_out - 1)))
            idx = n - fade_out + k
            samples[idx] = int(round(samples[idx] * gain))

    if sys.byteorder != "little":
        samples.byteswap()
    return samples.tobytes()


def pcm_to_wav_bytes(pcm: bytes) -> bytes:
    """Wrap raw PCM in a WAV container and return the bytes."""
    if len(pcm) % 2 != 0:
        pcm = pcm[:-1]
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(CHANNELS)
        wf.setsampwidth(SAMPLE_WIDTH)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(pcm)
    return buf.getvalue()


def write_wav(path: Path, pcm: bytes) -> None:
    """Write raw PCM to ``path`` as a 24 kHz mono WAV file (parent dirs are created)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if len(pcm) % 2 != 0:
        pcm = pcm[:-1]
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(CHANNELS)
        wf.setsampwidth(SAMPLE_WIDTH)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(pcm)


def wav_duration(path: Path) -> float | None:
    """Duration in seconds of a WAV file, or ``None`` if it cannot be read."""
    try:
        with wave.open(str(path), "rb") as wf:
            rate = wf.getframerate()
            return wf.getnframes() / rate if rate else None
    except (wave.Error, EOFError, OSError):
        return None


def read_wav_pcm(path: Path) -> bytes:
    """Return the raw PCM of a studio WAV (24 kHz mono s16le); raises ``ValueError`` for other formats."""
    try:
        with wave.open(str(path), "rb") as wf:
            if (wf.getframerate(), wf.getnchannels(), wf.getsampwidth()) != (SAMPLE_RATE, CHANNELS, SAMPLE_WIDTH):
                raise ValueError(f"{Path(path).name} is not a 24 kHz mono 16-bit WAV.")
            return wf.readframes(wf.getnframes())
    except (wave.Error, EOFError, OSError) as exc:
        raise ValueError(f"Could not read {Path(path).name}: {exc}") from exc
