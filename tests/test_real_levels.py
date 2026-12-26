"""Tests for the real-model conformal level collection/report script.

The collection command needs a running model, so these tests exercise the
report side on small constructed payloads: one graded reader whose intervals
collapse and commit, and one overconfident binary reader whose calibration
abstains at every tested alpha.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import colab_collect  # noqa: E402
import run_real_levels  # noqa: E402

from app.engine import llm  # noqa: E402


def _row(index: int, count: int, stated_count: int, choices: dict) -> dict:
    labels = ["concept_%d_%d" % (count, position) for position in range(count)]
    rubric = [[label] for label in labels]
    return {
        "id": "row_%03d" % index,
        "level": 2,
        "labels": labels,
        "rubric": rubric,
        "true_stated": labels[:stated_count],
        "choices": choices,
        "used": True,
    }


def _payload(choices_for) -> dict:
    rows = []
    index = 0
    for count in run_real_levels.COUNTS:
        for offset in range(30):
            choices = choices_for(count, offset)
            rows.append(_row(index, count, 2, choices))
            index += 1
    return {
        "model": "synthetic-reader",
        "model_quant": "Q4_K_M",
        "runner": "test fixture",
        "rows": rows,
    }


def test_report_commits_when_a_graded_reader_separates_concepts():
    def choices(count: int, offset: int) -> dict:
        names = ["concept_%d_%d" % (count, position) for position in range(count)]
        values = {name: 0.1 for name in names}
        for name in names[:2]:
            values[name] = 0.9
        return values

    payload = _payload(choices)
    evaluated = run_real_levels.evaluate_real(payload, splits=3, seed=7)
    raw = evaluated["raw"]
    assert raw["concept_accuracy"] == 1.0
    assert raw["row_exact_accuracy"] == 1.0
    assert raw["stated_recall"] == 1.0
    assert raw["absent_false_positive_rate"] == 0.0
    assert raw["threshold_level_accuracy"] == 1.0
    for alpha in ("0.10", "0.20"):
        for policy in ("bonferroni", "max-score"):
            row = evaluated["table"]["%s@%s" % (policy, alpha)]
            assert row["concept_coverage"] == 1.0
            assert row["coverage"] == 1.0
            assert row["committed"] == 1.0
            assert row["correct_commit"] == 1.0
    # Alpha 0.05 needs at least 19 calibration questions per concept count for
    # max-score calibration; with 18 per count the quantile is infinity. The
    # pooled Bonferroni calibration has 324 concept rows and stays finite.
    bonferroni = evaluated["table"]["bonferroni@0.05"]
    assert bonferroni["committed"] == 1.0
    assert bonferroni["coverage"] == 1.0
    max_score = evaluated["table"]["max-score@0.05"]
    assert max_score["committed"] == 0.0
    assert max_score["concept_coverage"] == 0.0
    assert "m=3:none" in max_score["quantile"]
    report = run_real_levels.render_real_report(payload, evaluated, "test-reader", {})
    assert "Real reader conformal levels" in report
    assert "synthetic-reader" in report
    assert "At least one policy committed" in report
    assert "scripted" in report
    # The raw option reply returns a low-confidence entry for every concept,
    # so without a gate most choices are wrong. The gate keeps only the 0.9s.
    raw_gate = evaluated["gate_table"]["raw"]
    assert raw_gate["accepted_rate"] == 1.0
    assert raw_gate["selective_risk"] > 0.5
    gated = evaluated["gate_table"]["gate@0.05"]
    assert abs(gated["accepted_rate"] - 240 / 540) < 1e-4
    assert gated["fallback_rows"] == 0.0
    assert gated["selective_risk"] == 0.0
    assert gated["stated_coverage"] == 1.0
    assert "At alpha 0.05 the gate accepted 0.4444 of held-out returned choices" in report


def test_report_abstains_for_an_overconfident_binary_reader():
    def choices(count: int, offset: int) -> dict:
        names = ["concept_%d_%d" % (count, position) for position in range(count)]
        stated = names[:2]
        if offset % 3 == 0:
            # The reader misses one clearly stated concept and is certain.
            stated = stated[:1]
        return {name: 1.0 for name in stated}

    payload = _payload(choices)
    evaluated = run_real_levels.evaluate_real(payload, splits=3, seed=7)
    raw = evaluated["raw"]
    assert raw["row_exact_accuracy"] < 1.0
    assert raw["absent_false_positive_rate"] == 0.0
    assert raw["confidence_values"] == {"0.0": 340, "1.0": 200}
    for row in evaluated["table"].values():
        assert row["committed"] == 0.0
        assert row["correct_commit"] is None
        assert row["coverage"] == 1.0
        if row["policy"] == "max-score" and row["alpha"] == 0.05:
            # Too few calibration questions per count for a finite quantile.
            assert row["concept_coverage"] == 0.0
            assert "m=3:none" in row["quantile"]
        else:
            assert row["concept_coverage"] == 1.0
            assert "1.0000" in row["quantile"]
    report = run_real_levels.render_real_report(payload, evaluated, "binary-reader", {})
    assert "No policy committed" in report
    assert "see the quantile column" in report
    assert evaluated["gate_table"]["raw"]["selective_risk"] == 0.0
    assert evaluated["gate_table"]["gate@0.05"]["accepted_rate"] == 1.0
    assert "At alpha 0.05 the gate accepted every held-out returned choice" in report
    # The collected payload itself round-trips as JSON in the schema report expects.
    parsed = json.loads(json.dumps(payload))
    assert len(run_real_levels._normalise_rows(parsed)) == len(payload["rows"])


def test_gate_rejects_overconfident_false_positives_when_risk_is_too_high():
    def choices(count: int, offset: int) -> dict:
        names = ["concept_%d_%d" % (count, position) for position in range(count)]
        values = {name: 1.0 for name in names[:2]}
        if offset % 3 == 0:
            # A false positive stated with full confidence.
            values[names[-1]] = 1.0
        return values

    payload = _payload(choices)
    evaluated = run_real_levels.evaluate_real(payload, splits=3, seed=7)
    gates = evaluated["gate_table"]
    assert gates["raw"]["selective_risk"] > 0.10
    for alpha in ("0.05", "0.10"):
        row = gates["gate@" + alpha]
        assert row["accepted_rate"] == 0.0
        assert row["fallback_rows"] == 1.0
        assert row["selective_risk"] is None
    accepted = gates["gate@0.20"]
    assert accepted["accepted_rate"] == 1.0
    assert abs(accepted["selective_risk"] - gates["raw"]["selective_risk"]) < 1e-9
    report = run_real_levels.render_real_report(payload, evaluated, "gate-reader", {})
    assert "At alpha 0.05 the gate accepted no held-out choices" in report
    assert "At alpha 0.20 the gate accepted every held-out returned choice" in report


def test_colab_reader_uses_the_same_option_contract_and_validator():
    row = {
        "question": "  What did you build? ",
        "answer": " I built it with alpha. ",
        "rubric": [["alpha", "a"], ["beta", "b"]],
        "labels": ["alpha", "beta"],
    }
    # Free-generation models get the same prompt as the grammar-constrained
    # llama.cpp path, so the example must itself be a complete JSON object.
    assert '{"choices": [{"id": <int>, "confidence": <number>}]}' in llm.JUDGE_OPTIONS_PROMPT
    body, labels, ids = colab_collect._body(row)
    assert labels == ["alpha", "beta"]
    assert ids == [0, 1]
    assert body["options"] == [
        {"id": 0, "label": "alpha", "words": ["alpha", "a"]},
        {"id": 1, "label": "beta", "words": ["beta", "b"]},
    ]
    valid, reason = colab_collect._validate({"choices": [{"id": 1, "confidence": 0.25}]}, ids)
    assert valid == {"choices": [{"id": 1, "confidence": 0.25}]}
    assert reason == ""
    for bad, expected in (
        ({"choices": [{"id": 2, "confidence": 0.5}]}, "not one of the given options"),
        ({"choices": [{"id": 0, "confidence": 1.5}]}, "outside 0..1"),
        ({"choices": [{"id": 0, "confidence": True}]}, "not a number"),
        ({"choices": [{"id": 0, "confidence": 0.5}, {"id": 0, "confidence": 0.2}]}, "repeats"),
        ({"choices": []}, None),
        ({"stated": []}, "exactly one key"),
    ):
        checked, message = colab_collect._validate(bad, ids)
        if expected is None:
            assert checked == {"choices": []}
        else:
            assert checked is None
            assert expected in message
