"""Calibration provenance, gate export and the natural-answer benchmark."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import eval_natural  # noqa: E402
import run_real_levels  # noqa: E402

from app.engine import conformal, llm  # noqa: E402


def test_gate_and_level_calibration_round_trip_provenance(tmp_path):
    provenance = {
        "version": 1,
        "model": "test-reader",
        "quant": "Q4",
        "prompt_hash": "abc123",
        "alpha": 0.1,
        "declared_coverage": 0.9,
    }
    gate = conformal.ConformalGate(
        alpha=0.1,
        threshold=0.5,
        accepted=10,
        total=20,
        errors=1,
        provenance=provenance,
    )
    gate_path = tmp_path / "gate.json"
    gate.save(str(gate_path))
    loaded = conformal.ConformalGate.load(str(gate_path))
    assert loaded == gate
    assert loaded.to_dict()["provenance"]["prompt_hash"] == "abc123"
    levels = conformal.ConformalLevelCalibration(
        alpha=0.1,
        quantile=0.2,
        calibration=50,
        max_concepts=4,
        quantiles={3: 0.2, 4: 0.3},
        provenance=provenance,
    )
    levels_path = tmp_path / "levels.json"
    levels.save(str(levels_path))
    loaded_levels = conformal.ConformalLevelCalibration.load(str(levels_path))
    assert loaded_levels == levels
    assert loaded_levels.to_dict()["provenance"]["model"] == "test-reader"


def test_provenance_warnings_detect_model_and_prompt_mismatch():
    gate = conformal.ConformalGate(
        alpha=0.1,
        threshold=0.5,
        accepted=1,
        total=1,
        errors=0,
        provenance={
            "model": "Qwen2.5-1.5B-Instruct",
            "quant": "Q4_K_M",
            "prompt_hash": "aaaa1111",
        },
    )
    assert conformal.provenance_mismatches(gate, "Qwen2.5-1.5B-Instruct", "Q4_K_M", "aaaa1111") == []
    warnings = conformal.provenance_mismatches(gate, "Qwen2.5-7B-Instruct", "4-bit", "bbbb2222")
    text = " ".join(warnings)
    assert "differs from the calibrated model" in text
    assert "differs from the calibrated quantization" in text
    assert "prompt hash" in text
    unset = conformal.provenance_mismatches(gate, "", "", "")
    assert any("model name is not set" in item for item in unset)
    bare = conformal.ConformalGate(alpha=0.1, threshold=0.5, accepted=1, total=1, errors=0)
    assert "no provenance metadata" in conformal.provenance_mismatches(bare, "x", "y", "z")[0]


def test_prompt_hash_is_stable_and_task_bound():
    first = llm.prompt_hash("judge_answer_options")
    assert first == llm.prompt_hash("judge_answer_options")
    assert len(first) == 64
    assert first != llm.prompt_hash("judge_answer")
    try:
        llm.prompt_hash("unknown")
    except ValueError as error:
        assert "unknown reader task" in str(error)
    else:
        raise AssertionError("an unknown reader task must raise")


def test_real_levels_report_exports_gate_files_with_provenance(tmp_path):
    payload = {
        "model": "synthetic-reader",
        "model_quant": "Q4",
        "runner": "test fixture",
        "rows": [],
    }
    for index in range(20):
        labels = ["a", "b", "c"]
        payload["rows"].append(
            {
                "id": "r%d" % index,
                "level": 2,
                "labels": labels,
                "rubric": [[label] for label in labels],
                "true_stated": ["a", "b"],
                "choices": {"a": 0.9, "b": 0.9, "c": 0.1},
                "used": True,
            }
        )
    output = tmp_path / "report.md"
    calibration_dir = tmp_path / "calibration"
    args = type(
        "Args",
        (),
        {
            "input": str(tmp_path / "input.json"),
            "output": str(output),
            "slug": "test-reader",
            "splits": 2,
            "seed": 7,
            "no_calibrations": False,
            "calibration_dir": str(calibration_dir),
        },
    )()
    # Write the dataset inside the repo-relative path is not possible for a
    # temp folder; _provenance uses the file name and its bytes instead.
    (tmp_path / "input.json").write_text(json.dumps(payload), encoding="utf-8")
    assert run_real_levels.report(args) == 0
    gate_files = sorted(calibration_dir.glob("gate_test-reader_a*.json"))
    assert len(gate_files) == len(run_real_levels.ALPHAS)
    for path in gate_files:
        data = json.loads(path.read_text(encoding="utf-8"))
        provenance = data["provenance"]
        assert provenance["model"] == "synthetic-reader"
        assert provenance["quant"] == "Q4"
        assert provenance["prompt_hash"] == llm.prompt_hash("judge_answer_options")
        assert provenance["declared_coverage"] == round(1.0 - data["alpha"], 6)
        assert provenance["dataset_sha256"]
        loaded = conformal.ConformalGate.load(str(path))
        assert loaded.alpha == data["alpha"]
        assert loaded.provenance["prompt_hash"] == provenance["prompt_hash"]
    level_files = sorted(calibration_dir.glob("levels_test-reader_*.json"))
    assert len(level_files) == 2
    for path in level_files:
        data = json.loads(path.read_text(encoding="utf-8"))
        assert data["provenance"]["model"] == "synthetic-reader"
    text = output.read_text(encoding="utf-8")
    assert "Fitted risk gates on every collected row" in text
    assert "gate alpha 0.10" in text
    assert "Fitted reference files" in text


def test_committed_natural_benchmark_is_valid_and_covers_every_style():
    rows = eval_natural.load_benchmark(ROOT / "calibration" / "natural_answers.json")
    assert len(rows) == 48
    assert len({row["probe_id"] for row in rows}) == 8
    styles = {row["style"] for row in rows}
    assert styles == {
        "strong_unpolished",
        "partial",
        "keyword_stuffed_bluff",
        "confident_wrong",
        "evasive",
        "contradictory",
    }
    for style in styles:
        assert sum(1 for row in rows if row["style"] == style) == 8
    # Keyword-stuffed bluffs state no concept even though they repeat rubric terms.
    bluff = [row for row in rows if row["style"] == "keyword_stuffed_bluff"]
    assert all(row["true_stated"] == [] for row in bluff)


def test_natural_benchmark_scoring_and_fallbacks_are_honest():
    rows = eval_natural.load_benchmark(ROOT / "calibration" / "natural_answers.json")
    calibration = eval_natural.calibrations_from_scripted()
    # A reader that is certain about every concept reproduces raw false accepts.
    choices = {
        row["id"]: {label: 1.0 for label in row["labels"]}
        for row in rows
    }
    predictions = eval_natural.predict_all(rows, choices, calibration)
    raw = eval_natural._metrics(rows, predictions[eval_natural.RAW])
    lexical = eval_natural._metrics(rows, predictions[eval_natural.LEXICAL])
    assert raw["false_accepts"] > lexical["false_accepts"]
    assert raw["false_rejects"] < lexical["false_rejects"]
    assert raw["fallback_rate"] == 0.0
    # With the committed 1.5B gate at alpha 0.05 nothing is accepted, so every
    # row falls back to the deterministic matcher.
    committed = json.loads((ROOT / "calibration" / "natural_answers_qwen2.5-1.5b.json").read_text(encoding="utf-8"))
    from_choices = {row["id"]: row["choices"] for row in committed["rows"]}
    gated = eval_natural.predict_all(rows, from_choices, calibration)["gate@0.05"]
    overall = eval_natural._metrics(rows, gated)
    assert overall["fallback_rate"] == 1.0
    assert overall["false_accepts"] == lexical["false_accepts"]
    # Level calibration transfer also abstains completely for this reader.
    levels = eval_natural.predict_all(rows, from_choices, calibration)["max-score@0.10"]
    assert eval_natural._metrics(rows, levels)["fallback_rate"] == 1.0


def test_transfer_across_synthetic_readers_is_measured():
    def payload(confident_wrong: bool) -> dict:
        rows = []
        for index in range(20):
            labels = ["a", "b", "c"]
            stated = ["a", "b"]
            if confident_wrong:
                choices = {"a": 1.0, "b": 1.0, "c": 1.0}
            else:
                choices = {"a": 0.9, "b": 0.9, "c": 0.1}
            rows.append(
                {
                    "id": "r%d" % index,
                    "level": 2,
                    "labels": labels,
                    "rubric": [[label] for label in labels],
                    "true_stated": stated,
                    "choices": choices,
                    "used": True,
                }
            )
        return {"model": "m", "runner": "fixture", "rows": rows}

    evaluated = run_real_levels.evaluate_models(
        {"good": payload(False), "binary": payload(True)}, splits=2, seed=3
    )
    assert set(evaluated["transfer"]) == {"good->binary", "binary->good"}
    good_to_binary = evaluated["transfer"]["good->binary"]
    assert good_to_binary["gate"]["selective_risk"] > 0.1
    assert good_to_binary["max_score"]["coverage"] == 1.0
    text = run_real_levels.render_model_comparison(evaluated)
    assert "Transfer across readers" in text
    assert "good->binary" in text
    assert "binary->good" in text
