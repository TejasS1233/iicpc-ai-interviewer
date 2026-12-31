"""Follow-up quality: B1 grounded deterministic fallbacks, A2 continuity and B2 budget."""
from __future__ import annotations

from app.copilot import Interviewer, _is_refusal
from app.engine import planner
from app.engine.probes import Probe
from app.engine.scoring import TurnRecord


def _probe(
    key="what",
    area="understanding",
    level=2,
    project="Ledger",
    question="What does Ledger do?",
    evidence=(),
    rubric=(("ledger",), ("rows",)),
    tags=(),
    follow_up="Can you explain more?",
):
    return Probe(
        key=key,
        area=area,
        level=level,
        project=project,
        question=question,
        reason="reason",
        evidence=tuple(evidence),
        rubric=tuple(rubric),
        follow_up=follow_up,
        tags=tuple(tags),
    )


def _turn(
    answer="It checks the ledger and writes the result to disk one row at a time.",
    outcome="below",
    level=None,
    specifics=(),
    question="What does Ledger do?",
    project="Ledger",
    probe_key="what",
    number=1,
    follow_up="Can you explain more?",
):
    return TurnRecord(
        number=number,
        question=question,
        answer=answer,
        area="understanding",
        project=project,
        probe_key=probe_key,
        level=level,
        coverage=0.0,
        hits=(),
        specifics=tuple(specifics),
        assessment="assessment",
        follow_up=follow_up,
        evidence=[],
        outcome=outcome,
    )


def _code_evidence(path="src/engine.py", start=4, end=8):
    return {"type": "code", "repo": "ledger", "path": path, "start_line": start, "end_line": end}


# --------------------------------------------------------- B1 / A2 fallback
def test_fallback_quotes_answer_and_uses_answer_specifics():
    interviewer = Interviewer()
    root = _probe(evidence=(_code_evidence(),))
    turn = _turn(
        answer="It checks the ledger and writes the result to disk one row at a time.",
        specifics=("reconcile_rows",),
    )
    question = interviewer._step_down_fallback(root, turn, 0)
    assert "It checks the ledger and writes the result" in question
    assert "reconcile_rows" in question
    assert "Can you point to one file, function or commit" not in question
    assert len(question) <= 320
    assert question.rstrip()[-1] in "?!."


def test_fallback_depth_two_names_real_code_evidence_and_avoids_repeats():
    interviewer = Interviewer()
    root = _probe(level=2, evidence=(_code_evidence("src/writer.py", 10, 14),))
    turn = _turn(
        answer="It checks the ledger and writes the result to disk one row at a time.",
        specifics=(),
    )
    first = interviewer._step_down_fallback(root, turn, 0)
    second = interviewer._step_down_fallback(root, turn, 1)
    assert "It checks the ledger" in second
    assert "src/writer.py" in second
    assert second != first
    assert len(second) <= 320
    assert second.rstrip()[-1] in "?!."

    interviewer.turns = [_turn(question=second, number=2)]
    third = interviewer._step_down_fallback(root, turn, 1)
    assert third.lower() != second.lower()
    assert third.rstrip()[-1] in "?!."


def test_fallback_below_level_three_steps_down_with_grounded_file():
    interviewer = Interviewer()
    root = _probe(level=3, area="design_reasoning", evidence=(_code_evidence("src/planner.py", 2, 9),))
    turn = _turn(
        answer="It checks the ledger and writes the result to disk one row at a time.",
        outcome="below",
        level=None,
    )
    question = interviewer._step_down_fallback(root, turn, 0)
    assert "Start smaller" in question
    assert "src/planner.py" in question
    assert "It checks the ledger" in question
    assert len(question) <= 320
    assert question.rstrip()[-1] in "?!."


def test_fallback_job_description_and_no_evidence_branches_quote_the_answer():
    interviewer = Interviewer()
    jd_root = _probe(project="Job description", tags=("jd",), follow_up=None)
    turn = _turn(
        answer="I have not used that kind of queue before, but I am willing to learn.",
        outcome="below",
        level=None,
        specifics=(),
        follow_up=None,
    )
    jd_question = interviewer._step_down_fallback(jd_root, turn, 0)
    assert "I have not used that kind of queue before" in jd_question
    assert "concrete example" in jd_question.lower()
    assert len(jd_question) <= 320
    assert jd_question.rstrip()[-1] in "?!."

    plain_root = _probe(evidence=(), follow_up=None)
    plain_question = interviewer._step_down_fallback(plain_root, turn, 0)
    assert "I have not used that kind of queue before" in plain_question
    assert len(plain_question) <= 320
    assert plain_question.rstrip()[-1] in "?!."


# ------------------------------------------------------------- B2 planner
def test_planner_allows_depth_two_on_persistent_primary_vagueness_when_covered():
    weak_primary = _turn(
        number=4,
        outcome="below",
        level=None,
        project="A",
        probe_key="how_follow",
        answer="Still unsure about the internals here.",
        follow_up="Second?",
        question="Follow up?",
    )
    assert planner.should_follow_up(
        weak_primary,
        turns_taken=4,
        remaining_probes=[],
        project_names=["A", "B", "C"],
        visited_projects={"A", "B", "C"},
        visited_areas={"understanding", "ownership", "design_reasoning", "job_fit"},
    )
    # A secondary project cannot spend a depth-2 follow-up first.
    weak_secondary = _turn(
        number=4,
        outcome="below",
        level=None,
        project="B",
        probe_key="how_follow",
        answer="Still unsure about the internals here.",
        follow_up="Second?",
        question="Follow up?",
    )
    assert not planner.should_follow_up(
        weak_secondary,
        turns_taken=4,
        remaining_probes=[],
        project_names=["A", "B", "C"],
        visited_projects={"A", "B", "C"},
        visited_areas={"understanding", "ownership", "design_reasoning", "job_fit"},
    )


