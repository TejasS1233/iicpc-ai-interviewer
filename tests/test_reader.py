"""The local model is a reader with strict checks, a cache and a fallback.

These tests drive the three reader tasks with the fake model in
tests/fakes/model.py. They cover the accepted path, every rejected path, the
cache, the timeout, and the behaviour inside a real interview.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from app.copilot import Interviewer
from app.engine import llm
from app.engine.probes import Probe
from app.engine.scoring import score_answer

ROOT = Path(__file__).resolve().parents[1]
FAKE = ROOT / "tests" / "fakes" / "model.py"

RUBRIC = (("snapshot", "backup", "save"), ("cache", "memory"), ("because", "why"))


def config(tmp_path, timeout=10.0, enabled=True):
    command = '"%s" "%s"' % (sys.executable, FAKE) if enabled else None
    return llm.Config(command=command, timeout=timeout, cache_dir=str(tmp_path / "cache"))


def calls(counter: Path) -> int:
    return len(counter.read_text(encoding="utf-8").splitlines()) if counter.exists() else 0


def use_model(monkeypatch, tmp_path, **modes):
    counter = tmp_path / "calls.txt"
    monkeypatch.setenv("INTERVIEW_MODEL_CMD", '"%s" "%s"' % (sys.executable, FAKE))
    monkeypatch.setenv("INTERVIEW_CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.setenv("FAKE_COUNTER", str(counter))
    monkeypatch.setenv("FAKE_MODE", "words")
    for key, value in modes.items():
        monkeypatch.setenv(key, value)
    return counter


def probe_with(rubric=RUBRIC, level=3, area="understanding", question="How does the cache work?"):
    return Probe(
        key="k",
        area=area,
        level=level,
        project="P",
        question=question,
        reason="test",
        evidence=(),
        rubric=rubric,
        follow_up="What else?",
    )


# ------------------------------------------------------------------ judge
def test_without_a_model_the_judge_is_disabled_and_makes_no_call(tmp_path):
    counter = tmp_path / "calls.txt"
    result = llm.judge_answer("How?", "The cache holds entries because lookups must be fast.", RUBRIC, config(tmp_path, enabled=False))
    assert not result.used
    assert result.status.startswith("disabled")
    assert calls(counter) == 0


def test_a_paraphrased_answer_earns_the_level_when_the_model_reads_it(tmp_path):
    probe = probe_with()
    # Same idea, none of the three rubric words in the sentence.
    answer = "It copies the table into RAM every second since a crash loses nothing."
    lexical = score_answer(probe, answer, None, probe.question)
    assert lexical[0] is None

    result = llm.judge_answer(probe.question, answer, RUBRIC, config(tmp_path))
    assert result.used, result.status
    assert result.payload["stated"] == ["snapshot", "cache", "because"]
    semantic = score_answer(probe, answer, None, probe.question, stated=result.payload["stated"])
    assert semantic[0] == 3
    assert semantic[1] == 1.0


def test_a_keyword_without_the_idea_can_be_denied_by_the_model():
    probe = probe_with(rubric=(("because", "why"), ("cache", "memory")))
    # The word "cache" is there, but the answer states nothing about memory or a reason.
    answer = "The cache is a thing in the code and that is it."
    assert score_answer(probe, answer, None, probe.question)[0] == 2
    result_level = score_answer(probe, answer, None, probe.question, stated=[])[0]
    assert result_level is None


def test_an_answer_that_denies_the_idea_is_not_credited(tmp_path, monkeypatch):
    monkeypatch.setenv("FAKE_JUDGE_MODE", "negate")
    probe = probe_with()
    answer = "I did not use a cache because a snapshot was never needed."
    result = llm.judge_answer(probe.question, answer, RUBRIC, config(tmp_path))
    assert result.used
    assert result.payload["stated"] == []
    assert score_answer(probe, answer, None, probe.question, stated=result.payload["stated"])[0] is None


@pytest.mark.parametrize(
    "judge_mode, phrase",
    [
        ("unknown_concept", "not in the rubric"),
        ("fake_quote", "not a fragment of the answer"),
        ("wrong_shape", "exactly one key"),
    ],
)
def test_a_bad_judge_reply_is_discarded_and_not_cached(tmp_path, monkeypatch, judge_mode, phrase):
    monkeypatch.setenv("FAKE_JUDGE_MODE", judge_mode)
    result = llm.judge_answer("How?", "The cache holds entries because lookups must be fast.", RUBRIC, config(tmp_path))
    assert not result.used
    assert phrase in result.status, result.status
    assert not list((tmp_path / "cache").rglob("*.json"))


def test_the_judge_reply_is_cached_by_content(tmp_path, monkeypatch):
    counter = tmp_path / "calls.txt"
    monkeypatch.setenv("FAKE_COUNTER", str(counter))
    cfg = config(tmp_path)
    answer = "The cache holds entries because lookups must be fast."
    first = llm.judge_answer("How?", answer, RUBRIC, cfg)
    second = llm.judge_answer("How?", answer, RUBRIC, cfg)
    assert first.status == "fresh"
    assert second.status == "cached"
    assert calls(counter) == 1
    assert first.payload == second.payload


def test_a_poisoned_judge_cache_is_not_trusted(tmp_path):
    cfg = config(tmp_path)
    answer = "The cache holds entries because lookups must be fast."
    key = llm._task_key(cfg, "judge_answer", llm.JUDGE_PROMPT, {
        "question": "How?",
        "answer": answer,
        "concepts": [{"label": group[0], "words": list(group)} for group in RUBRIC],
    })
    path = Path(cfg.cache_dir) / key[:2] / (key + ".json")
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"version": 2, "payload": {"stated": [{"concept": "cache", "quote": "not in the answer"}]}}), encoding="utf-8")
    result = llm.judge_answer("How?", answer, RUBRIC, cfg)
    assert not result.used
    assert "invalid" in result.status


def test_a_slow_judge_falls_back_within_the_turn_timeout(tmp_path, monkeypatch):
    monkeypatch.setenv("FAKE_MODE", "slow")
    result = llm.judge_answer("How?", "The cache holds entries because lookups must be fast.", RUBRIC, config(tmp_path, timeout=0.5))
    assert not result.used
    assert "did not answer" in result.status


@pytest.mark.parametrize("answer", ["", "   ", "WRONGGGG", "HUH", "not sure"])
def test_a_short_answer_skips_the_model_and_cache(tmp_path, monkeypatch, answer):
    counter = tmp_path / "calls.txt"
    monkeypatch.setenv("FAKE_COUNTER", str(counter))
    result = llm.judge_answer("How?", answer, RUBRIC, config(tmp_path))
    assert not result.used
    assert "too short" in result.status
    assert calls(counter) == 0
    assert not list((tmp_path / "cache").rglob("*.json"))


def test_judge_prompt_forbids_ellipses():
    assert "..." in llm.JUDGE_PROMPT
    assert "continuous verbatim substring" in llm.JUDGE_PROMPT
    assert "unrelated, nonsensical" in llm.JUDGE_PROMPT


# --------------------------------------------------------------- follow-up
def follow(tmp_path, missing=("cache",), mode=None, monkeypatch=None):
    if monkeypatch is not None and mode is not None:
        monkeypatch.setenv("FAKE_FOLLOWUP_MODE", mode)
    return llm.follow_up(
        question="How does the cache work?",
        answer="It has a dict.",
        missing=missing,
        rubric=RUBRIC,
        identifiers=["CacheStore", "evict"],
        asked=["What does the project do?"],
        config=config(tmp_path),
    )


def test_a_valid_follow_up_names_a_missing_concept_or_a_code_identifier(tmp_path):
    result = follow(tmp_path)
    assert result.used, result.status
    question = result.payload["question"]
    assert question.endswith("?")
    assert "CacheStore" in question or "cache" in question.lower()
    assert "cache" in result.payload["reason"].lower()


@pytest.mark.parametrize(
    "mode, phrase",
    [
        ("personal", "personal or protected"),
        ("nopunct", "not a question"),
        ("unanchored", "not tied"),
        ("repeat", "repeats a question"),
    ],
)
def test_a_bad_follow_up_is_rejected(tmp_path, monkeypatch, mode, phrase):
    result = follow(tmp_path, mode=mode, monkeypatch=monkeypatch)
    assert not result.used
    assert phrase in result.status, result.status


def test_a_bad_follow_up_is_retried_once_then_used(tmp_path, monkeypatch):
    counter = tmp_path / "calls.txt"
    log = tmp_path / "bodies.txt"
    monkeypatch.setenv("FAKE_COUNTER", str(counter))
    monkeypatch.setenv("FAKE_LOG_FILE", str(log))
    result = follow(tmp_path, mode="flaky", monkeypatch=monkeypatch)
    assert result.used, result.status
    assert result.status == "fresh"
    assert calls(counter) == 2
    retry = json.loads(log.read_text(encoding="utf-8").splitlines()[-1])
    assert "rejected" in retry["prompt"]
    # The accepted reply is cached, so the same input makes no new call.
    again = follow(tmp_path, mode="flaky", monkeypatch=monkeypatch)
    assert again.status == "cached"
    assert calls(counter) == 2


def test_a_bad_follow_up_is_retried_only_once(tmp_path, monkeypatch):
    counter = tmp_path / "calls.txt"
    monkeypatch.setenv("FAKE_COUNTER", str(counter))
    result = follow(tmp_path, mode="personal", monkeypatch=monkeypatch)
    assert not result.used
    assert "personal or protected" in result.status
    assert calls(counter) == 2


# --------------------------------------------------------------- classify
TERMS = ["cache", "expiry", "eviction", "threads"]


def test_the_model_reads_an_interviewers_own_question(tmp_path):
    result = llm.classify_question(
        "Why does the cache use expiry, and what happens on eviction?", TERMS, ["selfchat"], config(tmp_path)
    )
    assert result.used, result.status
    assert result.payload["area"] == "design_reasoning"
    assert result.payload["level"] == 3
    assert set(result.payload["concepts"]) <= set(TERMS)


@pytest.mark.parametrize(
    "mode, phrase",
    [
        ("bad_area", "allowed areas"),
        ("bad_level", "integer from 1 to 4"),
        ("bad_term", "not one of the given terms"),
    ],
)
def test_a_bad_classification_is_rejected(tmp_path, monkeypatch, mode, phrase):
    monkeypatch.setenv("FAKE_CLASSIFY_MODE", mode)
    result = llm.classify_question("Why does the cache use expiry?", TERMS, config=config(tmp_path))
    assert not result.used
    assert phrase in result.status, result.status


# ----------------------------------------------------- inside the interview
@pytest.fixture()
def args_from_corpus(corpus):
    def build(candidate: str) -> dict:
        return {
            "resume": {"text_path": str(corpus.resume(candidate))},
            "repos": [
                {"name": name, "url": "", "path": str(corpus.repo_path(candidate, name))}
                for name in corpus.repo_names(candidate)
            ],
            "job_description": {"path": str(corpus.job(candidate))},
            "build_results": corpus.build_results(candidate),
        }

    return build


def run_interview(args, answer_for=None, own_question=None, mode="copilot"):
    interviewer = Interviewer()
    brief = interviewer.start(args["resume"], args["repos"], args["job_description"], args["build_results"], mode)
    questions = []
    for _ in range(10):
        suggestion = interviewer.suggest()
        if not suggestion.get("question"):
            break
        question = suggestion["question"]
        if own_question is not None and not questions:
            question = own_question
        questions.append(question)
        answer = answer_for(question, interviewer) if answer_for else "I built it and I know the parts."
        interviewer.asked(question)
        interviewer.record(answer)
    return brief, questions, interviewer.report(), interviewer


@pytest.mark.integration
def test_the_model_reads_answers_during_a_real_interview(corpus, args_from_corpus, monkeypatch, tmp_path):
    counter = use_model(monkeypatch, tmp_path)

    def answers(question, it):
        probe = it.last_suggested
        labels = [group[0] for group in probe.rubric if group and group[0]] if probe else []
        if len(labels) >= 2:
            return "I wrote %s and built %s first because the storage was slow." % (labels[0], labels[1])
        return "I wrote it and built it first because the storage was slow."

    _, _, report, interviewer = run_interview(args_from_corpus("candidate_01"), answer_for=answers)
    assert report["verdict"] == "Author"
    names = {entry["name"]: entry for entry in report["heuristics"]}
    judge = names["Answers judged by the local model"]
    assert judge["raw_value"] >= 1
    assert "judge_answer" in judge["threshold"] or "verbatim quote" in judge["threshold"]
    assert any(turn.judged == "model" for turn in interviewer.turns)
    assert calls(counter) > 0


@pytest.mark.integration
def test_the_model_writes_the_follow_up_and_falls_back_when_it_is_bad(
    corpus, args_from_corpus, monkeypatch, tmp_path
):
    counter = use_model(monkeypatch, tmp_path)
    weak = "I do not know anything about it."
    _, questions, _, _ = run_interview(
        args_from_corpus("candidate_01"),
        answer_for=lambda question, _it: weak,
    )
    # The second question is the model's follow-up after the weak first answer.
    assert len(questions) >= 2
    assert questions[1].endswith("?")

    # Now the model writes a personal question: the static follow-up must win.
    monkeypatch.setenv("FAKE_FOLLOWUP_MODE", "personal")
    monkeypatch.setenv("INTERVIEW_CACHE_DIR", str(tmp_path / "cache2"))
    _, questions, _, _ = run_interview(
        args_from_corpus("candidate_01"),
        answer_for=lambda question, _it: weak,
    )
    assert not any("married" in question.lower() for question in questions)
    assert calls(counter) > 0


@pytest.mark.integration
def test_the_model_reads_the_interviewers_own_question(corpus, args_from_corpus, monkeypatch, tmp_path):
    use_model(monkeypatch, tmp_path)
    _, questions, _, interviewer = run_interview(
        args_from_corpus("candidate_01"),
        answer_for=lambda question, _it: "The cache keeps entries in memory until the expiry time passes.",
        own_question="Why does the cache use expiry in the store?",
    )
    assert questions[0] == "Why does the cache use expiry in the store?"
    assert interviewer.turns[0].area == "design_reasoning"
    assert interviewer.turns[0].level is not None

    monkeypatch.setenv("FAKE_CLASSIFY_MODE", "bad_area")
    monkeypatch.setenv("INTERVIEW_CACHE_DIR", str(tmp_path / "cache2"))
    _, _, _, interviewer = run_interview(
        args_from_corpus("candidate_01"),
        answer_for=lambda question, _it: "The cache keeps entries in memory until the expiry time passes.",
        own_question="Why does the cache use expiry in the store?",
    )
    # Fallback: deterministic question-term rubric at level 2.
    assert interviewer.turns[0].area == "understanding"


@pytest.mark.integration
def test_with_a_model_the_same_interview_replays_identically(corpus, args_from_corpus, monkeypatch, tmp_path):
    counter = use_model(monkeypatch, tmp_path)

    def answers(question, _it):
        return "It keeps a backup copy in memory because a crash must lose nothing."

    _, _, first, _ = run_interview(args_from_corpus("candidate_02"), answer_for=answers)
    after_first = calls(counter)
    _, _, second, _ = run_interview(args_from_corpus("candidate_02"), answer_for=answers)
    assert after_first > 0
    # Accepted replies come from the cache. A rejected reply is not cached by
    # design, so it is called again (at most one retry per run); the fallback
    # keeps the result identical either way.
    assert calls(counter) - after_first <= 2
    assert json.dumps(first, sort_keys=True) == json.dumps(second, sort_keys=True)


def test_contact_details_never_reach_the_model_cache(tmp_path):
    answer = "Mail me at dev@example.com and I built the cache because lookups are slow."
    result = llm.judge_answer("How?", answer, RUBRIC, config(tmp_path))
    assert result.used, result.status
    stored = "".join(path.read_text(encoding="utf-8") for path in (tmp_path / "cache").rglob("*.json"))
    assert "dev@example.com" not in stored
    assert "cache" in stored


def test_follow_up_prompt_gives_the_model_explicit_anchors(tmp_path, monkeypatch):
    log = tmp_path / "bodies.txt"
    monkeypatch.setenv("FAKE_LOG_FILE", str(log))
    result = llm.follow_up(
        question="How does the cache work?",
        answer="It is a dict.",
        missing=("cache",),
        rubric=RUBRIC,
        identifiers=["CacheStore"],
        asked=["What does it do?"],
        config=config(tmp_path),
    )
    assert result.used, result.status
    body = json.loads(log.read_text(encoding="utf-8").splitlines()[-1])
    assert "cachestore" in body["anchors"]
    assert "cache" in body["anchors"]
