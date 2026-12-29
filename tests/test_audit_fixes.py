"""Regression tests for the audit fixes: unlinked projects, duplicate repos,
AI-only stop, interviewer-own-question plan adaptation and job-fit anchors."""
from __future__ import annotations

from pathlib import Path

from app.copilot import Interviewer
from app.engine import scoring
from app.engine.planner import ProjectContext
from app.engine.probes import Probe
from app.engine.resume import Requirement, ResumeProject


def _resume(tmp_path, body: str) -> Path:
    path = tmp_path / "resume.txt"
    path.write_text(body, encoding="utf-8")
    return path


def _job(tmp_path, body: str) -> Path:
    path = tmp_path / "job.md"
    path.write_text(body, encoding="utf-8")
    return path


JOB = "Title: Backend Engineer\n\nRequirements\n- Python and SQL.\n- Write clear tests.\n"


def test_unlinked_project_stays_in_brief_and_report_after_linked_projects(tmp_path, corpus):
    repo_path = corpus.repo_path("candidate_01", "selfchat")
    repo_url = next(
        repo["url"]
        for repo in corpus.manifest("candidate_01")["repos"]
        if repo["name"] == "selfchat"
    )
    resume_path = _resume(
        tmp_path,
        "Jane Doe\njane@example.com\n\n"
        "PROJECTS\n"
        "Ledger API | Python\n"
        "%s\n"
        "- Built a Python command-line API with SQL queries and tests.\n\n"
        "Knitting Notes | Markdown\n"
        "- Wrote knitting patterns in Markdown.\n" % repo_url,
    )
    job_path = _job(tmp_path, JOB)
    interviewer = Interviewer()
    brief = interviewer.start(
        {"text_path": str(resume_path)},
        [{"name": "selfchat", "path": str(repo_path), "url": repo_url}],
        {"path": str(job_path)},
        [],
        "copilot",
    )
    names = [project["name"] for project in brief["projects"]]
    assert "Ledger API" in names and "Knitting Notes" in names
    assert brief["projects"][0]["repo"] == "selfchat"
    unlinked = next(project for project in brief["projects"] if project["name"] == "Knitting Notes")
    assert unlinked["repo"] is None
    assert unlinked["build_status"] == "unknown"
    assert unlinked["claims"] and all(claim["status"] == "unverifiable" for claim in unlinked["claims"])
    report = interviewer.report()
    verdict = next(project for project in report["projects"] if project["name"] == "Knitting Notes")
    assert verdict["repo"] is None
    assert verdict["verdict"] == "Inconclusive"


def test_one_repository_never_matches_two_resume_projects(tmp_path, corpus):
    repo_path = corpus.repo_path("candidate_01", "tlawng-raft")
    repo_url = next(
        repo["url"]
        for repo in corpus.manifest("candidate_01")["repos"]
        if repo["name"] == "tlawng-raft"
    )
    resume_path = _resume(
        tmp_path,
        "Jane Doe\njane@example.com\n\n"
        "PROJECTS\n"
        "Tlawng Raft | JavaScript\n"
        "%s\n"
        "- Built a browser game in JavaScript.\n\n"
        "Second Copy | JavaScript\n"
        "%s\n"
        "- Built a browser game in JavaScript.\n" % (repo_url, repo_url),
    )
    job_path = _job(tmp_path, JOB)
    interviewer = Interviewer()
    brief = interviewer.start(
        {"text_path": str(resume_path)},
        [{"name": "tlawng-raft", "path": str(repo_path), "url": repo_url}],
        {"path": str(job_path)},
        [],
        "copilot",
    )
    repos = [project["repo"] for project in brief["projects"]]
    assert repos.count("tlawng-raft") == 1
    assert repos.count(None) == 1
    report = interviewer.report()
    report_repos = [project["repo"] for project in report["projects"] if project["repo"] is not None]
    assert report_repos == ["tlawng-raft"]
    assert any("already used" in warning for warning in interviewer.ingest_warnings)


