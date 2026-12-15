"""The calibration set: construction labels, triad structure, and a smoke run."""
from __future__ import annotations

import json
import shutil
import sys
from collections import Counter
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import build_calibration  # noqa: E402
import run_calibration  # noqa: E402

MANIFEST = ROOT / "calibration" / "manifest.json"


@pytest.fixture(scope="session")
def entries():
    if not MANIFEST.exists():
        pytest.skip("calibration manifest has not been generated")
    return json.loads(MANIFEST.read_text(encoding="utf-8"))["candidates"]


def test_manifest_has_enough_labelled_candidates(entries):
    assert len(entries) == 120
    assert len({entry["id"] for entry in entries}) == 120
    splits = Counter(entry["split"] for entry in entries)
    assert splits == {"dev": 60, "test": 60}
    roles = Counter(entry["role"] for entry in entries)
    assert len(roles) == 13
    assert set(roles.values()) == {9, 12} or min(roles.values()) >= 9


def test_each_triad_is_one_specification_answered_three_ways(entries):
    triads = {}
    for entry in entries:
        triads.setdefault(entry["triad"], []).append(entry)
    assert len(triads) == 40
    for items in triads.values():
        assert sorted(item["answer"] for item in items) == ["partial", "strong", "weak"]
        facts = {
            (
                item["role"],
                item["profile"],
                item["slug"],
                item["repo_url"],
                item["actual_tests"],
                tuple(item["present_techs"]),
                tuple(claim["text"] for claim in item["claims"]),
            )
            for item in items
        }
        assert len(facts) == 1


def test_labels_are_complete_and_consistent(entries):
    allowed = {"verified", "contradicted", "unverifiable"}
    for entry in entries:
        assert entry["claims"]
        for claim in entry["claims"]:
            assert claim["kind"]
            assert claim["expected"] in allowed
        assert entry["expected_project_verdict"] in {"Author", "Inconclusive", "Not Author"}
        assert entry["expected_project_verdict"] == entry["expected_overall"]


def test_every_calibration_job_description_detects_its_own_role(entries):
    from app.ingest import roles

    for role in sorted({entry["role"] for entry in entries}):
        text = "# %s\n\nWe are hiring for this role.\n\n## Requirements\n\n%s\n" % (
            role.replace("_", " ").title(),
            "\n".join("- %s" % item for item in build_calibration.ROLE_REQUIREMENTS[role]),
        )
        assert roles.detect_role(text).id == role


@pytest.mark.skipif(shutil.which("git") is None, reason="git is not available")
def test_one_triad_runs_end_to_end(entries, tmp_path):
    triad = entries[:3]
    for entry in triad:
        build_calibration.materialize(entry, tmp_path)
    for entry in triad:
        row = run_calibration.run_one(entry, tmp_path)
        assert row["predicted_verdict"] == row["expected_verdict"]
        for claim in row["claims"]:
            assert claim["actual"] == claim["expected"], claim
