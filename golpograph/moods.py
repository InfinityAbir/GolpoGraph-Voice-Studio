"""Auto-mood: suggest the emotion tags the voice model understands for a plain script.

This is a small, fully offline rule-based tagger (no AI service, nothing to pay for). It reads each
sentence, looks for emotion words in Bengali and English, and puts a tag such as ``[sad]`` in front
of the sentences that clearly carry that feeling. It is deliberately conservative:

* only the five tags Maya2 documents are ever used: [sad] [excited] [whispers] [laughs] [sighs];
* never more than about one tag in three sentences, and never the same tag twice in a row;
* headings, scene labels and sentences you already tagged by hand are left alone;
* a script that already contains several tags is assumed to be tagged on purpose and is not touched.

Treat the result as a first draft: the studio keeps an Undo, and you can edit any tag afterwards.
"""

from __future__ import annotations

import re

TAGS = ("sad", "excited", "whispers", "laughs", "sighs")

# (substring, weight). Substrings let one stem match inflected forms (কাঁদ -> কাঁদল, কেঁদে is listed separately).
LEXICON: dict[str, list[tuple[str, int]]] = {
    "sad": [
        ("কান্না", 2), ("কাঁদ", 2), ("কেঁদ", 2), ("অশ্রু", 2), ("চোখের জল", 2), ("চোখ ভিজে", 2), ("শোক", 2),
        ("দুঃখ", 2), ("মারা যা", 2), ("মারা গ", 2), ("মৃত্যু", 2), ("ভেঙে পড়", 2), ("বুক ভেঙে", 2), ("হাহাকার", 2),
        ("বুকটা পাথর", 2), ("পাথরের মতো ভারী", 2), ("অনুশোচনা", 2), ("দাফন", 2), ("কবর", 1), ("বিদায়", 1),
        ("অসহায়", 1), ("নিঃস্ব", 2), ("একা ", 1), ("একাকী", 1), ("কষ্ট", 1), ("যন্ত্রণা", 1), ("অপমান", 1),
        ("অভিমান", 1), ("হারিয়ে", 1), ("ছেড়ে চলে", 1), ("ক্ষমা চাই", 1), ("ক্ষমা কর", 1), ("তাড়িয়ে", 1),
        ("অবহেলা", 1), ("বোঝা", 1), ("ঠকিয়ে", 1), ("বিশ্বাসঘাত", 2), ("ভারী হয়ে", 1),
        ("বাঁচাও", 2), ("বিপদ", 1), ("পায়ে পড়", 2), ("ভিক্ষা", 1), ("মিনতি", 2), ("কাতর", 2), ("দিশেহারা", 2),
        ("আতঙ্ক", 1), ("হতবাক", 1), ("মাটি সরে", 2), ("বুক কেঁপে", 2), ("গলা ভারী", 2), ("চোখে জল", 2), ("ধরা গলায়", 2),
        ("সর্বনাশ", 2), ("পথে বসা", 2), ("গ্রেপ্তার", 1), ("জেল", 1), ("নিখোঁজ", 1), ("হাসপাতাল", 1), ("অসুস্থ", 1),
        ("cry", 2), ("tears", 2), ("weep", 2), ("grief", 2), ("heartbroken", 2), ("died", 2), ("lonely", 1), ("sorry", 1),
    ],
    "excited": [
        ("আনন্দ", 2), ("খুশি", 2), ("খুশী", 2), ("উল্লাস", 2), ("অবশেষে", 2), ("বিজয়", 2), ("জয়ী", 2), ("জিতে", 1),
        ("সফল", 2), ("অবিশ্বাস্য", 2), ("অবাক", 1), ("চমক", 2), ("লাফিয়ে", 2), ("চিৎকার করে", 1), ("দারুণ", 2),
        ("অসাধারণ", 2), ("সুখবর", 2), ("সুসংবাদ", 2), ("স্বপ্ন সত্যি", 2), ("গর্বে", 1), ("গর্ব", 1), ("উৎসব", 1),
        ("amazing", 2), ("wow", 2), ("finally", 1), ("incredible", 2), ("congratulations", 2), ("won ", 1),
    ],
    "whispers": [
        ("ফিসফিস", 3), ("চুপিচুপি", 3), ("চুপি চুপি", 3), ("কানে কানে", 3), ("নিচু স্বরে", 3), ("নিচু গলায়", 3),
        ("আস্তে করে বল", 2), ("ফিসফিসিয়ে", 3), ("গোপনে", 1), ("কেউ শুনতে না", 2), ("মৃদু স্বরে", 2),
        ("whisper", 3), ("quietly said", 2), ("under his breath", 2), ("under her breath", 2),
    ],
    "laughs": [
        ("হো হো", 3), ("হা হা", 3), ("খিলখিল", 3), ("অট্টহাসি", 3), ("হেসে উঠ", 3), ("হেসে ফেল", 3), ("হাসতে হাসতে", 3),
        ("হেসে", 2), ("হাসল", 2), ("হাসিতে", 1), ("মুচকি", 1), ("laughed", 3), ("laughs", 3), ("giggle", 3), ("haha", 3), ("chuckle", 3),
    ],
    "sighs": [
        ("দীর্ঘশ্বাস", 3), ("দীর্ঘনিঃশ্বাস", 3), ("নিঃশ্বাস ফেল", 2), ("হাঁফ ছেড়ে", 3), ("স্বস্তির নিঃশ্বাস", 3),
        ("ক্লান্ত", 1), ("শ্বাস ফেল", 2), ("sighed", 3), ("sigh", 3),
    ],
}
THRESHOLD = {"sad": 2, "excited": 2, "whispers": 2, "laughs": 2, "sighs": 2}

