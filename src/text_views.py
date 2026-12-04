"""Canonicalization views, train-only Viterbi word segmentation, and composed noise engine.

Wave-2 hardened (W2-05, W2-11, W2-19, W2-30, W2-31, W2-32, W2-33, W2-56).
"""

from __future__ import annotations

import functools
import math
import random
import re
import unicodedata
from collections import Counter
from typing import Iterable, Sequence

# Single module-level opt-in flag read by both light_canon and canon_light (W2-30)
FOLD_CONFUSABLES = False

ZW_RE = re.compile(
    r"[\u200b\u200e\u200f\u202a-\u202e\u2060-\u2064\ufeff\u00ad\ufe0e\ufe0f]"
    r"|(?<![\u0980-\u09ff])[\u200c\u200d]|[\u200c\u200d](?![\u0980-\u09ff])"
)
ZW_CHARS = ["\u200b", "\u200c", "\u200d", "\u2060", "\ufeff"]

CONFUSABLES = str.maketrans({
    "а": "a", "с": "c", "е": "e", "о": "o", "р": "p", "х": "x", "у": "y", "і": "i", "ј": "j", "ѕ": "s",
    "һ": "h", "ԁ": "d", "ԛ": "q", "ԝ": "w", "ɡ": "g", "ı": "i", "к": "k", "м": "m", "т": "t",
    "А": "A", "В": "B", "Е": "E", "К": "K", "М": "M", "Н": "H", "О": "O", "Р": "P", "С": "C", "Т": "T",
    "Х": "X", "У": "Y", "Ј": "J", "Ѕ": "S", "І": "I",
    "ο": "o", "α": "a", "ν": "v", "ρ": "p", "τ": "t", "ι": "i", "κ": "k", "υ": "u", "χ": "x", "ε": "e",
    "Α": "A", "Β": "B", "Ε": "E", "Ζ": "Z", "Η": "H", "Ι": "I", "Κ": "K", "Μ": "M", "Ν": "N", "Ο": "O",
    "Ρ": "P", "Τ": "T", "Υ": "Y", "Χ": "X",
})
_HOMO_NOISE = {"a": "а", "e": "е", "o": "о", "c": "с", "p": "р", "x": "х", "y": "у", "i": "і", "s": "ѕ", "j": "ј"}
_LEET_DECODE = str.maketrans({"0": "o", "1": "i", "3": "e", "@": "a", "$": "s", "+": "t", "9": "g"})
_LEET_NOISE = {"o": "0", "i": "1", "l": "1", "e": "3", "a": "@", "s": "$", "t": "+", "g": "9"}
_DEFANG_RULES = [(r"hxxps?", "http"), (r"\[\.\]", "."), (r"\s+dot\s+", "."), (r"\[\s*at\s*\]", "@"), (r"\(\.\)", ".")]
_DECO_NOISE = ["🎉", "💰", "✅", "🔥", "🎁", "⚠️", "📦", "🏦", "👉", "💵", "📲"]

_ELONG_ASCII_RE = re.compile(r"([A-Za-z])\1{2,}")
_MULTI_SPACE_RE = re.compile(r"[ \t]{2,}")
_URL_EMAIL_RE = re.compile(
    r"(?:(?:https?|hxxps?|ftp)://\S+|www\.\S+|\S+\[\.\]\S+|\S+@\S+\.\S+|\b\d+(?:\.\d+)+\b)",
    re.I,
)

VIEW_MIX = {"raw": 0.40, "canon_light": 0.35, "canon_aggr": 0.25}


def _collapse_ascii_repeats(text: str) -> str:
    out: list[str] = []
    pos = 0
    for m in _URL_EMAIL_RE.finditer(text):
        if m.start() > pos:
            out.append(_ELONG_ASCII_RE.sub(r"\1\1", text[pos : m.start()]))
        out.append(m.group(0))
        pos = m.end()
    if pos < len(text):
        out.append(_ELONG_ASCII_RE.sub(r"\1\1", text[pos:]))
    return "".join(out)


