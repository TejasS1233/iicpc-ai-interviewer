"""Run the resume and job-description readers on the real hold-out files.

The files live in ``scripts/holdout/`` and are never committed: they are public
sample resumes and public job postings downloaded from the internet. This
script is deterministic and offline; it only reads the local files.

A multi-resume PDF is reported one row per segment. A packet whose boundaries
cannot be determined safely (``NeedsPageRange``) is reported as needing a page
range rather than being parsed as one person.

Besides the exact labelled fields, every run is checked against invariants that
must hold no matter what the file looks like:

* no crash, and no template heading ("Sample Resume", "First Name") accepted as
  a candidate name;
* every claim quote occurs verbatim in the parsed document text;
* a claim parsed without a repository is never ``contradicted`` (missing parse
  evidence stays unverifiable);
* an unfilled template caps confidence at 0.25 and an unnamed document caps it
  at 0.5.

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
from app.engine import verify  # noqa: E402
from app.engine.util import normalize_ws  # noqa: E402
from app.engine.verify import CONTRADICTED  # noqa: E402
from app.ingest import resume, split  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_DIR = os.path.join(ROOT, "scripts", "holdout")
SUSPICIOUS_NAME = re.compile(r"\b(resume|curriculum|sample|first name|last name|your name)\b", re.IGNORECASE)
TEMPLATE_CONFIDENCE_CAP = 0.25
UNNAMED_CONFIDENCE_CAP = 0.5
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_PHONE = re.compile(r"(?:\+\d{1,3}[\s.-]?)?(?:\(\d{2,4}\)|\d{2,4})[\s.-]?\d{3,4}[\s.-]?\d{3,4}")
_URL = re.compile(r"(?:https?://|www\.|(?:linkedin|github|gitlab)\.com/)", re.IGNORECASE)


def _contact_kinds(contact: str) -> str:
    """Which contact channels were read from the header: email, phone, url."""
    text = contact or ""
    kinds = []
    if _EMAIL.search(text):
        kinds.append("email")
    if _PHONE.search(text):
        kinds.append("phone")
    if _URL.search(text):
        kinds.append("url")
    return ",".join(kinds)


def _quote_checks(doc) -> tuple[int, int, int]:
    """(claims, quotes not verbatim in the text, claims contradicted without a repo)."""
    text = normalize_ws(doc.text or "")
    groups = list(doc.projects) + list(doc.experiences) + list(doc.items)
    claims = 0
    bad = 0
    contradicted = 0
    for group in groups:
        for claim in group.claims:
            claims += 1
            quote = normalize_ws(claim.quote or "")
            if not quote or quote not in text:
                bad += 1
        verdicts = verify.verify_project(None, group, doc.name or "")
        contradicted += sum(1 for verdict in verdicts if verdict.status == CONTRADICTED)
    return claims, bad, contradicted


def _row_from_doc(path: str, doc, label: str | None = None) -> dict:
    tiers = {tier: sum(1 for item in doc.items if item.tier == tier) for tier in (1, 2, 3)}
    claims, bad_quotes, contradicted = _quote_checks(doc)
    template = any(entry.get("field") == "template" for entry in doc.needs_confirmation)
    return {
        "file": os.path.basename(path),
        "label": label or os.path.basename(path),
        "kind": "resume",
        "error": None,
        "needs_page_range": False,
        "name": doc.name,
        "contact": _contact_kinds(doc.contact),
        "projects": len(doc.projects),
        "experiences": len(doc.experiences),
        "skills": len(doc.skills),
        "items": len(doc.items),
        "tier1": tiers[1],
        "tier2": tiers[2],
        "tier3": tiers[3],
        "confidence": round(doc.confidence, 2),
        "claims": claims,
        "bad_quotes": bad_quotes,
        "contradicted_without_repo": contradicted,
        "template": template,
        "unnamed": not doc.name,
        "warnings": list(doc.warnings),
        "name_suspicious": bool(SUSPICIOUS_NAME.search(doc.name or "")),
    }


def _empty_row(path: str, label: str, **extra) -> dict:
    row = {
        "file": os.path.basename(path),
        "label": label,
        "kind": "resume",
        "error": None,
        "needs_page_range": False,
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
        "claims": 0,
        "bad_quotes": 0,
        "contradicted_without_repo": 0,
        "template": False,
        "unnamed": True,
        "warnings": [],
        "name_suspicious": False,
    }
    row.update(extra)
    return row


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
                    rows.append(_empty_row(path, label, error="%s: %s" % (type(part_exc).__name__, part_exc)))
                    continue
                rows.append(_row_from_doc(path, part, label))
            return rows
        return [
            _empty_row(
                path,
                name,
                needs_page_range=True,
                reason=str(exc),
            )
        ]
    except Exception as exc:  # report, never hide
        return [_empty_row(path, name, error="%s: %s" % (type(exc).__name__, exc))]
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
        base = os.path.basename(lower)
        if lower.endswith((".pdf", ".docx")):
            rows.extend(check_resume(path))
        elif base.startswith("jd_") and lower.endswith((".txt", ".md")):
            rows.append(check_jd(path))
        elif lower.endswith((".txt", ".md")):
            # A plain-text resume in the labelled corpus.
            rows.extend(check_resume(path))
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


def _field_matches(field: str, actual, wanted) -> bool:
    if field == "needs_page_range":
        return bool(actual) == bool(wanted)
    if field == "confidence":
        return actual is not None and abs(float(actual) - float(wanted)) <= 0.011
    return actual == wanted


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
            if not _field_matches(field, actual, wanted):
                mismatches.append("%s: %s is %r, expected %r" % (label, field, actual, wanted))
    for label in sorted(set(by_label) - expected_labels):
        mismatches.append("%s: present in the hold-out run but not labelled" % label)
    return mismatches


def field_metrics(rows: list[dict], labels: list[dict]) -> list[dict]:
    """Per-field accuracy over every labelled field in the label file."""
    by_label = {row.get("label") or row["file"]: row for row in rows}
    totals: dict[str, list[int]] = {}
    for expected in labels:
        row = by_label.get(expected["label"])
        for field, wanted in expected.items():
            if field in ("label", "kind", "error"):
                continue
            slot = totals.setdefault(field, [0, 0])
            slot[1] += 1
            if row is not None and _field_matches(field, row.get(field), wanted):
                slot[0] += 1
    return [
        {"field": field, "correct": correct, "total": total, "accuracy": (correct / total if total else 0.0)}
        for field, (correct, total) in sorted(totals.items())
    ]


def render_metrics(metrics: list[dict]) -> str:
    lines = ["| Field | Matched | Accuracy |", "| --- | ---: | ---: |"]
    for entry in metrics:
        lines.append(
            "| %s | %d/%d | %.1f%% |"
            % (entry["field"], entry["correct"], entry["total"], entry["accuracy"] * 100.0)
        )
    return "\n".join(lines)


def invariants(rows: list[dict]) -> list[str]:
    """Facts that must hold for every resume row, labelled or not."""
    problems: list[str] = []
    for row in rows:
        label = row.get("label") or row["file"]
        if row.get("error"):
            problems.append("%s: parser error: %s" % (label, row["error"]))
            continue
        if row["kind"] != "resume":
            continue
        if row.get("name_suspicious"):
            problems.append("%s: a template heading was accepted as the name" % label)
        if row.get("bad_quotes"):
            problems.append("%s: %d claim quote(s) are not verbatim in the text" % (label, row["bad_quotes"]))
        if row.get("contradicted_without_repo"):
            problems.append(
                "%s: %d claim(s) were contradicted with no repository"
                % (label, row["contradicted_without_repo"])
            )
        confidence = float(row.get("confidence") or 0.0)
        if not 0.0 <= confidence <= 1.0:
            problems.append("%s: confidence %r is outside 0..1" % (label, confidence))
        if row.get("template") and confidence > TEMPLATE_CONFIDENCE_CAP + 1e-9:
            problems.append(
                "%s: template document confidence %.2f exceeds the %.2f cap"
                % (label, confidence, TEMPLATE_CONFIDENCE_CAP)
            )
        if row.get("unnamed") and not row.get("template") and confidence > UNNAMED_CONFIDENCE_CAP + 1e-9:
            problems.append(
                "%s: unnamed document confidence %.2f exceeds the %.2f cap"
                % (label, confidence, UNNAMED_CONFIDENCE_CAP)
            )
        if row.get("needs_page_range") and any(row.get(key) for key in ("projects", "experiences", "items")):
            problems.append("%s: entries were extracted from a packet that needs a page range" % label)
    return problems


def regenerate_labels(rows: list[dict], existing_path: str | None = None) -> dict:
    """Build a labels payload from the current run for the fields it reports."""
    description = (
        "Expected results for the public hold-out files in scripts/holdout/. The documents themselves are not "
        "committed. Each row is keyed by the label printed by check_holdout.py; a multi-resume PDF contributes one "
        "row per detected segment. Run: python scripts/check_holdout.py --check"
    )
    if existing_path and os.path.exists(existing_path):
        with open(existing_path, "r", encoding="utf-8") as handle:
            payload = json.load(handle)
        if isinstance(payload, dict) and payload.get("description"):
            description = payload["description"]
    labels: list[dict] = []
    for row in rows:
        entry: dict = {"label": row.get("label") or row["file"], "kind": row["kind"]}
        if row.get("error"):
            entry["error"] = True
        elif row["kind"] == "resume":
            if row.get("needs_page_range"):
                entry["needs_page_range"] = True
            else:
                for field in (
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
                ):
                    entry[field] = row.get(field)
        else:
            entry["requirements"] = row.get("requirements")
        labels.append(entry)
    return {"description": description, "rows": labels}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dir", default=DEFAULT_DIR)
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--check", action="store_true", help="compare rows with the labelled expectations")
    parser.add_argument("--metrics", action="store_true", help="print per-field accuracy and invariant results")
    parser.add_argument("--labels", default=os.path.join(ROOT, "scripts", "holdout_labels.json"))
    parser.add_argument("--write-labels", action="store_true", help="rewrite --labels from this run")
    args = parser.parse_args(argv)
    if not os.path.isdir(args.dir):
        print("no hold-out directory at %s" % args.dir, file=sys.stderr)
        return 1
    rows = collect(args.dir)
    if args.write_labels:
        payload = regenerate_labels(rows, args.labels)
        with open(args.labels, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, indent=2, ensure_ascii=False)
            handle.write("\n")
        print("wrote %d label row(s) to %s" % (len(payload["rows"]), args.labels), file=sys.stderr)
    if args.json:
        print(json.dumps(rows, indent=2, ensure_ascii=False))
    else:
        print(render(rows))
    problems = invariants(rows)
    if args.metrics or args.check:
        if os.path.exists(args.labels):
            metrics = field_metrics(rows, load_labels(args.labels))
            print("\nPer-field accuracy:", file=sys.stderr)
            print(render_metrics(metrics), file=sys.stderr)
    if problems:
        print("\n%d invariant violation(s):" % len(problems), file=sys.stderr)
        for problem in problems:
            print("  - %s" % problem, file=sys.stderr)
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
        if problems:
            return 1
        print("\nall labelled expectations and invariants hold (%d row(s))" % len(rows), file=sys.stderr)
    elif problems:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