#: Lines that are labels, not narration: "গল্প ১: …", "পর্ব ২", "থাম্বনেইল টেক্সট", "Part 3", scene markers, rules.
_HEADING = re.compile(r"^\s*(গল্প|পর্ব|থাম্বনেইল|অধ্যায়|দৃশ্য|শিরোনাম|Part|Episode|Story|Scene|Chapter|Title)\b", re.IGNORECASE)
_EXISTING_TAG = re.compile(r"\[[A-Za-z][A-Za-z ]{1,20}\]")
_TERMINATORS = "।॥!?"
_CLOSERS = "\"”’』»)]"
_OPEN_QUOTES = "“"
_LEADING_TAG = re.compile(r"^\s*[\"“‘'(«]*\s*\[[A-Za-z ]+\]")

#: A script that already has this many tags is considered hand-tagged.
HAND_TAGGED_AT = 3
MIN_GAP = 2          # at least this many sentences between two tags
MAX_DENSITY = 0.34   # tags / sentences, upper bound over the whole script
SAME_TAG_GAP = 4     # the same tag may not repeat within this many sentences


def split_sentences(line: str) -> list[str]:
    """Split one line into ``[sentence, separator, sentence, ...]``, never cutting inside a quotation.

    Dialogue such as ``"…না! …"—বাবার দাফন শেষ হলো!`` stays one unit, so a mood tag lands before the
    whole spoken passage instead of in the middle of it.
    """
    parts: list[str] = []
    start = 0
    in_quote = False
    i, n = 0, len(line)
    while i < n:
        ch = line[i]
        if ch == '"' or ch in _OPEN_QUOTES:
            in_quote = not in_quote if ch == '"' else True
        elif ch == "”":
            in_quote = False
        elif ch in _TERMINATORS or (ch == "." and i + 1 < n and line[i + 1].isspace()):
            j = i + 1
            while j < n and (line[j] in _TERMINATORS or line[j] == "."):
                j += 1
            k = j
            while k < n and line[k] in _CLOSERS:
                k += 1
            closes_quote = '"' in line[j:k] or "”" in line[j:k]
            if not in_quote or closes_quote:
                m = k
                while m < n and line[m].isspace():
                    m += 1
                if m > k or m == n:  # whitespace (or end of line) follows: a real boundary
                    parts.append(line[start:k])
                    parts.append(line[k:m])
                    start = m
                    in_quote = False
                    i = m
                    continue
        i += 1
    if start < n:
        parts.append(line[start:])
    return parts or [line]


def _score(sentence: str) -> dict[str, int]:
    low = sentence.lower()
    scores = {tag: 0 for tag in TAGS}
    for tag, words in LEXICON.items():
        for word, weight in words:
            if word.lower() in low:
                scores[tag] += weight
    # Exclamations only matter next to a positive word: many sad lines also end with "!".
    if scores["excited"] and ("!" in sentence or "！" in sentence):
        scores["excited"] += 1
    if "..." in sentence or "…" in sentence:
        if scores["sad"]:
            scores["sad"] += 1
        if scores["sighs"]:
            scores["sighs"] += 1
    return scores


def _is_narration(line: str) -> bool:
    stripped = line.strip()
    if len(stripped) < 12 or _HEADING.match(stripped):
        return False
    if stripped.endswith(":") and len(stripped) < 60:
        return False
    return bool(re.search(r"[A-Za-zঀ-৿]", stripped))


def suggest_moods(text: str, force: bool = False, allow: tuple[str, ...] = TAGS) -> dict:
    """Return ``{"text", "added", "counts", "skipped"}``; ``text`` is the script with tags inserted.

    ``allow`` limits which tags may be added (``[sad]`` makes Maya2 speak noticeably slower, so the studio
    leaves it out unless asked)."""
    allow = tuple(t for t in TAGS if t in allow) or TAGS
    existing = len(_EXISTING_TAG.findall(text))
    if existing >= HAND_TAGGED_AT and not force:
        return {"text": text, "added": 0, "counts": {}, "skipped": "already_tagged"}

    # Pass 1: split into lines -> sentences while remembering the original separators.
    lines = text.split("\n")
    parsed: list[list[str] | None] = []
    sentences_total = 0
    for line in lines:
        if not _is_narration(line):
            parsed.append(None)
            continue
        parts = split_sentences(line)  # sentence, sep, sentence, sep, ...
        parsed.append(parts)
        sentences_total += sum(1 for i, p in enumerate(parts) if i % 2 == 0 and p.strip())

    budget = max(1, int(sentences_total * MAX_DENSITY)) if sentences_total else 0
    counts: dict[str, int] = {}
    last_index = -10**6
    last_seen: dict[str, int] = {}
    position = 0
    added = 0

    for parts in parsed:
        if parts is None:
            continue
        for i in range(0, len(parts), 2):
            sentence = parts[i]
            if not sentence.strip():
                continue
            position += 1
            if _LEADING_TAG.match(sentence):
                last_index = position
                continue
            if added >= budget or position - last_index <= MIN_GAP:
                continue
            scores = _score(sentence)
            tag = max(allow, key=lambda t: scores[t])
            if scores[tag] < THRESHOLD[tag] or position - last_seen.get(tag, -10**6) <= SAME_TAG_GAP:
                continue
            lead = len(sentence) - len(sentence.lstrip())
            parts[i] = f"{sentence[:lead]}[{tag}] {sentence[lead:]}"
            counts[tag] = counts.get(tag, 0) + 1
            added += 1
            last_index = position
            last_seen[tag] = position

    out_lines = [line if parts is None else "".join(parts) for line, parts in zip(lines, parsed)]
    return {"text": "\n".join(out_lines), "added": added, "counts": counts, "skipped": None}
