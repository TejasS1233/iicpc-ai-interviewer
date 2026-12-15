"""Build the construction-labelled calibration set.

Truth comes from construction, not from a model's opinion. For every candidate
we decide, before writing anything:

- which technologies really occur in source or a manifest;
- how many test functions exist, and what the captured run reported;
- whether the build failed, and how much of the history the candidate authored;
- which resume claims are therefore supported, contradicted or unverifiable.

The resume, PDF, git history and build logs are then generated from those
facts. That makes every label auditable against a file in the generated set.

The set is 40 triads: one specification answered strongly, partly and weakly.
That gives 120 candidates and lets ranking be checked within a triad where the
only difference is the answer.

Usage:

    .venv\\Scripts\\python.exe scripts/build_calibration.py --write-manifest
    .venv\\Scripts\\python.exe scripts/build_calibration.py --build DIR
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import stat
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "calibration" / "manifest.json"

ROLE_ORDER = [
    ("backend", "backend"),
    ("frontend", "frontend"),
    ("fullstack", "fullstack"),
    ("data", "data"),
    ("ml", "data"),
    ("devops", "infrastructure"),
    ("mobile", "mobile"),
    ("security", "security"),
    ("design", "design"),
    ("product", "product"),
    ("writing", "content"),
    ("research", "research"),
    ("general", "general"),
]
NON_CODE = {"design", "product", "writing", "research", "general"}
LANGUAGES = ["python", "javascript", "java", "c"]
FORMATS = ["text", "pdf_single", "pdf_two_col", "markdown"]
SHAPES = ["solo", "shared", "bulk", "master", "monorepo", "fork", "none"]
PROFILES = ["honest", "inflated", "phantom", "failing", "mixed", "metric", "strict_libs"]
ANSWERS = ["strong", "partial", "weak"]
TRIADS = 40

NAMES = [
    "Aarav Menon", "Lalrinpuii Chhangte", "Rimjhim Hazarika", "Vanlalruata Pachuau",
    "Zoravar Sandhu", "Dhruv Vaghela", "Anjali Nambiar", "Meera Iyer", "Tenzin Norbu",
    "Kavya Reddy", "Arjun Deshpande", "Nongthombam Devi", "Farhan Qureshi", "Ishita Bose",
    "Rohan Kulkarni", "Sneha Patil", "Tashi Dorji", "Aditya Rao", "Priyanka Das",
    "Vikram Chauhan", "Ananya Pillai", "Harsh Vardhan", "Neha Sharma", "Karan Bhatia",
    "Divya Nair", "Manish Yadav", "Pooja Kamble", "Rahul Verma", "Sara Khan",
    "Nikhil Joshi", "Tara Menon", "Amit Ghosh", "Ritu Agarwal", "Sanjay Lal",
    "Bhavna Shah", "Deepak Mishra", "Lakshmi Rajan", "Imran Sheikh", "Anjali Rawat",
    "Yash Thakur",
]
PLACES = [
    "Aizawl, Mizoram", "Guwahati, Assam", "Pune, Maharashtra", "Kochi, Kerala",
    "Jaipur, Rajasthan", "Bhopal, Madhya Pradesh", "Bhubaneswar, Odisha",
    "Dehradun, Uttarakhand", "Nagpur, Maharashtra", "Coimbatore, Tamil Nadu",
]
PROJECTS = [
    "Kestrel Ledger", "Harbor Queue", "Juniper Index", "Marlin Tracker", "Osprey Notes",
    "Vector Loom", "Ridge Router", "Cinder Cache", "Willow Parser", "Atlas Billing",
    "Falcon Scheduler", "Cedar Search", "Lumen Board", "Ripple Wallet", "Basalt Store",
    "Quarry Sync", "Nimbus Inbox", "Sable Editor", "Tundra Maps", "Meridian Planner",
    "Onyx Chat", "Pine Ledger", "Slate Canvas", "Ember Queue", "Cobalt Index",
    "Drift Tracker", "Maple Notes", "Ivory Router", "Quartz Cache", "Larch Parser",
    "Delta Billing", "Comet Scheduler", "Grove Search", "Hollow Board", "Spruce Wallet",
    "Tidal Store", "Flint Sync", "Amber Inbox", "Vale Editor", "Rook Maps",
]
FEATURES = {
    "backend": "request router",
    "frontend": "filter panel",
    "fullstack": "checkout flow",
    "data": "ingestion pipeline",
    "ml": "scoring model",
    "devops": "deploy pipeline",
    "mobile": "offline sync",
    "security": "session gate",
    "design": "onboarding flow",
    "product": "activation plan",
    "writing": "launch essay",
    "research": "field study",
    "general": "course project",
}

# Technology display name, dependency name and a source line that really mentions it.
TECH = {
    "redis": ("Redis", "redis", "redis"),
    "postgresql": ("PostgreSQL", "psycopg2", "postgres"),
    "flask": ("Flask", "flask", "flask"),
    "sqlite": ("SQLite", "sqlite3", "sqlite"),
    "pytest": ("pytest", "pytest", "pytest"),
    "react": ("React", "react", "react"),
    "graphql": ("GraphQL", "graphql", "graphql"),
    "jwt": ("JWT", "jsonwebtoken", "jsonwebtoken"),
    "docker": ("Docker", "docker", "Dockerfile"),
    "mongodb": ("MongoDB", "mongodb", "mongo"),
    "spring": ("Spring Boot", "spring-boot-starter", "spring"),
    "hibernate": ("Hibernate", "hibernate-core", "hibernate"),
    "junit": ("JUnit", "junit", "junit"),
    "kubernetes": ("Kubernetes", "kubernetes", "kubernetes"),
    "kafka": ("Kafka", "kafka", "kafka"),
    "grpc": ("gRPC", "grpc", "grpc"),
}
TECH_POOL = {
    "python": ["redis", "postgresql", "flask", "sqlite", "pytest"],
    "javascript": ["react", "graphql", "jwt", "docker", "redis"],
    "java": ["spring", "hibernate", "junit", "docker", "postgresql"],
    "c": ["docker", "sqlite"],
}
PHANTOM_POOL = ["kubernetes", "kafka", "grpc", "redis", "postgresql"]

ROLE_REQUIREMENTS = {
    "backend": ["Build HTTP APIs with clear error handling", "Work with relational databases and indexes",
                "Write tests for the code you ship", "Explain trade-offs under load"],
    "frontend": ["Build accessible interfaces with keyboard support", "Manage component state without leaks",
                 "Test interactive behaviour", "Keep rendering fast on low-end phones"],
    "fullstack": ["Own a feature from database to interface", "Design and consume an HTTP API",
                  "Write tests at both ends", "Deploy and observe the result"],
    "data": ["Build reliable ingestion pipelines", "Model data for analysis",
             "Write and review SQL", "Validate data quality with tests"],
    "ml": ["Prepare and evaluate datasets", "Train and validate a model",
           "Measure the right metric", "Serve inference within a latency budget"],
    "devops": ["Automate infrastructure with code", "Build CI/CD pipelines",
               "Run containers in production", "Monitor and respond to incidents"],
    "mobile": ["Build offline-first mobile screens", "Manage local storage and sync",
               "Test on real device constraints", "Ship a release safely"],
    "security": ["Model threats before building", "Implement authentication and authorization",
                 "Test for injection and replay", "Monitor and audit access"],
    "design": ["Run user research and synthesize findings", "Design an interaction flow end to end",
               "Build and maintain design system components", "Test designs for accessibility"],
    "product": ["Run discovery with real users", "Prioritise a roadmap with evidence",
                "Define and track a success metric", "Align engineering and stakeholders"],
    "writing": ["Research and verify sources", "Structure an argument for a defined audience",
                "Edit to length and tone", "Publish on a deadline"],
    "research": ["Frame a research question", "Design a defensible method",
                 "Analyse results and acknowledge limits", "Communicate findings to reviewers"],
    "general": ["Explain your own work clearly", "Solve problems methodically",
                "Collaborate and take feedback", "Deliver to a deadline"],
}


def _tech_claims(spec: dict, feature: str) -> list[dict]:
    claims: list[dict] = []
    present = spec["present_techs"]
    profile = spec["profile"]
    if spec["non_code"]:
        return [
            {"text": "Led the %s from a vague brief to a finished result in six weeks." % feature,
             "kind": "ownership", "expected": "unverifiable"},
            {"text": "Interviewed %d users and rewrote the %s after the first round." % (3 + spec["index"] % 7, feature),
             "kind": "design", "expected": "unverifiable"},
            {"text": "Cut the deliverable by a third after review feedback, without losing the main point.",
             "kind": "design", "expected": "unverifiable"},
            {"text": "Chose the simpler format rather than a custom tool, because the audience had one week.",
             "kind": "design", "expected": "unverifiable"},
        ]
    if present:
        chosen = next((tech for tech in present if tech != "docker"), present[0])
        name = TECH[chosen][0]
        claims.append(
            {"text": "Built the %s with %s for durable storage and retries." % (feature, name),
             "kind": "technology", "expected": "verified"}
        )
    if profile in ("phantom", "mixed"):
        phantom = spec["phantom_tech"]
        claims.append(
            {"text": "Stored session state in %s so the service stayed stateless." % TECH[phantom][0],
             "kind": "technology", "expected": "contradicted"}
        )
    if profile == "strict_libs":
        claims.append(
            {"text": "Implemented the %s with only the standard library and no external dependencies." % feature,
             "kind": "negation", "expected": "verified"}
        )
    if profile in ("inflated", "mixed"):
        claims.append(
            {"text": "Wrote %d unit tests for the %s parser." % (spec["claimed_tests"], feature),
             "kind": "test_count", "expected": "contradicted"}
        )
    elif spec["actual_tests"] >= 3:
        claims.append(
            {"text": "Wrote %d unit tests for the %s parser." % (spec["actual_tests"], feature),
             "kind": "test_count", "expected": "verified"}
        )
    if profile == "failing":
        claims.append(
            {"text": "The build passes and all %d tests pass." % spec["actual_tests"],
             "kind": "build", "expected": "contradicted"}
        )
    if profile in ("honest", "inflated", "phantom", "failing", "mixed"):
        claims.append(
            {"text": "Reached 100 percent test coverage on the %s module." % feature,
             "kind": "coverage", "expected": "unverifiable"}
        )
    if profile == "metric":
        claims.append(
            {"text": "Reduced the median request time by 40 percent with a better index.",
             "kind": "metric", "expected": "unverifiable"}
        )
    claims.append(
        {"text": "Chose an append-only journal rather than rewriting the file in place, because an interrupted save must not lose older entries.",
         "kind": "design", "expected": "unverifiable"}
    )
    return claims


def _expanded(index: int, answer: str, entry_index: int | None = None) -> dict:
    """One candidate. `index` selects the specification; `answer` selects the
    scripted answer quality, so three calls with the same index differ only in
    how well the candidate answers."""
    entry_index = index * 3 + ANSWERS.index(answer) if entry_index is None else entry_index
    role, family = ROLE_ORDER[index % len(ROLE_ORDER)]
    non_code = role in NON_CODE
    language = "none" if non_code else LANGUAGES[index % len(LANGUAGES)]
    shape = "none" if non_code else SHAPES[index % len(SHAPES)]
    if shape == "none":
        shape = "solo"
    profile = "honest" if non_code else PROFILES[index % len(PROFILES)]
    format_name = FORMATS[index % len(FORMATS)]
    project = PROJECTS[index % len(PROJECTS)]
    feature = FEATURES[role]
    name = NAMES[index % len(NAMES)]
    handle = "cand-%03d" % index
    slug = project.lower().replace(" ", "-")
    actual_tests = 0 if non_code else 6 + index % 18
    present: list[str] = []
    phantom = None
    no_deps = profile == "strict_libs"
    if not non_code and not no_deps:
        pool = TECH_POOL[language]
        present = [pool[index % len(pool)], pool[(index + 1) % len(pool)]]
        present = list(dict.fromkeys(present))
        candidates = [tech for tech in PHANTOM_POOL if tech not in present]
        phantom = candidates[index % len(candidates)]
    elif not non_code:
        phantom = PHANTOM_POOL[index % len(PHANTOM_POOL)]
    claimed_tests = actual_tests
    if profile in ("inflated", "mixed"):
        claimed_tests = actual_tests * 5 + 10
    spec = {
        "index": index,
        "id": "cal_%03d" % entry_index,
        "triad": index,
        "answer": answer,
        "split": "dev" if index % 2 == 0 else "test",
        "role": role,
        "family": family,
        "non_code": non_code,
        "language": language,
        "format": format_name,
        "shape": shape,
        "profile": profile,
        "name": name,
        "handle": handle,
        "project": project,
        "slug": slug,
        "feature": feature,
        "location": PLACES[index % len(PLACES)],
        "actual_tests": actual_tests,
        "claimed_tests": claimed_tests,
        "present_techs": present,
        "phantom_tech": phantom,
        "no_deps": no_deps,
        "build_ok": profile != "failing",
    }
    claims = _tech_claims(spec, feature)
    spec["claims"] = claims
    spec["repo_url"] = "https://gitforge.example/%s/%s" % (handle, slug)
    contradicted = sum(1 for claim in claims if claim["expected"] == "contradicted")
    verified = sum(1 for claim in claims if claim["expected"] == "verified")
    if non_code:
        verdict = "Author" if answer == "strong" else "Inconclusive"
    elif contradicted >= 2:
        verdict = "Not Author"
    elif contradicted == 1:
        verdict = "Inconclusive" if answer == "strong" else "Not Author"
    elif answer == "strong" and verified >= 2:
        verdict = "Author"
    else:
        verdict = "Inconclusive"
    spec["expected_project_verdict"] = verdict
    spec["expected_overall"] = verdict
    return spec


def candidates() -> list[dict]:
    out: list[dict] = []
    for triad in range(TRIADS):
        for answer in ANSWERS:
            out.append(_expanded(triad, answer, triad * 3 + ANSWERS.index(answer)))
    return out


# ------------------------------------------------------------------ rendering
def _resume_lines(entry: dict) -> list[tuple[str, bool, int]]:
    """(text, bold, size) lines. One renderer for text, Markdown and PDF."""
    lines: list[tuple[str, bool, int]] = [
        (entry["name"], True, 18),
        ("%s | %s@mailbox.example | https://gitforge.example/%s" % (entry["location"], entry["handle"], entry["handle"]), False, 9),
        ("EDUCATION", True, 11),
        ("B.Tech in Computer Science, Reiek Valley Institute of Technology (2023 - 2027)", False, 10),
        ("SKILLS", True, 11),
        ("Languages: Python, JavaScript, Java, C", False, 10),
        ("Tools: Git, Linux, Docker", False, 10),
        ("PROJECTS", True, 11),
        ("%s - %s project (Jan 2026 - Mar 2026)" % (entry["project"], entry["feature"]), False, 10),
    ]
    if not entry["non_code"]:
        lines.append((entry["repo_url"], False, 10))
    for claim in entry["claims"]:
        lines.append(("- " + claim["text"], False, 10))
    return lines


def _resume_text(entry: dict) -> str:
    return "\n".join(text for text, _bold, _size in _resume_lines(entry)) + "\n"


def _resume_markdown(entry: dict) -> str:
    out: list[str] = ["# %s" % entry["name"], "", "%s | https://gitforge.example/%s" % (entry["location"], entry["handle"]), ""]
    for text, bold, _size in _resume_lines(entry)[2:]:
        if bold and text.isupper():
            out.extend(["## %s" % text.title(), ""])
            continue
        out.append(text)
    return "\n".join(out).rstrip() + "\n"


def _pdf_escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _wrap(text: str, width: int) -> list[str]:
    words = text.split()
    lines: list[str] = []
    current = ""
    for word in words:
        if len(current) + len(word) + 1 <= width:
            current = (current + " " + word).strip()
        else:
            if current:
                lines.append(current)
            current = word
    if current:
        lines.append(current)
    return lines or [""]


def _write_pdf(path: Path, entry: dict) -> None:
    two_column = entry["format"] == "pdf_two_col"
    operations: list[str] = []
    if two_column:
        lines = _resume_lines(entry)
        split = next(index for index, item in enumerate(lines) if item[0] == "PROJECTS")
        columns = [(40, lines[:split]), (330, lines[split:])]
        for x, column in columns:
            y = 770.0
            for text, bold, size in column:
                wrapped = _wrap(text, 34)
                for offset, piece in enumerate(wrapped):
                    px = x if offset == 0 or not piece.startswith("- ") else x + 10
                    font = "F2" if bold else "F1"
                    operations.append(
                        "BT /%s %.1f Tf 1 0 0 1 %.1f %.1f Tm (%s) Tj ET"
                        % (font, float(size), float(px), y, _pdf_escape(piece))
                    )
                    y -= 13.0
                y -= 2.0
    else:
        y = 770.0
        for text, bold, size in _resume_lines(entry):
            font = "F2" if bold else "F1"
            operations.append(
                "BT /%s %.1f Tf 1 0 0 1 40 %.1f Tm (%s) Tj ET"
                % (font, float(size), y, _pdf_escape(text))
            )
            y -= 14.0
    content = "\n".join(operations).encode("latin-1", "replace")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Resources << /Font << /F1 5 0 R /F2 6 0 R >> >> /Contents 4 0 R >>",
        b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>",
    ]
    payload = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, 1):
        offsets.append(len(payload))
        payload += b"%d 0 obj\n" % number + body + b"\nendobj\n"
    xref = len(payload)
    payload += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    for offset in offsets:
        payload += b"%010d 00000 n \n" % offset
    payload += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)
    path.write_bytes(bytes(payload))


# --------------------------------------------------------------- repositories
def _source_files(entry: dict) -> dict[str, str]:
    language = entry["language"]
    feature = entry["feature"].replace(" ", "_")
    techs = entry["present_techs"]
    files: dict[str, str] = {}
    if language == "python":
        imports = []
        for tech in techs:
            if tech == "redis":
                imports.append("import redis")
            elif tech == "postgresql":
                imports.append("import psycopg2")
            elif tech == "flask":
                imports.append("from flask import Flask")
            elif tech == "sqlite":
                imports.append("import sqlite3")
        files["app/__init__.py"] = ""
        files["app/core.py"] = "\n".join(imports + [
            "",
            "def handle_%s(payload):" % feature,
            "    cleaned = {key: value for key, value in payload.items() if value is not None}",
            "    if not cleaned:" + "        raise ValueError(\"empty payload\")",
            "    return cleaned",
            "",
            "def index_%s(rows):" % feature,
            "    return {row[\"id\"]: row for row in rows}",
            "",
        ])
        deps = []
        if not entry["no_deps"]:
            deps = [TECH[tech][1] for tech in techs]
            if entry["actual_tests"] and "pytest" not in deps:
                deps.append("pytest")
        files["requirements.txt"] = "\n".join(deps) + "\n"
        body = ["import unittest", "", "from app import core", "", ""]
        for number in range(entry["actual_tests"]):
            body += [
                "class TestCase%d(unittest.TestCase):" % number,
                "    def test_case_%d(self):" % number,
                "        self.assertEqual(core.handle_%s({\"a\": 1}), {\"a\": 1})" % feature,
                "",
            ]
        files["tests/test_core.py"] = "\n".join(body)
        files["README.md"] = "# %s\n\nA %s written in Python. No unreleased features.\n" % (
            entry["project"], entry["feature"])
    elif language == "javascript":
        imports = []
        for tech in techs:
            if tech == "react":
                imports.append('const React = require("react");')
            elif tech == "graphql":
                imports.append('const graphql = require("graphql");')
            elif tech == "jwt":
                imports.append('const jwt = require("jsonwebtoken");')
            elif tech == "mongodb":
                imports.append('const mongodb = require("mongodb");')
            elif tech == "redis":
                imports.append('const redis = require("redis");')
        files["src/index.js"] = "\n".join(imports + [
            "",
            "function handle%s(payload) {" % feature.title().replace("_", ""),
            "  const cleaned = Object.fromEntries(Object.entries(payload).filter(([, v]) => v != null));",
            "  if (!Object.keys(cleaned).length) throw new Error(\"empty payload\");",
            "  return cleaned;",
            "}",
            "",
            "module.exports = { handle%s };" % feature.title().replace("_", ""),
            "",
        ])
        deps = {}
        if not entry["no_deps"]:
            for tech in techs:
                deps[TECH[tech][1]] = "1.0.0"
        files["package.json"] = json.dumps(
            {"name": entry["slug"], "version": "1.0.0", "main": "src/index.js",
             "dependencies": deps, "scripts": {"test": "node --test"}}, indent=2) + "\n"
        body = ["const test = require(\"node:test\");", "const assert = require(\"node:assert\");", ""]
        for number in range(entry["actual_tests"]):
            body += ["test(\"case %d\", () => {" % number, "  assert.equal(1, 1);", "});", ""]
        files["test/core.test.js"] = "\n".join(body)
        files["README.md"] = "# %s\n\nA %s written in JavaScript. No unreleased features.\n" % (
            entry["project"], entry["feature"])
    elif language == "java":
        imports = []
        for tech in techs:
            if tech == "spring":
                imports.append("import org.springframework.boot.SpringApplication;")
            elif tech == "hibernate":
                imports.append("import org.hibernate.Session;")
            elif tech == "junit":
                imports.append("import org.junit.jupiter.api.Test;")
        files["src/main/java/com/example/App.java"] = "\n".join(imports + [
            "package com.example;",
            "",
            "public class App {",
            "    public static String handle(String payload) {",
            "        if (payload == null || payload.isEmpty()) throw new IllegalArgumentException(\"empty\");",
            "        return payload.trim();",
            "    }",
            "}",
            "",
        ])
        deps = []
        if not entry["no_deps"]:
            deps = [TECH[tech][1] for tech in techs]
        dependencies = "\n".join(
            "    <dependency><groupId>com.example</groupId><artifactId>%s</artifactId><version>1.0</version></dependency>" % dep
            for dep in deps
        )
        files["pom.xml"] = (
            "<project><modelVersion>4.0.0</modelVersion><groupId>com.example</groupId>"
            "<artifactId>%s</artifactId><version>1.0</version><dependencies>\n%s\n</dependencies></project>\n"
            % (entry["slug"], dependencies)
        )
        tests = ["package com.example;", "", "import org.junit.jupiter.api.Test;", "", "public class AppTest {"]
        for number in range(entry["actual_tests"]):
            tests += ["    @Test", "    void test_case_%d() {" % number,
                      "        App.handle(\"x\");", "    }", ""]
        tests.append("}")
        files["src/test/java/com/example/AppTest.java"] = "\n".join(tests) + "\n"
        files["README.md"] = "# %s\n\nA %s written in Java. No unreleased features.\n" % (
            entry["project"], entry["feature"])
    else:
        includes = []
        for tech in techs:
            if tech == "sqlite":
                includes.append("#include <sqlite3.h>")
            elif tech == "redis":
                includes.append("#include <hiredis/hiredis.h>")
        files["src/core.c"] = "\n".join(includes + [
            "#include <string.h>",
            "",
            "int handle_%s(const char *payload) {" % feature,
            "    if (payload == NULL || payload[0] == '\\0') return -1;",
            "    return (int)strlen(payload);",
            "}",
            "",
        ])
        tests = ["#include <assert.h>", "#include \"../src/core.c\"", ""]
        for number in range(entry["actual_tests"]):
            tests += ["void test_case_%d(void) {" % number,
                      "    assert(handle_%s(\"x\") == 1);" % feature, "}", ""]
        files["tests/test_core.c"] = "\n".join(tests)
        files["Makefile"] = "CC=cc\nCFLAGS=-Wall -Wextra\nall:\n\t$(CC) $(CFLAGS) src/core.c -o app\n"
        files["README.md"] = "# %s\n\nA %s written in C. No unreleased features.\n" % (
            entry["project"], entry["feature"])
    if any(tech == "docker" for tech in techs):
        files["Dockerfile"] = "FROM alpine:3.20\nCOPY . /app\nWORKDIR /app\n"
    return files


def remove_tree(path: Path) -> None:
    """Remove a generated tree; git objects are read-only on Windows."""
    if not path.exists():
        return
    for base, _dirs, files in os.walk(path):
        for name in files:
            try:
                os.chmod(os.path.join(base, name), stat.S_IWRITE)
            except OSError:
                pass
    shutil.rmtree(path, ignore_errors=True)


def _git(path: Path, *args: str, env: dict | None = None) -> None:
    subprocess.run(
        ["git", "-c", "safe.directory=*", "-C", str(path), *args],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        env=env,
    )


def _write_repo(entry: dict, root: Path) -> dict:
    repo = root / "repo"
    repo.mkdir(parents=True)
    branch = "master" if entry["shape"] == "master" else "main"
    _git(repo, "init", "-b", branch)
    files = _source_files(entry)
    prefix = "services/api/" if entry["shape"] == "monorepo" else ""
    if entry["shape"] == "monorepo":
        files = {prefix + name: text for name, text in files.items()}
        # A decoy in another package: scoping must keep it out of evidence.
        if entry["phantom_tech"]:
            files["services/web/decoy.py"] = "# %s is used by the other team\n" % TECH[entry["phantom_tech"]][0]
    dates = ["2026-01-05T10:00:00+00:00", "2026-01-19T10:00:00+00:00", "2026-02-02T10:00:00+00:00"]
    authors = [(entry["name"], entry["handle"] + "@mailbox.example")]
    if entry["shape"] == "shared":
        authors = [("Priya Nair", "priya.nair@mailbox.example"),
                   ("Priya Nair", "priya.nair@mailbox.example"),
                   (entry["name"], entry["handle"] + "@mailbox.example")]
    ordered = sorted(files.items())
    groups = [ordered[:1], ordered[1:max(2, len(ordered) - 2)], ordered[max(2, len(ordered) - 2):]]
    if entry["shape"] == "bulk":
        groups = [ordered]
    for index, group in enumerate(groups):
        if not group:
            continue
        for name, text in group:
            target = repo / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text, encoding="utf-8")
        author, email = authors[min(index, len(authors) - 1)]
        env = dict(os.environ)
        env["GIT_AUTHOR_NAME"] = author
        env["GIT_AUTHOR_EMAIL"] = email
        env["GIT_COMMITTER_NAME"] = author
        env["GIT_COMMITTER_EMAIL"] = email
        env["GIT_AUTHOR_DATE"] = dates[min(index, len(dates) - 1)]
        env["GIT_COMMITTER_DATE"] = env["GIT_AUTHOR_DATE"]
        _git(repo, "add", "-A")
        _git(repo, "commit", "-m", "step %d: %s" % (index + 1, entry["feature"]), env=env)
    if entry["shape"] == "fork":
        _git(repo, "remote", "add", "origin", "https://gitforge.example/mentor-labs/%s" % entry["slug"])
    return {
        "name": entry["slug"],
        "path": str(repo),
        "url": entry["repo_url"],
        "ref": branch,
        "scope": prefix.rstrip("/") if prefix else None,
    }


def _build_result(entry: dict, root: Path) -> dict:
    ok = entry["build_ok"]
    build_log = root / "build.log"
    run_output = root / "run_output.txt"
    tests = entry["actual_tests"]
    if ok:
        build_log.write_text("$ python -m compileall app tests\nok\n", encoding="utf-8")
        run_output.write_text("Ran %d tests in 0.12s\n\nOK\n" % tests, encoding="utf-8")
    else:
        build_log.write_text("g++ -std=c++17 -O2 src/core.cpp\nsrc/core.cpp:3:10: fatal error: core.hpp: No such file or directory\n", encoding="utf-8")
        run_output.write_text("Ran %d tests in 0.09s\n\nFAILED (failures=1)\n" % tests, encoding="utf-8")
    return {
        "repo": entry["slug"],
        "status": "success" if ok else "failure",
        "environment": "Docker image python:3.12-slim",
        "build_command": "compile all sources",
        "build_exit_code": 0 if ok else 1,
        "build_log_path": str(build_log),
        "run_command": "run the test suite",
        "run_exit_code": 0 if ok else 1,
        "run_output_path": str(run_output),
    }


def materialize(entry: dict, root: Path) -> dict:
    folder = root / entry["id"]
    folder.mkdir(parents=True, exist_ok=True)
    text_path = folder / ("resume.md" if entry["format"] == "markdown" else "resume.txt")
    if entry["format"] == "markdown":
        text_path.write_text(_resume_markdown(entry), encoding="utf-8")
    else:
        text_path.write_text(_resume_text(entry), encoding="utf-8")
    pdf_path = folder / "resume.pdf"
    _write_pdf(pdf_path, entry)
    job_path = folder / "job_description.md"
    requirements = "\n".join("- %s" % item for item in ROLE_REQUIREMENTS[entry["role"]])
    job_path.write_text("# %s\n\nWe are hiring for this role.\n\n## Requirements\n\n%s\n" % (
        entry["role"].replace("_", " ").title(), requirements), encoding="utf-8")
    repos = [] if entry["non_code"] else [_write_repo(entry, folder)]
    builds = [] if entry["non_code"] else [_build_result(entry, folder)]
    return {
        "resume": {"text_path": str(text_path), "pdf_path": str(pdf_path)},
        "repos": repos,
        "job_description": {"path": str(job_path)},
        "build_results": builds,
    }


def _manifest(entries: list[dict]) -> dict:
    return {
        "version": 1,
        "generated_by": "scripts/build_calibration.py",
        "triads": TRIADS,
        "candidates": entries,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write-manifest", action="store_true")
    parser.add_argument("--build", metavar="DIR")
    args = parser.parse_args(argv)
    entries = candidates()
    if args.write_manifest:
        MANIFEST.parent.mkdir(parents=True, exist_ok=True)
        MANIFEST.write_text(json.dumps(_manifest(entries), indent=2) + "\n", encoding="utf-8")
        print("wrote %d candidates to %s" % (len(entries), MANIFEST))
    if args.build:
        root = Path(args.build)
        remove_tree(root)
        root.mkdir(parents=True)
        for entry in entries:
            materialize(entry, root)
        print("materialised %d candidates in %s" % (len(entries), root))
    if not args.write_manifest and not args.build:
        print("candidates: %d" % len(entries))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
