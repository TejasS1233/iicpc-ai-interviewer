"""Hardening tests for real-world resumes: names, quality filters, DOCX text
boxes, CID fonts, multi-resume PDFs, non-project items and their probes."""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

from app.copilot import Interviewer
from app.engine import planner, probes, verify
from app.engine import resume as engine_resume
from app.engine.probes import Probe
from app.engine.resume import Requirement, ResumeProject
from app.engine.verify import UNVERIFIABLE
from app.ingest import items as items_mod
from app.ingest import names, pdf, quality, resume, split
from app.ingest.roles import load_roles

ROOT = Path(__file__).resolve().parents[1]
FAKE = ROOT / "tests" / "fakes" / "model.py"

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
MC = "http://schemas.openxmlformats.org/markup-compatibility/2006"
WPS = "http://schemas.microsoft.com/office/word/2010/wordprocessingShape"


# --------------------------------------------------------------- names
@pytest.mark.parametrize(
    "line, expected",
    [
        ("Jane Smith", "Jane Smith"),
        ("Jane Smith | jane@example.com | 555-123-4567", "Jane Smith"),
        ("Farah Bahar Sample Resume 2", "Farah Bahar"),
        ("EMILIALOPEZ", "EMILIALOPEZ"),
        ("Sample Resume 2", ""),
        ("FIRSTNAME LASTNAME", ""),
        ("John/Jane Doe", ""),
        ("Software Engineer", ""),
        ("Kasa Seoul, S.Korea", ""),
        ("Rochester, NY", ""),
        ("jane@example.com", ""),
        ("EDUCATION", ""),
    ],
)
def test_candidate_name_is_conservative(line, expected):
    assert names.candidate_name(line) == expected


def test_template_phrases_are_stripped_without_touching_names():
    assert names.strip_template_phrases("Sarah J. Whitten Adult Learner Sample Resume 2") == "Sarah J. Whitten"
    assert names.is_template_name("Sample Resume 1")
    assert names.is_placeholder("Email address here")
    assert names.is_placeholder("Name of skill/expertise")
    assert not names.is_placeholder("Built a cache in Python")
    assert names.combine_name_lines("NANCY", "NORTHWESTERN") == "NANCY NORTHWESTERN"
    assert names.combine_name_lines("Jane", "Smith") == ""
    assert names.looks_like_contact("github.com/janedoe")
    assert names.looks_like_location("Aizawl, Mizoram | aizawl@example.com")


# --------------------------------------------------------------- quality
def test_quality_drops_placeholders_and_trailing_notes_with_warnings():
    lines = [
        resume.SourceLine("Email address here", 1),
        resume.SourceLine("Jane Smith", 2),
        resume.SourceLine("PROJECTS", 3),
        resume.SourceLine("- Built a cache in Python", 4),
        resume.SourceLine("RESUME FORMATTING NOTES: keep it to one page", 5),
        resume.SourceLine("Tail advice that is not the candidate's", 6),
    ]
    warnings: list[str] = []
    cleaned = quality.clean_lines(list(lines), warnings)
    assert [line.text for line in cleaned] == [
        "Jane Smith",
        "PROJECTS",
        "- Built a cache in Python",
    ]
    assert any("template placeholder" in warning for warning in warnings)
    assert any("formatting notes" in warning for warning in warnings)


def test_trailing_notes_are_dropped_but_raw_text_is_kept(tmp_path):
    path = tmp_path / "resume.txt"
    path.write_text(
        "Jane Smith\njane@example.com\nPROJECTS\n- Built a cache in Python\n"
        "RESUME FORMATTING NOTES: this is advice, not a project.\n",
        encoding="utf-8",
    )
    doc = resume.parse(str(path))
    assert doc.name == "Jane Smith"
    assert "RESUME FORMATTING NOTES" in doc.text
    assert all("advice" not in line for values in doc.sections.values() for line in values)


def test_placeholder_only_template_gets_low_confidence_and_confirmation(tmp_path):
    path = tmp_path / "template.txt"
    path.write_text(
        "Sample Resume\nEmail address here\nXXX-XXX-XXXX\nYour City, ST\n"
        "EDUCATION\nBachelor of Arts | Major\nMonth Year\n",
        encoding="utf-8",
    )
    doc = resume.parse(str(path))
    assert doc.confidence <= 0.25
    assert any(item["field"] == "template" for item in doc.needs_confirmation)
    assert any("template placeholder" in warning for warning in doc.warnings)