def light_canon(
    text: str,
    *,
    preserve_newlines: bool = True,
    sep: str | None = None,
    fold_confusables: bool | None = None,
    collapse_repeats: bool = True,
) -> str:
    """Safe canonicalizer reading shared FOLD_CONFUSABLES flag when fold_confusables is None (W2-30)."""
    fold = FOLD_CONFUSABLES if fold_confusables is None else fold_confusables
    t = unicodedata.normalize("NFKC", "" if text is None else str(text))
    t = ZW_RE.sub("", t)
    if fold:
        t = t.translate(CONFUSABLES)
    if collapse_repeats:
        t = _collapse_ascii_repeats(t)
    if sep:
        t = re.compile(rf"[ \t]*{re.escape(sep)}[ \t]*").sub(f" {sep} ", t)
    if preserve_newlines:
        lines = [_MULTI_SPACE_RE.sub(" ", ln).strip() for ln in t.splitlines()]
        return "\n".join(lines).strip()
    return re.sub(r"\s+", " ", t).strip()


def canon_light(text: str, un_defang: bool = False, fold_confusables: bool | None = None) -> str:
    """Light canonicalizer synchronized with light_canon's FOLD_CONFUSABLES flag (W2-30, L6)."""
    fold = FOLD_CONFUSABLES if fold_confusables is None else fold_confusables
    t = unicodedata.normalize("NFKC", "" if text is None else str(text))
    t = ZW_RE.sub("", t)
    if fold:
        t = t.translate(CONFUSABLES)
    if un_defang:
        for pat, rep in _DEFANG_RULES:
            t = re.sub(pat, rep, t, flags=re.I)
    t = _collapse_ascii_repeats(t)
    lines = [_MULTI_SPACE_RE.sub(" ", ln).strip() for ln in t.splitlines()]
    return "\n".join(lines).strip()


def noise_score(text: str) -> float:
    """Estimate fraction of surface noise cues; uses ord(ch) for CONFUSABLES (W2-05)."""
    if not text:
        return 0.0
    n = len(text)
    zw = len(ZW_RE.findall(text))
    conf = sum(1 for ch in text if ord(ch) in CONFUSABLES)
    leet = len(re.findall(r"\b[A-Za-z]*\d[A-Za-z]*\b", text))
    return (zw + conf + 2.0 * leet) / max(1, n)


class ViterbiRespace:
    """Unigram Viterbi word segmenter with FitGuard check and LRU memoization (W2-11, W2-56)."""

    def __init__(self, maxlen: int = 24, min_gain: float = 1.0) -> None:
        self.maxlen = maxlen
        self.min_gain = min_gain
        self.c: Counter[str] = Counter()
        self.N = 0
        self.logp: dict[str, float] = {}
        self.unk = -15.0

    def fit(self, texts: Iterable[str]) -> "ViterbiRespace":
        text_list = list(texts)
        from src.guard import FitGuard

        FitGuard.check(text_list, require_armed=False)
        for t in text_list:
            for w in re.findall(r"[a-z]{2,}", canon_light(t, un_defang=False).lower()):
                self.c[w] += 1
                self.N += 1
        denom = max(1, self.N)
        self.logp = {w: math.log(n / denom) for w, n in self.c.items()}
        self.unk = math.log(1.0 / (denom * 10)) - 3.0
        self._segment_cached.cache_clear()
        return self

    def _cost(self, w: str) -> float:
        return -self.logp.get(w, self.unk - 1.2 * (len(w) - 1))

    @functools.lru_cache(maxsize=200_000)
    def _segment_cached(self, tok: str) -> str:
        n = len(tok)
        low = tok.lower()
        if n <= 5 or low in self.logp:
            return tok
        best = [1e18] * (n + 1)
        back = [0] * (n + 1)
        best[0] = 0.0
        for i in range(1, n + 1):
            for j in range(max(0, i - self.maxlen), i):
                c = best[j] + self._cost(low[j:i])
                if c < best[i]:
                    best[i], back[i] = c, j
        parts: list[str] = []
        i = n
        while i > 0:
            j = back[i]
            parts.append(tok[j:i])
            i = j
        parts.reverse()
        known_count = sum(1 for p in parts if p.lower() in self.logp)
        single_cost = self._cost(low)
        if len(parts) >= 2 and known_count >= 2 and (single_cost - best[n]) > self.min_gain:
            return " ".join(parts)
        return tok

    def segment(self, tok: str) -> str:
        return self._segment_cached(tok)

    def __call__(self, text: str) -> str:
        return re.sub(r"[A-Za-z]{6,}", lambda m: self._segment_cached(m.group(0)), text)


