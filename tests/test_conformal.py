"""Conformal abstention and the candidate-constrained reader.

Two layers are tested. First the conformal math: the split-conformal quantile,
prediction sets, and the risk gate with its finite-sample correction. Then the
reader task in ``llm.judge_answer_options``: the model may only return option
ids and confidences, bad ids or confidences are rejected, and a fitted gate can
drop low-confidence choices or abstain back to the deterministic keyword path.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from app.copilot import Interviewer
from app.engine import llm
from app.engine.conformal import (
    JOINT_LEVEL_METHOD,
    LEVEL_METHOD,
    ConformalGate,
    ConformalLevelCalibration,
    concept_states,
    conformal_quantile,
    fit_gate,
    fit_joint_level_calibration,
    fit_level_calibration,
    level_bounds,
    level_for_hits,
    load_gate,
    load_level_calibration,
    prediction_set,
)

ROOT = Path(__file__).resolve().parents[1]
FAKE = ROOT / "tests" / "fakes" / "model.py"

RUBRIC = (("snapshot", "backup", "save"), ("cache", "memory"), ("because", "why"))
ANSWER = "It copies the table into RAM every second since a crash loses nothing."


def config(tmp_path, enabled=True):
    command = '"%s" "%s"' % (sys.executable, FAKE) if enabled else None
    return llm.Config(command=command, timeout=10.0, cache_dir=str(tmp_path / "cache"))


def use_model(monkeypatch, tmp_path, **modes):
    monkeypatch.setenv("INTERVIEW_MODEL_CMD", '"%s" "%s"' % (sys.executable, FAKE))
    monkeypatch.setenv("INTERVIEW_CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.setenv("FAKE_MODE", "words")
    for key, value in modes.items():
        monkeypatch.setenv(key, value)


# ----------------------------------------------------------------- quantiles
def test_conformal_quantile_uses_the_finite_sample_rank():
    values = [1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0, 9.0, 10.0]
    # rank = ceil((10 + 1) * (1 - alpha))
    assert conformal_quantile(values, 0.2) == 9.0
    assert conformal_quantile(values, 0.5) == 6.0
    # 0.05 needs rank 11 on 10 points, which is +infinity.
    assert conformal_quantile(values, 0.05) is None
    assert conformal_quantile([], 0.1) is None
    with pytest.raises(ValueError):
        conformal_quantile(values, 1.2)


def test_prediction_sets_shrink_as_the_quantile_gets_tighter():
    probabilities = [0.8, 0.15, 0.05]
    assert prediction_set(probabilities, None) == [0, 1, 2]
    assert prediction_set(probabilities, 0.9) == [0, 1]
    assert prediction_set(probabilities, 0.3) == [0]
    assert prediction_set(probabilities, 0.05) == []


# ---------------------------------------------------------------------- gate
def test_the_gate_accepts_nothing_when_no_threshold_meets_the_risk_target():
    gate = fit_gate([0.9, 0.95, 0.6, 0.55], [0, 0, 1, 1], alpha=0.1)
    assert gate.accepted == 0
    assert gate.threshold > 1.0
    assert not gate.accept(0.99)
    assert gate.to_dict()["acceptance"] == 0.0


def test_the_gate_uses_the_plus_one_correction():
    perfect = [0.9] * 20
    zero_errors = [0] * 20
    gate = fit_gate(perfect, zero_errors, alpha=0.05)
    assert gate.accepted == 20
    assert gate.threshold == 0.9
    assert gate.errors == 0
    # (1 + 1) / (20 + 1) = 0.095 > 0.05, so one high-confidence error blocks acceptance.
    one_error = [1] + [0] * 19
    strict = fit_gate(perfect, one_error, alpha=0.05)
    assert strict.accepted == 0
    relaxed = fit_gate(perfect, one_error, alpha=0.10)
    assert relaxed.accepted == 20
    assert relaxed.errors == 1


def test_the_gate_drops_a_low_confidence_error_by_raising_its_threshold():
    confidences = [0.9] * 5 + [0.4] * 5
    losses = [0] * 5 + [1] * 5
    gate = fit_gate(confidences, losses, alpha=0.2)
    assert gate.threshold == 0.9
    assert gate.accepted == 5
    assert gate.errors == 0
    assert gate.acceptance == 0.5
    assert gate.accept(0.9) and not gate.accept(0.4)
    payload = gate.to_dict()
    assert payload["empirical_risk"] == 0.0
    assert payload["method"] == "conformal-risk"


def test_the_gate_validates_its_inputs():
    with pytest.raises(ValueError):
        fit_gate([0.9], [0, 1], alpha=0.1)
    with pytest.raises(ValueError):
        fit_gate([0.9], [0], alpha=0.0)
    empty = fit_gate([], [], alpha=0.1)
    assert empty.accepted == 0 and empty.threshold > 1.0
    with pytest.raises(ValueError):
        ConformalGate.from_dict({"alpha": 2, "threshold": 0.5})
    with pytest.raises(ValueError):
        ConformalGate.from_dict({"alpha": 0.1, "threshold": 5.0})


def test_the_gate_round_trips_through_json_and_the_environment(tmp_path, monkeypatch):
    gate = fit_gate([0.9] * 20, [0] * 20, alpha=0.05)
    path = tmp_path / "gate.json"
    gate.save(str(path))
    loaded = ConformalGate.load(str(path))
    assert loaded == gate
    assert load_gate(str(path)) == gate

    monkeypatch.setenv("INTERVIEW_CONFORMAL_GATE", str(path))
    assert load_gate() == gate
    monkeypatch.setenv("INTERVIEW_CONFORMAL_GATE", str(tmp_path / "missing.json"))
    assert load_gate() is None
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps({"alpha": 0.1}), encoding="utf-8")
    monkeypatch.setenv("INTERVIEW_CONFORMAL_GATE", str(bad))
    assert load_gate() is None


# ------------------------------------------------------------ options reader
def test_the_options_reader_only_returns_ids_from_the_candidate_set(tmp_path):
    result = llm.judge_answer_options("How does it work?", ANSWER, RUBRIC, config(tmp_path))
    assert result.used, result.status
    assert result.payload["stated"] == ["snapshot", "cache", "because"]
    assert [choice["label"] for choice in result.payload["choices"]] == ["snapshot", "cache", "because"]
    assert all(choice["accepted"] for choice in result.payload["choices"])
    assert result.payload["abstained"] == []
    assert result.payload["gate"] is None


def test_the_options_reader_reports_nothing_stated_when_no_option_matches(tmp_path):
    result = llm.judge_answer_options("How?", "I prefer to talk about something else entirely.", RUBRIC, config(tmp_path))
    assert result.used
    assert result.payload["stated"] == []
    assert result.payload["choices"] == []


def test_without_a_model_the_options_reader_is_disabled(tmp_path):
    result = llm.judge_answer_options("How?", ANSWER, RUBRIC, config(tmp_path, enabled=False))
    assert not result.used
    assert result.status.startswith("disabled")


@pytest.mark.parametrize(
    "mode, phrase",
    [
        ("bad_id", "not one of the given options"),
        ("bad_confidence", "outside 0..1"),
        ("wrong_shape", 'exactly one key, "choices"'),
    ],
)
def test_a_malformed_options_reply_is_discarded_and_not_cached(tmp_path, monkeypatch, mode, phrase):
    monkeypatch.setenv("FAKE_OPTIONS_MODE", mode)
    result = llm.judge_answer_options("How?", ANSWER, RUBRIC, config(tmp_path))
    assert not result.used
    assert phrase in result.status, result.status
    assert not list((tmp_path / "cache").rglob("*.json"))


def test_a_fitted_gate_can_drop_low_confidence_choices(tmp_path, monkeypatch):
    monkeypatch.setenv("FAKE_OPTIONS_MODE", "unsure")
    gate = ConformalGate(alpha=0.1, threshold=0.5, accepted=20, total=20, errors=0)
    result = llm.judge_answer_options("How?", ANSWER, RUBRIC, config(tmp_path), gate=gate)
    assert not result.used
    assert result.status.startswith("deterministic (conformal gate abstained on every choice")
    assert "accepted 0, abstained 3" in result.status


def test_a_gate_at_the_confidence_keeps_the_choices(tmp_path, monkeypatch):
    monkeypatch.setenv("FAKE_OPTIONS_MODE", "unsure")
    gate = ConformalGate(alpha=0.1, threshold=0.35, accepted=20, total=20, errors=0)
    result = llm.judge_answer_options("How?", ANSWER, RUBRIC, config(tmp_path), gate=gate)
    assert result.used, result.status
    assert result.payload["stated"] == ["snapshot", "cache", "because"]
    assert "accepted 3, abstained 0" in result.status
    assert result.payload["gate"]["threshold"] == 0.35


def test_the_options_reader_cache_is_content_addressed(tmp_path, monkeypatch):
    counter = tmp_path / "calls.txt"
    monkeypatch.setenv("FAKE_COUNTER", str(counter))
    first = llm.judge_answer_options("How?", ANSWER, RUBRIC, config(tmp_path))
    second = llm.judge_answer_options("How?", ANSWER, RUBRIC, config(tmp_path))
    assert first.used and second.used
    assert second.status == "cached"
    lines = counter.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1


@pytest.mark.integration
def test_the_grounded_reader_runs_inside_a_real_interview(corpus, monkeypatch, tmp_path):
    gate = ConformalGate(alpha=0.1, threshold=0.5, accepted=20, total=20, errors=0)
    gate_path = tmp_path / "gate.json"
    gate.save(str(gate_path))
    use_model(monkeypatch, tmp_path)
    monkeypatch.setenv("INTERVIEW_GROUNDED_READER", "1")
    monkeypatch.setenv("INTERVIEW_CONFORMAL_GATE", str(gate_path))

    def build_args():
        return {
            "resume": {"text_path": str(corpus.resume("candidate_01"))},
            "repos": [
                {"name": name, "url": "", "path": str(corpus.repo_path("candidate_01", name))}
                for name in corpus.repo_names("candidate_01")
            ],
            "job_description": {"path": str(corpus.job("candidate_01"))},
            "build_results": corpus.build_results("candidate_01"),
        }

    def answers(question, interviewer):
        probe = interviewer.last_suggested
        labels = [group[0] for group in probe.rubric if group and group[0]] if probe else []
        if len(labels) >= 2:
            return "I wrote %s and built %s first because the storage was slow." % (labels[0], labels[1])
        return "I wrote it and built it first because the storage was slow."

    interviewer = Interviewer()
    args = build_args()
    brief = interviewer.start(args["resume"], args["repos"], args["job_description"], args["build_results"], "copilot")
    assert brief["methods"]["grounded_reader"]["enabled"] is True
    for _ in range(5):
        suggestion = interviewer.suggest()
        if not suggestion.get("question"):
            break
        interviewer.asked(suggestion["question"])
        interviewer.record(answers(suggestion["question"], interviewer))
    report = interviewer.report()
    assert report["methods"]["grounded_reader"]["gate"]["threshold"] == 0.5
    assert interviewer.grounded_statuses
    assert report["methods"]["grounded_reader"]["statuses"] == interviewer.grounded_statuses
    assert all("accepted" in status and "abstained" in status for status in interviewer.grounded_statuses)
    assert any(turn.judged == "model" for turn in interviewer.turns)

    # Now an unreachable gate: every call must abstain to the keyword path.
    strict = ConformalGate(alpha=0.1, threshold=0.999, accepted=1, total=1, errors=0)
    strict.save(str(gate_path))
    monkeypatch.setenv("INTERVIEW_CACHE_DIR", str(tmp_path / "cache2"))
    fallback = Interviewer()
    args = build_args()
    fallback.start(args["resume"], args["repos"], args["job_description"], args["build_results"], "copilot")
    suggestion = fallback.suggest()
    fallback.asked(suggestion["question"])
    probe = fallback.last_suggested
    labels = [group[0] for group in probe.rubric if group and group[0]] if probe else []
    answer = "I worked on %s every day because it mattered." % " and ".join(labels) if labels else "I worked on it because it mattered."
    fallback.record(answer)
    assert fallback.grounded_statuses
    assert fallback.grounded_statuses[0].startswith("deterministic (conformal gate abstained")
    assert fallback.turns[0].judged != "model"


# ------------------------------------------------------- conformal level sets
def test_fit_level_calibration_uses_the_split_conformal_quantile():
    scores = [0.05 * index for index in range(1, 21)]
    calibration = fit_level_calibration(scores, alpha=0.2)
    assert calibration.alpha == 0.2
    assert calibration.calibration == 20
    assert calibration.quantile == conformal_quantile(scores, 0.2)
    tight = fit_level_calibration(scores, alpha=0.01)
    assert tight.quantile is None
    empty = fit_level_calibration([], alpha=0.1)
    assert empty.quantile is None and empty.calibration == 0
    with pytest.raises(ValueError):
        fit_level_calibration(scores, alpha=1.0)
    # A simultaneous level guarantee over several concepts uses the
    # Bonferroni split alpha / max_concepts.
    joint = fit_level_calibration(scores, alpha=0.2, max_concepts=3)
    assert joint.max_concepts == 3
    assert joint.quantile == conformal_quantile(scores, 0.2 / 3)
    with pytest.raises(ValueError):
        fit_level_calibration(scores, alpha=0.2, max_concepts=0)


def test_fit_joint_level_calibration_gives_a_quantile_per_concept_count():
    rows = [
        [0.01 * index + 0.002 * offset for offset in range(count)]
        for count in (2, 3)
        for index in range(1, 31)
    ]
    fitted = fit_joint_level_calibration(rows, alpha=0.2)
    assert fitted.method == JOINT_LEVEL_METHOD
    assert fitted.calibration == 60
    assert fitted.quantile is None
    assert fitted.max_concepts == 3
    for count in (2, 3):
        maxima = [max(row) for row in rows if len(row) == count]
        assert fitted.quantiles[count] == conformal_quantile(maxima, 0.2)
        assert fitted.quantile_for(count) == fitted.quantiles[count]
    # An unseen concept count has no quantile, so a live question abstains.
    assert fitted.quantile_for(4) is None
    # Too few calibration questions for the requested alpha -> no finite quantile.
    sparse = fit_joint_level_calibration([[0.1, 0.2], [0.2, 0.3]], alpha=0.05)
    assert sparse.quantile_for(2) is None
    # Empty calibration abstains for every count.
    empty = fit_joint_level_calibration([], alpha=0.1)
    assert empty.quantiles == {} and empty.quantile_for(2) is None
    with pytest.raises(ValueError):
        fit_joint_level_calibration(rows, alpha=0.0)
    with pytest.raises(ValueError):
        fit_joint_level_calibration([[0.1], []], alpha=0.1)
    with pytest.raises(ValueError):
        fit_joint_level_calibration([[0.1, 0.2]], alpha=0.1, max_concepts=1)
    with pytest.raises(ValueError):
        fit_joint_level_calibration("not rows", alpha=0.1)


def test_level_calibration_quantile_for_covers_legacy_and_joint_files(tmp_path, monkeypatch):
    legacy = ConformalLevelCalibration(alpha=0.1, quantile=0.2, calibration=50, max_concepts=2)
    assert legacy.quantile_for(1) == 0.2
    assert legacy.quantile_for(2) == 0.2
    assert legacy.quantile_for(3) is None
    uncapped = ConformalLevelCalibration(alpha=0.1, quantile=0.2, calibration=50)
    assert uncapped.quantile_for(9) == 0.2
    rows = [[0.1, 0.2], [0.2, 0.3], [0.05, 0.15], [0.1, 0.25], [0.05, 0.1]]
    joint = fit_joint_level_calibration(rows, alpha=0.2)
    assert joint.quantiles == {2: 0.3}
    path = tmp_path / "joint.json"
    joint.save(str(path))
    loaded = ConformalLevelCalibration.load(str(path))
    assert loaded == joint
    assert loaded.to_dict() == {
        "method": JOINT_LEVEL_METHOD,
        "alpha": 0.2,
        "quantile": None,
        "calibration": 5,
        "max_concepts": 2,
        "quantiles": {"2": 0.3},
    }
    monkeypatch.setenv("INTERVIEW_CONFORMAL_LEVELS", str(path))
    assert load_level_calibration() == joint
    with pytest.raises(ValueError):
        ConformalLevelCalibration.from_dict({"alpha": 0.1, "quantile": 0.2, "quantiles": {"x": 0.2}})
    with pytest.raises(ValueError):
        ConformalLevelCalibration.from_dict({"alpha": 0.1, "quantile": 0.2, "quantiles": {"0": 0.2}})
    with pytest.raises(ValueError):
        ConformalLevelCalibration.from_dict({"alpha": 0.1, "quantile": 0.2, "quantiles": {"2": 3.0}})
    with pytest.raises(ValueError):
        ConformalLevelCalibration.from_dict({"alpha": 0.1, "quantile": 0.2, "quantiles": [0.2]})


def test_level_calibration_round_trips_through_json_and_the_environment(tmp_path, monkeypatch):
    calibration = ConformalLevelCalibration(alpha=0.1, quantile=0.2, calibration=50)
    path = tmp_path / "levels.json"
    calibration.save(str(path))
    loaded = ConformalLevelCalibration.load(str(path))
    assert loaded == calibration
    assert loaded.to_dict() == {
        "method": LEVEL_METHOD,
        "alpha": 0.1,
        "quantile": 0.2,
        "calibration": 50,
        "max_concepts": 0,
    }
    assert load_level_calibration(str(path)) == calibration
    monkeypatch.setenv("INTERVIEW_CONFORMAL_LEVELS", str(path))
    assert load_level_calibration() == calibration
    monkeypatch.setenv("INTERVIEW_CONFORMAL_LEVELS", str(tmp_path / "missing.json"))
    assert load_level_calibration() is None
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps({"alpha": 2, "quantile": 0.2}), encoding="utf-8")
    monkeypatch.setenv("INTERVIEW_CONFORMAL_LEVELS", str(bad))
    assert load_level_calibration() is None
    with pytest.raises(ValueError):
        ConformalLevelCalibration.from_dict({"alpha": 0.1, "quantile": 3.0})


def test_concept_states_build_a_prediction_set_for_each_concept():
    confidences = {"snapshot": 0.9, "cache": 0.1, "because": 0.5}
    states = concept_states(confidences, ["snapshot", "cache", "because"], 0.2)
    assert states == {"snapshot": "present", "cache": "absent", "because": "ambiguous"}
    # Missing concepts have confidence 0 and are read as absent when q >= 0.
    assert concept_states({"snapshot": 0.9}, ["snapshot", "cache"], 0.2) == {
        "snapshot": "present",
        "cache": "absent",
    }
    # With a quantile of 0.5 or more both states are inside the prediction set.
    assert concept_states({"snapshot": 0.5}, ["snapshot"], 0.6) == {"snapshot": "ambiguous"}
    # No finite quantile abstains on every concept.
    assert concept_states({"snapshot": 0.99}, ["snapshot"], None) == {"snapshot": "ambiguous"}


def test_level_bounds_use_min_hits_and_partial_credit_like_the_scorer():
    labels = ["a", "b", "c"]
    # Two of three present and none ambiguous: the interval collapses to 3.
    assert level_bounds(3, labels, {"a", "b"}, set()) == (3, 3)
    # One present, one ambiguous, one absent: partial credit gives [2, 3].
    assert level_bounds(3, labels, {"a"}, {"b"}) == (2, 3)
    # All ambiguous spans from no level to the full level.
    assert level_bounds(3, labels, set(), {"a", "b", "c"}) == (None, 3)
    # Partial coverage alone commits to probe level minus one.
    assert level_bounds(3, labels, {"a"}, set()) == (2, 2)
    # Coverage 0.5 with one hit fails RUBRIC_MIN_HITS on a two-point probe.
    assert level_for_hits(2, 2, 1) == 1
    assert level_bounds(2, ["a", "b"], {"a"}, set()) == (1, 1)
    assert level_bounds(2, ["a", "b"], {"a", "b"}, set()) == (2, 2)
    # Below partial coverage with no ambiguity means no level was reached.
    assert level_bounds(3, labels, set(), set()) == (None, None)
    assert level_for_hits(3, 0, 0) is None


def test_a_calibrated_level_interval_commits_only_when_the_bounds_agree(tmp_path):
    calibration = ConformalLevelCalibration(alpha=0.1, quantile=0.2, calibration=50)
    spec = {"level": 3, "group_labels": ["snapshot", "cache", "because"]}
    result = llm.judge_answer_options(
        "How does it work?",
        ANSWER,
        RUBRIC,
        config(tmp_path),
        level_calibration=calibration,
        level_spec=spec,
    )
    assert result.used, result.status
    assert result.payload["stated"] == ["snapshot", "cache", "because"]
    assert result.payload["absent"] == []
    assert result.payload["ambiguous"] == []
    assert result.payload["level_interval"] == {
        "lower": 3,
        "upper": 3,
        "committed": True,
        "alpha": 0.1,
        "quantile": 0.2,
        "calibration": 50,
        "method": LEVEL_METHOD,
    }
    assert [choice["state"] for choice in result.payload["choices"]] == ["present", "present", "present"]
    assert "conformal levels alpha=0.10 quantile=0.2000, interval [3, 3]" in result.status

    # One missing concept at confidence 0 is safely absent, not ambiguous.
    partial = llm.judge_answer_options(
        "How does it work?",
        "It copies the table into RAM every second.",
        RUBRIC,
        config(tmp_path / "partial"),
        level_calibration=calibration,
        level_spec=spec,
    )
    assert partial.used, partial.status
    assert partial.payload["stated"] == ["snapshot", "cache"]
    assert partial.payload["absent"] == ["because"]
    assert partial.payload["level_interval"]["lower"] == 3
    assert partial.payload["level_interval"]["upper"] == 3


def test_a_max_score_level_calibration_uses_the_quantile_for_its_concept_count(tmp_path):
    spec = {"level": 3, "group_labels": ["snapshot", "cache", "because"]}
    joint = ConformalLevelCalibration(
        alpha=0.1,
        quantile=None,
        calibration=60,
        method=JOINT_LEVEL_METHOD,
        max_concepts=4,
        quantiles={2: 0.3, 3: 0.2, 4: 0.25},
    )
    result = llm.judge_answer_options(
        "How does it work?",
        ANSWER,
        RUBRIC,
        config(tmp_path),
        level_calibration=joint,
        level_spec=spec,
    )
    assert result.used, result.status
    assert result.payload["stated"] == ["snapshot", "cache", "because"]
    assert result.payload["level_interval"]["quantile"] == 0.2
    assert result.payload["level_interval"]["method"] == JOINT_LEVEL_METHOD
    assert "conformal levels alpha=0.10 quantile=0.2000, interval [3, 3]" in result.status

    # A concept count with no calibrated quantile abstains before any model call.
    missing = ConformalLevelCalibration(
        alpha=0.1,
        quantile=None,
        calibration=60,
        method=JOINT_LEVEL_METHOD,
        max_concepts=4,
        quantiles={2: 0.3, 4: 0.25},
    )
    skipped = llm.judge_answer_options(
        "How does it work?",
        ANSWER,
        RUBRIC,
        config(tmp_path / "missing"),
        level_calibration=missing,
        level_spec=spec,
    )
    assert not skipped.used
    assert "has no quantile for 3 concept(s); calibrated counts 2, 4" in skipped.status

    # A calibrated count whose quantile is infinite (too few calibration
    # questions) also abstains before any model call.
    infinite = ConformalLevelCalibration(
        alpha=0.1,
        quantile=None,
        calibration=2,
        method=JOINT_LEVEL_METHOD,
        max_concepts=3,
        quantiles={3: None},
    )
    skipped = llm.judge_answer_options(
        "How does it work?",
        ANSWER,
        RUBRIC,
        config(tmp_path / "infinite"),
        level_calibration=infinite,
        level_spec=spec,
    )
    assert not skipped.used
    assert "has no finite quantile for 3 concept(s)" in skipped.status


def test_a_question_with_more_concepts_than_the_calibration_covers_abstains(tmp_path):
    calibration = ConformalLevelCalibration(alpha=0.1, quantile=0.2, calibration=50, max_concepts=2)
    spec = {"level": 3, "group_labels": ["snapshot", "cache", "because"]}
    result = llm.judge_answer_options(
        "How does it work?",
        ANSWER,
        RUBRIC,
        config(tmp_path),
        level_calibration=calibration,
        level_spec=spec,
    )
    assert not result.used
    assert "covers at most 2 concept(s) but this question has 3" in result.status
    # With enough coverage the same question commits.
    allowed = ConformalLevelCalibration(alpha=0.1, quantile=0.2, calibration=50, max_concepts=3)
    committed = llm.judge_answer_options(
        "How does it work?",
        ANSWER,
        RUBRIC,
        config(tmp_path / "ok"),
        level_calibration=allowed,
        level_spec=spec,
    )
    assert committed.used, committed.status
    assert committed.payload["level_interval"]["committed"] is True


@pytest.mark.parametrize(
    "quantile, mode, fragment",
    [
        (0.2, "unsure", "interval [none, 3]"),
        (None, "semantic", "quantile=inf"),
    ],
)
def test_an_uncertain_or_uncalibrated_reader_abstains_to_keywords(tmp_path, monkeypatch, quantile, mode, fragment):
    monkeypatch.setenv("FAKE_OPTIONS_MODE", mode)
    calibration = ConformalLevelCalibration(alpha=0.1, quantile=quantile, calibration=50)
    spec = {"level": 3, "group_labels": ["snapshot", "cache", "because"]}
    result = llm.judge_answer_options(
        "How does it work?",
        ANSWER,
        RUBRIC,
        config(tmp_path),
        level_calibration=calibration,
        level_spec=spec,
    )
    assert not result.used
    assert result.status.startswith("deterministic (conformal level interval did not collapse;")
    assert fragment in result.status
    assert "present 0" in result.status


@pytest.mark.integration
def test_conformal_level_intervals_run_inside_a_real_interview(corpus, monkeypatch, tmp_path):
    calibration = ConformalLevelCalibration(alpha=0.1, quantile=0.2, calibration=50)
    levels_path = tmp_path / "levels.json"
    calibration.save(str(levels_path))
    use_model(monkeypatch, tmp_path)
    monkeypatch.setenv("INTERVIEW_GROUNDED_READER", "1")
    monkeypatch.setenv("INTERVIEW_CONFORMAL_LEVELS", str(levels_path))
    monkeypatch.delenv("INTERVIEW_CONFORMAL_GATE", raising=False)

    def build_args():
        return {
            "resume": {"text_path": str(corpus.resume("candidate_01"))},
            "repos": [
                {"name": name, "url": "", "path": str(corpus.repo_path("candidate_01", name))}
                for name in corpus.repo_names("candidate_01")
            ],
            "job_description": {"path": str(corpus.job("candidate_01"))},
            "build_results": corpus.build_results("candidate_01"),
        }

    def answer_for(interviewer):
        probe = interviewer.last_suggested
        labels = [group[0] for group in probe.rubric if group and group[0]] if probe else []
        if len(labels) >= 2:
            return "I wrote %s and built %s first because the storage was slow." % (labels[0], labels[1])
        return "I wrote it and built it first because the storage was slow."

    interviewer = Interviewer()
    args = build_args()
    brief = interviewer.start(args["resume"], args["repos"], args["job_description"], args["build_results"], "copilot")
    grounded = brief["methods"]["grounded_reader"]
    assert grounded["enabled"] is True
    assert grounded["level_calibration"]["quantile"] == 0.2
    suggestion = interviewer.suggest()
    interviewer.asked(suggestion["question"])
    recorded = interviewer.record(answer_for(interviewer))
    assert "reader" in recorded
    assert "conformal levels alpha=0.10 quantile=0.2000, interval [" in recorded["reader"]
    assert "committed" not in recorded["reader"] or recorded["reader"].startswith("model")
    assert interviewer.grounded_statuses[-1] == recorded["reader"]
    report = interviewer.report()
    assert report["methods"]["grounded_reader"]["level_calibration"]["alpha"] == 0.1
    assert report["methods"]["grounded_reader"]["statuses"] == interviewer.grounded_statuses

    # An unsure reader cannot collapse the interval, so the keyword path scores.
    monkeypatch.setenv("FAKE_OPTIONS_MODE", "unsure")
    monkeypatch.setenv("INTERVIEW_CACHE_DIR", str(tmp_path / "cache2"))
    fallback = Interviewer()
    args = build_args()
    fallback.start(args["resume"], args["repos"], args["job_description"], args["build_results"], "copilot")
    suggestion = fallback.suggest()
    fallback.asked(suggestion["question"])
    recorded = fallback.record(answer_for(fallback))
    assert "reader" in recorded
    assert fallback.grounded_statuses[-1].startswith("deterministic (conformal level interval did not collapse;")
    assert "level interval did not collapse" in recorded["reader"]
    assert fallback.turns[0].judged != "model"
