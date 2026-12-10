"""Resume and job-description parsing: never invent a project or a requirement."""
from __future__ import annotations

from app.engine import resume


def test_parses_a_resume_with_two_projects(corpus):
    doc = resume.parse(str(corpus.resume("candidate_01")))
    assert doc.name == "Lalrinpuii Chhangte"
    assert {project.name for project in doc.projects} == {"selfchat", "Tlawng Raft"}
    for project in doc.projects:
        assert project.url and project.url.startswith("https://")
        assert project.claims, project.name


def test_claims_keep_the_line_they_came_from(corpus):
    doc = resume.parse(str(corpus.resume("candidate_04")))
    jotter = next(project for project in doc.projects if project.name == "Jotter API")
    redis = next(claim for claim in jotter.claims if "redis" in claim.text.lower())
    assert redis.quote.lower().startswith("- ")
    assert "redis" in redis.quote.lower()


def test_requirements_stop_at_the_next_section(corpus):
    requirements = resume.requirement_lines(str(corpus.job("candidate_03")))
    assert len(requirements) == 6
    assert all("stipend" not in item.text.lower() for item in requirements)
    assert all(item.quote for item in requirements)


def test_requirement_quote_is_a_real_line(corpus):
    text = corpus.job("candidate_01").read_text(encoding="utf-8")
    for requirement in resume.requirement_lines(str(corpus.job("candidate_01"))):
        assert requirement.quote in text


def test_parsing_is_idempotent(corpus):
    path = str(corpus.resume("candidate_03"))
    first = resume.parse(path)
    second = resume.parse(path)
    assert first == second
