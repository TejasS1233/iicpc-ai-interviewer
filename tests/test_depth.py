"""Deeper questions: repository metrics, negation-aware scoring and follow-ups."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from app.copilot import Interviewer
from app.engine import metrics, probes, resume, verify
from app.engine.probes import Probe
from app.engine.resume import Claim
from app.engine.scoring import score_answer
from app.engine.verify import UNVERIFIABLE

ROOT = Path(__file__).resolve().parents[1]
FAKE = ROOT / "tests" / "fakes" / "model.py"


def _use_model(monkeypatch, tmp_path):
    counter = tmp_path / "calls.txt"
    log = tmp_path / "calls.jsonl"
    monkeypatch.setenv("INTERVIEW_MODEL_CMD", '"%s" "%s"' % (sys.executable, FAKE))
    monkeypatch.setenv("INTERVIEW_CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.setenv("FAKE_COUNTER", str(counter))
    monkeypatch.setenv("FAKE_LOG_FILE", str(log))
    monkeypatch.setenv("FAKE_MODE", "words")
    return counter, log


def _call_count(counter: Path) -> int:
    return len(counter.read_text(encoding="utf-8").splitlines()) if counter.exists() else 0


def _start(corpus, candidate: str) -> Interviewer:
    resume_path = corpus.resume(candidate)
    jd_path = corpus.job(candidate)
    repos = [
        {"name": name, "url": "", "path": str(corpus.repo_path(candidate, name))}
        for name in corpus.repo_names(candidate)
    ]
    interviewer = Interviewer()
    interviewer.start({"text_path": str(resume_path)}, repos, {"path": str(jd_path)}, [], "copilot")
    return interviewer


def _project(candidate: str, tail: str):
    doc = resume.parse(str(ROOT / "starter-kit" / "candidates" / candidate / "resume.txt"))
    return doc, next(
        project for project in doc.projects if tail in (project.url or "").lower() or tail in project.name.lower()
    )


def _requirements(candidate: str):
    return resume.requirement_lines(
        str(ROOT / "starter-kit" / "candidates" / candidate / "job_description.md")
    )


def test_repository_metrics_cover_the_en_git_factors(facts_for):
    data = metrics.repo_metrics(facts_for("candidate_01", "selfchat"))
    assert set(data) == {"commit_shape", "rework", "bus_factor", "tests", "smells", "dependencies", "hygiene"}
    assert data["commit_shape"]["commits"] == 13
    assert 0.0 <= data["commit_shape"]["bulk_share"] <= 1.0
    assert data["bus_factor"]["authors"] == 1
    assert data["bus_factor"]["bus_factor"] == 1
    assert data["tests"]["test_functions"] > 0
    assert data["tests"]["untested_file"]
    assert data["dependencies"]["count"] == 0
    assert data["hygiene"]["tags"] == 0


def test_metric_probes_carry_the_value_and_citable_evidence(corpus, facts_for):
    doc, project = _project("candidate_01", "selfchat")
    facts = facts_for("candidate_01", "selfchat")
    built = probes.build_probes(facts, project, _requirements("candidate_01"), doc.name)
    keys = {probe.key for probe in built}
    assert {"metric_commit_shape", "metric_rework", "metric_bus_factor", "metric_untested", "metric_dependencies", "metric_smells", "trace", "numeric"} <= keys
    for probe in built:
        if not probe.key.startswith("metric_") and probe.key not in ("trace", "numeric"):
            continue
        assert probe.metrics, probe.key
        assert probe.evidence, probe.key
        assert len(probe.question) <= 320, probe.question
        reply = probe.to_suggestion()
        assert reply.get("metrics") == probe.metrics


def test_numeric_probe_stores_the_answer_key_on_the_probe(facts_for):
    doc, project = _project("candidate_01", "selfchat")
    facts = facts_for("candidate_01", "selfchat")
    built = probes.build_probes(facts, project, _requirements("candidate_01"), doc.name)
    numeric = next(probe for probe in built if probe.key == "numeric")
    assert numeric.metrics["numeric"]["fact"] == "test_functions"
    assert str(numeric.metrics["numeric"]["value"]) in numeric.question or numeric.metrics["numeric"]["value"] > 0
    assert (str(numeric.metrics["numeric"]["value"]),) in numeric.rubric


def test_a_denied_technology_is_not_counted_as_stated():
    probe = Probe(
        key="k",
        area="job_fit",
        level=3,
        project="P",
        question="The job asks for Java and AWS.",
        reason="test",
        evidence=(),
        rubric=(("java",), ("aws",), ("python",), ("because",)),
    )
    answer = "I have no experience with Java or AWS. I wrote Python because speed mattered."
    level, coverage, hits, _specifics = score_answer(probe, answer, None, probe.question)
    assert "java" not in hits and "aws" not in hits
    assert "python" in hits
    assert coverage == 0.5
    # The same words stated positively still count.
    positive = "I used Java and AWS and Python because the service needed them."
    assert set(score_answer(probe, positive, None, probe.question)[2]) == {"java", "aws", "python", "because"}
    # A contrast clause starts a new positive statement.
    mixed = "I never used Java before, but I used Java later because the team asked."
    assert "java" in score_answer(probe, mixed, None, probe.question)[2]


def test_cross_project_probe_compares_two_projects(corpus, facts_for):
    doc, primary = _project("candidate_01", "selfchat")
    _doc, secondary = _project("candidate_01", "tlawng")
    cross = probes.build_cross_project_probe(
        facts_for("candidate_01", "selfchat"),
        primary,
        facts_for("candidate_01", "tlawng-raft"),
        secondary,
    )
    assert cross is not None
    assert cross.key == "cross"
    assert cross.level == 4
    assert primary.name in cross.question and secondary.name in cross.question
    assert {item["repo"] for item in cross.evidence} == {"selfchat", "tlawng-raft"}
    assert cross.metrics["cross"]["kind"] in {"language", "dependency", "portfolio"}


def test_unverified_claims_become_ownership_probes(facts_for):
    doc, project = _project("candidate_01", "selfchat")
    facts = facts_for("candidate_01", "selfchat")
    claim = Claim(text="Built an onboarding workflow for new users.", quote="Built an onboarding workflow for new users", order=0)
    project.claims = [claim]
    verdicts = verify.verify_project(facts, project, doc.name)
    assert verdicts[0].status == UNVERIFIABLE
    built = probes.build_unverified_probes(project, verdicts)
    assert built
    probe = built[0]
    assert probe.key == "claim_unverified_0"
    assert probe.area == "ownership" and probe.level == 3
    assert "The code does not confirm that" in probe.question
    assert probe.evidence[0]["type"] == "resume"


def test_follow_ups_chain_two_turns_on_weak_answers(corpus, facts_for):
    candidate = "candidate_01"
    manifest = corpus.manifest(candidate)
    resume_path = corpus.resume(candidate)
    jd_path = corpus.job(candidate)
    repos = [
        {"name": name, "url": "", "path": str(corpus.repo_path(candidate, name))}
        for name in corpus.repo_names(candidate)
    ]
    interviewer = Interviewer()
    interviewer.start({"text_path": str(resume_path)}, repos, {"path": str(jd_path)}, [], "copilot")
    weak = "I do not know anything about it."
    for _ in range(4):
        suggestion = interviewer.suggest()
        if not suggestion.get("question"):
            break
        interviewer.asked(suggestion["question"])
        interviewer.record(weak)
    keys = [turn.probe_key for turn in interviewer.turns]
    assert keys[0] == "what"
    assert keys[1] == "what_follow"
    assert keys[2] == "what_follow2"
    assert manifest["id"] == candidate


def test_the_model_writes_the_second_follow_up(corpus, monkeypatch, tmp_path):
    _counter, log = _use_model(monkeypatch, tmp_path)
    interviewer = _start(corpus, "candidate_01")
    weak = "I do not know anything about it."
    questions = []
    for _ in range(3):
        suggestion = interviewer.suggest()
        assert suggestion.get("question")
        questions.append(suggestion["question"])
        interviewer.asked(suggestion["question"])
        interviewer.record(weak)
    requests = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
    follow = [item for item in requests if item.get("task") == "follow_up"]
    assert len(follow) == 2
    assert follow[0]["question"] == questions[0]
    assert follow[1]["question"] == questions[1]
    assert follow[1]["asked"] == [questions[0], questions[1]]
    assert questions[2] != questions[1]
    assert "Which file or function" in questions[2]
    assert [turn.probe_key for turn in interviewer.turns] == ["what", "what_follow", "what_follow2"]


def test_follow_up_keeps_the_project_name_as_an_anchor(corpus, monkeypatch, tmp_path):
    _counter, log = _use_model(monkeypatch, tmp_path)
    interviewer = _start(corpus, "candidate_01")
    suggestion = interviewer.suggest()
    interviewer.asked(suggestion["question"])
    interviewer.record("I do not know anything about it.")
    follow = interviewer.suggest()
    project = interviewer.turns[0].project
    assert project
    requests = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
    follow_requests = [item for item in requests if item.get("task") == "follow_up"]
    assert follow_requests
    assert follow_requests[-1]["identifiers"][0] == project
    assert project.lower() in follow_requests[-1]["anchors"]
    assert project.lower() in follow["question"].lower()
    assert follow["reason"].startswith("Follow-up: ")


def test_prefetch_warms_judge_and_follow_up_without_changing_state(corpus, monkeypatch, tmp_path):
    counter, _log = _use_model(monkeypatch, tmp_path)
    interviewer = _start(corpus, "candidate_01")
    suggestion = interviewer.suggest()
    interviewer.asked(suggestion["question"])
    weak = "I do not know anything about it."
    before = _call_count(counter)
    result = interviewer.prefetch(weak)
    assert result == {"prefetched": True, "model_calls": {"judge": True, "follow_up": True}}
    after_prefetch = _call_count(counter)
    assert after_prefetch - before == 2
    assert interviewer.turns == []
    assert interviewer.model_usage == {}
    assert interviewer.pending is not None

    turn = interviewer.record(weak)
    follow = interviewer.suggest()
    assert turn["assessment"]
    assert follow["question"] and follow["question"] != suggestion["question"]
    assert _call_count(counter) == after_prefetch
    assert len(interviewer.turns) == 1
    assert interviewer.turns[0].probe_key == "what"
    assert interviewer.turns[0].judged == "model"


def test_start_adds_metrics_and_plan_notes_unverified_claims(facts_for, tmp_path):
    repo = tmp_path / "ledger"
    repo.mkdir()
    (repo / "ledger.py").write_text(
        "import argparse\n\n\ndef parse_rows(path):\n    return [line.strip() for line in open(path)]\n\n\nif __name__ == '__main__':\n    parser = argparse.ArgumentParser()\n    parser.add_argument('path')\n    parse_rows(parser.parse_args().path)\n",
        encoding="utf-8",
    )
    for args in (
        ["init", "-q"],
        ["config", "user.name", "Jane Doe"],
        ["config", "user.email", "jane@example.com"],
        ["add", "."],
        ["commit", "-q", "-m", "Add ledger parser"],
    ):
        subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)
    resume_path = tmp_path / "resume.txt"
    resume_path.write_text(
        "Jane Doe\njane@example.com\n\n"
        "Projects\n"
        "Ledger | Python\n"
        "https://github.com/jane/ledger\n"
        "- Built an onboarding workflow for new users.\n\n"
        "Other Tool | Python\n"
        "https://github.com/jane/other-tool\n"
        "- Built a reporting service.\n",
        encoding="utf-8",
    )
    jd_path = tmp_path / "jd.txt"
    jd_path.write_text("Title: Engineer\n\nRequirements\n- Strong Python skills.\n", encoding="utf-8")
    interviewer = Interviewer()
    brief = interviewer.start(
        {"text_path": str(resume_path)},
        [{"name": "Ledger", "path": str(repo)}],
        {"path": str(jd_path)},
        [],
        "copilot",
    )
    ledger = next(project for project in brief["projects"] if project["name"] == "Ledger")
    assert ledger["metrics"]["commit_shape"]["commits"] == 1
    assert ledger["metrics"]["commit_shape"]["single_file_commits"] == 1
    assert any(probe.key.startswith("claim_unverified_") for probe in interviewer.queue)
    assert any("not confirmed by code" in step["focus"] for step in brief["plan"])
    report = interviewer.report()
    assert "repo_metrics" in report
    assert any("Local path field" in warning for warning in brief["ingestion"]["warnings"])
