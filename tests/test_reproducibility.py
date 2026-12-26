"""Committed reports regenerate from committed data and scripts."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SLUG = "qwen2.5-1.5b-instruct-q4_k_m"


def _run(*args: str) -> None:
    done = subprocess.run(
        [sys.executable, *args],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        timeout=180,
    )
    assert done.returncode == 0, done.stdout[-2000:] + done.stderr[-2000:]


def test_real_levels_report_regenerates_from_committed_data(tmp_path):
    output = tmp_path / "REAL_LEVELS.md"
    calibration_dir = tmp_path / "calibration"
    _run(
        "scripts/run_real_levels.py",
        "report",
        "--input",
        str(ROOT / "calibration" / "real_levels.json"),
        "--output",
        str(output),
        "--calibration-dir",
        str(calibration_dir),
    )
    committed = ROOT / "calibration" / "REAL_LEVELS.md"
    assert output.read_text(encoding="utf-8") == committed.read_text(encoding="utf-8")
    for name in (
        "levels_%s_bonferroni.json" % SLUG,
        "levels_%s_max_score.json" % SLUG,
        "gate_%s_a0.05.json" % SLUG,
        "gate_%s_a0.10.json" % SLUG,
        "gate_%s_a0.20.json" % SLUG,
    ):
        generated = json.loads((calibration_dir / name).read_text(encoding="utf-8"))
        saved = json.loads((ROOT / "calibration" / name).read_text(encoding="utf-8"))
        assert generated == saved, name


def test_natural_answer_report_regenerates_from_committed_data(tmp_path):
    output = tmp_path / "NATURAL_ANSWERS.md"
    _run(
        "scripts/eval_natural.py",
        "report",
        "--input",
        str(ROOT / "calibration" / "natural_answers.json"),
        "--choices",
        str(ROOT / "calibration" / "natural_answers_qwen2.5-1.5b.json"),
        "--output",
        str(output),
    )
    committed = ROOT / "calibration" / "NATURAL_ANSWERS.md"
    assert output.read_text(encoding="utf-8") == committed.read_text(encoding="utf-8")


def test_reader_comparison_report_is_present_and_deterministic(tmp_path):
    # The comparison file is built from the committed reader files. One model
    # is enough to regenerate it deterministically; the 7B file joins the
    # comparison only when it is committed.
    models = ["qwen2.5-1.5b=%s" % (ROOT / "calibration" / "real_levels.json")]
    seven = ROOT / "calibration" / "real_levels_qwen2.5-7b.json"
    if seven.exists():
        models.append("qwen2.5-7b=%s" % seven)
    output = tmp_path / "MODEL_COMPARISON.md"
    args = ["scripts/run_real_levels.py", "compare", "--output", str(output), "--splits", "20"]
    for spec in models:
        args += ["--model", spec]
    _run(*args)
    committed = ROOT / "calibration" / "MODEL_COMPARISON.md"
    assert committed.exists()
    assert output.read_text(encoding="utf-8") == committed.read_text(encoding="utf-8")