# --------------------------------------------------------------- DOCX
def _run(text: str) -> str:
    return '<w:r><w:t xml:space="preserve">%s</w:t></w:r>' % text


def _p(text: str = "", *, style: str | None = None, extra_runs: str = "") -> str:
    ppr = '<w:pPr><w:pStyle w:val="%s"/></w:pPr>' % style if style else ""
    runs = (_run(text) if text else "") + extra_runs
    return "<w:p>%s%s</w:p>" % (ppr, runs)


def _write_docx(path, body_xml: str) -> None:
    document = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="%s" xmlns:mc="%s" xmlns:wps="%s">'
        "<w:body>%s</w:body></w:document>" % (W, MC, WPS, body_xml)
    )
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("word/document.xml", document)


def test_docx_reads_choice_text_boxes_fields_tables_and_skips_fallback(tmp_path):
    choice_box = (
        "<w:txbxContent>%s%s</w:txbxContent>"
        % (_p("Jane Smith", style="Title"), _p("jane@example.com"))
    )
    fallback_box = "<w:txbxContent>%s</w:txbxContent>" % _p("Fallback Ghost")
    body = (
        '<w:p><w:r><mc:AlternateContent>'
        '<mc:Choice Requires="wps">%s</mc:Choice>'
        "<mc:Fallback>%s</mc:Fallback>"
        "</mc:AlternateContent></w:r></w:p>" % (choice_box, fallback_box)
        + _p("Email address here")
        + _p("PROJECTS", style="Heading1")
        + _p("Cache Server")
        + _p("- Built a cache in Python")
        + "<w:sdt><w:sdtContent>%s</w:sdtContent></w:sdt>" % _p("Sourced line in a content control")
        + '<w:p><w:r><w:instrText>PAGE</w:instrText></w:r>%s</w:p>' % _run("Visible field 7")
        + '<w:p><w:r><w:t>no</w:t><w:noBreakHyphen/><w:t>break</w:t></w:r></w:p>'
        + '<w:tbl><w:tr><w:tc>%s</w:tc><w:tc>%s</w:tc></w:tr></w:tbl>' % (_p("Skill A"), _p("Skill B"))
        + _p("Resume Formatting Notes: keep it short")
        + _p("Tail advice")
    )
    path = tmp_path / "real.docx"
    _write_docx(path, body)
    doc = resume.parse(str(path))
    assert doc.name == "Jane Smith"
    assert "Fallback Ghost" not in doc.text
    assert doc.text.count("Jane Smith") == 1
    assert "Sourced line in a content control" in doc.text
    assert "Visible field 7" in doc.text and "PAGE" not in doc.text
    assert "no-break" in doc.text
    assert "Skill A | Skill B" in doc.text
    assert "Tail advice" in doc.text  # raw text is kept
    assert all("Tail advice" not in line for values in doc.sections.values() for line in values)
    assert any("template placeholder" in warning for warning in doc.warnings)
    assert doc.confidence <= 0.25


# --------------------------------------------------------------- PDF CID fonts
def test_cmap_codespace_selects_two_byte_decoding():
    cmap = (
        b"begincodespacerange\n<0000> <FFFF>\nendcodespacerange\n"
        b"1 beginbfchar\n<0001> <0041>\nendbfchar\n"
        b"1 beginbfchar\n<0002> <0042>\nendbfchar\n"
        b"1 beginbfrange\n<0003> <0004> <0043>\nendbfrange\n"
    )
    mapping, width = pdf._parse_cmap_with_codespace(cmap)
    assert width == 2
    assert mapping[1] == "A" and mapping[2] == "B"
    assert mapping[3] == "C" and mapping[4] == "D"
    font = pdf._Font(cmap=mapping, code_bytes=2)
    # Two-byte codes must not be split into four single-byte characters.
    assert pdf._decode_codes("\x00\x01\x00\x02\x00\x03", font) == [(1, "A"), (2, "B"), (3, "C")]


def test_simple_font_codespace_stays_one_byte():
    cmap = (
        b"begincodespacerange\n<00> <FF>\nendcodespacerange\n"
        b"1 beginbfrange\n<41> <43> <0061>\nendbfrange\n"
    )
    mapping, width = pdf._parse_cmap_with_codespace(cmap)
    assert width == 1
    assert pdf._decode_text("ABC", "cp1252", mapping, width) == "abc"


