"""The question budget: ten questions, a fixed narrative, no duplicates."""
from __future__ import annotations

from app.engine.planner import MAX_QUESTIONS, ProjectContext, order_questions, plan_for_brief
from app.engine.probes import Probe
from app.engine.resume import ResumeProject


def probe(key, level=2, area="understanding", project="P"):
    return Probe(
        key=key,
        area=area,
        level=level,
        project=project,
        question="question %s?" % key,
        reason="reason",
        evidence=(),
        rubric=(("x",),),
    )


def context(name):
    project = ResumeProject(name=name, url=None, descriptor="", dates="", claims=[], order=0)
    probes = [
        probe("what", 1, "understanding", name),
        probe("how", 2, "understanding", name),
        probe("why_literal", 3, "design_reasoning", name),
        probe("adapt", 4, "design_reasoning", name),
        probe("ownership_history", 2, "ownership", name),
        probe("tests", 2, "understanding", name),
        probe("job_0", 3, "job_fit", name),
        probe("job_1", 3, "job_fit", name),
    ]
    return ProjectContext(project=project, repo=None, probes=probes)


def test_the_script_opens_with_what_the_project_does():
    script = order_questions([context("P"), context("Q")])
    assert script[0].key == "what"
    assert script[0].project == "P"


def test_the_script_never_exceeds_the_budget():
    assert len(order_questions([context("P"), context("Q")])) <= MAX_QUESTIONS
    assert len(order_questions([context("P")])) <= MAX_QUESTIONS


def test_every_question_is_marked_asked_once():
    contexts = [context("P"), context("Q")]
    script = order_questions(contexts)
    for probe_ in script:
        assert probe_.asked
    assert len(script) == len({id(probe) for probe in script})


def test_a_job_requirement_is_never_asked_twice():
    contexts = [context("P"), context("Q")]
    script = order_questions(contexts)
    keys = [probe_.key for probe_ in script if probe_.key.startswith("job_")]
    assert len(keys) == len(set(keys))


def test_both_projects_appear_and_keep_their_own_probes():
    contexts = [context("P"), context("Q")]
    script = order_questions(contexts)
    projects = {probe_.project for probe_ in script}
    assert projects == {"P", "Q"}
    for probe_ in script:
        assert probe_.project in {"P", "Q"}


def test_no_context_returns_no_questions():
    assert order_questions([]) == []


def test_the_brief_plan_names_the_real_projects():
    plan = plan_for_brief([context("P"), context("Q")])
    areas = [entry["area"] for entry in plan]
    assert areas == ["understanding", "ownership", "design_reasoning", "job_fit"]
    text = " ".join(entry["focus"] for entry in plan)
    assert "P" in text and "Q" in text


def test_the_brief_plan_without_contexts_is_still_four_areas():
    plan = plan_for_brief([])
    assert [entry["area"] for entry in plan] == ["understanding", "ownership", "design_reasoning", "job_fit"]
