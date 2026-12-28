"""Job-description questions replace stored per-role questions."""
from __future__ import annotations

from app.engine import scoring
from app.engine.planner import ProjectContext, order_questions, plan_for_brief
from app.engine.probes import Probe, build_jd_probes
from app.engine.resume import Requirement, ResumeProject
from app.ingest import roles


def _probe(key, area="understanding", project="P"):
    return Probe(
        key=key,
        area=area,
        level=2,
        project=project,
        question="question %s?" % key,
        reason="reason",
        evidence=(),
        rubric=(("x",),),
    )


def _context(name):
    project = ResumeProject(name=name, url=None, descriptor="", dates="", claims=[], order=0)
    probes = [
        _probe("what", "understanding", name),
        _probe("how", "understanding", name),
        _probe("why_literal", "design_reasoning", name),
        _probe("ownership_history", "ownership", name),
        _probe("job_0", "job_fit", name),
    ]
    return ProjectContext(project=project, repo=None, probes=probes)


def test_jd_questions_come_from_requirement_lines_and_skip_credentials():
    requirements = [
        Requirement(
            text="Education: B.E. in Computer Science",
            quote="Education: B.E. in Computer Science",
            id="r1",
            category="required",
        ),
        Requirement(
            text="Build REST APIs with Python and FastAPI",
            quote="Build REST APIs with Python and FastAPI",
            id="r2",
            category="required",
        ),
    ]
    probes = build_jd_probes(requirements, roles.get_role("backend"))
    assert len(probes) == 1
    probe = probes[0]
    assert probe.key == "jd_1"
    assert probe.project == "Job description"
    assert "jd" in probe.tags and "job_fit" in probe.tags
    assert probe.evidence[0]["type"] == "job_description"
    assert "REST APIs with Python and FastAPI" in probe.question


def test_a_job_description_question_needs_two_rubric_points_for_any_credit():
    requirement = Requirement(
        text="Build REST APIs with Python and FastAPI",
        quote="Build REST APIs with Python and FastAPI",
        id="r1",
        category="required",
    )
    probe = build_jd_probes([requirement], roles.get_role("backend"))[0]
    weak_level, _coverage, weak_hits, _specifics = scoring.score_answer(
        probe, "I worked on Python.", None, probe.question
    )
    assert weak_level is None and len(weak_hits) == 1
    strong_level, _coverage, _hits, _specifics = scoring.score_answer(
        probe, "I built REST APIs with Python and FastAPI.", None, probe.question
    )
    assert strong_level == probe.level


def test_planner_caps_jd_questions_and_never_asks_a_requirement_twice():
    jd = [
        _probe("jd_0", "job_fit", "Job description"),
        _probe("jd_2", "job_fit", "Job description"),
        _probe("jd_3", "job_fit", "Job description"),
        _probe("jd_4", "job_fit", "Job description"),
        _probe("jd_5", "job_fit", "Job description"),
    ]
    script = order_questions([_context("P")], jd=jd)
    keys = [probe.key for probe in script]
    assert keys.count("job_0") == 1
    assert "jd_0" not in keys
    jd_keys = [probe.key for probe in script if probe.project == "Job description"]
    assert jd_keys == ["jd_2", "jd_3", "jd_4"]
    ownership = keys.index("ownership_history")
    assert all(index > ownership for index, key in enumerate(keys) if key in jd_keys)


def test_a_projectless_script_keeps_first_extra_then_jd_questions():
    extras = [_probe("claim_extra", project="Cert"), _probe("item_extra", project="Award")]
    jd = [_probe("jd_1", "job_fit", "Job description")]
    script = order_questions([], extras=extras, jd=jd)
    assert [probe.key for probe in script] == ["claim_extra", "jd_1", "item_extra"]


def test_brief_plan_notes_job_description_questions_and_keeps_four_areas():
    jd = [_probe("jd_1", "job_fit", "Job description")]
    plan = plan_for_brief([_context("P")], jd=jd)
    assert [entry["area"] for entry in plan] == ["understanding", "ownership", "design_reasoning", "job_fit"]
    assert "job-description question" in plan[-1]["focus"]
    plain = plan_for_brief([_context("P")])
    assert "job-description question" not in plain[-1]["focus"]