# --------------------------------------------------------------- split
def _fake_extracted(pages: list[list[tuple[str, float]]]):
    lines = []
    for number, entries in enumerate(pages, 1):
        for offset, (text, size) in enumerate(entries):
            lines.append(pdf.PdfLine(text, number, 0.0, 700.0 - offset * 12, size, False))
    return pdf.ExtractedPdf(pages=len(pages), lines=lines, warnings=[])


def test_split_detects_single_resume_across_pages():
    extracted = _fake_extracted(
        [
            [("Jane Smith", 18), ("jane@example.com", 10), ("EXPERIENCE", 11)],
            [("Engineer", 10), ("Built services", 10)],
        ]
    )
    plan = split.detect(extracted)
    assert plan.status == "single"
    assert len(plan.segments) == 1
    assert (plan.segments[0].start_page, plan.segments[0].end_page) == (1, 2)
    assert plan.segments[0].name == "Jane Smith"


def test_split_detects_two_resumes_and_keeps_continuation_pages():
    extracted = _fake_extracted(
        [
            [("Jane Smith", 18), ("jane@example.com", 10)],
            [("Bob Jones", 18), ("bob@example.com", 10)],
            [("EXPERIENCE", 11), ("Built services", 10)],
        ]
    )
    plan = split.detect(extracted)
    assert plan.status == "multiple"
    assert [(seg.start_page, seg.end_page, seg.name) for seg in plan.segments] == [
        (1, 1, "Jane Smith"),
        (2, 3, "Bob Jones"),
    ]
    message = split.message_for(plan)
    assert "2 resumes" in message and "pages=" in message


def test_split_is_unsure_for_unnamed_template_packets():
    extracted = _fake_extracted(
        [
            [("Sample Resume 1", 16), ("Email address here", 10)],
            [("Sample Resume 2", 16), ("Email address here", 10)],
        ]
    )
    plan = split.detect(extracted)
    assert plan.status == "unsure"
    assert "different resume titles" in plan.reason
    assert "did not guess" in split.message_for(plan)


def test_continuation_page_titles_and_locations_are_not_identities():
    lines = [
        pdf.PdfLine("Software Engineer", 2, 0, 700, 10, False),
        pdf.PdfLine("Kasa Seoul, S.Korea", 2, 0, 688, 10, False),
        pdf.PdfLine("EXPERIENCE", 2, 0, 676, 11, True),
    ]
    assert split.page_identity(lines) == ""


@pytest.mark.parametrize(
    "spec, expected",
    [
        ("2-4", [2, 3, 4]),
        ("4-2", [2, 3, 4]),
        ("5,2", [2, 5]),
        ("pages 1; 3", [1, 3]),
        (2, [2]),
        ((3, 1), [1, 2, 3]),
        ([1, 3, 3], [1, 3]),
    ],
)
def test_parse_page_spec_accepts_ranges_and_numbers(spec, expected):
    assert split.parse_page_spec(spec, 5) == expected


@pytest.mark.parametrize("spec", ["", "abc", "1-9", "0", "2-", [], (1, 6)])
def test_parse_page_spec_rejects_bad_ranges(spec):
    with pytest.raises(ValueError):
        split.parse_page_spec(spec, 5)


# --------------------------------------------------------------- items
SAMPLE_ITEMS_RESUME = """Arjun Mehta
arjun@example.com

EDUCATION
Bachelor of Technology in Computer Science
Delhi Technological University, New Delhi
2021 - 2025
CGPA: 8.7/10

CERTIFICATIONS
AWS Certified Solutions Architect - Associate, Amazon Web Services
Issued 2024
DeepLearning.AI: Machine Learning certificate of completion
2023
In progress: Google Cloud Professional Data Engineer

PUBLICATIONS
Graph neural networks for traffic forecasting
IEEE Conference on Big Data, 2024
A preprint on arXiv about caching
2023

ACHIEVEMENTS
International Olympiad in Informatics, gold medal
Dean's List

ACTIVITIES
Volunteer, Local Coding Club
- Taught Python to 30 students

LANGUAGES
English (native), Hindi (fluent), Spanish (basic)

COURSEWORK
Operating Systems, Databases, Distributed Systems
"""


def _items_doc(tmp_path):
    path = tmp_path / "items.txt"
    path.write_text(SAMPLE_ITEMS_RESUME, encoding="utf-8")
    return resume.parse(str(path))


