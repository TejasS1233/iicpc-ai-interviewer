"""Run the resume and job-description readers on the real hold-out files.

The files live in ``scripts/holdout/`` and are never committed: they are public
sample resumes and public job postings downloaded from the internet. This
script is deterministic and offline; it only reads the local files.

Usage:
    python scripts/check_holdout.py            # Markdown table
    python scripts/check_holdout.py --json     # JSON rows
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.engine import resume as engine_resume  # noqa: E402
from app.ingest import resume  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_DIR = os.path.join(ROOT, "scripts", "holdout")
SUSPICIOUS_NAME = re.compile(r"\b(resume|curriculum|sample|first name|last name|your name)\b", re.IGNORECASE)


def check_resume(path: str) -> dict:
    row = {"file": os.path.basename(path), "kind": "resume", "error": None}
    try:
        doc = resume.parse(path)
    except Exception as exc:  # report, never hide
        row["error"] = "%s: %s" % (type(exc).__name__, exc)
        return row
    row.update(
        {
            "name": doc.name,
            "projects": len(doc.projects),
            "experiences": len(doc.experiences),
            "skills": len(doc.skills),
            "confidence": round(doc.confidence, 2),
            "warnings": list(doc.warnings),
            "name_suspicious": bool(SUSPICIOUS_NAME.search(doc.name or "")),
        }
    )
    return row


def check_jd(path: str) -> dict:
    row = {"file": os.path.basename(path), "kind": "jd", "error": None}
    try:
        requirements = engine_resume.requirement_lines(path)
    except Exception as exc:
        row["error"] = "%s: %s" % (type(exc).__name__, exc)
        return row
    row["requirements"] = len(requirements)
    row["first"] = requirements[0].text[:80] if requirements else ""
    return row


def collect(directory: str) -> list[dict]:
    rows: list[dict] = []
    for path in sorted(glob.glob(os.path.join(directory, "*"))):
        lower = path.lower()
        if lower.endswith((".pdf", ".docx")):
            rows.append(check_resume(path))
        elif os.path.basename(lower).startswith("jd_") and lower.endswith((".txt", ".md")):
            rows.append(check_jd(path))
    return rows


def render(rows: list[dict]) -> str:
    lines = [
        "| File | Kind | Name / requirements | Projects | Experience | Skills | Confidence | Notes |",
        "| --- | --- | --- | ---: | ---: | ---: | ---: | --- |",
    ]
    for row in rows:
        if row["error"]:
            lines.append("| %s | %s | — | — | — | — | — | error: %s |" % (row["file"], row["kind"], row["error"]))
            continue
        if row["kind"] == "resume":
            notes = []
            if row.get("name_suspicious"):
                notes.append("name looks like a template heading")
            if not row["projects"] and not row["experiences"]:
                notes.append("no entries extracted")
            lines.append(
                "| %s | resume | %s | %d | %d | %d | %.2f | %s |"
                % (
                    row["file"],
                    row.get("name", "")[:40],
                    row["projects"],
                    row["experiences"],
                    row["skills"],
                    row["confidence"],
                    "; ".join(notes),
                )
            )
        else:
            lines.append(
                "| %s | jd | %d requirement(s): %s | — | — | — | — | |"
                % (row["file"], row["requirements"], row.get("first", "").replace("|", "/")[:60])
            )
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dir", default=DEFAULT_DIR)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    if not os.path.isdir(args.dir):
        print("no hold-out directory at %s" % args.dir, file=sys.stderr)
        return 1
    rows = collect(args.dir)
    if args.json:
        print(json.dumps(rows, indent=2, ensure_ascii=False))
    else:
        print(render(rows))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
