"""Small, dependency-free helpers shared by the engine.

Determinism rule: nothing in this module may depend on wall-clock time, dict
insertion order, the filesystem's directory order, or the host locale.
"""
from __future__ import annotations

import hashlib
import json
import re
from typing import Iterable, Iterator, Sequence

_WS = re.compile(r"[ \t\r\n]+")
_WORD = re.compile(r"[A-Za-z0-9_+#][A-Za-z0-9_+#.\-/]*")

# Function words plus words that carry no claim-specific meaning.
STOPWORDS = frozenset(
    """
    a an the and or but if then than that this these those of to in on at by for with from into
    over under about as is are was were be been being it its it's i me my we our you your he she
    they them their there here what which who whom whose when where why how not no nor so such
    can could should would may might must will shall do does did done have has had having also
    very much many more most some any all each every both few other another same own just only
    using used use wrote write written built build make made making add added adds get got
    """.split()
)

# Words that appear in almost every codebase and therefore say nothing about a claim.
CODE_COMMON = frozenset(
    """
    def class import return self none true false null int str float bool list dict set tuple
    public private static void main function const let var new error print file line data value
    name index size count test tests testing run running code project app tool tooling
    """.split()
)


def normalize_ws(text: str) -> str:
    """Collapse runs of whitespace and strip, matching the harness' normalisation."""
    return _WS.sub(" ", text).strip(" ")


def squash(text: str) -> str:
    """A looser key for comparing quotes: case-folded, alphanumeric only."""
    return re.sub(r"[^a-z0-9]+", "", text.lower())


def tokens(text: str) -> list[str]:
    """Lower-case content words, crudely stemmed. Enough for coverage maths."""
    out: list[str] = []
    for raw in _WORD.findall(text):
        word = raw.lower().strip(".-/")
        if not word or word in STOPWORDS:
            continue
        out.append(stem(word))
    return out


def match_tokens(text: str) -> list[str]:
    """Every word, stemmed, including function words.

    Rubric groups are curated and may contain words such as "wrote" or "first".
    Dropping those as stopwords would quietly make half a rubric unreachable,
    and would punish a passive sentence for the same content.
    """
    out: list[str] = []
    for raw in _WORD.findall(text):
        word = raw.lower().strip(".-/")
        if word:
            out.append(stem(word))
    return out


def stem(word: str) -> str:
    """Very small suffix stripper; deterministic and good enough to match plurals."""
    for suffix in ("ing", "ers", "ies", "es", "ed", "er", "ly", "s"):
        if len(word) > len(suffix) + 3 and word.endswith(suffix):
            if suffix == "ies":
                return word[: -len(suffix)] + "y"
            return word[: -len(suffix)]
    return word


def token_set(text: str) -> set[str]:
    return set(tokens(text))


def _compound_parts(text: str) -> list[str]:
    """Split hyphen/slash compounds and plain spaces into words.

    Underscores are kept inside identifiers: ``cache_item`` is one token, not
    evidence for both "cache" and "item" in claim verification.
    """
    spaced = re.sub(r"[-/]+", " ", text.lower())
    return [part.strip(".'") for part in spaced.split() if part.strip(".'")]


def _fold(text: str) -> str:
    """Separator-free lower-case key so 'z-score' and 'z score' agree."""
    return re.sub(r"[-/\s]+", "", text.lower())


def within_one_edit(left: str, right: str) -> bool:
    """True when two long words differ by at most one insertion, deletion or substitution.

    Only words of seven or more characters qualify, so short technical tokens
    ("go", "sql", "test") never match a different word by a typo tolerance.
    """
    if left == right:
        return True
    if min(len(left), len(right)) < 7 or left[0] != right[0]:
        return False
    if abs(len(left) - len(right)) > 1:
        return False
    i = j = edits = 0
    while i < len(left) and j < len(right):
        if left[i] == right[j]:
            i += 1
            j += 1
            continue
        edits += 1
        if edits > 1:
            return False
        if len(left) > len(right):
            i += 1
        elif len(right) > len(left):
            j += 1
        else:
            i += 1
            j += 1
    edits += (len(left) - i) + (len(right) - j)
    return edits <= 1


