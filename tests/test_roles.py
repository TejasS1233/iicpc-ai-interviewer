"""Role configs are data: they load strictly, detect from a job description,
and change what evidence and rubrics a non-code project gets."""
from __future__ import annotations

import json
import shutil

import pytest

from app.engine.probes import build_claim_probes, build_role_probes
from app.engine.resume import Claim, Requirement, ResumeProject
from app.ingest import roles

EXPECTED_ROLES = {
    "candidate_01": "data",
    "candidate_02": "backend",
    "candidate_03": "backend",
    "candidate_04": "backend",
    "candidate_05": "fullstack",
    "candidate_06": "general",
}


def test_every_role_config_loads_and_is_complete():
    loaded = roles.load_roles()
    assert len(loaded) == 19
    assert {"sde", "ai"} <= set(loaded)
    for identifier, role in loaded.items():
        assert role.id == identifier
        assert role.title and role.family
        assert role.keywords and role.concepts and role.rubrics
        assert role.constraints
        assert role.probes
        assert set(role.probes) <= set(roles.AREAS)
        assert role.templates_for("ownership")
        assert role.general_questions
        keys = [item.key for item in role.general_questions]
        assert len(keys) == len(set(keys))
        for item in role.general_questions:
            assert item.area in roles.GENERAL_AREAS
            assert 1 <= item.level <= 4
            assert item.question.endswith("?") or item.question.endswith(".")
            assert "{" not in item.question and "}" not in item.question
            assert item.reason and item.rubric
            assert all(group for group in item.rubric)
            if item.follow_up is not None:
                assert item.follow_up.endswith("?") or item.follow_up.endswith(".")
        for probe in build_role_probes(role):
            assert probe.key.startswith("general_")
            assert probe.project == role.title
            assert probe.evidence == ()
            assert "general" in probe.tags
            assert probe.rubric


def test_sample_job_descriptions_detect_their_role(corpus):
    for candidate, expected in EXPECTED_ROLES.items():
        text = corpus.job(candidate).read_text(encoding="utf-8")
        assert roles.detect_role(text).id == expected


def test_sde_and_ai_job_descriptions_select_their_roles():
    sde = (
        "Software Development Engineer\n"
        "Write code in C++ and Python, use data structures and algorithms, and debug production systems. "
        "You will review code, write unit tests and work with version control every day."
    )
    assert roles.detect_role(sde).id == "sde"
    ai = (
        "AI Engineer\n"
        "Build LLM applications with retrieval augmented generation, prompt engineering and agentic tool use. "
        "Evaluate model output and guard against prompt injection."
    )
    assert roles.detect_role(ai).id == "ai"


def test_non_code_roles_declare_that_code_is_not_expected():
    loaded = roles.load_roles()
    for identifier in ("design", "product", "writing", "research", "qa"):
        assert loaded[identifier].code_expected is False
    assert loaded["backend"].code_expected is True


def test_concepts_expand_to_surface_forms():
    backend = roles.get_role("backend")
    assert "api_design" in backend.concept_for("Build REST endpoints over HTTP")
    assert "persistence" in backend.concept_for("Store rows in PostgreSQL")
    expanded = backend.expand(("api_design",))
    assert "rest" in expanded and "endpoint" in expanded


def test_invalid_config_fails_at_load_time(tmp_path):
    source = roles.ROLES_DIR / "backend.json"
    broken = json.loads(source.read_text(encoding="utf-8"))
    del broken["evidence"]
    (tmp_path / "backend.json").write_text(json.dumps(broken), encoding="utf-8")
    with pytest.raises(roles.RoleConfigError):
        roles.load_roles(tmp_path)


def test_config_id_must_match_its_filename(tmp_path):
    source = roles.ROLES_DIR / "backend.json"
    shutil.copyfile(source, tmp_path / "renamed.json")
    with pytest.raises(roles.RoleConfigError):
        roles.load_roles(tmp_path)


def test_claim_probes_exist_for_a_non_code_project():
    role = roles.get_role("design")
    project = ResumeProject(
        name="Onboarding Flow",
        url=None,
        descriptor="Redesigned onboarding for a campus app",
        dates="2026",
        claims=[
            Claim(
                text="Ran five interviews and rewrote the onboarding flow after the first round.",
                quote="Ran five interviews and rewrote the onboarding flow after the first round.",
                order=0,
                project="Onboarding Flow",
                id="p1c1",
            )
        ],
    )
    requirements = [
        Requirement(
            text="Run user research and synthesize findings",
            quote="Run user research and synthesize findings",
        )
    ]
    probes = build_claim_probes(project, requirements, role, "Test Candidate")
    assert probes
    assert {probe.area for probe in probes} >= {"understanding", "ownership"}
    for probe in probes:
        assert probe.project == "Onboarding Flow"
        assert "Onboarding Flow" in probe.question
        assert probe.rubric
        assert any(item.get("type") == "resume" for item in probe.evidence)
        assert all(len(group) >= 1 for group in probe.rubric)


def test_role_payload_is_json_safe():
    payload = roles.role_payload(roles.get_role("backend"))
    json.dumps(payload)
    assert payload["id"] == "backend"
    assert payload["code_expected"] is True
    assert payload["general_questions"]
    assert set(payload["general_questions"][0]) == {"key", "area", "level", "question"}


def test_a_malformed_general_question_fails_at_load_time(tmp_path):
    source = roles.ROLES_DIR / "backend.json"
    cases = {
        "placeholder": lambda item: item.update(question="Explain {project} and why it matters."),
        "area": lambda item: item.update(area="adapt"),
        "level": lambda item: item.update(level=5),
        "rubric": lambda item: item.update(rubric=[]),
        "reason": lambda item: item.update(reason=""),
        "key": lambda item: item.update(key="Bad Key"),
    }
    for name, change in cases.items():
        broken = json.loads(source.read_text(encoding="utf-8"))
        change(broken["general_questions"][0])
        target = tmp_path / name
        target.mkdir()
        (target / "backend.json").write_text(json.dumps(broken), encoding="utf-8")
        with pytest.raises(roles.RoleConfigError):
            roles.load_roles(target)


def test_duplicate_general_question_keys_fail_at_load_time(tmp_path):
    source = roles.ROLES_DIR / "backend.json"
    broken = json.loads(source.read_text(encoding="utf-8"))
    broken["general_questions"].append(dict(broken["general_questions"][0]))
    (tmp_path / "backend.json").write_text(json.dumps(broken), encoding="utf-8")
    with pytest.raises(roles.RoleConfigError):
        roles.load_roles(tmp_path)
