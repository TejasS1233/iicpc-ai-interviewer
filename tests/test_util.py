"""The deterministic primitives everything else is built on."""
from __future__ import annotations

from app.engine.util import (
    content_terms,
    covered,
    digest,
    normalize_ws,
    one_line,
    stable_json,
    stem,
    term_hit,
    token_set,
    tokens,
)


def test_normalise_collapses_whitespace():
    assert normalize_ws("  a \t b\r\n c  ") == "a b c"


def test_stem_matches_plurals_and_gerunds():
    assert stem("caches") == "cach"
    assert stem("caching") == "cach"
    assert stem("parsers") == "pars"
    assert stem("returned") == "return"
    assert stem("is") == "is"


def test_tokens_drop_function_words():
    assert set(tokens("the parser is reading a file")) == {"pars", "read", "file"}


def test_content_terms_do_not_leak_generic_code_words():
    terms = content_terms("The values and types are returned by the parser")
    assert "values" not in terms
    assert "returned" not in terms
    assert "pars" in terms


def test_term_hit_accepts_compounds_and_prefixes():
    haystack = token_set("open addressing hash table with tombstones")
    assert term_hit("open-addressing", haystack)
    assert term_hit("tombstone", haystack)


def test_term_hit_does_not_match_everything():
    assert not term_hit("kubernetes", token_set("a small note taking app"))


def test_term_hit_treats_hyphen_slash_and_space_compounds_as_equal():
    assert term_hit("z-score", token_set("a rolling z score threshold"))
    assert term_hit("rust-wasm", token_set("edge detectors written as rust wasm nodes"))
    assert term_hit("javascript/typescript", token_set("I have written Javascript and TypeScript"))
    assert term_hit("end-to-end", token_set("I owned the feature end-to-end"))


def test_term_hit_tolerates_one_typo_in_long_words_only():
    assert term_hit("consensus", token_set("a multi agent concensus"))
    assert term_hit("consensu", token_set("multi agent concensus"))
    assert not term_hit("consensus", token_set("consistent conclusions"))
    # Short technical tokens are never fuzzy-matched.
    assert not term_hit("rust", token_set("rest and dust"))
    assert not term_hit("sql", token_set("sequel"))


def test_covered_returns_only_matching_needles():
    hit = covered({"hash", "tombstone", "redis"}, token_set("hash table with tombstones"))
    assert hit == {"hash", "tombstone"}


def test_stable_json_and_digest_ignore_key_order():
    left = {"b": 2, "a": [1, 3]}
    right = {"a": [1, 3], "b": 2}
    assert stable_json(left) == stable_json(right)
    assert digest(left) == digest(right)


def test_one_line_removes_newlines():
    assert one_line("first\nsecond\rthird") == "first second third"
