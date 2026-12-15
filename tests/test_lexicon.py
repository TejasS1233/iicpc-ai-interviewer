"""The shared matcher: strict enough for accusations, loose enough for prose."""
from __future__ import annotations

from app.ingest import lexicon, roles


def test_versioned_package_names_match_their_technology():
    assert lexicon.form_in("psycopg", "import psycopg2")
    assert lexicon.form_in("sqlite", "import sqlite3")


def test_a_word_prefix_does_not_match_a_longer_word():
    assert not lexicon.form_in("react", "the reactive layer")
    assert not lexicon.form_in("sql", "postgresql")


def test_punctuated_forms_are_matched_as_substrings():
    assert lexicon.form_in("docker-compose", "ran docker-compose up")
    assert lexicon.form_in(".net", "built on .net 8")


def test_variants_cover_common_inflections_without_overreaching():
    assert "caching" in lexicon.form_variants("cache")
    assert "threats" in lexicon.form_variants("threat")
    assert "reactive" not in lexicon.form_variants("react")


def test_concept_detection_accepts_inflected_prose():
    backend = roles.get_role("backend")
    assert "persistence" in backend.concept_for("Store rows in PostgreSQL")
    assert "caching" in backend.concept_for("Add caching for repeated reads")
    assert "api_design" in backend.concept_for("Build REST endpoints")
