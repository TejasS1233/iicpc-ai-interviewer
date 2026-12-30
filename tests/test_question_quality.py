"""Question and pacing quality: B3, B4, B5, A3, A4 and A6.

These tests pin the additive behaviours: grounded interviewer-asked
questions, reasoning-style numeric probes, the lexical mechanism threshold,
unscored bridge/closing cues, clarification step-downs and value-aware
AI-only stopping.
"""
from __future__ import annotations

import re
from types import SimpleNamespace

import pytest

from app.copilot import (
    ADHOC_IDENTIFIER_LIMIT,
    AI_ONLY_LOW_BUDGET,
    BRIDGE_MAX_CHARS,
    CLOSING_TEXT,
    Interviewer,
)
from app.engine import llm, planner, probes, resume, scoring
from app.engine.probes import Probe
from app.engine.repo import CodeFile, Commit, RepoFacts
from app.engine.resume import ResumeProject
from app.engine.scoring import TurnRecord


def _probe(
    key="what",
    area="understanding",
    level=2,
    project="P",
    question="What does P do?",
    evidence=(),
    rubric=(("cache", "cache"), ("hash", "hash")),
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
    number=1,
    outcome="met",
    project="P",
    area="understanding",
    probe_key="what",
    level=3,
    answer="a real answer with substance",
    question="What does P do?",
    follow_up=None,
):
    return TurnRecord(
        number=number,
        question=question,
        answer=answer,
        area=area,
        project=project,
        probe_key=probe_key,
        level=level,
        coverage=1.0 if level is not None else 0.0,
        hits=("cache",) if level is not None else (),
        specifics=(),
        assessment="assessment",
        follow_up=follow_up,
        evidence=[{"type": "answer", "turn": number, "quote": answer[:40]}],
        outcome=outcome,
    )


def _project(name="P"):
    return ResumeProject(name=name, url=None, descriptor="", dates="", claims=[], order=0)


# --------------------------------------------------------------- A4 clarify
def test_rephrase_returns_hint_and_unchanged_question_without_state_change():
    interviewer = Interviewer()
    probe = _probe(
        key="how",
        area="understanding",
        level=3,
        project="selfchat",
        question="Walk me through how selfchat/search.py ranks matches.",
        rubric=(("ranking",), ("scoring",)),
    )
    interviewer.pending = probe
    reply = interviewer.clarify("rephrase")
    assert reply["kind"] == "rephrase"
    assert reply["question"] == probe.question
    assert reply["text"]
    assert "rephrase" in reply["text"].lower() or "another way" in reply["text"].lower()
    assert "ranking" not in reply["text"].lower() and "scoring" not in reply["text"].lower()
    assert interviewer.pending is probe
    assert interviewer.turns == []
    assert not hasattr(reply, "__len__") or len(reply) == 3


def test_dont_know_steps_down_pending_probe_and_never_records_a_turn():
    interviewer = Interviewer()
    probe = _probe(
        key="how_follow2",
        area="understanding",
        level=3,
        project="selfchat",
        question="Which function in selfchat/search.py does that?",
        evidence=({"type": "code", "repo": "selfchat", "path": "search.py", "start_line": 1, "end_line": 4},),
        rubric=(("ranking",), ("scoring",)),
    )
    interviewer.pending = probe
    reply = interviewer.clarify("dont_know")
    assert reply["kind"] == "dont_know"
    assert "smaller" in reply["text"].lower()
    assert reply["question"] == interviewer.pending.question
    stepped = interviewer.pending
    assert stepped is not probe
    assert stepped.key == "how_step"
    assert stepped.level == max(1, probe.level - 1)
    assert stepped.area == probe.area and stepped.project == probe.project
    assert stepped.evidence == probe.evidence
    assert stepped.rubric == probe.rubric
    assert "step_down" in stepped.tags
    assert "search.py" in reply["question"]
    assert len(reply["question"]) <= 320
    assert reply["question"].rstrip()[-1] in "?!."
    assert interviewer.turns == []
    assert interviewer.last_suggested is None
    # Repeating the request never pushes the level below 1.
    second = interviewer.clarify("dont_know")
    assert second["kind"] == "dont_know"
    assert interviewer.pending.level == max(1, stepped.level - 1)
    third = interviewer.clarify("dont_know")
    assert third["kind"] == "dont_know"
    assert interviewer.pending.level == 1
    assert interviewer.turns == []


