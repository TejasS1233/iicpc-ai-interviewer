"""Stored role questions: planned with the project probes, graded, and separate
from the project verdicts."""
from __future__ import annotations

from app.copilot import Interviewer
from app.engine import scoring
from app.engine.probes import Probe


def args_from_corpus(corpus, candidate: str) -> dict:
    return {
        "resume": {"text_path": str(corpus.resume(candidate))},
        "repos": [
            {"name": name, "url": "", "path": str(corpus.repo_path(candidate, name))}
            for name in corpus.repo_names(candidate)
        ],
        "job_description": {"path": str(corpus.job(candidate))},
        "build_results": corpus.build_results(candidate),
    }


def _strong_answer(interviewer) -> str:
    probe = interviewer.last_suggested
    labels = [group[0] for group in probe.rubric if group and group[0]]
    if len(labels) >= 2:
        return "I wrote %s and built %s first because the storage was slow." % (labels[0], labels[1])
    return "I wrote it and built it first because the storage was slow."


def test_the_brief_lists_role_questions_and_the_queue_places_them(corpus):
    args = args_from_corpus(corpus, "candidate_01")
    interviewer = Interviewer()
    brief = interviewer.start(
        args["resume"], args["repos"], args["job_description"], args["build_results"], "copilot"
    )
    role = brief["role"]
    assert role["id"] == "data"
    assert role["general_questions"]
    assert "stored role question(s)" in brief["summary"]
    assert "Stored role questions" in brief["plan"][0]["focus"]
    general = [probe for probe in interviewer.queue if probe.key.startswith("general_")]
    assert general
    assert len(general) <= 3
    for probe in general:
        assert probe.evidence == ()
        assert "general" in probe.tags
        assert probe.project == role["title"]
    keys = [probe.key for probe in interviewer.queue]
    assert keys[0] == "what"
    ownership = [index for index, key in enumerate(keys) if key == "ownership_history"]
    first_general = next(index for index, key in enumerate(keys) if key.startswith("general_"))
    assert ownership and all(index < first_general for index in ownership)


def test_one_fluent_role_keyword_is_not_enough_for_credit():
    probe = Probe(
        key="general_general_story",
        area="understanding",
        level=2,
        project="General Candidate",
        question="Tell me about a piece of work you are proud of. What was the goal, and what was the result?",
        reason="Role question",
        evidence=(),
        rubric=(("goal", "problem", "result"), ("first", "then", "step"), ("test", "check", "review")),
        tags=("general", "role", "general", "understanding"),
    )
    fluent = "I designed and implemented a comprehensive, scalable solution with high quality results."
    assert scoring.assess(probe, fluent, None, probe.question, 1).level is None
    real = "The goal was saving notes. First I wrote the store, then a test that checks a cut-off line."
    assert scoring.assess(probe, real, None, probe.question, 1).level == 2


def test_a_role_answer_gets_a_role_follow_up_and_no_code_anchor(corpus):
    args = args_from_corpus(corpus, "candidate_01")
    interviewer = Interviewer()
    interviewer.start(
        args["resume"], args["repos"], args["job_description"], args["build_results"], "copilot"
    )
    general_probe = None
    for _ in range(6):
        suggestion = interviewer.suggest()
        probe = interviewer.last_suggested
        interviewer.asked(suggestion["question"])
        if probe.key.startswith("general_"):
            general_probe = probe
            interviewer.record("I did not work on that part.")
            break
        interviewer.record(_strong_answer(interviewer))
    assert general_probe is not None
    follow = interviewer.suggest()
    assert follow["question"] == general_probe.follow_up
    interviewer.asked(follow["question"])
    interviewer.record("I still cannot give an example.")
    second = interviewer.suggest()
    assert "file, function or commit" not in second["question"]
    interviewer.asked(second["question"])
    interviewer.record("The input and the output were notes, and I checked the result.")
    roles = {turn.project for turn in interviewer.turns if turn.level is not None}
    assert general_probe.project in roles
    assert len(interviewer.turns) <= 10
    # The role turn carries answer evidence only; it is never a project input.
    role_turns = [turn for turn in interviewer.turns if turn.project == general_probe.project]
    assert role_turns
    assert all(item.get("type") == "answer" for turn in role_turns for item in turn.evidence)
    assert scoring.notes_from({}, role_turns, [])["verified"] == []
    report = interviewer.report()
    assert report["verdict"] == "Author"
    assert all(project["verdict"] == "Author" for project in report["projects"])
