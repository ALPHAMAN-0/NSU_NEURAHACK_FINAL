"""Text utilities for the Citizen role (doc/04 section 5): normalisation, script and language
detection, the bilingual keyword list, alias matching and character n-gram TF-IDF.

Pure functions on CPU. Character n-grams need no per-language tokenizer, so they work across
Bangla, Banglish and English spellings.
"""
from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter

BN_DIGITS = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")
BN_RANGE = re.compile(r"[ঀ-৿]")
LATIN_RANGE = re.compile(r"[A-Za-z]")
PUNCT = re.compile(r"[\-‐-―_.,;:!?\"'()\[\]{}/\\|#@*+=~`<>।]+")
SPACES = re.compile(r"\s+")

# Romanised Bangla function and content words. A Latin-script report with any of these is Banglish.
BANGLISH_WORDS = frozenset({
    "e", "te", "er", "pani", "nai", "nei", "na", "kom", "beshi", "matro", "ase", "ashe", "asche",
    "ashche", "jol", "chap", "ekdom", "shob", "raat", "dhore", "theke", "ar", "ki", "keno", "bhai",
    "amader", "amar", "elakay", "elaka", "jome", "dorkar", "khub",
})

# Bilingual keyword list (Bangla, English, Banglish). Supply phrases match whole, with their own
# negation. Multi-word phrases match in order with up to two words in between.
KEYWORDS: dict[str, tuple[str, ...]] = {
    "no_water": (
        "পানি নেই", "পানি নাই", "পানি আসে না", "পানি আসছে না", "পানি পাচ্ছি না", "পানি পাই না",
        "no water", "water not coming", "line dry", "dry tap", "taps dry",
        "pani nai", "pani nei", "pani ase na", "pani ashe na", "pani asche na",
    ),
    "low_pressure": (
        "চাপ কম", "পানি কম", "পানির চাপ কম",
        "low pressure", "pressure low", "pressure is low", "trickle", "weak flow", "low flow",
        "pani kom", "chap kom", "pressure kom",
    ),
    "waterlogging": (
        "জলাবদ্ধতা", "জলাবদ্ধ", "পানি জমে", "জলজট",
        "waterlogging", "waterlogged", "flooded", "flooding", "water logging",
        "jolaboddhota", "pani jome",
    ),
}
WATERLOGGING_NEGATIONS = ("না", "নয়", "নয়")
SUPPLY_CATEGORIES = ("no_water", "low_pressure")


def normalise(text: str | None) -> str:
    """NFC, lower-case Latin, Bangla digits to ASCII, hyphens and punctuation to spaces."""
    if not text:
        return ""
    value = unicodedata.normalize("NFC", text).translate(BN_DIGITS).lower()
    value = PUNCT.sub(" ", value)
    return SPACES.sub(" ", value).strip()


def script_of(text: str) -> str:
    has_bn = bool(BN_RANGE.search(text or ""))
    has_latin = bool(LATIN_RANGE.search(text or ""))
    if has_bn and has_latin:
        return "mixed"
    if has_bn:
        return "bn"
    if has_latin:
        return "latin"
    return "none"


def detect_language(text: str) -> str:
    """`bn`, `en`, `banglish` or `mixed`, from the text itself (the supplied label is not trusted)."""
    script = script_of(text)
    if script in ("bn", "mixed"):
        return script
    tokens = normalise(text).split()
    if any(tok in BANGLISH_WORDS for tok in tokens):
        return "banglish"
    return "en"


def _phrase_positions(tokens: list[str], phrase: str, max_gap: int) -> list[tuple[int, int]]:
    """Occurrences of `phrase` as an ordered token sequence with up to `max_gap` words between."""
    words = normalise(phrase).split()
    found = []
    for start, tok in enumerate(tokens):
        if tok != words[0]:
            continue
        pos, ok = start, True
        for word in words[1:]:
            nxt = next((j for j in range(pos + 1, min(len(tokens), pos + 2 + max_gap)) if tokens[j] == word), None)
            if nxt is None:
                ok = False
                break
            pos = nxt
        if ok:
            found.append((start, pos))
    return found


def classify(text: str, max_gap: int = 2, negation_window: int = 2) -> str:
    """`no_water`, `low_pressure`, `waterlogging` or `other`. Supply phrases take precedence."""
    tokens = normalise(text).split()
    for category in SUPPLY_CATEGORIES:
        if any(_phrase_positions(tokens, kw, max_gap) for kw in KEYWORDS[category]):
            return category
    for kw in KEYWORDS["waterlogging"]:
        for _, end in _phrase_positions(tokens, kw, max_gap):
            following = tokens[end + 1:end + 1 + negation_window]
            if any(normalise(neg) in following for neg in WATERLOGGING_NEGATIONS):
                continue  # "জলাবদ্ধতা না" - negated, dropped
            return "waterlogging"
    return "other"


def alias_in_text(alias: str, text_norm: str) -> bool:
    """An alias appears at the start of a word (Bangla locative suffixes such as -এ are allowed)."""
    alias_norm = normalise(alias)
    if not alias_norm:
        return False
    pattern = r"(?:^|\s)" + re.escape(alias_norm)
    if not BN_RANGE.search(alias_norm):
        pattern += r"(?=\s|$)"  # Latin aliases match whole words only
    return re.search(pattern, text_norm) is not None


def char_ngrams(text: str, n_min: int = 2, n_max: int = 4) -> Counter:
    value = f" {normalise(text)} "
    grams: Counter = Counter()
    for n in range(n_min, n_max + 1):
        for i in range(len(value) - n + 1):
            grams[value[i:i + n]] += 1
    return grams


def ngram_similarity(a: str, b: str, n_min: int = 2, n_max: int = 3) -> float:
    """Cosine over raw character n-gram counts (landmark matching)."""
    ga, gb = char_ngrams(a, n_min, n_max), char_ngrams(b, n_min, n_max)
    return _cosine(ga, gb)


def _cosine(a: dict, b: dict) -> float:
    if not a or not b:
        return 0.0
    dot = sum(v * b.get(k, 0.0) for k, v in a.items())
    na = math.sqrt(sum(v * v for v in a.values()))
    nb = math.sqrt(sum(v * v for v in b.values()))
    return dot / (na * nb) if na and nb else 0.0


class TfIdf:
    """Character n-gram (2-4) TF-IDF over the reports of one request."""

    def __init__(self, documents: dict[str, str], n_min: int = 2, n_max: int = 4):
        self.vectors: dict[str, dict[str, float]] = {}
        grams = {key: char_ngrams(text, n_min, n_max) for key, text in documents.items()}
        df: Counter = Counter()
        for counts in grams.values():
            df.update(counts.keys())
        total = len(documents)
        for key, counts in grams.items():
            self.vectors[key] = {g: c * (math.log((1 + total) / (1 + df[g])) + 1.0) for g, c in counts.items()}

    def cosine(self, a: str, b: str) -> float:
        return _cosine(self.vectors.get(a, {}), self.vectors.get(b, {}))
