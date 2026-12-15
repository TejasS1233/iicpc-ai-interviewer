"""Structured resume extraction with confidence and a human confirmation step.

A resume is evidence written by an interested party. Before any of it can be
checked against a repository, two questions must be answered: *what exactly did
the candidate claim*, and *how sure is the parser that it read the document
correctly*? This module answers both.

The output is a versioned document, not a bag of strings:

- every project and claim has a stable id;
- every claim keeps the verbatim quote it came from (the harness checks it);
- every claim has a type, so the verifier can choose the right checks;
- every field carries a locator (text line, PDF page) and a confidence;
- anything the parser is not sure about is listed for human review, never
  silently promoted to fact.

Human confirmation is a real data step, not a UI nicety. `review_payload`
produces the exact structure a reviewer edits, and `apply_review` accepts only
corrections that refer to existing ids. A correction cannot invent a project
that was not in the document; an *add* must be explicit.
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field

from ..engine.util import normalize_ws
from . import pdf
from .lexicon import CLAIM_TYPE_PATTERNS, LANGUAGES, SECTION_ALIASES, TECHNOLOGIES, form_in

SCHEMA_VERSION = 2
REVIEW_VERSION = 1

BULLET = re.compile(r"^(?:[-*\u2022\u2013\u2014\u25aa\u25cf]|\(?\d{1,2}[.)])\s+(\S.*)")
HEADING = re.compile(r"^(?:#+[ \t]+)?([A-Z][A-Z \t&/,-]{2,}):?[ \t]*$")
URL = re.compile(r"https?://[^\s)>\]]+")
EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
PHONE = re.compile(r"(?:\+\d{1,3}[\s-]?)?(?:\(\d{2,4}\)[\s-]?)?\d{3,5}[\s-]?\d{3,5}(?:[\s-]?\d{3,5})?")
DATE = re.compile(
    r"\b(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s+\d{4}\b"
    r"|\b(?:19|20)\d{2}\b"
    r"|\b(?:present|current|now)\b",
    re.IGNORECASE,
)
TITLE_SEP = re.compile(r"\s+(?:[-|\u2013\u2014]|::)\s+")
TEST_CLAIM = re.compile(
    r"(\d{1,4})\s+(?:[A-Za-z][A-Za-z-]*\s+){0,3}?(?:tests?|test cases?|test functions?|unit tests?)\b",
    re.IGNORECASE,
)
COVERAGE_CLAIM = re.compile(r"\d{1,3}\s*(?:%|percent)", re.IGNORECASE)
NUMBER = re.compile(r"\b\d{1,6}\b")

_SENTENCE_END = (".", "!", "?", ";")


@dataclass(frozen=True)
class Locator:
    source: str
    line: int | None = None
    page: int | None = None
    x: float | None = None
    y: float | None = None

    def to_dict(self) -> dict:
        out = {"source": self.source}
        for key in ("line", "page", "x", "y"):
            value = getattr(self, key)
            if value is not None:
                out[key] = round(value, 2) if isinstance(value, float) else value
        return out


@dataclass
class Claim:
    text: str
    quote: str
    order: int
    project: str = ""
    id: str = ""
    kind: str = "other"
    technologies: tuple[str, ...] = ()
    numbers: tuple[int, ...] = ()
    confidence: float = 1.0
    locator: Locator | None = None

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "text": self.text,
            "quote": self.quote,
            "kind": self.kind,
            "technologies": list(self.technologies),
            "numbers": list(self.numbers),
            "confidence": round(self.confidence, 3),
            "locator": self.locator.to_dict() if self.locator is not None else None,
        }


@dataclass
class ResumeProject:
    name: str
    url: str | None
    descriptor: str
    dates: str
    claims: list[Claim] = field(default_factory=list)
    order: int = 0
    repo: str | None = None
    id: str = ""
    section: str = "projects"
    confidence: float = 1.0
    locator: Locator | None = None
    technologies: tuple[str, ...] = ()

    def text(self) -> str:
        parts = [self.name, self.descriptor] + [claim.text for claim in self.claims]
        return " ".join(part for part in parts if part)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "url": self.url,
            "descriptor": self.descriptor,
            "dates": self.dates,
            "section": self.section,
            "confidence": round(self.confidence, 3),
            "locator": self.locator.to_dict() if self.locator is not None else None,
            "technologies": list(self.technologies),
            "claims": [claim.to_dict() for claim in self.claims],
        }


@dataclass
class ResumeDoc:
    name: str
    contact: str
    projects: list[ResumeProject]
    sections: dict[str, list[str]]
    text: str
    source: str = "text"
    schema_version: int = SCHEMA_VERSION
    confidence: float = 1.0
    warnings: list[str] = field(default_factory=list)
    needs_confirmation: list[dict] = field(default_factory=list)
    skills: tuple[str, ...] = ()
    links: tuple[str, ...] = ()
    reviewed: bool = False
    review: dict = field(default_factory=dict)
    experiences: list[ResumeProject] = field(default_factory=list)

    def project_for_url(self, url: str) -> ResumeProject | None:
        wanted = url.rstrip("/").lower()
        for project in self.projects:
            if project.url and project.url.rstrip("/").lower() == wanted:
                return project
        return None

    def unmatched_projects(self) -> list[ResumeProject]:
        return [project for project in self.projects if project.repo is None]

    def to_dict(self) -> dict:
        return {
            "schema_version": self.schema_version,
            "source": self.source,
            "name": self.name,
            "contact": self.contact,
            "confidence": round(self.confidence, 3),
            "reviewed": self.reviewed,
            "skills": list(self.skills),
            "links": list(self.links),
            "warnings": list(self.warnings),
            "needs_confirmation": list(self.needs_confirmation),
            "projects": [project.to_dict() for project in self.projects],
            "experiences": [project.to_dict() for project in self.experiences],
        }


class ReviewError(ValueError):
    """A human correction is malformed or refers to something that is not there."""


@dataclass(frozen=True)
class SourceLine:
    text: str
    number: int
    page: int | None = None
    x: float | None = None
    y: float | None = None
    size: float | None = None
    bold: bool | None = None


# ------------------------------------------------------------------- readers
def read_text(path: str) -> str:
    with open(path, "rb") as handle:
        return handle.read().decode("utf-8", "replace")


def _text_lines(raw: str) -> list[SourceLine]:
    normalised = raw.replace("\r\n", "\n").replace("\r", "\n")
    return [SourceLine(text=line, number=index + 1) for index, line in enumerate(normalised.split("\n"))]


def _pdf_lines(path: str) -> tuple[list[SourceLine], list[str]]:
    extracted = pdf.extract(path)
    lines = [
        SourceLine(
            text=item.text,
            number=index + 1,
            page=item.page,
            x=item.x,
            y=item.y,
            size=item.size,
            bold=item.bold,
        )
        for index, item in enumerate(extracted.lines)
    ]
    return lines, list(extracted.warnings)


def parse(path, review_path=None) -> ResumeDoc:
    path = os.fspath(path)
    if path.lower().endswith(".pdf"):
        lines, warnings = _pdf_lines(path)
        doc = _parse_lines(lines, source="pdf", warnings=warnings)
    else:
        raw = read_text(path)
        doc = _parse_lines(_text_lines(raw), source="text", warnings=[])
        doc.text = raw.replace("\r\n", "\n").replace("\r", "\n")
    review_path = os.fspath(review_path) if review_path else _default_review_path(path)
    if review_path and os.path.exists(review_path):
        doc = apply_review(doc, _read_json(review_path), reviewer=review_path)
    return doc


def parse_with_fallback(text_path, pdf_path=None, review_path=None) -> ResumeDoc:
    """Prefer the text the harness supplies, and fall back to the PDF.

    The two files describe the same document. When both are readable the text
    is authoritative because it is what the harness checks quote evidence
    against; a structural disagreement between the two is reported.
    """
    text_doc = None
    text_path = os.fspath(text_path) if text_path else ""
    pdf_path = os.fspath(pdf_path) if pdf_path else None
    if text_path and os.path.exists(text_path):
        try:
            text_doc = parse(text_path, review_path=review_path)
        except (OSError, ValueError):
            text_doc = None
    if text_doc is not None and (text_doc.projects or text_doc.name):
        if pdf_path and os.path.exists(pdf_path):
            try:
                pdf_doc = parse(pdf_path, review_path=None)
            except (OSError, ValueError):
                pdf_doc = None
            if pdf_doc is not None and pdf_doc.projects:
                if len(pdf_doc.projects) != len(text_doc.projects):
                    text_doc.warnings.append(
                        "the PDF and the text have %d and %d project entries; the text was used"
                        % (len(pdf_doc.projects), len(text_doc.projects))
                    )
        return text_doc
    if pdf_path and os.path.exists(pdf_path):
        doc = parse(pdf_path, review_path=review_path)
        doc.warnings.append("the plain-text resume was missing or empty; the PDF was used")
        return doc
    if text_doc is not None:
        return text_doc
    raise FileNotFoundError("neither the text nor the PDF resume could be read")


def _default_review_path(path: str) -> str | None:
    explicit = os.environ.get("INTERVIEW_RESUME_REVIEW", "").strip()
    if explicit:
        return explicit
    for suffix in (".review.json", ".reviewed.json"):
        candidate = path + suffix
        if os.path.exists(candidate):
            return candidate
    return None


# -------------------------------------------------------------------- parser
def _parse_lines(lines: list[SourceLine], source: str, warnings: list[str]) -> ResumeDoc:
    raw_text = "\n".join(line.text for line in lines)
    name, contact = _identity(lines)
    body_size = _body_size(lines)
    sections, headings = _sectionise(lines, source, body_size)
    projects = _projects(sections.get("projects", []), "projects")
    experiences = _projects(sections.get("experience", []), "experience")
    experiences.extend(_projects(sections.get("research", []), "research"))
    _identify(projects, "p", 0)
    _identify(experiences, "e", 0)
    # Deduplicate by name, keeping the first. A resume sometimes repeats a heading.
    projects = _dedupe(projects, warnings)
    experiences = _dedupe(experiences, warnings)
    skills = _skills(sections.get("skills", []))
    links = tuple(_unique(match.group(0).rstrip(".,;") for line in lines for match in [URL.search(line.text)] if match))
    confidence, needs = _confidence(projects + experiences, lines, source, warnings)
    doc = ResumeDoc(
        name=name,
        contact=contact,
        projects=projects,
        sections={key: [line.text for line in value] for key, value in sections.items()},
        text=raw_text,
        source=source,
        confidence=confidence,
        warnings=_unique(warnings),
        needs_confirmation=needs,
        skills=skills,
        links=links,
        experiences=experiences,
    )
    return doc


def _identify(entries: list[ResumeProject], prefix: str, start: int) -> None:
    for offset, project in enumerate(entries):
        project.order = start + offset
        project.id = "%s%d" % (prefix, offset + 1)
        for claim_order, claim in enumerate(project.claims):
            claim.order = claim_order
            claim.id = "%sc%d" % (project.id, claim_order + 1)
            claim.project = project.name


def _dedupe(entries: list[ResumeProject], warnings: list[str]) -> list[ResumeProject]:
    seen: set[str] = set()
    unique: list[ResumeProject] = []
    for project in entries:
        key = project.name.casefold()
        if key in seen:
            warnings.append("a repeated entry was ignored: %s" % project.name)
            continue
        seen.add(key)
        unique.append(project)
    return unique


def _identity(lines: list[SourceLine]) -> tuple[str, str]:
    name = ""
    contact = ""
    for line in lines:
        text = normalize_ws(line.text.lstrip("# "))
        if not text:
            continue
        if not name:
            if EMAIL.search(text) or URL.search(text) or _looks_like_phone(text):
                continue
            if _heading_key(text) in SECTION_ALIASES:
                continue
            if len(text.split()) <= 8:
                name = text.strip("*_ ")
            continue
        if EMAIL.search(text) or URL.search(text) or _looks_like_phone(text):
            contact = text
            break
    return name, contact


def _looks_like_phone(text: str) -> bool:
    digits = re.sub(r"\D", "", text)
    return 7 <= len(digits) <= 15 and PHONE.search(text) is not None


def _body_size(lines: list[SourceLine]) -> float | None:
    sizes = [line.size for line in lines if line.size and not line.bold]
    if not sizes:
        sizes = [line.size for line in lines if line.size]
    if not sizes:
        return None
    ordered = sorted(sizes)
    return ordered[len(ordered) // 2]


def _sectionise(
    lines: list[SourceLine], source: str, body_size: float | None
) -> tuple[dict[str, list[SourceLine]], list[SourceLine]]:
    sections: dict[str, list[SourceLine]] = {}
    headings: list[SourceLine] = []
    current: str | None = None
    for index, line in enumerate(lines):
        text = line.text.strip()
        if not text:
            if current is not None:
                sections[current].append(line)
            continue
        alias = _heading_alias(text)
        if alias is not None:
            headings.append(line)
            current = alias
            sections.setdefault(current, [])
            continue
        if _unknown_heading(text, source, body_size, line, lines, index):
            current = None
            continue
        if current is not None:
            sections[current].append(line)
    return sections, headings


def _heading_alias(text: str) -> str | None:
    key = _heading_key(text)
    if key in SECTION_ALIASES:
        return SECTION_ALIASES[key]
    # A heading with a parenthetical qualifier: "PROJECTS (SELECTED)".
    shortened = re.sub(r"\s*\([^)]*\)\s*$", "", key).strip()
    if shortened in SECTION_ALIASES:
        return SECTION_ALIASES[shortened]
    return None


def _unknown_heading(
    text: str, source: str, body_size: float | None, line: SourceLine, lines: list[SourceLine], index: int
) -> bool:
    if source == "pdf":
        if not (body_size and line.size and line.bold and line.size >= body_size * 1.12):
            return False
        if len(_heading_key(text).split()) > 5 or text.rstrip().endswith(_SENTENCE_END):
            return False
        # A bold project title is followed by its link or its bullets; a section
        # heading is not. This is what keeps a styled project name from ending
        # the section it belongs to.
        look = index + 1
        while look < len(lines) and not lines[look].text.strip():
            look += 1
        if look < len(lines):
            following = lines[look].text.strip()
            if URL.search(following) or BULLET.fullmatch(following):
                return False
            if lines[look].x is not None and line.x is not None and lines[look].x > line.x + 6:
                return False
        return True
    stripped = text.strip("# ").strip()
    if len(stripped) < 4:
        return False
    if stripped[-1] in _SENTENCE_END and stripped.upper() != stripped:
        return False
    letters = [char for char in stripped if char.isalpha()]
    if not letters:
        return False
    upper = sum(1 for char in letters if char.isupper()) / len(letters)
    words = stripped.split()
    # Unknown all-caps headings end the previous section, as they do in most
    # plain-text exports. Title-case lines are far more likely to be entries.
    return upper >= 0.85 and len(words) <= 8


def _heading_key(text: str) -> str:
    cleaned = text.strip().strip("#").strip()
    cleaned = re.sub(r"^[^A-Za-z]+", "", cleaned)
    cleaned = re.sub(r"\s*[:\-|]\s*$", "", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned)
    return cleaned.upper()


def _projects(lines: list[SourceLine], section: str) -> list[ResumeProject]:
    projects: list[ResumeProject] = []
    index = 0
    total = len(lines)
    base_x = min((line.x for line in lines if line.x is not None), default=0.0)
    while index < total:
        line = lines[index]
        text = line.text.strip()
        if not text or BULLET.fullmatch(text) or URL.fullmatch(text):
            index += 1
            continue
        if not _is_title(lines, index, base_x, section):
            index += 1
            continue
        title = text
        url = None
        match = URL.search(title)
        if match is not None:
            url = match.group(0)
            title = (title[: match.start()] + " " + title[match.end() :]).strip()
        title_line = line
        index += 1
        if url is None:
            url = _next_url(lines, index, base_x)
        name, descriptor, dates = _split_title(title)
        claims: list[Claim] = []
        while index < total:
            current = lines[index]
            stripped = current.text.strip()
            if not stripped:
                look = index + 1
                while look < total and not lines[look].text.strip():
                    look += 1
                if look < total and _is_title(lines, look, base_x, section):
                    break
                index += 1
                continue
            bullet = BULLET.fullmatch(stripped)
            if bullet is not None:
                quote = stripped
                bullet_x = current.x
                index += 1
                quote, index = _continuation(lines, index, quote, bullet_x, base_x, section)
                body = normalize_ws(quote.lstrip("-*\u2022\u2013\u2014\u25aa\u25cf ").strip())
                body = re.sub(r"^\(?\d{1,2}[.)]\s*", "", body)
                if body:
                    claims.append(_claim(body, normalize_ws(quote), current, len(claims)))
            elif URL.fullmatch(stripped):
                if url is None:
                    url = stripped
                index += 1
            elif _is_continuation(current, lines[index - 1], base_x):
                index += 1
            else:
                break
        if not name:
            index += 1
            continue
        technologies = _technologies(" ".join([name, descriptor] + [claim.text for claim in claims]))
        confidence = 0.97
        if url is None:
            confidence -= 0.22 if section == "experience" else 0.12
        if not claims:
            confidence -= 0.3
        projects.append(
            ResumeProject(
                name=name,
                url=url,
                descriptor=descriptor,
                dates=dates,
                claims=claims,
                section=section,
                confidence=max(0.1, round(confidence, 3)),
                locator=_locator(title_line),
                technologies=technologies,
            )
        )
    return projects


def _next_url(lines: list[SourceLine], index: int, base_x: float) -> str | None:
    if index >= len(lines):
        return None
    text = lines[index].text.strip()
    match = URL.search(text)
    if match is None:
        return None
    if BULLET.fullmatch(text) is not None:
        return None
    if _is_continuation(lines[index], lines[index - 1], base_x) and text != match.group(0):
        return None
    return match.group(0)


def _continuation(
    lines: list[SourceLine], index: int, quote: str, bullet_x: float | None, base_x: float, section: str
) -> tuple[str, int]:
    while index < len(lines):
        line = lines[index]
        text = line.text.strip()
        if not text:
            break
        if BULLET.fullmatch(text) is not None or URL.fullmatch(text) is not None:
            break
        if _is_title(lines, index, base_x, section):
            break
        if not _is_continuation(line, lines[index - 1], base_x, bullet_x):
            break
        quote += " " + text
        index += 1
    return quote, index


def _is_continuation(line: SourceLine, previous: SourceLine, base_x: float, bullet_x: float | None = None) -> bool:
    text = line.text.strip()
    if not text or BULLET.fullmatch(text) or URL.fullmatch(text):
        return False
    if line.x is not None and previous.x is not None:
        expected = bullet_x if bullet_x is not None else previous.x
        return line.x >= (expected or base_x) + 3.0
    # Plain text: indentation is the only signal.
    raw = line.text
    return bool(raw[:1] in (" ", "\t"))


def _is_title(lines: list[SourceLine], index: int, base_x: float, section: str) -> bool:
    line = lines[index]
    text = line.text.strip()
    if not text or BULLET.fullmatch(text) or URL.fullmatch(text):
        return False
    if line.x is None and line.text[:1] in (" ", "\t"):
        return False
    if line.x is not None and line.x > base_x + 6:
        return False
    if URL.search(text):
        return True
    look = index + 1
    while look < len(lines) and not lines[look].text.strip():
        look += 1
    if look >= len(lines):
        return False
    following = lines[look]
    return URL.search(following.text) is not None or BULLET.fullmatch(following.text.strip()) is not None


def _split_title(line: str) -> tuple[str, str, str]:
    dates = ""
    match = DATE.search(line)
    if match is not None:
        start = match.start()
        dates = line[start:].strip(" ()|-\t")
        line = line[:start].strip(" ()|-\t")
    separator = TITLE_SEP.search(line)
    if separator is not None:
        name = line[: separator.start()].strip(" \t:(")
        descriptor = line[separator.end() :].strip(" \t:(")
    else:
        name = line.strip(" \t:(")
        descriptor = ""
    if not name:
        name = line.strip()
    return normalize_ws(name), normalize_ws(descriptor), normalize_ws(dates)


def _claim(text: str, quote: str, line: SourceLine, order: int) -> Claim:
    kind, technologies = _classify(text)
    numbers = tuple(dict.fromkeys(NUMBER.findall(text)))
    confidence = 0.96
    words = text.split()
    if len(words) < 5:
        confidence -= 0.22
    if len(quote) > len(text) + 8:
        confidence -= 0.05
    if "\ufffd" in text or "??" in text:
        confidence -= 0.3
    if kind == "other":
        confidence -= 0.08
    return Claim(
        text=text,
        quote=quote,
        order=order,
        kind=kind,
        technologies=technologies,
        numbers=tuple(int(value) for value in numbers),
        confidence=max(0.1, round(confidence, 3)),
        locator=_locator(line),
    )


def _classify(text: str) -> tuple[str, tuple[str, ...]]:
    lowered = text.lower()
    technologies = _technologies(text)
    if TEST_CLAIM.search(text) is not None:
        return "test_count", technologies
    if COVERAGE_CLAIM.search(text) is not None and "coverage" in lowered:
        return "coverage", technologies
    for kind, phrases in CLAIM_TYPE_PATTERNS:
        if kind in ("test_count", "coverage"):
            continue
        if any(phrase in lowered for phrase in phrases):
            if kind == "technology" and technologies:
                return kind, technologies
            if kind != "technology":
                return kind, technologies
    if technologies:
        return "technology", technologies
    return "other", technologies


def _technologies(text: str) -> tuple[str, ...]:
    lowered = text.lower()
    found: list[str] = []
    for name, forms in sorted(TECHNOLOGIES.items()):
        if any(form_in(form, lowered) for form in forms):
            found.append(name)
    for name, forms in sorted(LANGUAGES.items()):
        if name in found:
            continue
        if any(form_in(form, lowered) for form in forms):
            found.append(name)
    return tuple(found)


def _skills(lines: list[SourceLine]) -> tuple[str, ...]:
    found: list[str] = []
    for line in lines:
        text = normalize_ws(line.text.lstrip("-*\u2022 "))
        if not text:
            continue
        text = re.sub(r"^[A-Za-z /&+-]{2,30}:\s*", "", text)
        for part in re.split(r"[,;|/]|(?:\s{2,})", text):
            item = normalize_ws(part.strip(" ."))
            if 1 < len(item) <= 40:
                found.append(item)
    seen: set[str] = set()
    out: list[str] = []
    for item in found:
        key = item.casefold()
        if key in seen:
            continue
        seen.add(key)
        out.append(item)
    return tuple(out[:80])


def _confidence(
    projects: list[ResumeProject], lines: list[SourceLine], source: str, warnings: list[str]
) -> tuple[float, list[dict]]:
    needs: list[dict] = []
    if not projects:
        needs.append(
            {
                "level": "document",
                "id": "document",
                "field": "projects",
                "value": "",
                "confidence": 0.0,
                "reason": "No project or experience entry was extracted.",
            }
        )
    for project in projects:
        if project.confidence < 0.85:
            reason = "No repository link was found for this entry." if project.url is None else "The entry has no claims."
            needs.append(
                {
                    "level": "project",
                    "id": project.id,
                    "field": "url" if project.url is None else "claims",
                    "value": project.url or project.name,
                    "confidence": project.confidence,
                    "reason": reason,
                }
            )
        for claim in project.claims:
            if claim.confidence < 0.8:
                needs.append(
                    {
                        "level": "claim",
                        "id": claim.id,
                        "field": "text",
                        "value": claim.text,
                        "confidence": claim.confidence,
                        "reason": "The claim is short or was reconstructed from wrapped lines.",
                    }
                )
    if source == "pdf" and any("column" in warning for warning in warnings):
        needs.append(
            {
                "level": "document",
                "id": "document",
                "field": "layout",
                "value": "two-column",
                "confidence": 0.6,
                "reason": "A two-column layout was detected; confirm the reading order.",
            }
        )
    confidences = [project.confidence for project in projects] or [0.0]
    confidence = round(sum(confidences) / len(confidences), 3)
    if not lines:
        confidence = 0.0
    needs.sort(key=lambda item: (item["confidence"], item["id"], item["field"]))
    return confidence, needs


def _locator(line: SourceLine) -> Locator:
    return Locator(
        source="pdf" if line.page is not None else "text",
        line=None if line.page is not None else line.number,
        page=line.page,
        x=line.x,
        y=line.y,
    )


# -------------------------------------------------------------------- review
def review_payload(doc: ResumeDoc) -> dict:
    """The exact object a human reviewer edits to confirm or correct extraction."""
    return {
        "review_version": REVIEW_VERSION,
        "schema_version": doc.schema_version,
        "source": doc.source,
        "name": doc.name,
        "contact": doc.contact,
        "confidence": round(doc.confidence, 3),
        "needs_confirmation": list(doc.needs_confirmation),
        "projects": [
            {
                "id": project.id,
                "name": project.name,
                "url": project.url,
                "action": "keep",
                "claims": [
                    {"id": claim.id, "text": claim.text, "kind": claim.kind, "action": "keep"}
                    for claim in project.claims
                ],
            }
            for project in doc.projects
        ],
    }


def apply_review(doc: ResumeDoc, payload: object, reviewer: str = "") -> ResumeDoc:
    """Apply a reviewer's corrections, rejecting anything that is not grounded.

    The reviewer may keep, drop or edit an existing project or claim, and may
    add a project explicitly. They may not silently rename an id or attach a
    claim to a project that does not exist.
    """
    if not isinstance(payload, dict):
        raise ReviewError("the review is not a JSON object")
    if payload.get("review_version") != REVIEW_VERSION:
        raise ReviewError("unsupported review version: %r" % payload.get("review_version"))
    items = payload.get("projects")
    if not isinstance(items, list):
        raise ReviewError("the review has no projects list")
    known = {project.id: project for project in doc.projects}
    seen: set[str] = set()
    result: list[ResumeProject] = []
    corrections = 0
    for entry in items:
        if not isinstance(entry, dict):
            raise ReviewError("a project entry is not an object")
        identifier = str(entry.get("id") or "")
        action = str(entry.get("action") or "keep")
        if action == "add":
            project = _reviewed_project(entry)
            if not project.name:
                raise ReviewError("an added project needs a name")
            result.append(project)
            corrections += 1
            continue
        if identifier not in known:
            raise ReviewError("unknown project id: %s" % identifier)
        if identifier in seen:
            raise ReviewError("duplicate project id: %s" % identifier)
        seen.add(identifier)
        project = known[identifier]
        if action == "drop":
            corrections += 1
            continue
        if action != "keep":
            raise ReviewError("unknown project action: %s" % action)
        if "name" in entry and str(entry["name"]).strip():
            name = normalize_ws(str(entry["name"]))
            if name != project.name:
                project.name = name
                corrections += 1
        if "url" in entry:
            url = entry["url"]
            project.url = normalize_ws(str(url)) if url else None
        for claim in project.claims:
            claim.project = project.name
        before = [(claim.id, claim.text, claim.quote, claim.kind) for claim in project.claims]
        claims = _review_claims(project, entry.get("claims"))
        if claims is not None:
            after = [(claim.id, claim.text, claim.quote, claim.kind) for claim in claims]
            if after != before:
                corrections += 1
            project.claims = claims
        result.append(project)
    missing = set(known) - seen
    if missing:
        raise ReviewError("the review leaves project id(s) unmentioned: %s" % ", ".join(sorted(missing)))
    doc.projects = result
    for index, project in enumerate(doc.projects):
        project.order = index
        if not project.id:
            project.id = "p%d" % (index + 1)
        for claim_order, claim in enumerate(project.claims):
            claim.order = claim_order
            claim.project = project.name
            if not claim.id:
                claim.id = "%sc%d" % (project.id, claim_order + 1)
    doc.reviewed = True
    doc.review = {
        "version": REVIEW_VERSION,
        "reviewer": reviewer,
        "corrections": corrections,
        "confirmed": bool(payload.get("confirmed", True)),
    }
    doc.confidence, doc.needs_confirmation = _confidence(doc.projects, _text_lines(doc.text), doc.source, doc.warnings)
    return doc


def _review_claims(project: ResumeProject, entries: object) -> list[Claim] | None:
    if entries is None:
        return None
    if not isinstance(entries, list):
        raise ReviewError("claims for %s are not a list" % project.id)
    known = {claim.id: claim for claim in project.claims}
    seen: set[str] = set()
    out: list[Claim] = []
    for entry in entries:
        if not isinstance(entry, dict):
            raise ReviewError("a claim entry in %s is not an object" % project.id)
        identifier = str(entry.get("id") or "")
        action = str(entry.get("action") or "keep")
        if action == "add":
            text = normalize_ws(str(entry.get("text") or ""))
            if not text:
                raise ReviewError("an added claim in %s has no text" % project.id)
            out.append(
                Claim(
                    text=text,
                    quote=text,
                    order=len(out),
                    project=project.name,
                    id="%srev%d" % (project.id, len(out) + 1),
                    kind=str(entry.get("kind") or _classify(text)[0]),
                    confidence=0.99,
                )
            )
            continue
        if identifier not in known:
            raise ReviewError("unknown claim id %s in %s" % (identifier, project.id))
        if identifier in seen:
            raise ReviewError("duplicate claim id %s" % identifier)
        seen.add(identifier)
        claim = known[identifier]
        if action == "drop":
            continue
        if action != "keep":
            raise ReviewError("unknown claim action: %s" % action)
        if "text" in entry:
            text = normalize_ws(str(entry["text"]))
            if not text:
                raise ReviewError("claim %s was edited to empty text" % identifier)
            if text != claim.text:
                claim.text = text
                claim.quote = text
                claim.kind = str(entry.get("kind") or _classify(text)[0])
            elif "kind" in entry:
                claim.kind = str(entry["kind"])
        out.append(claim)
    missing = set(known) - seen
    if missing:
        raise ReviewError("the review leaves claim id(s) unmentioned in %s: %s" % (project.id, ", ".join(sorted(missing))))
    return out


def _reviewed_project(entry: dict) -> ResumeProject:
    name = normalize_ws(str(entry.get("name") or ""))
    claims: list[Claim] = []
    for item in entry.get("claims") or []:
        if not isinstance(item, dict):
            raise ReviewError("an added claim is not an object")
        text = normalize_ws(str(item.get("text") or ""))
        if not text:
            continue
        claims.append(
            Claim(
                text=text,
                quote=text,
                order=len(claims),
                kind=str(item.get("kind") or _classify(text)[0]),
                confidence=0.99,
            )
        )
    return ResumeProject(
        name=name,
        url=(normalize_ws(str(entry["url"])) if entry.get("url") else None),
        descriptor="",
        dates="",
        claims=claims,
        section="review",
        confidence=1.0,
    )


def _read_json(path: str) -> dict:
    with open(path, "r", encoding="utf-8") as handle:
        value = json.load(handle)
    if not isinstance(value, dict):
        raise ReviewError("the review file is not a JSON object")
    return value


def _unique(items) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for item in items:
        if item in seen:
            continue
        seen.add(item)
        out.append(item)
    return out