def test_non_project_sections_become_tiered_items(tmp_path):
    doc = _items_doc(tmp_path)
    by_section: dict[str, list[ResumeProject]] = {}
    for item in doc.items:
        by_section.setdefault(item.section, []).append(item)
    assert set(by_section) == {
        "education",
        "certifications",
        "publications",
        "achievements",
        "activities",
        "languages",
        "coursework",
    }
    # One education entry holds degree, institution and dates together.
    assert len(by_section["education"]) == 1
    assert by_section["education"][0].tier == 2
    assert len(by_section["education"][0].claims) == 4
    assert any(claim.text.startswith("CGPA") for claim in by_section["education"][0].claims)
    # Certifications: recognised issuer is tier 1, course completion and
    # in-progress entries are supporting detail.
    certs = by_section["certifications"]
    assert len(certs) == 3
    assert [item.tier for item in certs] == [1, 2, 2]
    assert "In progress" in certs[2].name
    # Publications: peer-reviewed venue/title tier 1, arXiv preprint tier 2.
    pubs = by_section["publications"]
    assert len(pubs) == 2
    assert pubs[0].tier == 1 and "IEEE" in pubs[0].claims[1].text
    assert pubs[1].tier == 2
    # Awards, activities, languages and coursework.
    assert [item.tier for item in by_section["achievements"]] == [1, 2]
    assert all(item.tier == 3 for item in by_section["activities"] + by_section["languages"] + by_section["coursework"])
    # Every claim carries a verbatim quote from the resume and its target kind.
    expected_kind = items_mod.SECTION_CLAIM_KIND
    for item in doc.items:
        for claim in item.claims:
            assert claim.quote and claim.quote in SAMPLE_ITEMS_RESUME
            assert claim.kind == expected_kind[item.section]
            assert claim.id.startswith(item.id)
    assert any("extracted 11 non-project item(s)" in warning for warning in doc.warnings)


def test_item_claims_are_always_unverifiable_even_with_a_repository(tmp_path):
    doc = _items_doc(tmp_path)
    for item in doc.items:
        verdicts = verify.verify_project(None, item, doc.name)
        assert verdicts
        assert all(verdict.status == UNVERIFIABLE for verdict in verdicts)
        assert all(verdict.checks for verdict in verdicts)
        assert all(verdict.checks[0].kind == claim.kind for verdict, claim in zip(verdicts, item.claims))
        for verdict in verdicts:
            assert any(item["type"] == "resume" for item in verdict.evidence)
    # An item claim stays unverifiable even if a caller attaches repo facts.
    claim = doc.items[0].claims[0]
    verdict = verify.verify_claim(None, claim, doc.name)
    assert verdict.status == UNVERIFIABLE
    assert "cannot confirm" in verdict.explanation


def test_item_probes_cite_resume_lines_and_are_tiered(tmp_path):
    doc = _items_doc(tmp_path)
    role = load_roles()["data"]
    requirements = [
        Requirement("Experience deploying models with Python and SQL", "deploying models", "r1", "required"),
        Requirement("Strong communication and teamwork", "teamwork", "r2", "required"),
    ]
    cert = next(item for item in doc.items if item.section == "certifications" and item.tier == 1)
    built = probes.build_item_probes(cert, requirements, role, doc.name)
    assert built
    question = built[0]
    assert question.key == "item_certifications"
    assert "tier1" in question.tags and "resume_item" in question.tags
    assert question.evidence and question.evidence[0]["type"] == "resume"
    assert question.evidence[0]["quote"] == cert.claims[0].quote
    assert cert.name[:20].lower() in question.question.lower()
    assert len(question.question) <= 320 and "\n" not in question.question
    assert question.rubric and all(group for group in question.rubric)
    assert all(probe.key == "item_certifications" or probe.key.startswith("job_") for probe in built)


def _probe(key: str, project: str, *, tags: tuple[str, ...] = ()) -> Probe:
    return Probe(
        key=key,
        area="understanding",
        level=2,
        project=project,
        question="question %s?" % key,
        reason="reason",
        evidence=(),
        rubric=(("x",),),
        tags=tags,
    )


def _context(name: str):
    project = ResumeProject(name=name, url=None, descriptor="", dates="", claims=[], order=0)
    built = [
        _probe(key, name)
        for key in ("what", "how", "why_literal", "adapt", "ownership_history", "tests", "job_0", "job_1")
    ]
    return planner.ProjectContext(project=project, repo=None, probes=built)