def test_planner_still_blocks_primary_depth_two_while_job_fit_is_unvisited():
    weak_primary = _turn(
        number=4,
        outcome="below",
        level=None,
        project="A",
        probe_key="how_follow",
        answer="Still unsure about the internals here.",
        follow_up="Second?",
        question="Follow up?",
    )
    job_probe = _probe(key="job_0", area="job_fit", level=3, project="A")
    assert not planner.should_follow_up(
        weak_primary,
        turns_taken=4,
        remaining_probes=[job_probe],
        project_names=["A", "B", "C"],
        visited_projects={"A", "B", "C"},
        visited_areas={"understanding", "ownership", "design_reasoning"},
    )


def test_planner_reserves_the_only_spare_turn_for_the_primary_project():
    secondary_weak = _turn(
        number=9,
        outcome="below",
        level=None,
        project="B",
        probe_key="how",
        answer="I am not sure how it works.",
        follow_up="Can you explain?",
        question="How does B work?",
    )
    assert not planner.should_follow_up(
        secondary_weak,
        turns_taken=9,
        remaining_probes=[],
        project_names=["A", "B"],
        visited_projects={"A", "B"},
        visited_areas={"understanding", "ownership", "design_reasoning", "job_fit"},
    )
    primary_weak = _turn(
        number=9,
        outcome="below",
        level=None,
        project="A",
        probe_key="how",
        answer="I am not sure how it works.",
        follow_up="Can you explain?",
        question="How does A work?",
    )
    assert planner.should_follow_up(
        primary_weak,
        turns_taken=9,
        remaining_probes=[],
        project_names=["A", "B"],
        visited_projects={"A", "B"},
        visited_areas={"understanding", "ownership", "design_reasoning", "job_fit"},
    )


def test_planner_protects_unvisited_projects_before_a_secondary_follow_up():
    secondary_weak = _turn(
        number=3,
        outcome="below",
        level=None,
        project="A",
        probe_key="how",
        answer="I am not sure how it works.",
        follow_up="Can you explain?",
        question="How does A work?",
    )
    remaining = [
        _probe(key="what", area="understanding", level=1, project="B"),
        _probe(key="what", area="understanding", level=1, project="C"),
    ]
    assert not planner.should_follow_up(
        secondary_weak,
        turns_taken=8,
        remaining_probes=remaining,
        project_names=["A", "B", "C"],
        visited_projects={"A"},
        visited_areas={"understanding", "ownership", "design_reasoning", "job_fit"},
    )


def test_follow_ups_are_capped_across_the_whole_interview():
    weak = _turn(
        number=2,
        outcome="below",
        level=None,
        project="Ledger",
        probe_key="how",
        answer="It reads a file and writes some rows.",
        follow_up="Can you explain?",
        question="How does Ledger work?",
    )
    covered = dict(
        turns_taken=2,
        remaining_probes=[],
        project_names=["Ledger"],
        visited_projects={"Ledger"},
        visited_areas={"understanding", "ownership", "design_reasoning", "job_fit"},
    )
    assert planner.should_follow_up(weak, follow_ups_taken=0, **covered)
    assert planner.should_follow_up(weak, follow_ups_taken=1, **covered)
    assert not planner.should_follow_up(weak, follow_ups_taken=2, **covered)
    assert planner.MAX_FOLLOW_UPS == 2


def test_follow_up_never_steals_a_reserved_job_description_slot():
    weak = _turn(
        number=4,
        outcome="below",
        level=None,
        project="Ledger",
        probe_key="how",
        answer="It reads a file and writes some rows.",
        follow_up="Can you explain?",
        question="How does Ledger work?",
    )
    jd = [
        _probe(key="jd_%d" % index, area="job_fit", level=2, project="Job description")
        for index in range(3)
    ]
    common = dict(
        project_names=["Ledger"],
        visited_projects={"Ledger"},
        visited_areas={"understanding", "ownership", "design_reasoning", "job_fit"},
    )
    # Two slots left, three JD questions still open: no slack for a follow-up.
    assert not planner.should_follow_up(
        weak, turns_taken=8, remaining_probes=jd, jd_asked=0, **common
    )
    # One slot left with the third JD question open is reserved for that question.
    assert not planner.should_follow_up(
        weak, turns_taken=9, remaining_probes=jd[2:], jd_asked=2, **common
    )
    # Four slots left with three JD questions open leaves exactly one slack turn.
    assert planner.should_follow_up(
        weak, turns_taken=6, remaining_probes=jd, jd_asked=0, **common
    )


def test_typed_refusals_are_unanswered_and_earn_no_follow_up():
    for phrase in ("I don't know", "i dont know", "same q", "Irrelevant?!", "idk"):
        assert _is_refusal(phrase), phrase
    assert not _is_refusal("I wrote the scheduler in Go and tested it with two bots.")

    interviewer = Interviewer()
    probe = _probe(
        key="what",
        area="understanding",
        level=1,
        project="Ledger",
        question="What does Ledger do?",
        follow_up="Name one thing a user can do with it.",
    )
    interviewer.queue = [probe]
    interviewer.pending = probe
    reply = interviewer.record("I dont know")
    turn = interviewer.turns[-1]
    assert turn.outcome == "unanswered"
    assert turn.level is None
    assert turn.follow_up is None
    assert reply["follow_up"] is None
    assert "nothing is concluded" in reply["assessment"]
