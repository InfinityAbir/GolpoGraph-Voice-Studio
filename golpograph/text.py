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