def test_item_probes_fill_spare_slots_and_never_exceed_budget():
    extras = [
        _probe("item_certifications", "AWS Certified", tags=("tier1", "resume_item")),
        _probe("item_publications", "IEEE Paper", tags=("tier1", "resume_item")),
        _probe("item_education", "B.Tech", tags=("tier2", "resume_item")),
    ]
    script = planner.order_questions([_context("P")], extras=extras)
    assert len(script) == planner.MAX_QUESTIONS
    keys = [probe.key for probe in script]
    # One project with eight probes leaves two spare slots, so the two
    # highest-priority items are asked and the third waits.
    assert keys.count("item_certifications") == 1
    assert keys.count("item_publications") == 1
    assert "item_education" not in keys
    assert all(probe.project in {"P", "AWS Certified", "IEEE Paper"} for probe in script)
    assert keys[0] == "what"
    assert len(script) == len({id(probe) for probe in script})


def test_full_project_script_is_never_displaced_by_item_probes():
    extras = [_probe("item_certifications", "AWS Certified", tags=("tier1", "resume_item"))]
    plain = planner.order_questions([_context("P"), _context("Q")])
    with_items = planner.order_questions([_context("P"), _context("Q")], extras=extras)
    assert [probe.key for probe in plain] == [probe.key for probe in with_items]
    assert all(probe.project in {"P", "Q"} for probe in with_items)
    assert not extras[0].asked


def test_item_probes_are_asked_when_there_are_no_projects():
    extras = [
        _probe("item_%d" % index, "Item %d" % index, tags=("tier2", "resume_item"))
        for index in range(12)
    ]
    script = planner.order_questions([], extras=extras)
    assert len(script) == planner.MAX_QUESTIONS
    assert all(probe.asked for probe in script)
    plan = planner.plan_for_brief([], extras=extras)
    assert [entry["area"] for entry in plan] == ["understanding", "ownership", "design_reasoning", "job_fit"]
    assert "Item 0" in " ".join(entry["focus"] for entry in plan)


# --------------------------------------------------------------- prose JD fallback
def test_prose_job_description_yields_requirements_and_marks_preferred(tmp_path):
    path = tmp_path / "jd_prose.md"
    path.write_text(
        "# Product Designer\n\n"
        "We are a small team building tools for researchers.\n\n"
        "What you'll bring\n\n"
        "You have shipped end-to-end product design work from discovery through prototype and usability testing. "
        "You can explain why a design decision was made and what alternative was rejected. "
        "You collaborate closely with engineers and product managers and give and receive critique.\n\n"
        "Nice to have\n\n"
        "You have built and maintained a design system with accessible components. "
        "You are familiar with Figma and prototyping tools.\n\n"
        "Benefits\n\n"
        "You will receive health insurance and a learning budget.\n",
        encoding="utf-8",
    )
    requirements = engine_resume.requirement_lines(str(path))
    assert requirements
    texts = [item.text for item in requirements]
    assert any("end-to-end product design" in text for text in texts)
    assert any("design system" in text for text in texts)
    assert all("health insurance" not in text for text in texts)
    preferred = [item for item in requirements if item.category == "preferred"]
    assert preferred and any("design system" in item.text for item in preferred)
    for item in requirements:
        assert item.quote and item.quote in path.read_text(encoding="utf-8")


def test_legal_boilerplate_is_not_a_requirement(tmp_path):
    path = tmp_path / "jd_legal.txt"
    path.write_text(
        "Requirements\n\n"
        "- You have experience writing Python services and tests.\n\n"
        "We are an equal opportunity employer. All qualified applicants will receive consideration "
        "without regard to race, and we require authorization to work in the country.\n",
        encoding="utf-8",
    )
    requirements = engine_resume.requirement_lines(str(path))
    assert len(requirements) == 1
    assert "Python" in requirements[0].text


# ---------------------------------------------------------- experience handling
def test_inline_repeated_heading_keeps_an_award_line_in_awards(tmp_path):
    path = tmp_path / "resume.txt"
    path.write_text(
        "Jane Doe\njane@example.com\n\n"
        "Projects\n"
        "Ledger API | Python\n"
        "- Built an HTTP API in Python with tests.\n\n"
        "Awards and Honours\n"
        "Best Paper Award: National conference finalist.\n"
        "Open Source Contribution: Published several packages on npm.\n",
        encoding="utf-8",
    )
    doc = resume.parse(str(path))
    assert [project.name for project in doc.projects] == ["Ledger API"]
    assert all(
        "Published several packages" not in claim.text
        for project in doc.projects
        for claim in project.claims
    )
    awards = [item for item in doc.items if item.section == "achievements"]
    assert any("Published several packages" in item.text() for item in awards)


