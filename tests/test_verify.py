"""Claim verification is the auditable core: no model, no false accusations."""
from __future__ import annotations

from app.engine import resume
from app.engine.build import BuildFacts
from app.engine.verify import CONTRADICTED, UNVERIFIABLE, VERIFIED, verify_project


def _repo_for(corpus, candidate: str, project) -> str | None:
    if not project.url:
        return None
    tail = project.url.rstrip("/").split("/")[-1]
    return tail if tail in corpus.repo_names(candidate) else None


def _verdicts(corpus, facts_for, candidate: str):
    doc = resume.parse(str(corpus.resume(candidate)))
    builds = {item["repo"]: BuildFacts.from_result(item) for item in corpus.build_results(candidate)}
    rows = []
    for project in doc.projects:
        repo = _repo_for(corpus, candidate, project)
        facts = facts_for(candidate, repo) if repo else None
        rows.extend(
            (candidate, project.name, verdict)
            for verdict in verify_project(facts, project, doc.name, builds.get(repo))
        )
    return rows


def test_only_real_overclaims_are_contradicted(corpus, facts_for):
    rows = [row for candidate in corpus.candidates() for row in _verdicts(corpus, facts_for, candidate)]
    contradicted = [
        (candidate, project, verdict.explanation)
        for candidate, project, verdict in rows
        if verdict.status == CONTRADICTED
    ]
    assert len(rows) == 42
    # Three technologies the resume claims and the repository itself says are
    # not implemented, plus one build that does not compile.
    assert len(contradicted) == 4
    technologies = {text.lower() for _c, _p, text in contradicted if "not implemented" in text.lower()}
    assert len(technologies) == 3
    assert all(any(word in text for word in ("redis", "jwt", "kubernetes")) for text in technologies)
    assert [(candidate, project) for candidate, project, text in contradicted if "not implemented" not in text.lower()] == [
        ("candidate_06", "emberkv")
    ]


def test_jotter_api_claims_are_contradicted_by_its_own_checklist(corpus, facts_for):
    rows = _verdicts(corpus, facts_for, "candidate_04")
    jotter = [(verdict) for _c, project, verdict in rows if project == "Jotter API"]
    bad = [verdict for verdict in jotter if verdict.status == CONTRADICTED]
    assert len(bad) == 3
    for verdict in bad:
        assert "not implemented yet" in verdict.explanation
        assert any(item.get("type") == "resume" for item in verdict.evidence)
        assert any(item.get("type") == "code" for item in verdict.evidence)


def test_other_project_of_the_same_candidate_is_unaffected(corpus, facts_for):
    rows = _verdicts(corpus, facts_for, "candidate_04")
    logtally = [verdict for _c, project, verdict in rows if project == "logtally"]
    assert logtally
    assert all(verdict.status != CONTRADICTED for verdict in logtally)
    assert any(verdict.status == VERIFIED for verdict in logtally)


def test_a_build_failure_contradicts_a_tested_claim(corpus, facts_for):
    rows = _verdicts(corpus, facts_for, "candidate_06")
    bad = [verdict for _c, project, verdict in rows if project == "emberkv" and verdict.status == CONTRADICTED]
    assert len(bad) == 1
    assert "build" in bad[0].explanation.lower()
    assert any(item.get("type") == "build" for item in bad[0].evidence)


def test_every_contradiction_cites_code_the_repo_has(corpus, facts_for):
    for candidate in corpus.candidates():
        for _candidate, project, verdict in _verdicts(corpus, facts_for, candidate):
            if verdict.status != CONTRADICTED:
                continue
            for item in verdict.evidence:
                if item.get("type") != "code":
                    continue
                facts = facts_for(candidate, _repo_for(corpus, candidate, _project_for(corpus, candidate, project)))
                assert facts.file(item["path"]) is not None
                assert 1 <= item["start_line"] <= item["end_line"] <= len(facts.file(item["path"]).lines)


def _project_for(corpus, candidate: str, name: str):
    doc = resume.parse(str(corpus.resume(candidate)))
    return next(project for project in doc.projects if project.name == name)


def test_unverifiable_claims_never_cite_a_contradiction_as_support(corpus, facts_for):
    for candidate in corpus.candidates():
        for _candidate, _project, verdict in _verdicts(corpus, facts_for, candidate):
            if verdict.status == UNVERIFIABLE:
                assert verdict.checks
                assert all(check.status != CONTRADICTED for check in verdict.checks)


def test_verification_is_idempotent(corpus, facts_for):
    first = [(project, verdict.status, verdict.explanation) for _c, project, verdict in _verdicts(corpus, facts_for, "candidate_04")]
    second = [(project, verdict.status, verdict.explanation) for _c, project, verdict in _verdicts(corpus, facts_for, "candidate_04")]
    assert first == second
