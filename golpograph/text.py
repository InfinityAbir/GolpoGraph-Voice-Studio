"""Script pre-processing: split long scripts into server-sized chunks."""

from __future__ import annotations

import re

# Sentence terminators: Bengali/Hindi danda, double danda, '.', '!' and '?'.
_SENTENCE_SPLIT = re.compile(r"(?<=[।॥.!?])\s+")
_PARAGRAPH_SPLIT = re.compile(r"\n\s*\n+")

#: The Maya3 server rejects inputs longer than this many characters.
SERVER_MAX_CHARS = 4000


def split_script_into_chunks(text: str, max_chars: int = 1200) -> list[tuple[str, bool]]:
    """Split a long script into ``(chunk_text, is_paragraph_end)`` pairs.

    Paragraph breaks are honoured first, then sentence boundaries, and finally
    spaces when a single sentence is longer than ``max_chars``. ``is_paragraph_end``
    lets the caller insert a longer pause after a paragraph than between chunks
    that were split inside one.
    """
    max_chars = max(1, min(int(max_chars), SERVER_MAX_CHARS))
    paragraphs = [p.strip() for p in _PARAGRAPH_SPLIT.split(text.strip()) if p.strip()]
    chunks: list[tuple[str, bool]] = []

    for para in paragraphs:
        para_clean = re.sub(r"\s+", " ", para).strip()
        if len(para_clean) <= max_chars:
            chunks.append((para_clean, True))
            continue

        current = ""
        para_chunks: list[str] = []

        for sent in _SENTENCE_SPLIT.split(para_clean):
            sent = sent.strip()
            if not sent:
                continue
            if len(sent) > max_chars:
                if current:
                    para_chunks.append(current)
                    current = ""
                buf = ""
                for word in sent.split(" "):
                    if buf and len(buf) + 1 + len(word) > max_chars:
                        para_chunks.append(buf)
                        buf = word
                    else:
                        buf = f"{buf} {word}".strip()
                current = buf
            elif current and len(current) + 1 + len(sent) > max_chars:
                para_chunks.append(current)
                current = sent
            else:
                current = f"{current} {sent}".strip()

        if current:
            para_chunks.append(current)

        last = len(para_chunks) - 1
        chunks.extend((ch, idx == last) for idx, ch in enumerate(para_chunks))

    return chunks


# ---------------------------------------------------------------------------
# Pronunciation dictionary
# ---------------------------------------------------------------------------

#: Characters that count as "inside a word": letters/digits plus the Indic blocks, whose vowel
#: signs are not matched by ``\w`` (the danda marks U+0964/0965 are punctuation, so they are excluded; a plain ``\b`` would cut Bengali words in the wrong place).
_WORD_CHARS = r"\w\u0900-\u0963\u0966-\u0DFF\u200c\u200d"

MAX_DICTIONARY_ENTRIES = 500
MAX_DICTIONARY_FIELD = 80


def clean_pronunciations(entries) -> list[dict[str, str]]:
    """Validate a dictionary payload: ``[{"from": "...", "to": "..."}]`` -> cleaned list."""
    if not isinstance(entries, list):
        raise ValueError("Pronunciation dictionary must be a list.")
    cleaned: list[dict[str, str]] = []
    seen: set[str] = set()
    for item in entries:
        if not isinstance(item, dict):
            continue
        src = " ".join(str(item.get("from", "")).split())
        dst = " ".join(str(item.get("to", "")).split())
        if not src or not dst or src.casefold() in seen:
            continue
        if len(src) > MAX_DICTIONARY_FIELD or len(dst) > MAX_DICTIONARY_FIELD:
            raise ValueError(f"Dictionary entries are limited to {MAX_DICTIONARY_FIELD} characters.")
        seen.add(src.casefold())
        cleaned.append({"from": src, "to": dst})
    if len(cleaned) > MAX_DICTIONARY_ENTRIES:
        raise ValueError(f"Dictionary is limited to {MAX_DICTIONARY_ENTRIES} entries.")
    return cleaned


def apply_pronunciations(text: str, entries: list[dict[str, str]] | None) -> str:
    """Replace whole words/phrases (case-insensitive) with their spoken respelling.

    Longer phrases win over shorter ones, and replacements are never re-scanned, so
    ``AI -> এ আই`` cannot loop. Only the text sent to the voice engine is changed:
    subtitles keep the original spelling.
    """
    if not entries or not text:
        return text
    ordered = sorted(entries, key=lambda e: len(e["from"]), reverse=True)
    lookup = {e["from"].casefold(): e["to"] for e in ordered}
    pattern = re.compile(
        r"(?<![" + _WORD_CHARS + r"])(?:" + "|".join(re.escape(e["from"]) for e in ordered) + r")(?![" + _WORD_CHARS + r"])",
        re.IGNORECASE,
    )
    return pattern.sub(lambda m: lookup.get(m.group(0).casefold(), m.group(0)), text)


# ---------------------------------------------------------------------------
# Mood tags are instructions for the voice, not words: keep them out of saved scripts
# ---------------------------------------------------------------------------

_KNOWN_TAGS = (
    "sad|excited|whispers|laughs|sighs|calm|curious|happy|serious|surprised|angry|crying|whisper|laugh|sigh"
)
_TAG_RE = re.compile(r"[ \t]*\[(?:" + _KNOWN_TAGS + r")\][ \t]*", re.IGNORECASE)


def strip_mood_tags(text: str) -> str:
    """Remove ``[sad]``-style mood tags so the text is exactly what the voice says (for forced alignment)."""
    cleaned = _TAG_RE.sub(" ", text)
    cleaned = re.sub(r"[ \t]+\n", "\n", cleaned)
    cleaned = re.sub(r"\n[ \t]+", "\n", cleaned)
    cleaned = re.sub(r"(?<=\S)[ \t]{2,}(?=\S)", " ", cleaned)
    return cleaned.strip() + ("\n" if text.endswith("\n") else "")