def test_clarify_rejects_bad_kind_and_missing_open_question():
    interviewer = Interviewer()
    with pytest.raises(ValueError):
        interviewer.clarify("rephrase")
    interviewer.last_suggested = _probe()
    with pytest.raises(ValueError):
        interviewer.clarify("hint")


# ----------------------------------------------------------- A3 transition
def test_bridge_is_added_after_a_turn_and_omitted_before_one():
    interviewer = Interviewer()
    first, second = _probe(key="what"), _probe(key="how")
    interviewer.queue = [first, second]
    interviewer.contexts = []
    suggestion = interviewer.suggest()
    assert suggestion["question"] == first.question
    assert "bridge" not in suggestion
    interviewer.asked(first.question)
    interviewer.record("I do not know anything about it.")
    follow = interviewer.suggest()
    assert follow["question"]
    assert follow["bridge"]
    assert len(follow["bridge"]) <= BRIDGE_MAX_CHARS
    assert not re.search(r"\d|\blevel\b|\brubric\b|\bconcept\b", follow["bridge"], re.IGNORECASE)


def test_closing_and_bridge_are_added_on_terminal_suggestions():
    interviewer = Interviewer()
    interviewer.turns = [_turn(outcome="met")]
    interviewer.queue = []
    interviewer.contexts = []
    reply = interviewer.suggest()
    assert reply["question"] is None
    assert reply["reason"]
    assert reply["closing"] == CLOSING_TEXT
    assert reply["bridge"]
    assert len(reply["bridge"]) <= BRIDGE_MAX_CHARS
    assert "bridge" not in Interviewer()._decorate_suggestion({"question": None, "reason": "x"}, terminal=True)
    assert "closing" in Interviewer()._decorate_suggestion({"question": None, "reason": "x"}, terminal=True)


def test_selector_paths_also_carry_bridge_and_closing():
    class Selector:
        def __init__(self):
            self.used = set()
            self.pool = [_probe(key="how", question="How does P work?")]
            self.stopped = False
            self.stop_reason = ""

        def choose(self):
            return self.pool.pop(0) if self.pool else None

    interviewer = Interviewer()
    interviewer.robust = Selector()
    first = interviewer.suggest()
    assert first["question"] == "How does P work?"
    assert "bridge" not in first
    interviewer.turns = [_turn(outcome="partial", level=2)]
    second = interviewer.suggest()
    assert second["question"] is None
    assert second["closing"] == CLOSING_TEXT
    assert second["bridge"] and len(second["bridge"]) <= BRIDGE_MAX_CHARS


# ------------------------------------------------------- A6 AI-only pacing
def test_ai_only_does_not_stop_on_a_vague_last_key_answer_with_follow_up_left():
    project = _project("P")
    queue = [
        _probe("ownership_history", "ownership", 3, "P", "Which parts did you write?"),
        _probe("what", "understanding", 2, "P", "What does P do?"),
        _probe("why_literal", "design_reasoning", 3, "P", "Why this value?"),
        _probe("job_0", "job_fit", 2, "P", "Which part shows Python?"),
    ]
    interviewer = Interviewer()
    interviewer.mode = "ai_only"
    interviewer.contexts = [planner.ProjectContext(project=project, repo=None, probes=queue)]
    interviewer.queue = queue
    interviewer.turns = [
        _turn(1, "met", "P", "ownership", "ownership_history"),
        _turn(2, "met", "P", "understanding", "what"),
        _turn(3, "met", "P", "design_reasoning", "why_literal"),
        _turn(4, "met", "P", "job_fit", "job_0"),
        _turn(
            5,
            "partial",
            "P",
            "understanding",
            "how",
            level=2,
            question="How does the index work?",
            follow_up="Which function builds the index?",
        ),
    ]
    assert not interviewer._evidence_sufficient()
    reply = interviewer.suggest()
    assert reply["question"] is not None