def term_hit(term: str, haystack: set[str]) -> bool:
    """Whether a term is represented in a token set.

    Tolerances, in order of strength: the term is present; a compound term
    matches across hyphen/space/slash spellings ("z-score" vs "z score",
    "rust-wasm" vs "rust wasm"); a hyphen/slash compound is covered when each
    of its parts is present; a long word may differ by one typo
    ("concensus" vs "consensus"); or a token shares a six-character prefix
    ("recovery" vs "recover", "checksums" vs "checksum" after stemming).
    """
    if term in haystack:
        return True
    parts = _compound_parts(term)
    if not parts:
        return False
    # Build a separator-normalised view of the haystack so a term written with
    # spaces or hyphens matches an answer written the other way.
    view: set[str] = set()
    joined: set[str] = set()
    for token in haystack:
        token_parts = _compound_parts(token) or [token.lower()]
        for part in token_parts:
            view.add(part)
            view.add(stem(part))
        joined.add(_fold(token))
    folded_term = _fold(term)
    if len(parts) > 1 and folded_term and any(folded_term in item for item in joined):
        return True
    if all(
        any(
            variant in view
            or (len(variant) >= 7 and any(within_one_edit(variant, token) for token in view))
            for variant in (part, stem(part))
        )
        for part in parts
    ):
        return True
    long_parts = [part for part in parts if len(part) >= 4]
    if long_parts and all(
        any(part == token or (len(part) >= 6 and token.startswith(part[:6])) for token in view)
        for part in long_parts
    ):
        return True
    if len(term) >= 6:
        prefix = term[:6]
        return any(token.startswith(prefix) and abs(len(token) - len(term)) <= 4 for token in view)
    return False


def covered(needles: Iterable[str], haystack: set[str]) -> set[str]:
    return {needle for needle in needles if term_hit(needle, haystack)}


def _generic(word: str) -> bool:
    """Whether a raw word is boilerplate, before or after stemming."""
    if word in STOPWORDS or word in CODE_COMMON:
        return True
    if word.rstrip("s") in CODE_COMMON:
        return True
    return stem(word) in CODE_COMMON or stem(word) in STOPWORDS


def content_terms(text: str) -> set[str]:
    """Terms worth matching a resume claim against code: no stopwords, no generic code words.

    The raw word is filtered as well as its stem, so plurals of generic words
    ("values", "types") do not sneak through as distinctive terms.
    """
    out: set[str] = set()
    for raw in _WORD.findall(text):
        word = raw.lower().strip(".-/")
        if not word or _generic(word):
            continue
        stemmed = stem(word)
        if stemmed.isdigit():
            continue
        out.add(stemmed)
    return out


def numbers_in(text: str) -> list[int]:
    return [int(m) for m in re.findall(r"\b\d{1,6}\b", text)]


def coverage(needles: Iterable[str], haystack: set[str]) -> float:
    wanted = list(needles)
    if not wanted:
        return 0.0
    hits = sum(1 for n in wanted if n in haystack)
    return hits / len(wanted)


def stable_json(value) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def digest(value) -> str:
    return hashlib.sha256(stable_json(value).encode("utf-8")).hexdigest()[:16]


def one_line(text: str) -> str:
    """Harness fields marked one_line must not contain \\n or \\r."""
    return normalize_ws(text.replace("\r", " ").replace("\n", " "))


def snippet(text: str, most: int) -> str:
    text = normalize_ws(text)
    if len(text) <= most:
        return text
    return text[: most - 1].rstrip() + "…"


def unique(items: Iterable[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for item in items:
        if item not in seen:
            seen.add(item)
            out.append(item)
    return out


def chunked(items: Sequence, size: int) -> Iterator[Sequence]:
    for start in range(0, len(items), size):
        yield items[start : start + size]
