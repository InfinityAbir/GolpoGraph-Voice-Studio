"""Link a project to a video story folder (``voice.txt`` / ``voice2.txt`` ... next to ``voice.mp3`` / ``voice2.mp3``).

The GolpoGraph video pipeline reads ``voice.mp3``, ``voice2.mp3``, ``voice3.mp3`` and finds each part's text in
``voice.txt``, ``voice2.txt``, ``voice3.txt``, and the text must be exactly what the voice says. So:

* ``scan`` reads those text files (they become scenes, part 1 = scene 1, ...);
* ``save_voices`` writes the finished audio as ``voice.mp3`` / ``voiceN.mp3`` (mono, 44.1 kHz, 128 kbps) and, only when
  missing, the matching ``.txt`` **without mood tags**;
* an existing ``voiceN.mp3`` or ``.txt`` is never replaced unless the caller says so (those can be real recordings).

Only those file names are ever read or written, whatever folder the user points at.
"""

from __future__ import annotations

import re
import shutil
from pathlib import Path

from .text import strip_mood_tags

TEXT_FILE_RE = re.compile(r"^(?:voice|scripts?)(\d*)\.txt$", re.IGNORECASE)
MAX_TEXT_BYTES = 1_000_000
MAX_PARTS = 99


def part_number(name: str) -> int | None:
    match = TEXT_FILE_RE.match(name)
    if not match:
        return None
    return int(match.group(1)) if match.group(1) else 1


def voice_name(index: int, ext: str) -> str:
    """Part 1 is ``voice.mp3``; part N is ``voiceN.mp3`` (the names the video pipeline expects)."""
    return f"voice.{ext}" if index == 1 else f"voice{index}.{ext}"


def resolve_folder(raw: str) -> Path:
    raw = (raw or "").strip().strip('"')
    if not raw:
        raise ValueError("Enter the path of the story folder first.")
    folder = Path(raw).expanduser()
    if not folder.is_absolute():
        raise ValueError("Use the full folder path, for example E:\\Videos\\my_story.")
    folder = folder.resolve()
    if not folder.is_dir():
        raise ValueError(f"That folder does not exist: {folder}")
    return folder


def scan(raw_folder: str) -> dict:
    """Read the part scripts from a story folder."""
    folder = resolve_folder(raw_folder)
    found: dict[int, Path] = {}
    for path in folder.iterdir():
        n = part_number(path.name)
        if n is None or not path.is_file() or n > MAX_PARTS:
            continue
        # voice.txt wins over scripts.txt for the same number
        if n not in found or path.name.lower().startswith("voice"):
            found[n] = path
    parts = []
    for n in sorted(found):
        path = found[n]
        if path.stat().st_size > MAX_TEXT_BYTES:
            raise ValueError(f"{path.name} is larger than 1 MB.")
        text = path.read_text(encoding="utf-8-sig", errors="replace").replace("\r\n", "\n").replace("\r", "\n").strip()
        if text:
            parts.append({"part": n, "file": path.name, "text": text,
                          "has_mp3": (folder / voice_name(n, "mp3")).is_file()})
    return {"folder": str(folder), "parts": parts}


def save_voices(raw_folder: str, items: list[dict], overwrite: bool = False) -> dict:
    """Copy finished MP3s (and tag-free texts) into the folder.

    ``items``: ``[{"index": 1, "mp3": Path, "text": "..."}]`` in part order. Returns per-file results.
    """
    folder = resolve_folder(raw_folder)
    results: list[dict] = []
    for item in items:
        index = int(item["index"])
        if not 1 <= index <= MAX_PARTS:
            raise ValueError("Too many parts for one story folder.")
        mp3_target = folder / voice_name(index, "mp3")
        txt_target = folder / voice_name(index, "txt")
        entry = {"part": index, "mp3": mp3_target.name, "txt": txt_target.name}
        if mp3_target.exists() and not overwrite:
            entry["mp3_status"] = "kept_existing"
        else:
            shutil.copyfile(item["mp3"], mp3_target)
            entry["mp3_status"] = "written"
        # scripts.txt style names count as "has a text file" too, so never create a second one next to it
        has_text = txt_target.exists() or any(
            (folder / f"{base}{'' if index == 1 else index}.txt").exists() for base in ("scripts", "script"))
        if has_text and not overwrite:
            entry["txt_status"] = "kept_existing"
        else:
            txt_target.write_text(strip_mood_tags(item.get("text", "")).strip() + "\n", encoding="utf-8")
            entry["txt_status"] = "written"
        results.append(entry)
    return {"folder": str(folder), "files": results}