def _probe(key: str, area: str, question: str, project: str = "P") -> Probe:
    return Probe(
        key=key,
        area=area,
        level=2,
        project=project,
        question=question,
        reason="reason",
        evidence=(),
        rubric=(("x",),),
    )


def _turn(project: str, area: str, level: int = 3) -> scoring.TurnRecord:
    return scoring.TurnRecord(
        number=1,
        question="question",
        answer="a real answer with substance",
        area=area,
        project=project,
        probe_key="probe",
        level=level,
        coverage=1.0,
        hits=("x",),
        specifics=(),
        assessment="ok",
        follow_up=None,
        evidence=[{"type": "answer", "turn": 1, "quote": "a real answer"}],
        outcome="met",
    )


def test_ai_only_stops_when_evidence_is_sufficient_and_copilot_does_not():
    project = ResumeProject(name="P", url=None, descriptor="", dates="", claims=[], order=0)
    queue = [
        _probe("ownership_history", "ownership", "Which parts did you write?"),
        _probe("what", "understanding", "What does P do?"),
        _probe("why_literal", "design_reasoning", "Why this value?"),
        _probe("job_0", "job_fit", "Which part shows Python?"),
    ]
    interviewer = Interviewer()
    interviewer.contexts = [ProjectContext(project=project, repo=None, probes=queue)]
    interviewer.queue = queue
    interviewer.turns = [
        _turn("P", "ownership"),
        _turn("P", "understanding"),
        _turn("P", "design_reasoning"),
        _turn("P", "job_fit"),
    ]
    interviewer.mode = "ai_only"
    reply = interviewer.suggest()
    assert reply["question"] is None
    assert "AI-only stop" in reply["reason"]
    interviewer.mode = "copilot"
    assert interviewer.suggest()["question"] is not None


def test_ai_only_does_not_stop_while_one_planned_area_is_uncovered():
    project = ResumeProject(name="P", url=None, descriptor="", dates="", claims=[], order=0)
    queue = [
        _probe("ownership_history", "ownership", "Which parts did you write?"),
        _probe("why_literal", "design_reasoning", "Why this value?"),
    ]
    interviewer = Interviewer()
    interviewer.contexts = [ProjectContext(project=project, repo=None, probes=queue)]
    interviewer.queue = queue
    interviewer.turns = [
        _turn("P", "ownership"),
        _turn("P", "understanding"),
    ]
    interviewer.mode = "ai_only"
    assert interviewer.suggest()["question"] is not None


def test_interviewer_own_question_replaces_a_matching_planned_probe():
    interviewer = Interviewer()
    first = _probe(
        "how",
        "understanding",
        "Walk me through what happens inside selfchat/search.py, from the input it receives to the output it produces.",
        project="selfchat",
    )
    second = _probe("what", "understanding", "In a few sentences, what does selfchat do?", project="selfchat")
    interviewer.queue = [first, second]
    interviewer.asked("Walk me through selfchat/search.py from the input it receives to the output")
    assert ("selfchat", "how") in interviewer.skipped_probes
    assert interviewer.plan_adaptations[-1]["action"] == "skipped plan item"
    reply = interviewer.suggest()
    assert reply["question"] == second.question


def test_job_description_answer_credits_its_requirement_with_a_repository_anchor():
    requirement = Requirement(
        text="Write clear tests: you write automated tests and say what they cover.",
        quote="- Write clear tests: you write automated tests and say what they cover.",
        id="r2",
        category="required",
    )
    turn = _turn("Job description", "job_fit", level=2)
    turn.probe_key = "jd_1"
    anchor = [{"type": "commit", "repo": "selfchat", "commit": "abcdef1"}]
    entries = scoring.job_fit_levels(
        [turn],
        [Requirement("Python and SQL.", "- Python and SQL.", "r1", "required"), requirement],
        None,
        requirement_anchors={1: anchor},
    )
    entry = entries[1]
    assert entry["level"] == 2
    assert any(item.get("type") == "commit" for item in entry["evidence"])
    assert entries[0]["level"] is None
