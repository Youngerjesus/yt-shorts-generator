"""Korean sentence, clause, quotation and word boundaries for vertical captions."""

import re
import unicodedata

QUOTES = re.compile(r"""“[^”]+”|‘[^’]+’|"[^"]+"|'[^']+'|「[^」]+」""")
BOUNDARY = re.compile(r"(?<=[.!?。！？])\s+|[\r\n]+")
PUNCTUATION = ".,!?。！？…，:;”’」)]"


def sentences(text):
    return [part.strip() for part in BOUNDARY.split(text) if part.strip()]


def split_narration_to_subtitles(narration, max_chars=10, min_chars=2):
    if not isinstance(narration, str):
        raise TypeError("Expected narration text")
    if not 0 < min_chars <= max_chars:
        raise ValueError("Invalid caption length")
    text = " ".join(unicodedata.normalize("NFC", narration).split())
    if len(text) <= max_chars:
        return [text] if text else []

    # Keep short quoted speech together even when it contains spaces or commas.
    protected = set()
    for match in QUOTES.finditer(text):
        if len(match[0]) <= max_chars:
            protected.update(range(match.start() + 1, match.end()))
    # A shortest path over text offsets balances ragged lines, avoids stranded
    # particles and punctuation and prefers clauses over arbitrary hard breaks.
    end = len(text)
    cost = [float("inf")] * end + [0]
    after = [end] * end
    for i in range(end - 1, -1, -1):
        if text[i].isspace():
            continue
        for j in range(i + 1, min(i + max_chars, end) + 1):
            if text[j - 1].isspace():
                continue
            k = j + int(j < end and text[j].isspace())
            penalty = (max_chars - (j - i)) ** 2 if k < end else 0
            if j - i < min_chars:
                penalty += 150
            if k < end:
                if j in protected or k in protected:
                    penalty += 1200
                if text[k] in PUNCTUATION:
                    penalty += 1000
                if text[j - 1] in ".!?。！？" and k != j:
                    penalty -= 80
                elif text[j - 1] in ",，" and not (
                    text[j - 2 : j - 1].isdigit() and text[k].isdigit()
                ):
                    penalty -= 35
                elif k == j:
                    penalty += 500
                    if text[k] in "은는이가을를와과의에":
                        penalty += 150
            if penalty + cost[k] < cost[i]:
                cost[i], after[i] = penalty + cost[k], k
    lines = []
    i = 0
    while i < end:
        lines.append(text[i : after[i]].strip())
        i = after[i]
    return lines
