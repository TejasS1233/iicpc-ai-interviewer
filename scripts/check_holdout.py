"""Run the resume and job-description readers on the real hold-out files.

The files live in ``scripts/holdout/`` and are never committed: they are public
sample resumes and public job postings downloaded from the internet. This
script is deterministic and offline; it only reads the local files.

A multi-resume PDF is reported one row per segment. A packet whose boundaries
cannot be determined safely (``NeedsPageRange``) is reported as needing a page
range rather than being parsed as one person.

Usage:
    python scripts/check_holdout.py            # Markdown table
    python scripts/check_holdout.py --json     # JSON rows
    python scripts/check_holdout.py --check    # compare with holdout_labels.json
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
from app.ingest import resume, split  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_DIR = os.path.join(ROOT, "scripts", "holdout")
SUSPICIOUS_NAME = re.compile(r"\b(resume|curriculum|sample|first name|last name|your name)\b", re.IGNORECASE)


def _row_from_doc(path: str, doc, label: str | None = None) -> dict:
    tiers = {tier: sum(1 for item in doc.items if item.tier == tier) for tier in (1, 2, 3)}
    return {
        "file": os.path.basename(path),
        "label": label or os.path.basename(path),
        "kind": "resume",
        "error": None,
        "name": doc.name,
        "projects": len(doc.projects),
        "experiences": len(doc.experiences),
        "skills": len(doc.skills),
        "items": len(doc.items),
        "tier1": tiers[1],
        "tier2": tiers[2],
        "tier3": tiers[3],
        "confidence": round(doc.confidence, 2),
        "warnings": list(doc.warnings),
        "name_suspicious": bool(SUSPICIOUS_NAME.search(doc.name or "")),
    }


def check_resume(path: str) -> list[dict]:
    name = os.path.basename(path)
    try:
        doc = resume.parse(path)
    except split.NeedsPageRange as exc:
        plan = exc.plan
        if plan is not None and plan.status == "multiple":
            rows = []
            for segment in plan.segments:
                label = "%s p.%d-%d" % (name, segment.start_page, segment.end_page)
                pages = (segment.start_page, segment.end_page)
                try:
                    part = resume.parse(path, pages=pages)
                except Exception as part_exc:  # report, never hide
                    rows.append(
                        {
                            "file": name,
                            "label": label,
                            "kind": "resume",
                            "error": "%s: %s" % (type(part_exc).__name__, part_exc),
                        }
                    )
                    continue
                rows.append(_row_from_doc(path, part, label))
            return rows
        return [
            {
                "file": name,
                "label": name,
                "kind": "resume",
                "error": None,
                "needs_page_range": True,
                "reason": str(exc),
                "name": "",
                "projects": 0,
                "experiences": 0,
                "skills": 0,
                "items": 0,
                "tier1": 0,
                "tier2": 0,
                "tier3": 0,
                "confidence": 0.0,
                "warnings": [],
                "name_suspicious": False,
            }
        ]
    except Exception as exc:  # report, never hide
        return [{"file": name, "label": name, "kind": "resume", "error": "%s: %s" % (type(exc).__name__, exc)}]
    return [_row_from_doc(path, doc)]


def check_jd(path: str) -> dict:
    row = {"file": os.path.basename(path), "label": os.path.basename(path), "kind": "jd", "error": None}
    try:
        requirements = engine_resume.requirement_lines(path)
    except Exception as exc:  # report, never hide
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
            rows.extend(check_resume(path))
        elif os.path.basename(lower).startswith("jd_") and lower.endswith((".txt", ".md")):
            rows.append(check_jd(path))
    return rows


def render(rows: list[dict]) -> str:
    lines = [
        "| File | Kind | Name / requirements | Projects | Experience | Skills | Items (T1/T2/T3) | Confidence | Notes |",
        "| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | --- |",
    ]
    for row in rows:
        label = row.get("label") or row["file"]
        if row.get("error"):
            lines.append("| %s | %s | - | - | - | - | - | - | error: %s |" % (label, row["kind"], row["error"]))
            continue
        if row.get("needs_page_range"):
            lines.append(
                "| %s | resume | needs page range | - | - | - | - | - | %s |"
                % (label, row.get("reason", "").replace("|", "/")[:160])
            )
            continue
        if row["kind"] == "resume":
            notes = []
            if row.get("name_suspicious"):
                notes.append("name looks like a template heading")
            if not row["name"]:
                notes.append("no readable name")
            if not row["projects"] and not row["experiences"] and not row.get("items"):
                notes.append("no entries extracted")
            if row.get("warnings"):
                notes.append("%d warning(s)" % len(row["warnings"]))
            lines.append(
                "| %s | resume | %s | %d | %d | %d | %d (%d/%d/%d) | %.2f | %s |"
                % (
                    label,
                    row.get("name", "")[:40],
                    row["projects"],
                    row["experiences"],
                    row["skills"],
                    row.get("items", 0),
                    row.get("tier1", 0),
                    row.get("tier2", 0),
                    row.get("tier3", 0),
                    row["confidence"],
                    "; ".join(notes),
                )
            )
        else:
            lines.append(
                "| %s | jd | %d requirement(s): %s | - | - | - | - | - | |"
                % (label, row["requirements"], row.get("first", "").replace("|", "/")[:60])
            )
    return "\n".join(lines)


def load_labels(path: str) -> list[dict]:
    with open(path, "r", encoding="utf-8") as handle:
        payload = json.load(handle)
    return payload.get("rows", payload) if isinstance(payload, dict) else payload


def compare(rows: list[dict], labels: list[dict]) -> list[str]:
    """Compare collected rows with the labelled expectations."""
    mismatches: list[str] = []
    by_label = {row.get("label") or row["file"]: row for row in rows}
    expected_labels = set()
    for expected in labels:
        label = expected["label"]
        expected_labels.add(label)
        row = by_label.get(label)
        if row is None:
            mismatches.append("%s: missing from the hold-out run" % label)
            continue
        if expected.get("error") and not row.get("error"):
            mismatches.append("%s: expected an error, got none" % label)
            continue
        if row.get("error") and not expected.get("error"):
            mismatches.append("%s: unexpected error: %s" % (label, row["error"]))
            continue
        for field, wanted in expected.items():
            if field in ("label", "kind", "error"):
                continue
            actual = row.get(field)
            if field == "needs_page_range":
                actual = bool(actual)
            elif field == "confidence":
                if actual is None or abs(float(actual) - float(wanted)) > 0.011:
                    mismatches.append("%s: %s is %r, expected %r" % (label, field, actual, wanted))
                continue
            if actual != wanted:
                mismatches.append("%s: %s is %r, expected %r" % (label, field, actual, wanted))
    for label in sorted(set(by_label) - expected_labels):
        mismatches.append("%s: present in the hold-out run but not labelled" % label)
    return mismatches


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dir", default=DEFAULT_DIR)
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--check", action="store_true", help="compare rows with the labelled expectations")
    parser.add_argument("--labels", default=os.path.join(ROOT, "scripts", "holdout_labels.json"))
    args = parser.parse_args()
    if not os.path.isdir(args.dir):
        print("no hold-out directory at %s" % args.dir, file=sys.stderr)
        return 1
    rows = collect(args.dir)
    if args.json:
        print(json.dumps(rows, indent=2, ensure_ascii=False))
    else:
        print(render(rows))
    if args.check:
        if not os.path.exists(args.labels):
            print("no labels file at %s" % args.labels, file=sys.stderr)
            return 1
        mismatches = compare(rows, load_labels(args.labels))
        if mismatches:
            print("\n%d mismatch(es) against %s:" % (len(mismatches), os.path.basename(args.labels)), file=sys.stderr)
            for mismatch in mismatches:
                print("  - %s" % mismatch, file=sys.stderr)
            return 1
        print("\nall labelled expectations match (%d row(s))" % len(rows), file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
