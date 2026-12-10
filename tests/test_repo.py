"""Repository facts come from git plumbing and are citable on main."""
from __future__ import annotations

import re

SHA = re.compile(r"^[0-9a-f]{40}$")
SHORT = re.compile(r"^[0-9a-f]{7,40}$")


def test_head_is_a_full_commit_on_main(facts_for):
    facts = facts_for("candidate_01", "selfchat")
    assert SHA.match(facts.head)
    assert facts.commits
    assert facts.commits[0].sha == facts.head


def test_commit_shas_are_citable(facts_for):
    facts = facts_for("candidate_02", "campus-eats")
    for commit in facts.commits:
        assert SHORT.match(commit.sha), commit.sha


def test_commit_dates_are_ordered(facts_for):
    facts = facts_for("candidate_05", "sprint-board")
    first, last = facts.first_commit(), facts.latest_commit()
    assert first is not None and last is not None
    assert first.date <= last.date


def test_every_indexed_file_exists_on_main(facts_for):
    facts = facts_for("candidate_03", "parcel-tracker")
    for item in facts.files:
        assert facts.file(item.path) is item
        assert 0 < len(item.lines) or item.text == ""


def test_campus_eats_has_four_authors(facts_for):
    facts = facts_for("candidate_02", "campus-eats")
    authors = dict(facts.author_counts())
    assert len(authors) == 4
    assert authors["Rimjhim Hazarika"] / sum(authors.values()) < 0.5


def test_sprint_board_is_one_bulk_commit(facts_for):
    facts = facts_for("candidate_05", "sprint-board")
    assert len(facts.commits) == 2
    assert facts.bulk_ratio() >= 0.5
    assert facts.largest_commit().size == len(facts.files)


def test_test_functions_are_counted_from_test_files(facts_for):
    facts = facts_for("candidate_01", "selfchat")
    count, files = facts.tests()
    assert count >= 1
    assert files
    assert facts.test_function_count() >= 30
    for item in files:
        assert "test" in item.path.lower() or item.kind == "test"


def test_languages_are_sorted_by_lines(facts_for):
    facts = facts_for("candidate_04", "logtally")
    languages = facts.languages()
    assert languages
    assert languages == sorted(languages, key=lambda pair: -pair[1])


def test_word_lines_return_real_line_numbers(facts_for):
    facts = facts_for("candidate_01", "selfchat")
    pattern = re.compile(r"def\s+\w+")
    rows = facts.word_lines(pattern, limit=5, kinds=("source",))
    assert rows
    for path, number, line in rows:
        item = facts.file(path)
        assert item is not None
        assert 1 <= number <= len(item.lines)
        assert item.lines[number - 1].strip() == line.strip()


def test_distinctive_identifiers_exclude_common_words(facts_for):
    facts = facts_for("candidate_06", "emberkv")
    names = facts.distinctive_identifiers()
    assert names
    assert all(len(name) >= 4 for name in names)
    assert "data" not in {name.lower() for name in names}