def canon_aggr(
    text: str,
    respacer: ViterbiRespace | None = None,
    lexicon: dict[str, str] | None = None,
    noise_thr: float = 0.015,
) -> str:
    """Aggressive canonicalization verifying de-leet against respacer/lexicon (W2-19) and preserving newlines (W2-31)."""
    t = canon_light(text, un_defang=False)
    if noise_score(text) > noise_thr:
        known = set(respacer.logp.keys()) if respacer is not None else set()
        if lexicon:
            known.update(k.lower() for k in lexicon.keys())
            known.update(v.lower() for v in lexicon.values())

        def _safe_deleet(m: re.Match[str]) -> str:
            tok = m.group(0)
            if len(tok) > 12:
                return tok
            dec = tok.translate(_LEET_DECODE)
            if not known or dec.lower() in known:
                return dec
            return tok

        t = re.sub(
            r"\b([A-Za-z]{2,}[013@$+9][A-Za-z013@$+9]*|[A-Za-z]*[013@$+9][A-Za-z]{2,})\b",
            _safe_deleet,
            t,
        )
        if respacer is not None:
            t = respacer(t)
    if lexicon:
        t = re.sub(r"[A-Za-z0-9']+", lambda m: lexicon.get(m.group(0).lower(), m.group(0)), t)
    return t


def make_view(
    text: str,
    rng: random.Random,
    respacer: ViterbiRespace | None = None,
    lexicon: dict[str, str] | None = None,
    view_mix: dict[str, float] | None = None,
) -> str:
    mix = view_mix or VIEW_MIX
    v = rng.choices(list(mix), weights=list(mix.values()))[0]
    if v == "raw":
        return text
    if v == "canon_light":
        return canon_light(text, un_defang=False)
    if v == "light_canon":
        return light_canon(text)
    return canon_aggr(text, respacer=respacer, lexicon=lexicon)


def _alpha_for(ch: str) -> str | None:
    """Substitute only Bangla independent consonants (0x0995-0x09B9, etc.) or ASCII letters (W2-33)."""
    o = ord(ch)
    if (0x0995 <= o <= 0x09B9) or (0x09DC <= o <= 0x09DF) or o in (0x09F0, 0x09F1):
        return "কখগঘঙচছজঝঞটঠডঢণতথদধনপফবভমযরলশষসহ"
    if ch.isascii() and ch.isalpha():
        return "abcdefghijklmnopqrstuvwxyz"
    return None


def _char_ops(s: str, rng: random.Random, p: float) -> str:
    out: list[str] = []
    for ch in s:
        alpha = _alpha_for(ch)
        if alpha is None:
            out.append(ch)
            continue
        r = rng.random()
        if r < p * 0.25:
            continue
        if r < p * 0.50:
            out.extend((ch, rng.choice(alpha)))
        elif r < p * 0.72:
            out.append(rng.choice(alpha))
        elif r < p * 0.88:
            out.append(ch * rng.randint(2, 4))
        else:
            out.append(ch)
    return "".join(out)


def _misspell(s: str, rng: random.Random, p: float, keywords: Sequence[str]) -> str:
    for w in keywords:
        i = s.lower().find(w.lower())
        if i >= 0 and rng.random() < p:
            s = s[:i] + _char_ops(s[i : i + len(w)], rng, 0.6) + s[i + len(w) :]
    return s


