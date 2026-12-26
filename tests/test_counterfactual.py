"""Mutation-grounded counterfactual probes.

A small repository is written to a temporary folder, a test suite that passes
is run, and a mutant that breaks one tested condition must be reported as a
test-kill with the failing test name in its rubric. A red baseline suite must
fall back to the static oracle, because a failing suite cannot witness a kill.
"""
from __future__ import annotations

import sys

from app.engine import counterfactual
from app.engine.repo import CodeFile, RepoFacts

SOURCE = """import math


def is_even(number):
    if number % 2 == 0:
        return True
    return False


def clamp_score(value):
    return min(value, 100)
"""

TEST = """import unittest

from app import calc


class TestCalc(unittest.TestCase):
    def test_even_number(self):
        self.assertTrue(calc.is_even(4))
        self.assertFalse(calc.is_even(3))
"""

FAILING_TEST = TEST.replace("self.assertTrue(calc.is_even(4))", "self.assertTrue(calc.is_even(3))")


def _repo(tmp_path, test_text=TEST) -> RepoFacts:
    (tmp_path / "app").mkdir(parents=True, exist_ok=True)
    (tmp_path / "tests").mkdir(parents=True, exist_ok=True)
    (tmp_path / "app" / "__init__.py").write_text("", encoding="utf-8")
    (tmp_path / "tests" / "__init__.py").write_text("", encoding="utf-8")
    (tmp_path / "app" / "calc.py").write_text(SOURCE, encoding="utf-8")
    (tmp_path / "tests" / "test_calc.py").write_text(test_text, encoding="utf-8")
    files = [
        CodeFile("app/__init__.py", "", [], "source", "python"),
        CodeFile("app/calc.py", SOURCE, SOURCE.splitlines(), "source", "python"),
        CodeFile("tests/__init__.py", "", [], "test", "python"),
        CodeFile("tests/test_calc.py", test_text, test_text.splitlines(), "test", "python"),
    ]
    repo = RepoFacts(name="calc", path=str(tmp_path), head="deadbeef")
    repo.files = files
    repo._by_path = {item.path: item for item in files}
    repo._source_terms = {"is_even", "clamp_score", "true", "false", "min", "value"}
    return repo


def test_negate_condition_flips_a_comparison_once():
    flipped = counterfactual.negate_condition("    if number % 2 == 0:")
    assert flipped == "    if number % 2 != 0:"
    assert counterfactual.negate_condition("def is_even(number):") is None
    assert counterfactual.negate_condition("# if x == 1") is None


def test_negate_condition_handles_boolean_connectives_and_plain_ifs():
    assert counterfactual.negate_condition("    if a and b:") == "    if a or b:"
    assert counterfactual.negate_condition("    while ready:") == "    while not (ready):"


def test_perturb_constant_changes_a_numeric_literal():
    changed = counterfactual.perturb_constant("    return min(value, 100)")
    assert changed == "    return min(value, 101)"
    assert counterfactual.perturb_constant("def f(number):") is None
    assert counterfactual.perturb_constant("    total = 0") is None


def test_infer_test_command_is_an_allowlisted_command():
    repo = _repo_for_command()
    command = counterfactual.infer_test_command(repo, repo.tests()[1])
    assert command is not None
    assert command[:3] == [sys.executable, "-m", "unittest"]
    unknown = RepoFacts(name="docs", path="")
    unknown.files = [CodeFile("tests/test_readme.txt", "hello", ["hello"], "test", "text")]
    assert counterfactual.infer_test_command(unknown, unknown.tests()[1]) is None


def _repo_for_command() -> RepoFacts:
    files = [CodeFile("tests/test_calc.py", TEST, TEST.splitlines(), "test", "python")]
    repo = RepoFacts(name="calc", path="")
    repo.files = files
    return repo


def test_a_mutant_that_breaks_a_test_is_a_test_kill(tmp_path, monkeypatch):
    monkeypatch.setenv("INTERVIEW_CACHE_DIR", str(tmp_path / "cache"))
    repo = _repo(tmp_path / "repo")
    mutants = counterfactual.analyze(repo, max_mutants=3, run_tests=True, timeout=30)
    assert mutants
    killed = [mutant for mutant in mutants if mutant.oracle == "test-kill"]
    assert killed, [(mutant.path, mutant.line, mutant.oracle, mutant.detail) for mutant in mutants]
    chosen = killed[0]
    assert chosen.path == "app/calc.py"
    assert "!=" in chosen.mutated
    assert chosen.killed is True
    assert "test_even_number" in chosen.failing


