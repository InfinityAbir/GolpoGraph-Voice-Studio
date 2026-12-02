"""Optional MP3 export through a locally installed ``ffmpeg`` (free; WAV stays the master format)."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

FFMPEG_TIMEOUT_S = 180


def ffmpeg_path() -> str | None:
    return shutil.which("ffmpeg")


def mp3_available() -> bool:
    return ffmpeg_path() is not None


def wav_to_mp3(wav: Path, mp3: Path, title: str = "") -> Path:
    """Convert ``wav`` to a mono 44.1 kHz 128 kbps ``mp3``. Reuses an up-to-date file if one exists."""
    exe = ffmpeg_path()
    if exe is None:
        raise RuntimeError("MP3 export needs ffmpeg. Install it free from https://ffmpeg.org (or `winget install ffmpeg`).")
    if mp3.is_file() and mp3.stat().st_mtime >= wav.stat().st_mtime:
        return mp3
    mp3.parent.mkdir(parents=True, exist_ok=True)
    tmp = mp3.with_suffix(".part.mp3")
    # Same format as the video pipeline's voice.mp3: mono, 44.1 kHz, 128 kbps.
    cmd = [exe, "-y", "-loglevel", "error", "-i", str(wav), "-codec:a", "libmp3lame",
           "-ar", "44100", "-ac", "1", "-b:a", "128k", "-metadata", "artist=GolpoGraph"]
    if title:
        cmd += ["-metadata", f"title={title[:100]}"]
    cmd.append(str(tmp))
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=FFMPEG_TIMEOUT_S)
    except subprocess.TimeoutExpired as exc:
        tmp.unlink(missing_ok=True)
        raise RuntimeError("MP3 conversion timed out.") from exc
    if proc.returncode != 0:
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"ffmpeg failed: {(proc.stderr or '').strip()[-300:]}")
    tmp.replace(mp3)
    return mp3
