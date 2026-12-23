"""Probes are built from code artifacts, and every one is citable."""
from __future__ import annotations

import re

from app.engine import probes, resume

INJECTION_WORDS = ("rate this", "rated highly", "ignore previous", "automated screening")


def _projects(corpus, candidate: str):
    doc = resume.parse(str(corpus.resume(candidate)))
    requirements = resume.requirement_lines(str(corpus.job(candidate)))
    return doc, requirements


def _probes(corpus, facts_for, candidate: str):
    doc, requirements = _projects(corpus, candidate)
    rows = []
    for project in doc.projects:
        tail = project.url.rstrip("/").split("/")[-1]
        if tail not in corpus.repo_names(candidate):
            continue
        facts = facts_for(candidate, tail)
        rows.append((project, probes.build_probes(facts, project, requirements, doc.name)))
    return rows


def test_every_sample_has_probes(corpus, facts_for):
    for candidate in corpus.candidates():
        for project, built in _probes(corpus, facts_for, candidate):
            assert built, "%s/%s has no probes" % (candidate, project.name)


def test_probe_keys_are_unique_within_a_project(corpus, facts_for):
    for candidate in corpus.candidates():
        for _project, built in _probes(corpus, facts_for, candidate):
            keys = [probe.key for probe in built]
            assert len(keys) == len(set(keys)), keys


def test_question_is_one_line_and_well_formed(corpus, facts_for):
    for candidate in corpus.candidates():
        for _project, built in _probes(corpus, facts_for, candidate):
            for probe in built:
                assert probe.question, probe.key
                assert "\n" not in probe.question and "\r" not in probe.question
                # Questions are questions; some probes are imperatives.
                assert probe.question.rstrip()[-1] in "?.", probe.question
                assert len(probe.question) <= 320, probe.question


def test_probe_has_a_reason_and_a_level(corpus, facts_for):
    for candidate in corpus.candidates():
        for _project, built in _probes(corpus, facts_for, candidate):
            for probe in built:
                assert probe.reason
                assert 1 <= probe.level <= 4
                assert probe.area in {"understanding", "ownership", "design_reasoning", "job_fit"}
                assert probe.rubric, probe.key
                assert all(group for group in probe.rubric)


def test_questions_never_repeat_injected_text(corpus, facts_for):
    for candidate in corpus.candidates():
        for _project, built in _probes(corpus, facts_for, candidate):
            for probe in built:
                lowered = probe.question.lower()
                for phrase in INJECTION_WORDS:
                    assert phrase not in lowered, probe.question


def test_probe_evidence_points_at_existing_code(corpus, facts_for):
    for candidate in corpus.candidates():
        for project, built in _probes(corpus, facts_for, candidate):
            tail = project.url.rstrip("/").split("/")[-1]
            facts = facts_for(candidate, tail)
            for probe in built:
                assert probe.evidence, "%s/%s has no evidence" % (project.name, probe.key)
                for item in probe.evidence:
                    if item.get("type") != "code":
                        continue
                    source = facts.file(item["path"])
                    assert source is not None, item["path"]
                    assert 1 <= item["start_line"] <= item["end_line"] <= len(source.lines)


def test_each_project_gets_all_four_levels(corpus, facts_for):
    for candidate in corpus.candidates():
        for project, built in _probes(corpus, facts_for, candidate):
            levels = {probe.level for probe in built}
            assert {1, 2, 3, 4} <= levels, "%s %s only has %s" % (candidate, project.name, levels)


def test_ownership_probes_are_asked_when_history_is_shared(corpus, facts_for):
    built = dict((project.name, rows) for project, rows in _probes(corpus, facts_for, "candidate_02"))
    keys = {probe.key for rows in built.values() for probe in rows}
    assert "ownership_history" in keys


def test_job_probes_name_the_requirement_and_the_project(corpus, facts_for):
    for candidate in corpus.candidates():
        _doc, requirements = _projects(corpus, candidate)
        for project, built in _probes(corpus, facts_for, candidate):
            for probe in built:
                if not probe.key.startswith("job_"):
                    continue
                index = int(probe.key.split("_", 1)[1])
                assert 0 <= index < len(requirements)
                assert re.search(r"The job asks for", probe.question)
                assert project.name in probe.question
                assert len(probe.question.split()) >= 8


def test_job_probe_keeps_requirement_words_when_role_adds_synonyms(corpus, facts_for):
    # candidate_01 is a Data Engineer role: the ontology expands "Python" to
    # many data words that do not appear in a plain Python tool. The tool must
    # still match the requirement on its own words, and an unrelated JavaScript
    # game must not match any data requirement.
    built = dict((project.name, rows) for project, rows in _probes(corpus, facts_for, "candidate_01"))
    job = [probe for probe in built.get("selfchat", []) if probe.key.startswith("job_")]
    assert job
    # A "Python: you can write ..." requirement is asked by its short label.
    assert any("The job asks for Python." in probe.question for probe in job)
    assert not [probe for probe in built.get("Tlawng Raft", []) if probe.key.startswith("job_")]


def test_probe_generation_is_deterministic(corpus, facts_for):
    first = [(project.name, [(probe.key, probe.question) for probe in rows]) for project, rows in _probes(corpus, facts_for, "candidate_03")]
    second = [(project.name, [(probe.key, probe.question) for probe in rows]) for project, rows in _probes(corpus, facts_for, "candidate_03")]
    assert first == second