def test_ai_only_value_aware_stop_reason_when_budget_is_low():
    project = _project("P")
    queue = [
        _probe("ownership_history", "ownership", 2, "P", "Which parts did you write?"),
        _probe("how", "understanding", 2, "P", "How does P work?"),
        _probe("why_literal", "design_reasoning", 2, "P", "Why this value?"),
        _probe("job_0", "job_fit", 2, "P", "Which part shows Python?"),
    ]
    interviewer = Interviewer()
    interviewer.mode = "ai_only"
    interviewer.contexts = [planner.ProjectContext(project=project, repo=None, probes=queue)]
    interviewer.queue = queue
    interviewer.index = 1
    areas = ["ownership", "understanding", "design_reasoning", "job_fit"]
    interviewer.turns = [
        _turn(index + 1, "met", "P", areas[index % 4], "probe", level=3)
        for index in range(10 - AI_ONLY_LOW_BUDGET)
    ]
    reply = interviewer.suggest()
    assert reply["question"] is None
    assert "AI-only stop" in reply["reason"]
    assert "remaining" in reply["reason"].lower() or "value" in reply["reason"].lower()
    assert reply["closing"] == CLOSING_TEXT


def test_ai_only_keeps_the_standard_stop_reason_when_budget_is_plentiful():
    project = _project("P")
    queue = [
        _probe("ownership_history", "ownership", 2, "P", "Which parts did you write?"),
        _probe("what", "understanding", 2, "P", "What does P do?"),
        _probe("why_literal", "design_reasoning", 2, "P", "Why this value?"),
        _probe("job_0", "job_fit", 2, "P", "Which part shows Python?"),
    ]
    interviewer = Interviewer()
    interviewer.mode = "ai_only"
    interviewer.contexts = [planner.ProjectContext(project=project, repo=None, probes=queue)]
    interviewer.queue = queue
    interviewer.turns = [
        _turn(1, "met", "P", "ownership", "ownership_history"),
        _turn(2, "met", "P", "understanding", "what"),
        _turn(3, "met", "P", "design_reasoning", "why_literal"),
        _turn(4, "met", "P", "job_fit", "job_0"),
    ]
    reply = interviewer.suggest()
    assert reply["question"] is None
    assert reply["reason"].startswith("AI-only stop:")
    assert "value" not in reply["reason"].lower()


# ------------------------------------------------------- B3 adhoc grounding
def test_adhoc_question_is_grounded_in_repository_files_and_identifiers(corpus, facts_for):
    facts = facts_for("candidate_01", "selfchat")
    interviewer = Interviewer()
    interviewer.facts_by_project = {"selfchat": facts}
    probe = interviewer._adhoc_probe("How does selfchat find words that match a query?")
    assert probe.evidence
    for item in probe.evidence:
        if item.get("type") == "code":
            source = facts.file(item["path"])
            assert source is not None
            assert 1 <= item["start_line"] <= item["end_line"] <= len(source.lines)
    assert probe.level == 2
    assert len(probe.rubric) <= len(resume_content_terms(probe.question)) + ADHOC_IDENTIFIER_LIMIT
    identifiers = [group[0] for group in probe.rubric if len(group) == 1 and group[0] not in probe.question.lower()]
    assert identifiers
    assert any(name in facts.identifiers() or name in facts.distinctive_identifiers() for name in identifiers)


def resume_content_terms(question):
    from app.engine.util import content_terms

    return sorted(content_terms(question))[:8]


def test_adhoc_question_without_repo_match_does_not_fabricate_evidence(corpus, facts_for):
    facts = facts_for("candidate_01", "selfchat")
    interviewer = Interviewer()
    interviewer.facts_by_project = {"selfchat": facts}
    probe = interviewer._adhoc_probe("What did you eat for breakfast?")
    assert probe.evidence == ()
    assert probe.level == 2
    assert probe.rubric == (("breakfast",), ("eat",)) or all(len(group) == 1 for group in probe.rubric)