def _protected_spans(text: str, extra_patterns: Sequence[str] = ()) -> list[tuple[int, int]]:
    """Protect URLs, emails, amounts/numbers, masked phones, code fences, and IDs (W2-32)."""
    pats = [
        r"```[\s\S]*?```",
        r"(?:https?|hxxps?|ftp)://\S+",
        r"www\.\S+",
        r"\S+\[\.\]\S+",
        r"\S+@\S+\.\S+",
        r"\s*\|\|\|\s*",
        r"\b01[X\d]{9}\b",
        r"\b\d[\d,]*(?:\.\d+)?\b",
        r"\b[A-Z]{2,}\d+\b",
        *extra_patterns,
    ]
    raw: list[tuple[int, int]] = []
    for pat in pats:
        for m in re.finditer(pat, text, flags=re.I):
            raw.append((m.start(), m.end()))
    if not raw:
        return []
    raw.sort()
    merged: list[tuple[int, int]] = [raw[0]]
    for st, en in raw[1:]:
        pst, pen = merged[-1]
        if st <= pen:
            merged[-1] = (pst, max(pen, en))
        else:
            merged.append((st, en))
    return merged


def _corrupt_chunk(
    s: str,
    rng: random.Random,
    level: int,
    p: float,
    K: set[str],
    sensitive_words: Sequence[str],
) -> str:
    if not s:
        return s
    if "char" in K:
        s = _char_ops(s, rng, p)
    if "sens" in K and sensitive_words:
        s = _misspell(s, rng, 0.35 * level, sensitive_words)
    if "space" in K:
        s = re.sub(r" ", lambda _: "" if rng.random() < p * 2 else ("  " if rng.random() < 0.2 else " "), s)
    if "case" in K:
        s = "".join(c.upper() if (c.isascii() and c.isalpha() and rng.random() < p) else c for c in s)
    if "homo" in K:
        s = "".join(_HOMO_NOISE.get(c, c) if rng.random() < p * 1.5 else c for c in s)
    if "zw" in K:
        s = "".join(c + (rng.choice(ZW_CHARS) if rng.random() < p else "") for c in s)
    if "leet" in K:
        s = "".join(_LEET_NOISE.get(c.lower(), c) if rng.random() < p * 0.8 else c for c in s)
    if "deco" in K and level >= 2 and s.strip():
        for _ in range(rng.randint(1, level)):
            i = rng.randrange(len(s) + 1)
            s = s[:i] + rng.choice(_DECO_NOISE) + s[i:]
    return s


def apply_noise(
    text: str,
    rng: random.Random,
    level: int = 2,
    kinds: Sequence[str] | None = None,
    sensitive_words: Sequence[str] = (),
    protected_patterns: Sequence[str] = (),
) -> str:
    if level <= 0 or not text:
        return text
    p = {1: 0.03, 2: 0.08, 3: 0.16}[min(3, level)]
    K = set(kinds or ("char", "sens", "space", "case", "homo", "zw", "deco", "leet", "defang"))
    spans = _protected_spans(text, extra_patterns=protected_patterns)

    pieces: list[str] = []
    pos = 0
    for st, en in spans:
        if st > pos:
            pieces.append(_corrupt_chunk(text[pos:st], rng, level, p, K, sensitive_words))
        span_txt = text[st:en]
        if "defang" in K and level >= 2 and ("http" in span_txt.lower() or "www." in span_txt.lower()):
            span_txt = span_txt.replace("http", "hxxp").replace(".", rng.choice(["[.]", " dot ", "."]))
        pieces.append(span_txt)
        pos = en
    if pos < len(text):
        pieces.append(_corrupt_chunk(text[pos:], rng, level, p, K, sensitive_words))
    return "".join(pieces)


def sample_level(rng: random.Random, weights: Sequence[float] = (0.30, 0.25, 0.28, 0.17)) -> int:
    return rng.choices([0, 1, 2, 3], weights=list(weights))[0]
