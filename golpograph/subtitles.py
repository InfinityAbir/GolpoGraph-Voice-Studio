"""Subtitle export (SRT / WebVTT) from per-chunk timings recorded during generation.

The voice engine only reports audio, not word timings, so each chunk's time span is divided
between its sentences in proportion to their length. That is accurate to well under a second
for narration and is a good starting point to fine-tune in a video editor.
"""

from __future__ import annotations

import re

_SENTENCE = re.compile(r"(?<=[।॥.!?])\s+")
_CLAUSE = re.compile(r"(?<=[,;:،、])\s+")
_TAG = re.compile(r"\[[^\]\n]{1,24}\]")

#: Longest subtitle line before it is split further.
MAX_CUE_CHARS = 84


def _clean(text: str) -> str:
    return " ".join(_TAG.sub(" ", text).split())


def _split_long(sentence: str, limit: int) -> list[str]:
    """Break an over-long sentence at clauses first, then at word boundaries."""
    if len(sentence) <= limit:
        return [sentence]
    pieces: list[str] = []
    for clause in _CLAUSE.split(sentence):
        if len(clause) <= limit:
            pieces.append(clause)
            continue
        buf = ""
        for word in clause.split(" "):
            if buf and len(buf) + 1 + len(word) > limit:
                pieces.append(buf)
                buf = word
            else:
                buf = f"{buf} {word}".strip()
        if buf:
            pieces.append(buf)
    # Merge tiny clause fragments back together so cues do not flicker.
    merged: list[str] = []
    for piece in pieces:
        if merged and len(merged[-1]) + 1 + len(piece) <= limit and (len(merged[-1]) < 18 or len(piece) < 18):
            merged[-1] = f"{merged[-1]} {piece}"
        else:
            merged.append(piece)
    return merged


def build_cues(segments: list[dict], max_chars: int = MAX_CUE_CHARS) -> list[dict]:
    """Turn ``[{"text","start","end"}]`` chunk timings into ``[{"text","start","end"}]`` cues."""
    cues: list[dict] = []
    for seg in segments:
        try:
            start, end = float(seg["start"]), float(seg["end"])
        except (KeyError, TypeError, ValueError):
            continue
        text = _clean(str(seg.get("text", "")))
        if not text or end <= start:
            continue
        parts: list[str] = []
        for sentence in _SENTENCE.split(text):
            parts.extend(_split_long(sentence.strip(), max_chars))
        parts = [p for p in parts if p]
        weights = [max(1, len(p.replace(" ", ""))) for p in parts]
        total = float(sum(weights))
        cursor = start
        for part, weight in zip(parts, weights):
            span = (end - start) * weight / total
            cues.append({"text": part, "start": cursor, "end": min(end, cursor + span)})
            cursor += span
    return cues


def _stamp(seconds: float, sep: str) -> str:
    ms = int(round(max(0.0, seconds) * 1000))
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d}{sep}{ms:03d}"


def to_srt(segments: list[dict]) -> str:
    lines: list[str] = []
    for i, cue in enumerate(build_cues(segments), start=1):
        lines += [str(i), f"{_stamp(cue['start'], ',')} --> {_stamp(cue['end'], ',')}", cue["text"], ""]
    return "\n".join(lines)


def to_vtt(segments: list[dict]) -> str:
    lines = ["WEBVTT", ""]
    for cue in build_cues(segments):
        lines += [f"{_stamp(cue['start'], '.')} --> {_stamp(cue['end'], '.')}", cue["text"], ""]
    return "\n".join(lines)