def test_adhoc_question_model_cannot_grant_level_four(corpus, facts_for, monkeypatch):
    facts = facts_for("candidate_01", "selfchat")
    interviewer = Interviewer()
    interviewer.facts_by_project = {"selfchat": facts}
    monkeypatch.setattr(
        llm,
        "classify_question",
        lambda *args, **kwargs: SimpleNamespace(
            used=True,
            payload={"area": "ownership", "level": 4, "concepts": ["query", "word"]},
            status="used",
        ),
    )
    probe = interviewer._adhoc_probe("How does selfchat use query words?")
    assert probe.level < 4


# ------------------------------------------------------------ B4 numeric
def test_numeric_probe_asks_for_reasoning_not_a_bare_count(corpus, facts_for):
    docs = resume.parse(str(corpus.resume("candidate_01")))
    project = next(p for p in docs.projects if "selfchat" in p.name.lower())
    facts = facts_for("candidate_01", "selfchat")
    built = probes.build_probes(facts, project, [], docs.name)
    numeric = next(probe for probe in built if probe.key == "numeric")
    assert numeric.metrics["numeric"]["fact"] == "test_functions"
    value = numeric.metrics["numeric"]["value"]
    assert value > 0
    assert str(value) in numeric.question
    assert (str(value),) in numeric.rubric
    lowered = numeric.question.lower()
    assert "how many" not in lowered
    assert "why" in lowered or "which" in lowered
    assert len(numeric.question) <= 320
    assert numeric.question.rstrip()[-1] in "?!."
    for item in numeric.evidence:
        if item.get("type") == "code":
            assert facts.file(item["path"]) is not None


def test_numeric_probe_commit_fallback_is_a_reasoning_question():
    core = CodeFile(
        path="app.py",
        text="def run():\n    return 1\n",
        lines=["def run():", "    return 1"],
        kind="source",
        language="python",
    )
    repo = RepoFacts(
        name="Tiny",
        path=".",
        commits=[
            Commit(
                sha="abc1234",
                author="A",
                email="a@example.com",
                date="2026-01-01",
                subject="Change the default",
                files=("app.py",),
            )
        ],
        files=[core],
    )
    project = _project("Tiny")
    probe = probes._numeric_probe(repo, project, core)
    assert probe is not None
    assert probe.metrics["numeric"]["fact"] == "commits"
    assert probe.metrics["numeric"]["value"] == 1
    assert "1" in probe.question
    assert "how many" not in probe.question.lower()
    assert "why" in probe.question.lower() or "which" in probe.question.lower()
    assert (probe.rubric[0] == ("1",))
    assert len(probe.question) <= 320
    assert probe.question.rstrip()[-1] in "?!."


# ------------------------------------------------------------- B5 lexical
def test_bare_keyword_list_earns_no_lexical_credit():
    probe = _probe(
        question="How does the cache stay fast?",
        rubric=(("cache", "cache"), ("hash", "hash"), ("shard", "shard")),
    )
    for answer in (
        "cache hash shard",
        "cache, hash, shard",
        "Cache. Hash. Shard.",
        "cache hash shard add fix",
    ):
        level, coverage, hits, _specifics = scoring.score_answer(probe, answer, None, probe.question)
        assert level is None, answer
        assert hits == (), answer
        assert coverage == 0.0


def test_mechanism_sentence_still_earns_lexical_credit():
    probe = _probe(
        question="How does the cache stay fast?",
        rubric=(("cache", "cache"), ("hash", "hash"), ("shard", "shard")),
    )
    level, coverage, hits, _specifics = scoring.score_answer(
        probe,
        "It uses a cache and hashes keys because lookups must stay fast.",
        None,
        probe.question,
    )
    assert level == probe.level
    assert hits == ("cache", "hash")
    assert coverage >= scoring.RUBRIC_PASS
    concise = scoring.score_answer(probe, "Cache improves latency.", None, probe.question)
    assert concise[2] == ("cache",)


def test_lexical_mechanism_threshold_is_declared_in_heuristics():
    entries = scoring._heuristics([])
    found = [
        entry
        for entry in entries
        if entry.get("raw_value") == scoring.LEXICAL_MECHANISM_MIN and "mechanism" in entry.get("name", "").lower()
    ]
    assert found
    assert found[0]["threshold"] == scoring.LEXICAL_MECHANISM_MIN
    assert "scoring.py" in found[0]["source"]
