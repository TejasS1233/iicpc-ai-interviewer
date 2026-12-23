"""Hold-out harness tests: fixed per-field labels, metrics and invariants.

The real hold-out files (scripts/holdout/) are not committed. These tests build
a wider labelled corpus in a temporary folder from plain text, Markdown and
DOCX resumes in several formats and scripts, plus job descriptions, and check
every labelled field, the per-field accuracy report and the invariants that
must hold for any document.
"""
from __future__ import annotations

import importlib.util
import json
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "check_holdout.py"


def _load():
    spec = importlib.util.spec_from_file_location("check_holdout", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


holdout = _load()


def _docx(path: Path, paragraphs: list[str]) -> None:
    ns = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    body = "".join(
        "<w:p><w:r><w:t>%s</w:t></w:r></w:p>" % text.replace("&", "&amp;").replace("<", "&lt;")
        for text in paragraphs
    )
    document = '<w:document xmlns:w="%s"><w:body>%s</w:body></w:document>' % (ns, body)
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("[Content_Types].xml", "<Types/>")
        archive.writestr("word/document.xml", document)


TEXTS = {
    "classic.txt": (
        "Priya Raman\n"
        "priya.raman@example.com | +91 98765 43210 | github.com/priya-raman\n\n"
        "SUMMARY\n"
        "Backend engineer.\n\n"
        "SKILLS\n"
        "Python, SQL, Docker\n\n"
        "EXPERIENCE\n"
        "Software Engineer | Acme Labs | 2022 - Present\n"
        "- Built payment APIs in Python.\n\n"
        "PROJECTS\n"
        "Ledger API | Python | 2024\n"
        "https://github.com/priya-raman/ledger-api\n"
        "- Built a REST API with SQLite storage.\n"
        "- Wrote 20 unit tests with pytest.\n\n"
        "EDUCATION\n"
        "Bachelor of Technology in Computer Science, Anna University, 2016 - 2020\n"
    ),
    "academic.txt": (
        "Dr. Amara Okafor\n"
        "amara.okafor@example.org | +44 20 7946 0958\n\n"
        "EDUCATION\n"
        "PhD in Computational Biology, University of Lagos, 2018 - 2022\n"
        "BSc in Biochemistry, University of Ibadan, 2014 - 2018\n\n"
        "CERTIFICATIONS\n"
        "Certified Data Analyst, 2023\n"
        "Good Clinical Practice, 2021\n\n"
        "ACHIEVEMENTS\n"
        "Best Paper Award, 2022\n"
        "Dean's List, 2017\n\n"
        "ACTIVITIES\n"
        "Volunteer Tutor, Community Science Club\n"
    ),
    "template.txt": (
        "FirstName LastName\n"
        "Email address here\n"
        "(XXX) XXX-XXXX\n\n"
        "SKILLS\n"
        "Name of skill/expertise\n\n"
        "EXPERIENCE\n"
        "Title of Role | Organization Name | Month Year\n"
        "\u2022 Bullet point of transferable skills or accomplishments\n\n"
        "EDUCATION\n"
        "University Name\n"
    ),
    "unnamed.txt": (
        "SKILLS\n"
        "Rust, PostgreSQL\n\n"
        "PROJECTS\n"
        "Queue Runner | Rust\n"
        "- Built a job queue in Rust with PostgreSQL.\n"
        "- Added retry and backoff support.\n\n"
        "- Fast parser in Rust.\n"
    ),
    "international.txt": (
        "\u674e\u4f1f\n"
        "li.wei@example.cn | +86 138 0013 8000 | linkedin.com/in/liwei\n\n"
        "SKILLS\n"
        "Go, Kubernetes, Linux\n\n"
        "EXPERIENCE\n"
        "Site Reliability Engineer | CloudWorks | 2021 - Present\n"
        "- Managed Kubernetes clusters across three regions.\n\n"
        "PROJECTS\n"
        "Mesh Dashboard | Go\n"
        "- Built a service mesh dashboard in Go.\n"
    ),
    "noisy.txt": (
        "Random notes without any resume structure\n"
        "just a line or two\n"
    ),
    "jd_01.txt": (
        "Title: Platform Engineer\n\n"
        "Requirements\n"
        "- Strong Python and SQL skills.\n"
        "- Experience building REST APIs.\n"
        "- Familiarity with Docker and Linux.\n"
    ),
    "jd_02.md": (
        "# Data Engineer\n\n"
        "## What you'll bring\n"
        "- Experience with Python and SQL.\n"
        "- Familiarity with Airflow or a similar scheduler.\n"
    ),
}

# Fixed per-field expectations for the synthetic labelled corpus.
EXPECTED = {
    "classic.txt": {
        "kind": "resume",
        "name": "Priya Raman",
        "contact": "email,phone,url",
        "projects": 1,
        "experiences": 1,
        "skills": 3,
        "items": 1,
        "tier1": 0,
        "tier2": 1,
        "tier3": 0,
        "confidence": 0.98,
    },
    "academic.txt": {
        "kind": "resume",
        "name": "Dr. Amara Okafor",
        "contact": "email,phone",
        "projects": 0,
        "experiences": 0,
        "skills": 0,
        "items": 7,
        "tier1": 2,
        "tier2": 4,
        "tier3": 1,
        "confidence": 1.0,
    },
    "docx_resume.docx": {
        "kind": "resume",
        "name": "Mateo Garc\u00eda",
        "contact": "email,phone,url",
        "projects": 1,
        "experiences": 1,
        "skills": 3,
        "items": 1,
        "tier1": 0,
        "tier2": 1,
        "tier3": 0,
        "confidence": 0.98,
    },
    "international.txt": {
        "kind": "resume",
        "name": "\u674e\u4f1f",
        "contact": "email,phone,url",
        "projects": 1,
        "experiences": 1,
        "skills": 3,
        "items": 0,
        "tier1": 0,
        "tier2": 0,
        "tier3": 0,
        "confidence": 0.91,
    },
    "jd_01.txt": {"kind": "jd", "requirements": 3},
    "jd_02.md": {"kind": "jd", "requirements": 2},
    "noisy.txt": {
        "kind": "resume",
        "name": "",
        "contact": "",
        "projects": 0,
        "experiences": 0,
        "skills": 0,
        "items": 0,
        "tier1": 0,
        "tier2": 0,
        "tier3": 0,
        "confidence": 0.0,
    },
    "template.txt": {
        "kind": "resume",
        "name": "",
        "contact": "",
        "projects": 0,
        "experiences": 0,
        "skills": 0,
        "items": 0,
        "tier1": 0,
        "tier2": 0,
        "tier3": 0,
        "confidence": 0.0,
    },
    "unnamed.txt": {
        "kind": "resume",
        "name": "",
        "contact": "",
        "projects": 1,
        "experiences": 0,
        "skills": 2,
        "items": 0,
        "tier1": 0,
        "tier2": 0,
        "tier3": 0,
        "confidence": 0.5,
    },
}

RESUME_FIELDS = (
    "name",
    "contact",
    "projects",
    "experiences",
    "skills",
    "items",
    "tier1",
    "tier2",
    "tier3",
    "confidence",
)


@pytest.fixture(scope="module")
def corpus_dir(tmp_path_factory) -> Path:
    directory = tmp_path_factory.mktemp("holdout_corpus")
    for name, text in TEXTS.items():
        (directory / name).write_text(text, encoding="utf-8")
    _docx(
        directory / "docx_resume.docx",
        [
            "Mateo Garc\u00eda",
            "mateo.garcia@example.com | +34 612 345 678 | github.com/mgarcia",
            "SKILLS",
            "Go, Docker, PostgreSQL",
            "EXPERIENCE",
            "Backend Engineer | Soluciones Sur | 2021 - Present",
            "- Built billing services in Go.",
            "PROJECTS",
            "Fleet Tracker | Go",
            "https://github.com/mgarcia/fleet-tracker",
            "- Built a fleet tracking API in Go.",
            "- Added PostgreSQL storage and Docker packaging.",
            "EDUCATION",
            "BSc in Computer Science, Universidad de Sevilla, 2017 - 2021",
        ],
    )
    return directory


def _rows_by_label(rows: list[dict]) -> dict[str, dict]:
    return {row.get("label") or row["file"]: row for row in rows}


def test_wider_corpus_matches_fixed_per_field_labels(corpus_dir):
    rows = holdout.collect(str(corpus_dir))
    by_label = _rows_by_label(rows)
    assert set(by_label) == set(EXPECTED)
    for label, wanted in EXPECTED.items():
        row = by_label[label]
        assert not row.get("error"), "%s: %s" % (label, row.get("error"))
        for field, value in wanted.items():
            if field == "confidence":
                assert row[field] == pytest.approx(value, abs=0.011), label
            else:
                assert row[field] == value, "%s.%s" % (label, field)
    assert holdout.invariants(rows) == []

    # Template and unnamed documents are flagged, not silently trusted.
    assert by_label["template.txt"]["template"] is True
    assert by_label["template.txt"]["confidence"] <= holdout.TEMPLATE_CONFIDENCE_CAP
    assert by_label["template.txt"]["name_suspicious"] is False
    assert by_label["unnamed.txt"]["unnamed"] is True
    assert by_label["unnamed.txt"]["confidence"] <= holdout.UNNAMED_CONFIDENCE_CAP
    # A missing parse never turns into a contradiction.
    for row in rows:
        if row["kind"] == "resume":
            assert row["bad_quotes"] == 0
            assert row["contradicted_without_repo"] == 0


def test_extracted_claims_and_quotes_cover_each_format(corpus_dir):
    rows = _rows_by_label(holdout.collect(str(corpus_dir)))
    for label in ("classic.txt", "academic.txt", "docx_resume.docx", "international.txt", "unnamed.txt"):
        assert rows[label]["claims"] > 0, label
        assert rows[label]["bad_quotes"] == 0, label
        assert rows[label]["contradicted_without_repo"] == 0, label


def test_labels_round_trip_and_per_field_metrics(corpus_dir, tmp_path):
    rows = holdout.collect(str(corpus_dir))
    labels_path = tmp_path / "labels.json"
    labels_path.write_text(json.dumps(holdout.regenerate_labels(rows), indent=2), encoding="utf-8")
    labels = holdout.load_labels(str(labels_path))

    assert holdout.compare(rows, labels) == []
    metrics = {entry["field"]: entry for entry in holdout.field_metrics(rows, labels)}
    for field in ("name", "contact", "projects", "experiences", "skills", "items", "tier1", "tier2", "tier3", "confidence", "requirements"):
        assert field in metrics, field
        assert metrics[field]["accuracy"] == 1.0, field
    assert metrics["name"]["total"] == 7
    assert metrics["requirements"]["total"] == 2

    broken = [dict(row) for row in rows]
    for row in broken:
        if row["label"] == "classic.txt":
            row["name"] = "Wrong Person"
        if row["label"] == "jd_01.txt":
            row["requirements"] = 99
    mismatches = holdout.compare(broken, labels)
    assert any("classic.txt: name is 'Wrong Person'" in item for item in mismatches)
    assert any("jd_01.txt: requirements is 99" in item for item in mismatches)
    broken_metrics = {entry["field"]: entry for entry in holdout.field_metrics(broken, labels)}
    assert broken_metrics["name"]["correct"] == 6
    assert broken_metrics["name"]["total"] == 7
    assert broken_metrics["requirements"]["correct"] == 1
    assert broken_metrics["projects"]["accuracy"] == 1.0


def test_compare_confidence_tolerance_and_missing_rows(corpus_dir):
    rows = holdout.collect(str(corpus_dir))
    labels = holdout.regenerate_labels(rows)["rows"]
    for entry in labels:
        if entry["label"] == "classic.txt":
            entry["confidence"] = 0.97  # within 0.011 tolerance
    assert holdout.compare(rows, labels) == []
    for entry in labels:
        if entry["label"] == "classic.txt":
            entry["confidence"] = 0.80
    assert any("confidence" in item for item in holdout.compare(rows, labels))
    extra = holdout.regenerate_labels(rows)
    extra["rows"].append({"label": "ghost.txt", "kind": "resume", "name": ""})
    mismatches = holdout.compare(rows, extra["rows"])
    assert any("ghost.txt: missing from the hold-out run" in item for item in mismatches)


def test_invariants_catch_each_violation(corpus_dir):
    rows = holdout.collect(str(corpus_dir))
    base = next(row for row in rows if row["label"] == "classic.txt")

    def problems_for(**changes) -> str:
        row = dict(base)
        row.update(changes)
        return "\n".join(holdout.invariants([row]))

    assert "not verbatim" in problems_for(bad_quotes=2)
    assert "contradicted with no repository" in problems_for(contradicted_without_repo=1)
    assert "template heading" in problems_for(name_suspicious=True)
    assert "exceeds the 0.25 cap" in problems_for(template=True, confidence=0.8)
    assert "exceeds the 0.50 cap" in problems_for(unnamed=True, template=False, confidence=0.8)
    assert "outside 0..1" in problems_for(confidence=1.4)
    assert "parser error" in problems_for(error="ValueError: boom")
    assert "entries were extracted" in problems_for(needs_page_range=True, projects=2)

    packet_ok = dict(base)
    packet_ok.update(needs_page_range=True, projects=0, experiences=0, items=0, claims=0, name="")
    assert holdout.invariants([packet_ok]) == []


def test_check_holdout_cli_writes_labels_and_passes_check(corpus_dir, tmp_path, capsys):
    labels = tmp_path / "labels.json"
    assert holdout.main(["--dir", str(corpus_dir), "--labels", str(labels), "--write-labels"]) == 0
    capsys.readouterr()
    assert labels.exists()
    assert holdout.main(["--dir", str(corpus_dir), "--labels", str(labels), "--check"]) == 0
    captured = capsys.readouterr()
    assert "Per-field accuracy" in captured.err
    assert "all labelled expectations and invariants hold" in captured.err
    payload = json.loads(labels.read_text(encoding="utf-8"))
    assert {row["label"] for row in payload["rows"]} == set(EXPECTED)
