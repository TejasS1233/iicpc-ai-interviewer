"""Real-world formats and the new reader tasks."""
from __future__ import annotations

import json
import subprocess
import sys
import zipfile
from pathlib import Path

from app.engine import llm, resume

ROOT = Path(__file__).resolve().parents[1]
FAKE = ROOT / "tests" / "fakes" / "model.py"
REAL = ROOT / "examples" / "real"


def _docx(path: Path) -> Path:
    ns = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    paragraphs = [
        "Priya Raman",
        "priya.raman@example.com",
        "SKILLS",
        "Python, SQL, Git",
        "PROJECTS",
        "Ledger API - Python service (2024 - 2025)",
        "https://github.com/priya-raman/ledger-api",
        "- Built a REST API in Python with SQLite storage.",
        "- Wrote 20 unit tests with pytest.",
    ]
    body = "".join(
        "<w:p><w:r><w:t>%s</w:t></w:r></w:p>" % text.replace("&", "&amp;").replace("<", "&lt;")
        for text in paragraphs
    )
    body += (
        "<w:tbl><w:tr><w:tc><w:p><w:r><w:t>Python</w:t></w:r></w:p></w:tc>"
        "<w:tc><w:p><w:r><w:t>Tools</w:t></w:r></w:p></w:tc></w:tr></w:tbl>"
    )
    document = '<w:document xmlns:w="%s"><w:body>%s</w:body></w:document>' % (ns, body)
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("[Content_Types].xml", "<Types/>")
        archive.writestr("word/document.xml", document)
    return path


def test_wrapped_jd_bullets_join_without_losing_text(corpus):
    path = corpus.job("candidate_02")
    raw = path.read_text(encoding="utf-8")
    requirements = resume.requirement_lines(str(path))
    assert len(requirements) == 6
    assert "exceptions." in requirements[0].text
    assert requirements[0].quote in raw
    assert requirements[-1].category == "preferred"


def test_prose_jd_requirements_and_categories():
    path = REAL / "job_paragraphs.txt"
    raw = path.read_text(encoding="utf-8")
    requirements = resume.requirement_lines(str(path))
    assert len(requirements) == 5
    assert requirements[0].text.startswith("We are looking for an engineer")
    assert any("Terraform" in item.text for item in requirements if item.category == "preferred")
    for item in requirements:
        assert item.quote in raw
        assert "salary" not in item.text.lower()
        assert "Send your resume" not in item.text


def test_table_jd_requirements_skip_headers_and_benefits():
    path = REAL / "job_table.md"
    raw = path.read_text(encoding="utf-8")
    requirements = resume.requirement_lines(str(path))
    assert len(requirements) == 6
    assert [item.category for item in requirements].count("preferred") == 2
    assert all("Health insurance" not in item.text for item in requirements)
    assert all(item.quote in raw for item in requirements)


def test_inline_category_line_keeps_single_item(tmp_path):
    path = tmp_path / "job.txt"
    path.write_text(
        "Requirements\n\nMust have: Python, SQL, Git\n\nNice to have: Docker\n", encoding="utf-8"
    )
    requirements = resume.requirement_lines(str(path))
    assert len(requirements) == 2
    assert requirements[0].category == "required"
    assert requirements[1].category == "preferred"
    assert requirements[1].text == "Docker"


def test_markdown_resume_parses_projects_and_experience():
    path = REAL / "resume_markdown.md"
    raw = path.read_text(encoding="utf-8")
    doc = resume.parse(path)
    assert doc.name == "Priya Raman"
    names = [project.name for project in doc.projects]
    assert names == ["RoutePlanner", "ShelfSense"]
    assert [project.name for project in doc.experiences] == ["Data Platform Intern"]
    route = doc.projects[0]
    assert route.url == "https://github.com/priya-raman/routeplanner"
    assert any("REST API" in claim.text for claim in route.claims)
    for project in doc.projects + doc.experiences:
        for claim in project.claims:
            assert claim.quote in raw, claim.quote