def test_experience_uses_the_role_as_title_when_org_comes_first(tmp_path):
    path = tmp_path / "resume.txt"
    path.write_text(
        "Jane Doe\njane@example.com\n\n"
        "Experience\n"
        "Thadomal Shahani Engineering College | AI/ML Research Intern June 2026 - August 2026\n"
        "- Led development of E-JEPA, an SE (3)-equivariant world model.\n\n"
        "Projects\n"
        "Ledger API | Python\n"
        "- Built an HTTP API in Python.\n",
        encoding="utf-8",
    )
    doc = resume.parse(str(path))
    assert len(doc.experiences) == 1
    experience = doc.experiences[0]
    assert experience.name == "AI/ML Research Intern"
    assert "Thadomal Shahani Engineering College" in experience.descriptor
    assert experience.claims and experience.claims[0].project == "AI/ML Research Intern"


def test_experience_without_repo_becomes_resume_only_probe(tmp_path):
    resume_path = tmp_path / "resume.txt"
    resume_path.write_text(
        "Jane Doe\njane@example.com\n\n"
        "Experience\n"
        "Thadomal Shahani Engineering College | AI/ML Research Intern June 2026 - August 2026\n"
        "- Led development of E-JEPA, an SE (3)-equivariant world model.\n\n"
        "Skills\nPython, SQL\n",
        encoding="utf-8",
    )
    jd_path = tmp_path / "jd.txt"
    jd_path.write_text(
        "Title: Data Engineer\n\nRequirements\n"
        "- Strong programming expertise in Python and SQL.\n"
        "- Experience building data pipelines.\n",
        encoding="utf-8",
    )
    interviewer = Interviewer()
    brief = interviewer.start(
        {"text_path": str(resume_path)},
        [],
        {"path": str(jd_path)},
        [],
        "copilot",
    )
    assert brief["projects"] == []
    assert [entry["name"] for entry in brief["resume_experiences"]] == ["AI/ML Research Intern"]
    assert brief["resume_experiences"][0]["organization"] == "Thadomal Shahani Engineering College"
    assert brief["resume_experiences"][0]["repo"] is None
    assert "without a linked repository" in brief["summary"]
    assert interviewer.queue
    first = interviewer.queue[0]
    assert first.project == "AI/ML Research Intern"
    assert first.evidence and first.evidence[0]["type"] == "resume"
    report = interviewer.report()
    assert report["projects"] == []
    assert report["resume_experiences"][0]["name"] == "AI/ML Research Intern"
    assert any("experience" in note["text"].lower() for note in interviewer.notes()["unclear"])


