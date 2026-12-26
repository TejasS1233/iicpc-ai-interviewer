"""The model layer is an extractor with a cache and a kill switch, not a judge."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from app.engine import llm, resume
from app.engine.resume import Requirement

ROOT = Path(__file__).resolve().parents[1]
FAKE = ROOT / "tests" / "fakes" / "model.py"
KIT = ROOT / "starter-kit"
COPILOT = ROOT / "app" / "copilot.py"
STRONG = ROOT / "scripts" / "answers" / "candidate_01_strong.json"

JD = """# Requirements

- SQL: write queries with joins and explain what a query returns.
- Python: write tested scripts that transform CSV and JSON files.
- Testing: write automated tests for your own code and say what they cover.
"""


def setup(tmp_path, monkeypatch, mode="words", timeout=60):
    path = tmp_path / "job_description.md"
    path.write_text(JD, encoding="utf-8")
    base = resume.requirement_lines(str(path))
    counter = tmp_path / "calls.txt"
    monkeypatch.setenv("FAKE_MODE", mode)
    monkeypatch.setenv("FAKE_COUNTER", str(counter))
    command = '"%s" "%s"' % (sys.executable, FAKE)
    config = llm.Config(command=command, timeout=timeout, cache_dir=str(tmp_path / "cache"))
    return path, base, counter, config


def calls(counter):
    return len(counter.read_text(encoding="utf-8").splitlines()) if counter.exists() else 0


def test_the_model_is_off_unless_configured(monkeypatch):
    monkeypatch.setenv("INTERVIEW_MODEL_CMD", "")
    assert not llm.Config.from_env(str(ROOT)).enabled
    monkeypatch.setenv("INTERVIEW_MODEL_CMD", "   ")
    assert not llm.Config.from_env(str(ROOT)).enabled


def test_without_a_model_the_parsed_lines_are_used(tmp_path, monkeypatch):
    path, base, counter, _ = setup(tmp_path, monkeypatch)
    config = llm.Config(command=None, timeout=60, cache_dir=str(tmp_path / "cache"))
    result = llm.refine(base, path.read_text(encoding="utf-8"), config)
    assert [item.text for item in result.requirements] == [item.text for item in base]
    assert result.source.startswith("deterministic")
    assert calls(counter) == 0


def test_a_valid_reply_replaces_the_wording_and_keeps_the_quote(tmp_path, monkeypatch):
    path, base, _counter, config = setup(tmp_path, monkeypatch)
    result = llm.refine(base, path.read_text(encoding="utf-8"), config)
    assert result.status == "fresh"
    assert result.source == llm.MODEL_SOURCE
    assert len(result.requirements) == len(base)
    for rewritten, original in zip(result.requirements, base):
        assert rewritten.quote in original.quote
        assert rewritten.text != original.text


def test_the_second_call_comes_from_the_cache(tmp_path, monkeypatch):
    path, base, counter, config = setup(tmp_path, monkeypatch)
    text = path.read_text(encoding="utf-8")
    first = llm.refine(base, text, config)
    second = llm.refine(base, text, config)
    assert calls(counter) == 1
    assert first.status == "fresh"
    assert second.status == "cached"
    assert first.source == second.source
    assert [item.text for item in first.requirements] == [item.text for item in second.requirements]


@pytest.mark.parametrize(
    "mode, phrase",
    [
        ("invent", "rejected"),
        ("short", "rejected"),
        ("invisible", "rejected"),
        ("prose", "did not write one JSON object"),
        ("exit", "exited 2"),
    ],
)
def test_a_bad_reply_is_discarded_in_full(tmp_path, monkeypatch, mode, phrase):
    path, base, _counter, config = setup(tmp_path, monkeypatch, mode=mode)
    result = llm.refine(base, path.read_text(encoding="utf-8"), config)
    assert phrase in result.source, result.source
    assert [item.text for item in result.requirements] == [item.text for item in base]
    assert not list((tmp_path / "cache").rglob("*.json"))


def test_a_bad_reply_is_retried_once_then_used(tmp_path, monkeypatch):
    path, base, counter, config = setup(tmp_path, monkeypatch, mode="flaky")
    result = llm.refine(base, path.read_text(encoding="utf-8"), config)
    assert result.status == "fresh"
    assert result.source == llm.MODEL_SOURCE
    assert calls(counter) == 2
    # The accepted reply is cached, so a replay makes no new call.
    again = llm.refine(base, path.read_text(encoding="utf-8"), config)
    assert again.status == "cached"
    assert calls(counter) == 2


def test_a_failing_command_is_not_retried(tmp_path, monkeypatch):
    path, base, counter, config = setup(tmp_path, monkeypatch, mode="exit")
    result = llm.refine(base, path.read_text(encoding="utf-8"), config)
    assert "exited 2" in result.source
    assert calls(counter) == 1


def test_a_timeout_falls_back(tmp_path, monkeypatch):
    path, base, _counter, config = setup(tmp_path, monkeypatch, mode="slow", timeout=1)
    result = llm.refine(base, path.read_text(encoding="utf-8"), config)
    assert "did not answer within 1 s" in result.source
    assert [item.text for item in result.requirements] == [item.text for item in base]


def test_an_unwritable_cache_discards_the_reply(tmp_path, monkeypatch):
    path, base, _counter, config = setup(tmp_path, monkeypatch)
    blocker = tmp_path / "blocker"
    blocker.write_text("not a directory", encoding="utf-8")
    config = llm.Config(command=config.command, timeout=config.timeout, cache_dir=str(blocker / "cache"))
    result = llm.refine(base, path.read_text(encoding="utf-8"), config)
    assert "not cached" in result.source
    assert [item.text for item in result.requirements] == [item.text for item in base]


def test_a_poisoned_cache_is_not_trusted(tmp_path, monkeypatch):
    path, base, counter, config = setup(tmp_path, monkeypatch)
    text = path.read_text(encoding="utf-8")
    key = llm.cache_key(config, base, text)
    poisoned = Path(config.cache_dir) / key[:2] / (key + ".json")
    poisoned.parent.mkdir(parents=True)
    poisoned.write_text(json.dumps({"version": 1, "payload": {"requirements": []}}), encoding="utf-8")
    result = llm.refine(base, text, config)
    assert "cached model reply is invalid" in result.source
    assert calls(counter) == 0


def test_the_quote_must_be_a_fragment_of_the_line_it_replaces():
    base = [Requirement(text="SQL: write queries with joins", quote="SQL: write queries with joins")]
    good = {"requirements": [{"text": "Queries and joins are the core of the SQL work", "quote": "write queries with joins"}]}
    requirements, reason = llm.validate(good, base)
    assert requirements is not None, reason
    assert requirements[0].quote == "write queries with joins"

    # Not a contiguous fragment: the colon and the word "write" come between.
    bad = {"requirements": [{"text": "Queries and joins are the core of the SQL work", "quote": "SQL queries with joins"}]}
    requirements, reason = llm.validate(bad, base)
    assert requirements is None
    assert "not a fragment" in reason


def test_a_restatement_may_not_add_requirements():
    base = [
        Requirement(text="SQL queries", quote="SQL: write queries with joins"),
        Requirement(text="Python scripts", quote="Python: write tested scripts"),
    ]
    added = {
        "requirements": [
            {"text": "SQL queries with joins", "quote": "write queries with joins"},
            {"text": "Python Kubernetes cluster deployment experience", "quote": "Python: write tested scripts"},
        ]
    }
    requirements, reason = llm.validate(added, base)
    assert requirements is None
    assert "adds terms" in reason


def test_scoring_math_never_imports_the_model():
    import ast

    def imports_llm(path):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                if any(alias.name.split(".")[-1] == "llm" for alias in node.names):
                    return True
            elif isinstance(node, ast.ImportFrom):
                if node.module and node.module.split(".")[-1] == "llm":
                    return True
                if any(alias.name == "llm" for alias in node.names):
                    return True
        return False

    # The thresholds, verdicts and ranking are pure functions of facts and
    # the transcript. Only the orchestrator (copilot.py) may ask the reader.
    for path in (ROOT / "app" / "engine").glob("*.py"):
        if path.name == "llm.py":
            continue
        assert not imports_llm(path), path.name
    assert imports_llm(COPILOT)
    copilot = COPILOT.read_text(encoding="utf-8")
    allowed = {
        "llm.refine(",
        "llm.heuristic(",
        "llm.reader_heuristics(",
        "llm.judge_answer(",
        "llm.judge_answer_options(",
        "llm.follow_up(",
        "llm.classify_question(",
        "llm.resume_structure(",
        "llm.paragraph_requirements(",
        "llm.model_identity(",
        "llm.prompt_hash(",
    }
    import re

    used = {name for name in allowed if name in copilot}
    assert used == allowed, used
    for line in copilot.splitlines():
        for match in re.findall(r"\bllm\.\w+\(", line):
            assert match in allowed, line


@pytest.mark.integration
def test_a_varying_model_cannot_change_a_replayed_run(tmp_path, monkeypatch):
    """A model that answers differently each call must not break repro.

    The first run fills the cache, the second reads it. If the cache were not
    authoritative, run two would differ from run one and repro would fail.
    """
    if not STRONG.exists():
        pytest.skip("strong script is generated by scripts/make_scripts.py")
    command = '"%s" "%s"' % (sys.executable, FAKE)
    def repro_with(counter_path, out):
        env = dict(
            os.environ,
            INTERVIEW_MODEL_CMD=command,
            INTERVIEW_CACHE_DIR=str(tmp_path / "cache"),
            FAKE_MODE="vary",
            FAKE_COUNTER=str(counter_path),
        )
        argv = [
            sys.executable,
            "-m",
            "harness",
            "repro",
            "--cmd",
            '"%s" "%s"' % (sys.executable, COPILOT),
            "--candidate",
            "candidates/candidate_01",
            "--job-description",
            "candidates/candidate_01/job_description.md",
            "--script",
            str(STRONG),
            "--out",
            str(out),
        ]
        done = subprocess.run(argv, cwd=KIT, env=env, capture_output=True, text=True)
        assert done.returncode == 0, done.stdout[-2500:] + done.stderr[-2500:]

    first_counter = tmp_path / "calls-first.txt"
    second_counter = tmp_path / "calls-second.txt"
    repro_with(first_counter, tmp_path / "repro-first")
    assert calls(first_counter) > 1
    repro_with(second_counter, tmp_path / "repro-second")
    # Every reader task was cached by the first run, so the replay is served
    # from the cache alone even though the model would answer differently.
    assert calls(second_counter) == 0
