"""Scoring is rubric coverage, never fluency or length."""
from __future__ import annotations

from app.engine.probes import Probe
from app.engine.resume import Claim, Requirement, ResumeProject
from app.engine.scoring import (
    TurnRecord,
    area_level,
    job_fit_levels,
    notes_from,
    project_verdict,
    ranking_key,
    ranking_reason,
    score_answer,
)
from app.engine.verify import CONTRADICTED, UNVERIFIABLE, VERIFIED, ClaimVerdict


def probe(level=3, area="ownership", rubric=None, project="P"):
    return Probe(
        key="k",
        area=area,
        level=level,
        project=project,
        question="What did you write?",
        reason="test",
        evidence=(),
        rubric=rubric or (("wrote", "built"), ("store", "storage"), ("test", "tests", "tested"), ("because", "why")),
        follow_up=None,
    )


def turn(number=1, level=3, area="ownership", project="P", specifics=(), answer="I wrote the store and the tests because the old format corrupts data."):
    return TurnRecord(
        number=number,
        question="What did you write?",
        answer=answer,
        area=area,
        project=project,
        probe_key="ownership_history",
        level=level,
        coverage=1.0,
        hits=(),
        specifics=tuple(specifics),
        assessment="",
        follow_up=None,
        evidence=[{"type": "answer", "turn": number, "quote": answer[:40]}],
    )


def verdict(status, text="a claim", evidence=None):
    return ClaimVerdict(
        claim=Claim(text=text, quote=text, order=0),
        status=status,
        evidence=evidence or [{"type": "code", "repo": "r", "path": "a.py", "start_line": 1, "end_line": 1}],
        checks=[],
        explanation=text,
    )


def project(name="P"):
    return ResumeProject(name=name, url=None, descriptor="", dates="", claims=[], order=0)


def test_concise_and_verbose_answers_score_the_same():
    target = probe()
    concise = "I wrote the storage layer and the tests, because the old format corrupts data."
    verbose = (
        "Honestly, I think I wrote the storage layer myself, and I also wrote the tests for it, "
        "mainly because the old format could corrupt data if a write was partial."
    )
    assert score_answer(target, concise, None, target.question)[:3] == score_answer(target, verbose, None, target.question)[:3]


def test_a_confident_empty_answer_earns_no_level():
    target = probe()
    text = "I designed the whole architecture and led the team. It was challenging and I learned a lot."
    level, coverage, _hits, _specifics = score_answer(target, text, None, target.question)
    assert level is None
    assert coverage < 0.5


def test_a_too_short_answer_is_not_scored():
    target = probe()
    assert score_answer(target, "I wrote it.", None, target.question)[0] is None
    assert score_answer(target, "", None, target.question)[0] is None


def test_partial_coverage_grants_one_level_below():
    target = probe(level=3)
    # One of the four rubric groups: an ownership verb and nothing else.
    text = "I built the parser quickly."
    level, coverage, _hits, _specifics = score_answer(target, text, None, target.question)
    assert coverage == 0.25
    assert level == 2


def test_level_one_probe_needs_the_pass_threshold_not_partial_credit():
    target = probe(
        level=1,
        area="understanding",
        rubric=(("forge",), ("benchmark",), ("platform",), ("leaderboard",)),
    )
    level, coverage, _hits, _specifics = score_answer(
        target, "Forge is a tool that I built for my project work.", None, target.question
    )
    assert coverage == 0.25
    assert level is None
    level, coverage, _hits, _specifics = score_answer(
        target, "Forge is a benchmark tool for stress testing order books.", None, target.question
    )
    assert coverage == 0.5
    assert level == 1