@pytest.mark.skipif(shutil.which("git") is None, reason="git is not available")
def test_experience_with_a_matched_repo_is_a_verified_project(tmp_path):
    repo = tmp_path / "e-jepa"
    repo.mkdir()
    (repo / "benchmark.py").write_text(
        "import argparse\n\n\ndef benchmark():\n    parser = argparse.ArgumentParser()\n    return parser\n",
        encoding="utf-8",
    )
    for args in (
        ["init", "-q"],
        ["config", "user.name", "Jane Doe"],
        ["config", "user.email", "jane@example.com"],
        ["add", "."],
        ["commit", "-q", "-m", "Add benchmark CLI"],
    ):
        subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)

    resume_path = tmp_path / "resume.txt"
    resume_path.write_text(
        "Jane Doe\njane@example.com\n\n"
        "Experience\n"
        "Software Engineering Intern - E-JEPA June 2026 - August 2026\n"
        "- Built a Python CLI for E-JEPA benchmarking with argparse.\n\n"
        "Projects\n"
        "Unlinked Notes | Markdown\n"
        "- Built a note search tool in Python.\n",
        encoding="utf-8",
    )
    jd_path = tmp_path / "jd.txt"
    jd_path.write_text(
        "Title: Data Engineer\n\nRequirements\n"
        "- Strong programming expertise in Python.\n",
        encoding="utf-8",
    )
    interviewer = Interviewer()
    brief = interviewer.start(
        {"text_path": str(resume_path)},
        [{"name": "e-jepa", "path": str(repo)}],
        {"path": str(jd_path)},
        [],
        "copilot",
    )
    names = [project["name"] for project in brief["projects"]]
    assert "Software Engineering Intern" in names
    # Every resume project appears once. A project with no linked repository
    # stays in the list with repo null, build_status unknown and claims marked
    # unverifiable, and it is interviewed from its resume claims.
    assert "Unlinked Notes" in names
    unlinked = next(project for project in brief["projects"] if project["name"] == "Unlinked Notes")
    assert unlinked["repo"] is None
    assert unlinked["build_status"] == "unknown"
    assert unlinked["claims"] and all(claim["status"] == "unverifiable" for claim in unlinked["claims"])
    resume_projects = brief["resume_projects"]
    listed = next(entry for entry in resume_projects if entry["name"] == "Unlinked Notes")
    assert listed["repo"] is None
    assert listed["claims"]
    matched = next(entry for entry in brief["resume_experiences"] if entry["name"] == "Software Engineering Intern")
    assert matched["repo"] == "e-jepa"
    verdicts = interviewer.verdicts["Software Engineering Intern"]
    assert verdicts and all(
        verdict.checks for verdict in verdicts
    )
    assert any(verdict.status == "verified" for verdict in verdicts)
    assert [entry["name"] for entry in brief["resume_experiences"]] == ["Software Engineering Intern"]
    report = interviewer.report()
    report_names = [project["name"] for project in report["projects"]]
    assert "Unlinked Notes" in report_names
    unlinked_verdict = next(project for project in report["projects"] if project["name"] == "Unlinked Notes")
    assert unlinked_verdict["repo"] is None
    assert unlinked_verdict["verdict"] == "Inconclusive"
    assert any(entry["name"] == "Unlinked Notes" for entry in report["resume_projects"])
    assert any("project" in note["text"].lower() for note in interviewer.notes()["unclear"])
    assert any(probe.project == "Unlinked Notes" for probe in interviewer.queue)


# --------------------------------------------------------------- roadmap
@pytest.mark.parametrize(
    "line, expected",
    [
        ("홍길동", "홍길동"),
        ("박지민", "박지민"),
        ("李小龙", "李小龙"),
        ("محمد بن علي", "محمد بن علي"),
        ("अमित शर्मा", "अमित शर्मा"),
        ("José Álvarez", "José Álvarez"),
        ("Łukasz Żółć", "Łukasz Żółć"),
        ("Seoul, Republic of Korea", ""),
        ("+91 98765 43210", ""),
    ],
)
def test_candidate_name_accepts_major_scripts(line, expected):
    assert names.candidate_name(line) == expected


@pytest.mark.parametrize(
    "line",
    [
        "+91 98765 43210",
        "+44 20 7946 0958",
        "+81 90-1234-5678",
        "+86 138 0013 8000",
        "+55 11 91234-5678",
    ],
)
def test_international_phones_are_contact_details_not_names(line):
    assert names.looks_like_contact(line)
    assert names.candidate_name(line) == ""


def test_resume_with_international_name_splits_a_packet(tmp_path):
    path = tmp_path / "resume.txt"
    path.write_text(
        "홍길동\n+82 10-1234-5678\n\nPROJECTS\nLedger API | Python\n- Built a REST API in Python.\n",
        encoding="utf-8",
    )
    doc = resume.parse(str(path))
    assert doc.name == "홍길동"
    assert [project.name for project in doc.projects] == ["Ledger API"]
    assert "+82 10-1234-5678" in doc.contact


def test_extracted_projects_never_duplicate_a_deterministic_entry():
    doc = engine_resume.ResumeDoc(
        name="Jane Doe",
        contact="",
        projects=[
            engine_resume.ResumeProject(
                name="Ledger API",
                url="https://github.com/jane/ledger-api",
                descriptor="",
                dates="",
                claims=[engine_resume.Claim("Built a REST API in Python", "Built a REST API in Python.", 0)],
                order=0,
                id="p1",
            )
        ],
        sections={},
        text="Built a REST API in Python.\n",
        source="text",
        confidence=0.9,
    )
    payload = {
        "projects": [
            {"name": "ledger-api", "url": "", "claims": []},
            {"name": "Another Name", "url": "https://github.com/jane/ledger-api", "claims": []},
            {
                "name": "Re-read Of Same",
                "url": "",
                "claims": [{"text": "Built a REST API in Python", "quote": "Built a REST API in Python."}],
            },
            {
                "name": "Notes Search",
                "url": "",
                "claims": [{"text": "Search notes quickly", "quote": "Built a note search tool."}],
            },
        ]
    }
    updated = resume.apply_extracted_projects(doc, payload)
    assert [project.name for project in updated.projects] == ["Ledger API", "Notes Search"]
    assert updated.confidence <= 0.7
    assert any("low confidence" in warning for warning in updated.warnings)


