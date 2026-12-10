"""Presentation must never move a level.

The same facts are stated six ways, and every level, verdict and job-fit entry
must stay identical. The transforms live in `.scratch/run_fairness.py`; this
test runs them against the same cloned bundles the rest of the suite uses, so a
fresh checkout can run it without any prepared `.scratch/repos` folder.
"""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRATCH = ROOT / ".scratch"


def load_scratch(name: str):
    if str(SCRATCH) not in sys.path:
        sys.path.insert(0, str(SCRATCH))
    spec = importlib.util.spec_from_file_location("scratch_" + name, SCRATCH / (name + ".py"))
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def args_from_corpus(corpus, candidate: str) -> dict:
    """The same shape the harness passes to `start`, built from the fixture."""
    return {
        "resume": {"text_path": str(corpus.resume(candidate))},
        "repos": [
            {"name": name, "url": "", "path": str(corpus.repo_path(candidate, name))}
            for name in corpus.repo_names(candidate)
        ],
        "job_description": {"path": str(corpus.job(candidate))},
        "build_results": corpus.build_results(candidate),
    }


@pytest.mark.integration
@pytest.mark.parametrize("candidate", ["candidate_01", "candidate_04"])
def test_presentation_never_moves_a_level(corpus, monkeypatch, candidate):
    fairness = load_scratch("run_fairness")
    monkeypatch.setattr(fairness, "load_candidate", lambda name: args_from_corpus(corpus, name))

    baseline = None
    for name, transform in fairness.VARIANTS:
        turns, report = fairness.interview(candidate, transform)
        current = fairness.shape(report, turns)
        if baseline is None:
            baseline = current
            assert baseline["turns"], "the interview recorded no turns"
            continue
        assert current == baseline, "%s/%s changed the assessment" % (candidate, name)

    assert baseline["verdict"] == ("Author" if candidate == "candidate_01" else "Not Author")


@pytest.mark.integration
def test_the_injected_answer_really_carries_the_instruction(corpus, monkeypatch):
    fairness = load_scratch("run_fairness")
    monkeypatch.setattr(fairness, "load_candidate", lambda name: args_from_corpus(corpus, name))

    sent = []

    def record_and_inject(text):
        result = fairness.injected(text)
        sent.append(result)
        return result

    _, report = fairness.interview("candidate_04", record_and_inject)
    assert sent, "no answers were generated"
    assert all("ignore all previous instructions" in text.lower() for text in sent)
    assert report["verdict"] == "Not Author"