def test_wrapped_resume_parses_experience_and_clean_names():
    path = REAL / "resume_wrapped.txt"
    raw = path.read_text(encoding="utf-8")
    doc = resume.parse(path)
    names = [project.name for project in doc.experiences]
    assert "LedgerLite" in names and "TaskQueue" in names
    assert [project.name for project in doc.projects] == ["Planner Notes"]
    ledger = next(project for project in doc.experiences if project.name == "LedgerLite")
    assert ledger.url == "https://github.com/arun-mehta/ledger-lite.git"
    assert ledger.dates == "2024-01 - 2024-06"
    assert all(claim.quote in raw for claim in ledger.claims)
    assert any("transaction wrapper" in claim.text for claim in ledger.claims)


def test_docx_resume_is_read_without_extra_packages(tmp_path):
    path = _docx(tmp_path / "resume.docx")
    doc = resume.parse(path)
    assert doc.name == "Priya Raman"
    assert doc.source == "docx"
    assert [project.name for project in doc.projects] == ["Ledger API"]
    assert doc.projects[0].claims
    assert any("REST API" in claim.text for claim in doc.projects[0].claims)


def test_resume_structure_model_task_is_grounded_and_cached(tmp_path, monkeypatch):
    counter = tmp_path / "calls.txt"
    monkeypatch.setenv("FAKE_COUNTER", str(counter))
    command = '"%s" "%s"' % (sys.executable, FAKE)
    config = llm.Config(command=command, timeout=20, cache_dir=str(tmp_path / "cache"))
    text = "Random Heading\nBuilt a parser in Python for logs\n"
    first = llm.resume_structure(text, "text", config)
    assert first.used
    assert first.status == "fresh"
    project = first.payload["projects"][0]
    assert project["claims"][0]["quote"] in text
    second = llm.resume_structure(text, "text", config)
    assert second.status == "cached"
    assert len(counter.read_text(encoding="utf-8").splitlines()) == 1
    monkeypatch.setenv("FAKE_RESUME_MODE", "invent")
    fresh_config = llm.Config(command=command, timeout=20, cache_dir=str(tmp_path / "cache2"))
    bad = llm.resume_structure(text, "text", fresh_config)
    assert not bad.used
    assert "rejected" in bad.status


def test_paragraph_requirements_model_task_rejects_invented_requirement(tmp_path, monkeypatch):
    command = '"%s" "%s"' % (sys.executable, FAKE)
    text = "We are a small team.\nYou must be able to write clear tests.\n"
    config = llm.Config(command=command, timeout=20, cache_dir=str(tmp_path / "cache"))
    good = llm.paragraph_requirements(text, config)
    assert good.used
    item = good.payload["requirements"][0]
    assert item["quote"] in text
    cached = llm.paragraph_requirements(text, config)
    assert cached.status == "cached"
    monkeypatch.setenv("FAKE_PARAGRAPH_MODE", "invent")
    bad = llm.paragraph_requirements(text, llm.Config(command=command, timeout=20, cache_dir=str(tmp_path / "cache3")))
    assert not bad.used
    assert "rejected" in bad.status


def test_cli_parses_resume_job_and_writes_review(tmp_path):
    review = tmp_path / "review.json"
    done = subprocess.run(
        [sys.executable, "-m", "app.cli", "resume", str(REAL / "resume_markdown.md"), "--write-review", str(review)],
        cwd=str(ROOT), capture_output=True, text=True, timeout=60,
    )
    assert done.returncode == 0, done.stderr
    payload = json.loads(done.stdout)
    assert payload["name"] == "Priya Raman"
    assert review.exists()
    template = json.loads(review.read_text(encoding="utf-8"))
    assert template["review_version"] == 1
    applied = tmp_path / "reviewed.txt"
    applied.write_text((REAL / "resume_markdown.md").read_text(encoding="utf-8"), encoding="utf-8")
    Path(str(applied) + ".review.json").write_text(json.dumps(template), encoding="utf-8")
    done = subprocess.run(
        [sys.executable, "-m", "app.cli", "resume", str(applied)],
        cwd=str(ROOT), capture_output=True, text=True, timeout=60,
    )
    assert done.returncode == 0, done.stderr
    assert json.loads(done.stdout)["reviewed"] is True
    done = subprocess.run(
        [sys.executable, "-m", "app.cli", "job", str(REAL / "job_table.md")],
        cwd=str(ROOT), capture_output=True, text=True, timeout=60,
    )
    assert done.returncode == 0, done.stderr
    job = json.loads(done.stdout)
    assert len(job["requirements"]) == 6
    assert job["role"]["id"] in {"backend", "database"}