def test_low_confidence_parse_gets_model_projects_and_review_skips_the_model(tmp_path, monkeypatch):
    log = tmp_path / "calls.jsonl"
    monkeypatch.setenv("INTERVIEW_MODEL_CMD", '"%s" "%s"' % (sys.executable, FAKE))
    monkeypatch.setenv("INTERVIEW_CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.setenv("FAKE_LOG_FILE", str(log))
    monkeypatch.setenv("FAKE_MODE", "words")

    def structure_calls():
        if not log.exists():
            return 0
        return sum(
            1
            for line in log.read_text(encoding="utf-8").splitlines()
            if '"task": "resume_structure"' in line
        )

    resume_path = tmp_path / "resume.txt"
    resume_path.write_text(
        "Sample Resume 2\njane@example.com\n\nSKILLS\nPython SQL Docker\n\nPROJECTS\n"
        "Ledger API | Python\n- Built a REST API in Python.\n",
        encoding="utf-8",
    )
    jd_path = tmp_path / "jd.txt"
    jd_path.write_text("Title: Backend Engineer\n\nRequirements\n- Python and REST APIs.\n", encoding="utf-8")
    interviewer = Interviewer()
    brief = interviewer.start({"text_path": str(resume_path)}, [], {"path": str(jd_path)}, [], "copilot")
    assert interviewer.resume.confidence < 0.6
    names = [project["name"] for project in brief["resume_projects"]]
    assert "Ledger API" in names
    assert len(names) == 2
    assert interviewer.model_usage["resume_structure"]["used"] == 1
    assert any("low confidence" in warning for warning in interviewer.ingest_warnings)
    assert structure_calls() == 1

    # A human review is never second-guessed: the model is not even asked.
    parsed = resume.parse(str(resume_path))
    review_path = tmp_path / "review.json"
    review_path.write_text(json.dumps(resume.review_payload(parsed)), encoding="utf-8")
    reviewed = Interviewer()
    reviewed.start(
        {"text_path": str(resume_path), "review_path": str(review_path)},
        [],
        {"path": str(jd_path)},
        [],
        "copilot",
    )
    assert reviewed.resume.reviewed
    assert "resume_structure" not in reviewed.model_usage
    assert structure_calls() == 1


def test_cli_and_interviewer_thread_pages_and_review(tmp_path, monkeypatch):
    from app import cli

    seen = {}
    real_parse = engine_resume.parse

    def recording_parse(path, review_path=None, pages=None):
        seen["parse"] = (str(path), review_path, pages)
        return real_parse(str(path))

    monkeypatch.setattr(engine_resume, "parse", recording_parse)
    sample = tmp_path / "resume.txt"
    sample.write_text("Jane Doe\njane@example.com\n\nProjects\nLedger API | Python\n- Built an API.\n", encoding="utf-8")
    assert cli.main(["resume", str(sample), "--pages", "2-3", "--review", "review.json"]) == 0
    assert seen["parse"] == (str(sample), "review.json", "2-3")

    resume_text = tmp_path / "plain.txt"
    resume_text.write_text(
        "Jane Doe\njane@example.com\n\nProjects\nLedger API | Python\n- Built an API in Python.\n", encoding="utf-8"
    )
    jd_path = tmp_path / "jd.txt"
    jd_path.write_text("Title: Backend Engineer\n\nRequirements\n- Python.\n", encoding="utf-8")
    captured = {}
    real_fallback = engine_resume.parse_with_fallback

    def recording_fallback(text_path, pdf_path=None, review_path=None, docx_path=None, pages=None):
        captured.update(pages=pages, review_path=review_path)
        return real_fallback(text_path, review_path=review_path, docx_path=docx_path)

    monkeypatch.setattr(engine_resume, "parse_with_fallback", recording_fallback)
    interviewer = Interviewer()
    interviewer.start(
        {"text_path": str(resume_text), "pages": "3", "review_path": "r.json"},
        [],
        {"path": str(jd_path)},
        [],
        "copilot",
    )
    assert captured == {"pages": "3", "review_path": "r.json"}
