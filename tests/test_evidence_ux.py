"""Evidence UX helpers: what would change a verdict and ranking breakdowns."""
from __future__ import annotations

from app.engine import scoring


def _inputs(**overrides) -> dict:
    base = {
        "project": "Demo",
        "repo_attached": True,
        "code_expected": True,
        "answered": 2,
        "ownership_present": True,
        "ownership_level": 3,
        "ownership_level_three": True,
        "other_areas_level_two": 1,
        "specifics": 3,
        "verified": 2,
        "contradicted": 0,
        "serious_contradictions": 0,
        "owned_claims_exist": True,
        "claims": [],
    }
    base.update(overrides)
    return base


def test_verdict_conditions_name_the_author_margins():
    conditions = scoring.verdict_conditions(_inputs())
    text = " ".join(conditions)
    assert "Author is lost" in text
    assert "ownership drops below level 3" in text
    assert "verified claims fall below 2" in text


def test_verdict_conditions_explain_an_inconclusive_project():
    conditions = scoring.verdict_conditions(
        _inputs(verified=1, ownership_level=2, ownership_level_three=False, specifics=1)
    )
    text = " ".join(conditions)
    assert "verified claim(s)" in text
    assert "ownership level 3" in text
    assert "identifier(s)" in text
    assert "One contradicted claim" in text


def test_verdict_conditions_explain_not_author_and_contradiction():
    not_author = scoring.verdict_conditions(
        _inputs(
            verified=0,
            contradicted=2,
            serious_contradictions=2,
            ownership_level=2,
            ownership_level_three=False,
            owned_claims_exist=False,
            claims=[{"status": scoring.CONTRADICTED, "serious": True, "digest": "a"}] * 2,
        )
    )
    text = " ".join(not_author)
    assert "fewer than 2 remain" in text
    assert "Ownership at level 3" in text
    contradiction = scoring.verdict_conditions(
        _inputs(
            verified=1,
            contradicted=1,
            serious_contradictions=1,
            claims=[{"status": scoring.CONTRADICTED, "serious": True, "digest": "a"}],
        )
    )
    joined = " ".join(contradiction)
    assert "Resolving the contradicted claim" in joined
    assert "second contradicted claim" in joined