def test_a_red_baseline_falls_back_to_the_static_oracle(tmp_path, monkeypatch):
    monkeypatch.setenv("INTERVIEW_CACHE_DIR", str(tmp_path / "cache"))
    repo = _repo(tmp_path / "repo", test_text=FAILING_TEST)
    mutants = counterfactual.analyze(repo, max_mutants=3, run_tests=True, timeout=30)
    assert mutants
    assert all(mutant.oracle == "static" for mutant in mutants)
    assert all(mutant.killed is None for mutant in mutants)
    assert all("baseline" in mutant.detail for mutant in mutants)


def test_without_running_tests_the_oracle_is_static(tmp_path):
    repo = _repo(tmp_path / "repo")
    mutants = counterfactual.analyze(repo, max_mutants=3, run_tests=False)
    assert mutants
    assert all(mutant.oracle == "static" for mutant in mutants)
    assert all("not executed" in mutant.detail for mutant in mutants)


def test_no_tests_means_no_counterfactual_probes(tmp_path):
    repo = _repo(tmp_path / "repo")
    repo.files = [item for item in repo.files if item.kind == "source"]
    repo._by_path = {item.path: item for item in repo.files}
    assert counterfactual.analyze(repo, run_tests=False) == []
    assert counterfactual.build_counterfactual_probes(repo, "Calc", run_tests=False) == []


def test_counterfactual_probes_are_repository_specific_and_citable(tmp_path, monkeypatch):
    monkeypatch.setenv("INTERVIEW_CACHE_DIR", str(tmp_path / "cache"))
    repo = _repo(tmp_path / "repo")
    probes = counterfactual.build_counterfactual_probes(repo, "Calc Project", max_probes=2, run_tests=True, timeout=30)
    assert probes
    probe = probes[0]
    assert probe.key == "why_counterfactual_0"
    assert probe.project == "Calc Project"
    assert probe.area == "design_reasoning"
    assert probe.level == 3
    assert "app/calc.py" in probe.question
    assert "if number % 2 == 0:" in probe.question or "if number % 2 != 0:" in probe.question
    assert probe.question.endswith("?")
    assert "counterfactual" in probe.tags
    assert "test-kill" in probe.tags
    assert "why" in probe.tags
    assert probe.evidence and probe.evidence[0]["type"] == "code"
    assert probe.evidence[0]["path"] == "app/calc.py"
    identifiers = {word.lower() for group in probe.rubric for word in group}
    assert "is_even" in identifiers or "number" in identifiers
    assert identifiers & {"fail", "break", "error", "raise", "crash", "assert"}
    assert probe.follow_up and probe.follow_up.endswith("?")


def test_static_fallback_still_requires_a_test_reference(tmp_path):
    repo = _repo(tmp_path / "repo")
    # Rename the tested symbol and test so no source identifier is mentioned.
    text = TEST.replace("is_even", "unrelated_symbol").replace("test_even_number", "test_alpha")
    (tmp_path / "repo" / "tests" / "test_calc.py").write_text(text, encoding="utf-8")
    repo.files = [
        CodeFile("app/calc.py", SOURCE, SOURCE.splitlines(), "source", "python"),
        CodeFile("tests/test_calc.py", text, text.splitlines(), "test", "python"),
    ]
    repo._by_path = {item.path: item for item in repo.files}
    repo.head = "other"
    assert counterfactual.build_counterfactual_probes(repo, "Calc", run_tests=False) == []


def test_counterfactual_probes_run_against_a_real_candidate_repository(corpus, facts_for, tmp_path, monkeypatch):
    monkeypatch.setenv("INTERVIEW_CACHE_DIR", str(tmp_path / "cache"))
    repo = facts_for("candidate_01", "selfchat")
    probes = counterfactual.build_counterfactual_probes(
        repo, "selfchat", max_probes=2, run_tests=True, timeout=30, max_mutants=16
    )
    assert probes, "the real selfchat repository has tests and killed mutants"
    for probe in probes:
        assert probe.project == "selfchat"
        assert probe.evidence and probe.evidence[0]["repo"] == "selfchat"
        assert probe.question.endswith("?")
    assert any("test-kill" in probe.tags for probe in probes)
    assert any(probe.evidence[0]["type"] == "code" for probe in probes)


def test_the_key_detection_reads_common_test_output():
    output = "FAIL: test_even_number (tests.test_calc.TestCalc)\nFAILED tests/test_calc.py::test_clamp\n--- FAIL: TestScore\n"
    assert counterfactual._failing_tests(output) == ["test_even_number", "test_clamp", "TestScore"]