def test_identifiers_already_in_the_question_are_not_specific():
    class Repo:
        def distinctive_identifiers(self):
            return {"WriteAheadLog", "Tombstone"}

    target = probe()
    answer = "The WriteAheadLog handles recovery, the Tombstone marks deletion, the store records each test result."
    _level, _coverage, _hits, specifics = score_answer(
        target, answer, Repo(), "Why does the WriteAheadLog exist?"
    )
    assert "WriteAheadLog" not in specifics
    assert "Tombstone" in specifics


def test_area_level_takes_the_best_answer_and_its_evidence():
    turns = [turn(1, 2), turn(2, 4), turn(3, 4), turn(4, 3, area="understanding")]
    level, evidence = area_level(turns, "ownership")
    assert level == 4
    assert evidence


def test_a_requirement_can_be_evidenced_by_another_answer():
    requirements = [Requirement(text="Testing: you write automated tests for your own code and can say what they cover.", quote="q")]
    tests_turn = turn(
        1,
        level=3,
        area="understanding",
        answer="I wrote automated tests for my own code; each one covers a behaviour and says what it would break.",
    )
    tests_turn.probe_key = "tests"
    entries = job_fit_levels([tests_turn], requirements)
    assert entries[0]["level"] == 3
    assert entries[0]["evidence"]


def test_an_unasked_requirement_has_a_null_level_and_a_job_quote():
    requirements = [Requirement(text="SQL: write joins against a relational database.", quote="the line")]
    entries = job_fit_levels([], requirements)
    assert entries[0]["level"] is None
    assert entries[0]["evidence"] == [{"type": "job_description", "quote": "the line"}]


def test_no_answers_is_inconclusive():
    report = project_verdict(project(), None, [verdict(VERIFIED)], [], [])
    assert report["verdict"] == "Inconclusive"


def test_two_contradictions_are_not_author():
    verdicts = [verdict(CONTRADICTED), verdict(CONTRADICTED)]
    report = project_verdict(project(), None, verdicts, [turn(specifics=("a", "b"))], [])
    assert report["verdict"] == "Not Author"


def test_one_contradiction_with_ownership_is_inconclusive_not_author():
    verdicts = [verdict(CONTRADICTED), verdict(VERIFIED), verdict(VERIFIED)]
    report = project_verdict(project(), None, verdicts, [turn(specifics=("a", "b"))], [])
    assert report["verdict"] == "Inconclusive"
    assert "contradicted" in report["reason"]


def test_one_contradiction_without_a_level_three_ownership_answer_is_not_author():
    from app.ingest import roles

    verdicts = [verdict(CONTRADICTED), verdict(VERIFIED)]
    weak = [turn(level=None)]
    report = project_verdict(project(), None, verdicts, weak, [], role=roles.get_role("backend"))
    assert report["verdict"] == "Not Author"


def test_a_contradiction_is_decisive_even_with_no_scorable_answers():
    from app.ingest import roles

    verdicts = [verdict(CONTRADICTED), verdict(VERIFIED)]
    report = project_verdict(project(), None, verdicts, [], [], role=roles.get_role("backend"))
    assert report["verdict"] == "Not Author"


def test_a_claim_only_role_is_authored_from_the_interview():
    from app.ingest import roles

    role = roles.get_role("design")
    turns = [turn(1, level=3, area="ownership"), turn(2, level=2, area="understanding")]
    report = project_verdict(project(), None, [], turns, [], role=role)
    assert report["verdict"] == "Author"
    assert report["evidence_basis"] == "interview"


def test_a_claim_only_role_without_a_second_area_stays_inconclusive():
    from app.ingest import roles

    role = roles.get_role("design")
    turns = [turn(1, level=3, area="ownership")]
    report = project_verdict(project(), None, [], turns, [], role=role)
    assert report["verdict"] == "Inconclusive"


def test_a_small_rubric_needs_two_stated_points_to_pass():
    target = probe(level=3, rubric=(("wrote", "built"), ("storage", "store")))
    level, coverage, _hits, _specifics = score_answer(
        target, "I built the parser quickly.", None, target.question
    )
    assert coverage == 0.5
    assert level == 2


def test_overall_verdict_does_not_hide_a_contradiction_behind_silence():
    from app.engine.scoring import overall_verdict

    reports = [{"name": "P", "verdict": "Not Author"}]
    assert overall_verdict(reports, []) == "Not Author"



def test_verified_claims_plus_ownership_and_identifiers_are_author():
    verdicts = [verdict(VERIFIED), verdict(VERIFIED)]
    report = project_verdict(project(), None, verdicts, [turn(specifics=("a", "b"))], [])
    assert report["verdict"] == "Author"


def test_verified_claims_without_identifiers_are_not_author():
    verdicts = [verdict(VERIFIED), verdict(VERIFIED)]
    report = project_verdict(project(), None, verdicts, [turn(specifics=("a",))], [])
    assert report["verdict"] == "Inconclusive"


def test_verified_but_undiscussed_claims_go_to_unclear():
    projects = [project("P"), project("Q")]
    verdicts = {"P": [verdict(VERIFIED, "P: verified from code")]}
    turns = [turn(project="Q")]
    notes = notes_from(verdicts, turns, projects)
    assert not [note for note in notes["verified"] if "P:" in note["text"]]
    assert notes["unclear"]
    assert notes["unclear"][0]["evidence"]


def test_notes_never_leave_a_verdict_without_evidence():
    projects = [project("P")]
    verdicts = {"P": [verdict(VERIFIED), verdict(CONTRADICTED), verdict(UNVERIFIABLE)]}
    notes = notes_from(verdicts, [], projects)
    # An unclear note is allowed to have no evidence; the other groups are not.
    for group in ("verified", "contradicted"):
        for note in notes[group]:
            assert note["evidence"]
    for note in notes["unclear"]:
        if note["text"].startswith("P:"):
            assert note["evidence"]


def test_ranking_does_not_reward_more_projects():
    def report(projects):
        return {
            "verdict": "Author",
            "projects": projects,
            "skills": {area: {"level": 3} for area in ("ownership", "understanding", "design_reasoning")},
            "job_fit": [{"level": 3}],
        }

    two = report([{"verdict": "Author"}, {"verdict": "Author"}])
    three = report([{"verdict": "Author"}, {"verdict": "Author"}, {"verdict": "Author"}])
    assert ranking_key(two, "b")[:1] == ranking_key(three, "b")[:1]
    assert ranking_key(two, "b")[1] == ranking_key(three, "b")[1]


def test_ranking_puts_not_author_last_and_breaks_ties_by_id():
    def report(verdict):
        return {
            "verdict": verdict,
            "projects": [{"verdict": verdict}],
            "skills": {area: {"level": 3} for area in ("ownership", "understanding", "design_reasoning")},
            "job_fit": [{"level": 3}],
        }

    author_a = ranking_key(report("Author"), "a")
    author_b = ranking_key(report("Author"), "b")
    bad = ranking_key(report("Not Author"), "a")
    assert author_a < author_b
    assert author_b < bad


def test_ranking_reason_is_one_line():
    for verdict in ("Author", "Inconclusive", "Not Author"):
        reason = ranking_reason(
            {
                "verdict": verdict,
                "projects": [{"verdict": verdict, "reason": "one claim is contradicted by the code"}],
                "skills": {area: {"level": 3} for area in ("ownership", "understanding", "design_reasoning")},
                "job_fit": [{"level": 3}],
            }
        )
        assert "\n" not in reason and "\r" not in reason
        assert reason


def test_inconclusive_reports_always_carry_a_short_reason():
    report = project_verdict(project(), None, [], [], [])
    assert report["verdict"] == "Inconclusive"
    assert report["reason"]
    report = project_verdict(project(), None, [verdict(CONTRADICTED), verdict(CONTRADICTED)], [], [])
    assert report["verdict"] == "Not Author"
    assert "contradicted" in report["reason"]
