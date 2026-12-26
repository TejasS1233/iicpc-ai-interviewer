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
import unicodedata
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import dataclass, field

from ..engine.util import normalize_ws
from . import items as items_mod
from . import names, pdf, quality, split
from .lexicon import CLAIM_TYPE_PATTERNS, LANGUAGES, SECTION_ALIASES, TECHNOLOGIES, form_in

SCHEMA_VERSION = 2
REVIEW_VERSION = 1

# "x" is what a Wingdings bullet becomes when the symbol font has no ToUnicode
# map; the PDF readers in the wild emit it for a large share of resumes.
BULLET = re.compile(r"^(?:[-*\u2022\u2013\u2014\u25aa\u25cf\u25e6\u00b7]|[xX\u0192\u00a3\u203a](?=\s)|\(?\d{1,2}[.)])\s+(\S.*)")
HEADING = re.compile(r"^(?:#+[ \t]+)?([A-Z][A-Z \t&/,-]{2,}):?[ \t]*$")
URL = re.compile(r"https?://[^\s)>\]]+")
EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
PHONE = re.compile(r"(?:\+\d{1,3}[\s-]?)?(?:\(\d{2,4}\)[\s-]?)?\d{3,5}[\s-]?\d{3,5}(?:[\s-]?\d{3,5})?")
# Real resumes are full of placeholder dates ("May 20xx", "Jun 20XX") and of
# month abbreviations with or without a period. A four-digit-only pattern
# misses most career-centre samples and reads their titles as body text.
_YEAR = r"(?:19|20)[0-9xX]{2}"
_MONTH = r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*\.?"
DATE = re.compile(
    r"\b" + _MONTH + r"\s+" + _YEAR + r"\b"
    r"|\b" + _YEAR + r"[-/](?:0?[1-9]|1[0-2])\b"
    r"|\b(?:0?[1-9]|1[0-2])[-/]" + _YEAR + r"\b"
    r"|\b" + _YEAR + r"\b"
    r"|\b(?:present|current|now|ongoing)\b",
    re.IGNORECASE,
)
# A single date or a range on one line, with the formats resumes use:
# "May 20xx", "2024-01", "01/2024", "2024-01 - 2024-06", "Jan 2024 - Present".
_DATE_ATOM = (
    r"(?:" + _MONTH + r"\s+" + _YEAR + r"(?:,\s*" + _YEAR + r")?"
    + r"|" + _YEAR + r"[-/](?:0?[1-9]|1[0-2])"
    + r"|(?:0?[1-9]|1[0-2])[-/]" + _YEAR
    + r"|" + _YEAR + r")"
)
# Soft hyphens (\xad) turn up as the dash between months in exported PDFs.
_DASHES = "-\u2013\u2014\xad"
DATE_RANGE = re.compile(
    r"(?:Expected\s+|Earned\s+)?(?:" + _DATE_ATOM + r")"
    r"(?:\s*[" + _DASHES + r"]\s*(?:" + _DATE_ATOM + r"|present|current|now|ongoing)(?:\s*\([^)]*\))?)?",
    re.IGNORECASE,
)
RESUME_WORDS = {"resume", "curriculum vitae", "cv", "profile", "personal details"}
TITLE_SEP = re.compile(r"\s+(?:[-|\u2013\u2014]|::)\s+")
TEST_CLAIM = re.compile(
    r"(\d{1,4})\s+(?:[A-Za-z][A-Za-z-]*\s+){0,3}?(?:tests?|test cases?|test functions?|unit tests?)\b"
    r"(?!(?:\s+(?:data|set|sets|records|fixtures|environment|env|input|inputs)\b))",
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
    tier: int = 0

    def text(self) -> str:
        parts = [self.name, self.descriptor] + [claim.text for claim in self.claims]
        return " ".join(part for part in parts if part)

    def to_dict(self) -> dict:
        payload = {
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
        if self.tier:
            payload["tier"] = self.tier
        return payload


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
    items: list[ResumeProject] = field(default_factory=list)

    def project_for_url(self, url: str) -> ResumeProject | None:
        from .repository import normalize_repo_url

        wanted = normalize_repo_url(url)
        if not wanted:
            return None
        for project in self.projects:
            if project.url and normalize_repo_url(project.url) == wanted:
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
            "items": [item.to_dict() for item in self.items],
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
    links: tuple[str, ...] = ()


# ------------------------------------------------------------------- readers
def read_text(path: str) -> str:
    with open(path, "rb") as handle:
        return handle.read().decode("utf-8", "replace")


def _text_lines(raw: str) -> list[SourceLine]:
    normalised = raw.replace("\r\n", "\n").replace("\r", "\n")
    return [SourceLine(text=line, number=index + 1) for index, line in enumerate(normalised.split("\n"))]


def _pdf_lines(path: str, pages=None) -> tuple[list[SourceLine], list[str]]:
    extracted = pdf.extract(path)
    selected = extracted.lines
    warnings = list(extracted.warnings)
    if pages is not None:
        wanted = set(split.parse_page_spec(pages, extracted.pages))
        selected = [item for item in selected if item.page in wanted]
        # Page-scoped extraction warnings ("page 7 had no decodable text")
        # belong only to the pages actually parsed.
        warnings = [
            warning
            for warning in warnings
            if not (
                (match := re.match(r"^page (\d+)\b", warning))
                and int(match.group(1)) not in wanted
            )
        ]
        groups: dict[int, list] = {}
        for item in selected:
            groups.setdefault(item.page, []).append(item)
        distinct: list[str] = []
        for number in sorted(groups):
            identity = split.page_identity(groups[number])
            if identity and identity not in distinct and not any(split._same_person(identity, seen) for seen in distinct):
                distinct.append(identity)
        if len(distinct) > 1:
            warnings.append(
                "the selected pages appear to contain more than one candidate name (%s); check that the page range covers one resume"
                % ", ".join(distinct[:4])
            )
    else:
        plan = split.detect(extracted)
        if plan.status in ("multiple", "unsure"):
            raise split.NeedsPageRange(split.message_for(plan), plan=plan, page_count=extracted.pages)
    links = [link for link in extracted.links if selected and link.page in {item.page for item in selected}]

    def attached(item) -> tuple[str, ...]:
        if item.y is None:
            return ()
        found: list[str] = []
        for link in links:
            if link.page != item.page:
                continue
            middle = (link.y0 + link.y1) / 2.0
            if item.y - 1.0 <= middle <= item.y + max(item.size or 9.0, 8.0) * 1.4 + 2.0:
                found.append(link.url)
        return tuple(_unique(found))

    lines = [
        SourceLine(
            text=item.text,
            number=index + 1,
            page=item.page,
            x=item.x,
            y=item.y,
            size=item.size,
            bold=item.bold,
            links=attached(item),
        )
        for index, item in enumerate(selected)
    ]
    return lines, warnings


def _docx_lines(path: str) -> tuple[list[SourceLine], list[str]]:
    """Read paragraphs, table rows, text boxes and fields from a .docx.

    Word templates commonly place the header, contact details and even whole
    sections in text boxes. Office writes each text box twice inside
    ``mc:AlternateContent`` (a ``Choice`` and a ``Fallback``); only the Choice
    branch is read so the text is not doubled. Complex fields contribute their
    displayed result runs; instruction text (``w:instrText``) is ignored.
    """
    warnings: list[str] = []
    try:
        with zipfile.ZipFile(path) as archive:
            try:
                payload = archive.read("word/document.xml")
            except KeyError as error:
                raise ValueError("the DOCX has no word/document.xml") from error
    except (OSError, zipfile.BadZipFile) as error:
        raise ValueError("the DOCX could not be read: %s" % error) from error
    ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    mc = "{http://schemas.openxmlformats.org/markup-compatibility/2006}"
    try:
        root = ET.fromstring(payload)
    except ET.ParseError as error:
        raise ValueError("the DOCX document.xml is malformed: %s" % error) from error

    def choice_children(element):
        for child in list(element):
            if child.tag == mc + "AlternateContent":
                branch = child.find(mc + "Choice")
                if branch is None:
                    branch = child.find(mc + "Fallback")
                if branch is not None:
                    yield from choice_children(branch)
                continue
            yield child

    def segments(element):
        for child in choice_children(element):
            tag = child.tag
            if tag == ns + "txbxContent":
                yield ("box", child)
            elif tag == ns + "t":
                if child.text:
                    yield ("text", child.text)
            elif tag in (ns + "tab", ns + "br", ns + "cr"):
                yield ("text", " ")
            elif tag == ns + "noBreakHyphen":
                yield ("text", "-")
            elif tag in (ns + "instrText", ns + "delText", ns + "pPr", ns + "rPr"):
                continue
            else:
                yield from segments(child)

    def heading_of(paragraph) -> bool:
        style = paragraph.find("./%spPr/%spStyle" % (ns, ns))
        style_name = style.get(ns + "val", "") if style is not None else ""
        return style_name.lower().startswith("heading") or style_name.lower() == "title"

    def paragraph_style(paragraph) -> tuple[bool, float | None]:
        """Whether the paragraph text is bold, and its nominal font size."""
        bold_runs = 0
        text_runs = 0
        sizes: list[float] = []
        for run in paragraph.iter(ns + "r"):
            text = "".join(node.text or "" for node in run.iter(ns + "t"))
            if not text.strip():
                continue
            text_runs += 1
            properties = run.find(ns + "rPr")
            if properties is not None:
                bold = properties.find(ns + "b")
                if bold is not None and bold.get(ns + "val", "true").lower() not in ("0", "false", "off"):
                    bold_runs += 1
                size = properties.find(ns + "sz")
                if size is not None and size.get(ns + "val"):
                    try:
                        sizes.append(float(size.get(ns + "val")) / 2.0)
                    except ValueError:
                        pass
        bold = bool(text_runs) and bold_runs == text_runs
        size_value = max(sizes) if sizes else None
        return bold, size_value

    def is_list_paragraph(paragraph) -> bool:
        return paragraph.find("./%spPr/%snumPr" % (ns, ns)) is not None

    def paragraph_texts(paragraph) -> list[str]:
        texts: list[str] = []
        buffer: list[str] = []

        def flush() -> None:
            text = normalize_ws("".join(buffer))
            if text:
                texts.append(text)
            buffer.clear()

        for kind, value in segments(paragraph):
            if kind == "text":
                buffer.append(value)
            else:
                flush()
                texts.extend(box_texts(value))
        flush()
        return texts

    def box_texts(box) -> list[str]:
        texts: list[str] = []
        for kind, value in blocks(box):
            if kind == "p":
                texts.extend(paragraph_texts(value))
        return texts

    def blocks(container):
        for child in choice_children(container):
            tag = child.tag
            if tag == ns + "p":
                yield ("p", child)
            elif tag == ns + "tbl":
                yield ("tbl", child)
            elif tag == ns + "sdt":
                content = child.find(ns + "sdtContent")
                if content is not None:
                    yield from blocks(content)
            elif tag == ns + "customXml":
                yield from blocks(child)

    def table_texts(table) -> list[str]:
        texts: list[str] = []
        for row in table.findall("./%str" % ns):
            cells: list[str] = []
            for cell in row.findall("./%stc" % ns):
                parts: list[str] = []
                for kind, value in blocks(cell):
                    if kind == "p":
                        parts.extend(paragraph_texts(value))
                cell_text = normalize_ws(" ".join(part for part in parts if part))
                if cell_text:
                    cells.append(cell_text)
            if cells:
                texts.append(" | ".join(cells))
        return texts

    lines: list[SourceLine] = []
    body = root.find("./%sbody" % ns)
    if body is None:
        return lines, ["the DOCX has no body"]
    for kind, value in blocks(body):
        if kind == "p":
            heading = heading_of(value)
            bold, size = paragraph_style(value)
            listed = is_list_paragraph(value)
            for text in paragraph_texts(value):
                if listed and not BULLET.match(text) and not text.startswith(("#", "•")):
                    text = "• " + text
                lines.append(
                    SourceLine(
                        text=text,
                        number=len(lines) + 1,
                        size=size,
                        bold=True if (heading or bold) else None,
                    )
                )
        elif kind == "tbl":
            for text in table_texts(value):
                lines.append(SourceLine(text=text, number=len(lines) + 1))
    if not lines:
        warnings.append("the DOCX contains no readable text")
    return lines, warnings


def parse(path, review_path=None, pages=None) -> ResumeDoc:
    path = os.fspath(path)
    lower = path.lower()
    if lower.endswith(".pdf"):
        lines, warnings = _pdf_lines(path, pages=pages)
        doc = _parse_lines(lines, source="pdf", warnings=warnings)
    elif lower.endswith(".docx"):
        lines, warnings = _docx_lines(path)
        doc = _parse_lines(lines, source="docx", warnings=warnings)
        doc.text = "\n".join(line.text for line in lines)
    else:
        raw = read_text(path)
        doc = _parse_lines(_text_lines(raw), source="text", warnings=[])
        doc.text = raw.replace("\r\n", "\n").replace("\r", "\n")
    review_path = os.fspath(review_path) if review_path else _default_review_path(path)
    if review_path and os.path.exists(review_path):
        doc = apply_review(doc, _read_json(review_path), reviewer=review_path)
    return doc


def parse_with_fallback(text_path, pdf_path=None, review_path=None, docx_path=None, pages=None) -> ResumeDoc:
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
                pdf_doc = parse(pdf_path, review_path=None, pages=pages)
            except split.NeedsPageRange:
                pdf_doc = None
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
        try:
            doc = parse(pdf_path, review_path=review_path, pages=pages)
        except split.NeedsPageRange:
            raise
        except ValueError:
            doc = None
        if doc is not None:
            doc.warnings.append("the plain-text resume was missing or empty; the PDF was used")
            return doc
    if docx_path and os.path.exists(docx_path):
        doc = parse(docx_path, review_path=review_path)
        doc.warnings.append("the plain-text resume was missing or empty; the DOCX was used")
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
    lines = quality.clean_lines(lines, warnings)
    name, contact = _identity(lines)
    body_size = _body_size(lines)
    sections, headings = _sectionise(lines, source, body_size)
    heading_names: dict[str, str] = {}
    for heading in headings:
        alias = _heading_alias(heading.text)
        if alias and alias not in heading_names:
            heading_names[alias] = heading.text.strip().strip("#").strip()
    projects = _projects(sections.get("projects", []), "projects", heading_names.get("projects", ""))
    experiences = _projects(sections.get("experience", []), "experience", heading_names.get("experience", ""))
    experiences.extend(_projects(sections.get("research", []), "research", heading_names.get("research", "")))
    experiences.extend(_projects(sections.get("writing", []), "writing", heading_names.get("writing", "")))
    # Deduplicate by name, keeping the first. A resume sometimes repeats a heading.
    projects = _dedupe(projects, warnings)
    experiences = _dedupe(experiences, warnings)
    # "Employer | Role" is as common as "Role - Employer". For an experience
    # entry the role is the useful title, so put it first when the split is
    # unambiguous; claims are identified afterwards so their project matches.
    _prefer_role_names(experiences)
    _identify(projects, "p", 0)
    _identify(experiences, "e", 0)
    items = items_mod.build_items(sections, warnings)
    skills = _skills(sections.get("skills", []))
    text_links = [match.group(0).rstrip(".,;") for line in lines for match in [URL.search(line.text)] if match]
    annotation_links = [
        url for line in lines for url in line.links if url.lower().startswith(("http://", "https://"))
    ]
    links = tuple(_unique(text_links + annotation_links))
    # A resume is untrusted text. Text addressed to a model is recorded in the
    # warnings, never obeyed, and invisible characters are flagged too.
    from ..engine import security

    for finding in security.scan_text(raw_text, "resume"):
        warnings.append(
            "prompt-injection text was found in the resume at line %d (%s): %s"
            % (finding.start_line, finding.kind, finding.quote[:80])
        )
    template_doc = any("unfilled template" in warning for warning in warnings)
    confidence, needs = _confidence(
        projects + experiences,
        lines,
        source,
        warnings,
        name=name,
        items=items,
        template=template_doc,
    )
    if not name:
        warnings.append("no candidate name was found in the resume header")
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
        items=items,
    )
    return doc


_EXPERIENCE_ROLE = re.compile(
    r"\b(?:interns?|internship|engineer|developer|programmer|researcher|scientist|analyst|"
    r"consultant|manager|designer|architect|specialist|associate|assistant|leader|lead|head|"
    r"director|founder|co-?founder|fellow|mentor|instructor|teacher|tutor|writer|editor|"
    r"freelance|contractor|coordinator|treasurer|secretary|president|chair|captain|volunteer|"
    r"webmaster|cashier|attendant|advocate|member)\b",
    re.IGNORECASE,
)
_EXPERIENCE_ORG = re.compile(
    r"\b(?:college|university|institute|institution|school|academy|labs?|inc\.?|llc|ltd\.?|"
    r"corp(?:oration)?|company|technologies|solutions|systems|software|services|foundation|"
    r"hospital|bank|group|mit|iit|nit|iiit)\b",
    re.IGNORECASE,
)


_ROLE_TAIL = re.compile(
    r"^(?P<role>(?:(?:senior|junior|lead|staff|principal|assistant|associate|executive|vice|co)[ -])*"
    r"(?:[A-Z][A-Za-z/&+.'-]*\s+){0,4}"
    r"[A-Za-z/&+.'-]*?(?:interns?|engineer|developer|programmer|researcher|scientist|analyst|consultant|"
    r"manager|designer|architect|specialist|associate|assistant|leader|director|founder|fellow|"
    r"mentor|instructor|teacher|tutor|writer|editor|representative|coordinator|treasurer|secretary|"
    r"president|chair|captain|volunteer|webmaster|cashier|member|advocate|attendant|counselor)"
    r"(?:/[A-Za-z/&+.'-]*)?)\b"
    r"(?P<tail>[\s,(].*)$",
    re.IGNORECASE,
)


def _trim_role_location(entry: ResumeProject) -> None:
    """Move a trailing location out of a role title: "Teaching Assistant
    University Park, Pennsylvania" becomes role + descriptor."""
    match = _ROLE_TAIL.match(entry.name)
    if match is None:
        return
    tail = match.group("tail").strip(" ,|-")
    if not tail:
        return
    # Only a location-like tail ("University Park, Pennsylvania") is moved;
    # a second role word belongs to the title itself. A bracketed note such as
    # "(Mentor: Dr. John Carroll)" is not a second role even if it names one.
    without_notes = re.sub(r"\([^)]*\)", " ", tail)
    if _EXPERIENCE_ROLE.search(without_notes) or not (
        "," in tail or re.search(r"\b(?:remote|hybrid|virtual|on-?site)\b", tail, re.IGNORECASE)
    ):
        return
    entry.name = match.group("role").strip(" ,|-")
    entry.descriptor = (tail + ", " + entry.descriptor).strip(" ,") if entry.descriptor else tail


def _prefer_role_names(experiences: list[ResumeProject]) -> None:
    """Use the role as the entry name when the title is written "Org | Role".

    The swap is deliberately conservative: it happens only when the descriptor
    contains a role word, the name does not, and the name looks like an
    organisation (or the descriptor starts with the role). Projects keep their
    own title, because "LedgerLite - personal finance backend" is not a job.
    """
    for entry in experiences:
        _trim_role_location(entry)
        name, descriptor = entry.name, entry.descriptor
        if not name or not descriptor:
            continue
        early_role = _EXPERIENCE_ROLE.search(" ".join(descriptor.split()[:6])) is not None
        if (
            _EXPERIENCE_ROLE.search(descriptor)
            and not _EXPERIENCE_ROLE.search(name)
            and (_EXPERIENCE_ORG.search(name) or early_role)
        ):
            entry.name, entry.descriptor = descriptor, name
            _trim_role_location(entry)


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
    """The candidate name and contact line from the document header.

    A name may share its line with an email address, a phone number or a
    template label ("Sample Resume 2"). It may also be split across two DOCX
    paragraphs ("NANCY" then "NORTHWESTERN"). Template names, locations, job
    titles and placeholder lines never become the name.
    """
    name = ""
    contact = ""
    visible = [
        (index, normalize_ws(line.text.lstrip("# ").replace("\u00a0", " ")))
        for index, line in enumerate(lines)
    ]
    visible = [(index, text) for index, text in visible if text]
    # The name lives in the header. Stop at the first section heading so a job
    # title or employer deep in the document is never promoted to a name.
    for position, (index, text) in enumerate(visible[:14]):
        if not name:
            if _heading_alias(text) is not None or _heading_key(text) in SECTION_ALIASES:
                break
            if text.lower().strip(".: ") in RESUME_WORDS:
                continue
            candidate = names.candidate_name(text)
            if not candidate:
                if not contact and names.looks_like_contact(text):
                    contact = text
                continue
            name = candidate
            if not contact and names.looks_like_contact(text):
                contact = text
            if position + 1 < len(visible):
                following = visible[position + 1][1]
                combined = names.combine_name_lines(name, following)
                if combined:
                    name = combined
            continue
        if not contact and names.looks_like_contact(text):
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


_ALIAS_KEYS = tuple(sorted(SECTION_ALIASES, key=len, reverse=True))
_TITLE_COLON = re.compile(r"^(?P<head>[A-Za-z][A-Za-z &/,\-]{2,40}?):\s*(?P<rest>\S.*)$")


def _split_inline_heading(text: str) -> tuple[str, str, str] | None:
    """Recognise a heading glued to the first line of its section.

    PDF exports lose the space or newline between a heading and the text that
    follows it ("EDUCATION:The Pennsylvania State University",
    "SKILLSArcGIS, Tableau"). A line is split only when it begins with a known
    all-caps section alias and is followed by a colon, whitespace and an
    uppercase/digit/bullet, or directly by an uppercase letter. Returns
    ``(section, heading_text, remainder)`` or ``None``.
    """
    stripped = text.strip().strip("#").strip()
    if not stripped or len(stripped) < 4:
        return None
    for key in _ALIAS_KEYS:
        if not stripped.startswith(key):
            continue
        rest = stripped[len(key):]
        if not rest:
            continue
        if rest[0] in ":|":
            remainder = rest[1:].strip()
            if remainder:
                return SECTION_ALIASES[key], key, remainder
            continue
        if rest[0].isspace():
            remainder = rest.strip()
            if remainder and (remainder[0].isupper() or remainder[0].isdigit() or BULLET.match(remainder)):
                return SECTION_ALIASES[key], key, remainder
            continue
        if rest[0].isupper() and len(rest) > 1 and (rest[1].islower() or rest[1].isdigit()):
            return SECTION_ALIASES[key], key, rest.strip()
    match = _TITLE_COLON.match(stripped)
    if match is not None:
        head = match.group("head").strip()
        alias = _heading_alias(head)
        # A mixed-case "Honors:", "Certifications:", "Relevant Coursework:" or
        # "Languages:" line inside an active section is a labelled content line,
        # not a new section. Treating it as a heading is what made skill rows
        # bleed into certifications and education rows into coursework. Only
        # ALL-CAPS "TITLE: content" lines are treated as exported headings here.
        letters = [char for char in head if char.isalpha()]
        all_caps = bool(letters) and all(char.isupper() for char in letters)
        if alias is not None and all_caps:
            remainder = match.group("rest").strip()
            if remainder:
                return alias, head, remainder
    return None


def _merged_heading(lines: list[SourceLine], index: int) -> tuple[SourceLine, int] | None:
    """Join a heading that a narrow text box split over two lines."""
    text = lines[index].text.strip()
    if not text or index + 1 >= len(lines):
        return None
    following = lines[index + 1].text.strip()
    if not following or len(following) > 40 or _heading_alias(text) is not None:
        return None
    if _heading_alias(text + " " + following) is None:
        return None
    combined = SourceLine(
        text=text + " " + following,
        number=lines[index].number,
        page=lines[index].page,
        x=lines[index].x,
        y=lines[index].y,
        size=lines[index].size,
        bold=lines[index].bold,
    )
    return combined, index + 2


def _sectionise(
    lines: list[SourceLine], source: str, body_size: float | None
) -> tuple[dict[str, list[SourceLine]], list[SourceLine]]:
    sections: dict[str, list[SourceLine]] = {}
    headings: list[SourceLine] = []
    current: str | None = None
    index = 0
    while index < len(lines):
        line = lines[index]
        text = line.text.strip()
        if not text:
            if current is not None:
                sections[current].append(line)
            index += 1
            continue
        merged = _merged_heading(lines, index)
        if merged is not None:
            merged_line, next_index = merged
            alias = _heading_alias(merged_line.text)
            headings.append(merged_line)
            current = alias
            sections.setdefault(current, [])
            index = next_index
            continue
        alias = _heading_alias(text)
        if alias is not None:
            headings.append(line)
            current = alias
            sections.setdefault(current, [])
            index += 1
            continue
        if current == "skills":
            # "Certifications: CompTIA A+" listed inside a skills block is a
            # credential, not a skill keyword. Move the row to the
            # certifications section and keep reading the rest of the block.
            certifier = re.match(r"^certifications?\s*:\s*(\S.*)$", text, re.IGNORECASE)
            if certifier is not None:
                sections.setdefault("certifications", []).append(
                    SourceLine(
                        text=certifier.group(1).strip(),
                        number=line.number,
                        page=line.page,
                        x=line.x,
                        y=line.y,
                        size=line.size,
                        bold=line.bold,
                    )
                )
                index += 1
                continue
        inline = _split_inline_heading(text)
        if inline is not None and inline[0] != current and current is not None and ":" in text:
            # A colon-joined line inside an active section is usually a labelled
            # content line even when the label matches a section alias
            # ("Certifications: CompTIA A+" inside Skills). Only an ALL-CAPS
            # heading may reopen a section that already has content.
            if not _is_all_caps(inline[1]) and any(
                (entry.text or "").strip() for entry in sections.get(current, [])
            ):
                inline = None
        if (
            inline is not None
            and inline[0] != current
            and any((entry.text or "").strip() for entry in sections.get(inline[0], []))
        ):
            # A known heading repeated inline never reopens a different
            # section that already has content. In an awards list, "Open
            # Source Contribution: published packages..." is an entry, not a
            # second Projects heading that steals the line from Achievements.
            # The same section repeating ("Technical Skills: ..." inside
            # Skills) is still split normally.
            inline = None
        if inline is not None:
            alias, heading_text, remainder = inline
            headings.append(
                SourceLine(
                    text=heading_text,
                    number=line.number,
                    page=line.page,
                    x=line.x,
                    y=line.y,
                    size=line.size,
                    bold=line.bold,
                )
            )
            current = alias
            sections.setdefault(current, [])
            sections[current].append(
                SourceLine(
                    text=remainder,
                    number=line.number,
                    page=line.page,
                    x=line.x,
                    y=line.y,
                    size=line.size,
                    bold=line.bold,
                )
            )
            index += 1
            continue
        if _unknown_heading(text, source, body_size, line, lines, index):
            current = None
            index += 1
            continue
        if current is not None:
            sections[current].append(line)
        index += 1
    return sections, headings


def _is_all_caps(text: str) -> bool:
    letters = [char for char in (text or "") if char.isalpha()]
    return bool(letters) and all(char.isupper() for char in letters)


def _compact_heading(key: str) -> str:
    """Fold case, spaces, "and"/"&" and kerned gaps for a heading lookup.

    "Honors & Awards", "HONORS AND AWARDS" and a PDF export that split a kerned
    word ("Hon ors & Awards") all compare equal.
    """
    compact = key.replace(" ", "").replace("&", "AND")
    return compact.replace("AND", "")


_ALIAS_COMPACT = {_compact_heading(key): alias for key, alias in SECTION_ALIASES.items()}


def _heading_alias(text: str) -> str | None:
    key = _heading_key(text)
    if key in SECTION_ALIASES:
        return SECTION_ALIASES[key]
    # A heading with a parenthetical qualifier: "PROJECTS (SELECTED)".
    shortened = re.sub(r"\s*\([^)]*\)\s*$", "", key).strip()
    if shortened in SECTION_ALIASES:
        return SECTION_ALIASES[shortened]
    # Two runs that were kerned on one line export with the space lost or
    # moved ("Related Work and ResearchExperience", "Hon ors & Awards"), and
    # "&" and "and" alternate. Compare the folded letters as a last resort.
    compact = _compact_heading(shortened)
    if compact and compact in _ALIAS_COMPACT:
        return _ALIAS_COMPACT[compact]
    return None


def _unknown_heading(
    text: str, source: str, body_size: float | None, line: SourceLine, lines: list[SourceLine], index: int
) -> bool:
    raw = text.strip()
    if re.match(r"^[-\u2022\u2013\u2014*\u25aa\u25cf]\s+", raw):
        # A bullet is content, even when its label is an acronym ("• GPA:
        # 3.5/4.0", "• AWS Certified ..."). It can never open or close a section.
        return False
    stripped = text.strip("# ").strip()
    words = stripped.split()
    if source == "pdf":
        # Many PDF exports carry no bold flag (BaseFont has no "Bold" part) and
        # distinguish headings only by a slightly larger size and/or all caps.
        larger = bool(
            body_size and line.size and line.size >= body_size * 1.08 and len(words) <= 5
        )
        bold = bool(line.bold and line.size and body_size and line.size >= body_size * 1.02)
        caps = _is_all_caps(stripped) and len(words) <= 5 and len(stripped) <= 48
        if not (larger or bold or caps):
            return False
        if len(_heading_key(text).split()) > 5 or stripped.endswith(_SENTENCE_END):
            return False
        if DATE.search(stripped) is not None or "|" in stripped:
            return False
        # A styled project title is followed by its link or its bullets; a section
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
            if DATE.search(following) is not None and len(following.split()) <= 14:
                return False
        return True
    if line.bold and 1 <= len(words) <= 5 and len(stripped) <= 48:
        # A styled heading in a DOCX is marked bold or with a Heading style.
        # An entry title can be bold too, so reject a dated line and a line
        # followed by a bullet, link or date.
        if stripped[-1] not in _SENTENCE_END and DATE.search(stripped) is None:
            look = index + 1
            while look < len(lines) and not lines[look].text.strip():
                look += 1
            if look >= len(lines):
                return True
            following = lines[look].text.strip()
            if URL.search(following) or BULLET.fullmatch(following) or DATE.search(following):
                return False
            return True
    if len(stripped) < 4:
        return False
    if stripped[-1] in _SENTENCE_END and stripped.upper() != stripped:
        return False
    letters = [char for char in stripped if char.isalpha()]
    if not letters:
        return False
    upper = sum(1 for char in letters if char.isupper()) / len(letters)
    # Unknown all-caps headings end the previous section, as they do in most
    # plain-text exports. A row that carries a value ("GPA: 8.7/10", "AWS:
    # certified") or digits is a content line with an acronym, not a heading.
    if upper >= 0.85 and len(words) <= 8 and ":" not in stripped and not any(char.isdigit() for char in stripped):
        return True
    # A short Title Case line with no date/separator, standing alone between
    # blank lines, is usually an unknown section heading (e.g. "Hobbies").
    if len(words) <= 4 and not DATE.search(stripped) and not any(sep in stripped for sep in ("|", " - ", " \u2013 ", ":")):
        if all(word[0].isupper() for word in words if word[0].isalpha()):
            before = lines[index - 1].text.strip() if index > 0 else ""
            after = lines[index + 1].text.strip() if index + 1 < len(lines) else ""
            return before == "" and after == ""
    return False


def _heading_key(text: str) -> str:
    cleaned = text.strip().strip("#").strip()
    cleaned = _strip_accents(cleaned)
    cleaned = re.sub(r"^[^A-Za-z]+", "", cleaned)
    cleaned = re.sub(r"\s*[:\-|]\s*$", "", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned)
    cleaned = re.sub(r"[\u2013\u2014]", "-", cleaned)
    return cleaned.upper()


def _strip_accents(text: str) -> str:
    """Fold accents for heading/section lookup without changing stored text."""
    normalised = unicodedata.normalize("NFKD", text or "")
    return "".join(char for char in normalised if not unicodedata.combining(char) or char in "ß")


def _projects(lines: list[SourceLine], section: str, default_name: str = "") -> list[ResumeProject]:
    projects: list[ResumeProject] = []
    synthetic = False
    if default_name:
        first = next((line for line in lines if line.text.strip()), None)
        if first is not None and BULLET.fullmatch(first.text.strip()):
            synthetic = True
            # A section that holds only bullets (e.g. "Open Source Contributions")
            # still names an entry: the section heading is its title.
            lines = [
                SourceLine(
                    text=default_name,
                    number=first.number,
                    page=first.page,
                    x=min((line.x for line in lines if line.x is not None), default=first.x),
                    y=first.y,
                    size=first.size,
                    bold=True,
                )
            ] + lines
    index = 0
    total = len(lines)
    base_x = min((line.x for line in lines if line.x is not None), default=0.0)
    while index < total:
        line = lines[index]
        text = line.text.strip()
        if not text or BULLET.fullmatch(text) or URL.fullmatch(text):
            index += 1
            continue
        if not (synthetic and index == 0) and not _is_title(lines, index, base_x, section):
            index += 1
            continue
        synthetic = False
        title = re.sub(r"^#{1,6}\s+", "", text).strip()
        url = None
        match = URL.search(title)
        if match is not None:
            url = match.group(0)
            title = (title[: match.start()] + " " + title[match.end() :]).strip()
        title_line = line
        annotation_url = _annotation_url(title_line.links)
        index += 1
        # A two-line header puts the role on one line and the employer,
        # location and dates on the next ("Teaching Assistant" / "Penn State
        # College of IST ... Sep 20xx - Dec 20xx"). That second line is part
        # of the title block, never a claim. Only a dated, short line directly
        # below the title is absorbed.
        if index < total and DATE.search(title) is None:
            following = lines[index]
            follow_text = normalize_ws(following.text)
            if (
                follow_text
                and not BULLET.fullmatch(follow_text)
                and not URL.fullmatch(follow_text)
                and DATE.search(follow_text) is not None
                and len(follow_text.split()) <= 14
                and follow_text[-1] not in _SENTENCE_END
                and (following.x is None or base_x <= following.x <= base_x + 6)
                and not follow_text.startswith(("#", "|"))
            ):
                title = title + " | " + follow_text
                index += 1
        if url is None:
            url = annotation_url or _next_url(lines, index, base_x)
        name, descriptor, dates = _split_title(title)
        if annotation_url:
            descriptor = _strip_link_labels(descriptor)
        # Some templates print the organisation and dates first and the role
        # underneath: "Penn State IT Service Desk, University Park, PA  Jan
        # 20xx - Present" / "IT Consultant". The dated line is the header; the
        # undated role line below it is the entry's name, not a claim.
        if section in ("experience", "research", "writing") and index < total and DATE.search(title) is not None:
            follow = lines[index]
            follow_text = normalize_ws(follow.text)
            if (
                follow_text
                and len(follow_text.split()) <= 9
                and _EXPERIENCE_ROLE.search(follow_text) is not None
                and BULLET.fullmatch(follow_text) is None
                and follow_text[-1] not in _SENTENCE_END
                and "|" not in follow_text
                and DATE.search(follow_text) is None
                and (follow.x is None or base_x <= follow.x <= base_x + 6)
            ):
                organisation = normalize_ws((name + " " + descriptor).strip())
                name, descriptor = follow_text, organisation
                index += 1
        claims: list[Claim] = []
        while index < total:
            current = lines[index]
            stripped = current.text.strip()
            if not stripped.strip("-*+\u2022\u2013\u2014\u25aa\u25cf\u25a0\u25e6 \t"):
                # A line that holds only a bullet mark (an export artefact).
                index += 1
                continue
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
                quote_line = normalize_ws(stripped)
                bullet_x = current.x
                index += 1
                quote, index = _continuation(lines, index, quote, bullet_x, base_x, section)
                body = normalize_ws(quote.lstrip("-*\u2022\u2013\u2014\u25aa\u25cf\u25e6 ").strip())
                body = re.sub(r"^\(?\d{1,2}[.)]\s*", "", body)
                body = re.sub(r"\s+([,.;:!?])", r"\1", body).strip(" \u25e6\u2022\u25cf\u25aa")
                if body:
                    claims.append(_claim(body, quote_line, current, len(claims)))
            elif URL.fullmatch(stripped):
                if url is None:
                    url = stripped
                index += 1
            elif _is_continuation(current, lines[index - 1], base_x):
                index += 1
            elif (
                not stripped.startswith("#")
                and not _is_title(lines, index, base_x, section)
                and (current.x is None or current.x <= base_x + 6)
            ):
                # A real resume often describes a project in a paragraph, not
                # only in bullets. Keep the paragraph as one claim; its quote
                # stays on the first physical line so it remains verbatim.
                paragraph = normalized = normalize_ws(stripped)
                quote_line = normalized
                index += 1
                while index < total:
                    follow = lines[index]
                    follow_text = follow.text.strip()
                    if not follow_text:
                        break
                    if BULLET.fullmatch(follow_text) or URL.fullmatch(follow_text):
                        break
                    if _is_title(lines, index, base_x, section):
                        break
                    if follow.x is not None and follow.x > base_x + 6:
                        break
                    paragraph += " " + normalize_ws(follow_text)
                    index += 1
                if len(paragraph.split()) >= 3:
                    claims.append(_claim(paragraph, quote_line, current, len(claims)))
            else:
                break
        if not name:
            index += 1
            continue
        technologies = _technologies(" ".join([name, descriptor] + [claim.text for claim in claims]))
        confidence = 0.97
        if url is None and section == "projects":
            confidence -= 0.12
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


def _annotation_url(links: tuple[str, ...]) -> str | None:
    """Pick the project link from PDF link annotations on a title line.

    A title can carry a live-demo link and a code link next to each other.
    A code host wins so repository matching uses the source link.
    """
    urls = [url for url in links if url.lower().startswith(("http://", "https://"))]
    if not urls:
        return None
    code_hosts = ("github.com", "gitlab.com", "bitbucket.org", "codeberg.org")
    for url in urls:
        host = re.sub(r"^https?://(?:www\.)?", "", url.lower()).split("/", 1)[0]
        if any(host == item or host.endswith("." + item) for item in code_hosts):
            return url
    return urls[0]


def _strip_link_labels(descriptor: str) -> str:
    """Drop link label words ("Website | Code") that sat in the title text."""
    labels = ("website", "code", "demo", "live", "github", "repo", "repository", "link", "video", "paper")
    pattern = re.compile(r"(?:\s*\|\s*|\s+)(?:%s)\s*$" % "|".join(labels), re.IGNORECASE)
    previous = None
    while descriptor and descriptor != previous:
        previous = descriptor
        descriptor = pattern.sub("", descriptor).strip(" \t|-")
    return descriptor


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
    if not text or not text.strip("-*+\u2022\u2013\u2014\u25aa\u25cf\u25a0\u25e6 \t"):
        return False
    if BULLET.fullmatch(text) or URL.fullmatch(text):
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
    if _heading_alias(text) is not None or _heading_key(text) in SECTION_ALIASES:
        return False
    if line.x is None and line.text[:1] in (" ", "\t"):
        return False
    if line.x is not None and line.x > base_x + 6:
        return False
    words = text.split()
    if len(words) == 0 or len(words) > 16:
        return False
    # A date note in brackets ("May 20xx - August 20xx (Summers)") ends the
    # line with ")", which is not a sentence stop.
    if text.rstrip(")")[-1:] in _SENTENCE_END:
        return False
    if URL.search(text):
        return True
    if re.match(r"^#{2,}\s+\S", text) and len(words) <= 14:
        return True
    look = index + 1
    while look < len(lines) and not lines[look].text.strip():
        look += 1
    if look >= len(lines):
        # The last line of a section can still be a one-line entry when it
        # carries its own date or separator ("Camp Counselor ... May 20xx -
        # August 20xx"). Body paragraphs were already rejected above.
        return bool(
            (DATE.search(text) is not None and any(sep in text for sep in (" \u2013 ", " - ", "|", "(")))
            or (line.bold and len(words) <= 12)
        )
    following = lines[look]
    follow_text = following.text.strip()
    if URL.search(follow_text) is not None or BULLET.fullmatch(follow_text) is not None:
        return True
    # A short, undated line whose next line carries the date is the first
    # line of a two-line entry header, not a body paragraph.
    if (
        DATE.search(text) is None
        and len(words) <= 14
        and (line.x is None or line.x <= base_x + 6)
        and (following.x is None or following.x <= base_x + 6)
        and DATE.search(follow_text) is not None
        and len(follow_text.split()) <= 14
        and follow_text[-1] not in _SENTENCE_END
    ):
        return True
    indented_next = (following.x is not None and line.x is not None and following.x > line.x + 6) or (
        following.x is None and following.text[:1] in (" ", "\t")
    )
    dated = DATE.search(text) is not None and (" \u2013 " in text or " - " in text or "|" in text or "(" in text)
    separated = any(sep in text for sep in ("|", " \u2013 ", " - ", ":"))
    if dated or (separated and len(words) <= 12 and (line.bold or indented_next)):
        return True
    if line.bold and len(words) <= 12:
        return True
    return False


def _split_title(line: str) -> tuple[str, str, str]:
    dates = ""
    line = (line or "").replace("\xad", "-")
    # PDF kerning splits a placeholder year into "20 xx"; put it back before
    # matching the date so the tail does not leak into the title.
    line = re.sub(r"\b(19|20)\s+([xX]{2})\b", r"\1\2", line)
    line = re.sub(r"\bCo\s+-\s*(?=[A-Z])", "Co-", line)
    match = DATE_RANGE.search(line) or DATE.search(line)
    if match is not None:
        dates = re.sub(r"^(?:Expected|Earned)\s+", "", match.group(0).strip(), flags=re.IGNORECASE).strip(" |-\t")
        # Remove "Expected", "Earned" and similar labels sitting just before
        # the date so they do not become the tail of the entry name.
        prefix = line[: match.start()]
        prefix = re.sub(r"(?:expected|earned|graduated|started|completed|available)\s*$", "", prefix, flags=re.IGNORECASE)
        line = (prefix + " " + line[match.end() :]).strip(" \t|-,")
    separator = TITLE_SEP.search(line)
    if separator is not None:
        name = line[: separator.start()].strip(" \t:(")
        descriptor = line[separator.end() :].strip(" \t:(")
    else:
        # "Role, Employer, City" and "Org, Role" are as common as pipe and
        # dash separators. Split on the first comma when the left side is a
        # short plausible title.
        comma = line.find(",")
        if 0 < comma <= 70 and len(line[:comma].split()) <= 9 and line[comma + 1 :].strip():
            name = line[:comma].strip(" \t:(")
            descriptor = line[comma + 1 :].strip(" \t:(")
        else:
            name = line.strip(" \t:(")
            descriptor = ""
    if not name or name == "(":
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


def _split_outside_parentheses(text: str) -> list[str]:
    """Split a skills line on commas, semicolons, pipes and wide gaps.

    Commas inside brackets ("Unit Testing (pytest, JUnit)") stay together.
    """
    parts: list[str] = []
    depth = 0
    current: list[str] = []
    for char in text:
        if char in "([":
            depth += 1
        elif char in ")]":
            depth = max(0, depth - 1)
        if char in ",;|" and depth == 0:
            parts.append("".join(current))
            current = []
            continue
        current.append(char)
    parts.append("".join(current))
    out: list[str] = []
    for part in parts:
        out.extend(re.split(r"\s{2,}", part))
    return [part for part in out if part.strip()]


def _skills(lines: list[SourceLine]) -> tuple[str, ...]:
    # Join wrapped physical lines before splitting. A new label ("Tools: ...")
    # or a bullet starts a new line; anything else continues the last one.
    logical: list[str] = []
    buffer = ""
    label = re.compile(r"^[A-Za-z][A-Za-z /&+-]{1,30}\s*:\s*")
    for line in lines:
        text = normalize_ws(line.text)
        if not text:
            continue
        if BULLET.fullmatch(text) is not None or label.match(text) is not None:
            if buffer:
                logical.append(buffer)
            buffer = text
        else:
            buffer = (buffer + " " + text).strip() if buffer else text
    if buffer:
        logical.append(buffer)
    found: list[str] = []
    for text in logical:
        text = normalize_ws(text.lstrip("-*\u2022 \u25e6"))
        if not text:
            continue
        languages_row = re.match(r"^languages?\s*:", text, re.IGNORECASE) is not None
        text = label.sub("", text, count=1)
        parts = _split_outside_parentheses(text)
        if languages_row:
            # "English (fluent) and Spanish (fluent)" is a list of languages.
            split_parts: list[str] = []
            for part in parts:
                split_parts.extend(re.split(r"\s+(?:and|&)\s+", part, flags=re.IGNORECASE))
            parts = split_parts
        for part in parts:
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
    projects: list[ResumeProject],
    lines: list[SourceLine],
    source: str,
    warnings: list[str],
    name: str = "",
    items: list[ResumeProject] | None = None,
    template: bool = False,
) -> tuple[float, list[dict]]:
    needs: list[dict] = []
    items = items or []
    if template:
        needs.append(
            {
                "level": "document",
                "id": "document",
                "field": "template",
                "value": "",
                "confidence": 0.0,
                "reason": "Many unfilled template lines were removed; confirm this is the candidate's real resume.",
            }
        )
    if not name:
        needs.append(
            {
                "level": "document",
                "id": "document",
                "field": "name",
                "value": "",
                "confidence": 0.0,
                "reason": "No candidate name was found in the header; confirm the candidate's name.",
            }
        )
    if not projects and not items:
        needs.append(
            {
                "level": "document",
                "id": "document",
                "field": "projects",
                "value": "",
                "confidence": 0.0,
                "reason": "No project, experience, education or credential entry was extracted.",
            }
        )
    for project in projects:
        is_project = project.section == "projects"
        if is_project and project.url is None:
            needs.append(
                {
                    "level": "project",
                    "id": project.id,
                    "field": "url",
                    "value": project.name,
                    "confidence": project.confidence,
                    "reason": "No repository link was found for this entry.",
                }
            )
        elif project.confidence < 0.85:
            needs.append(
                {
                    "level": "project" if is_project else "experience",
                    "id": project.id,
                    "field": "claims",
                    "value": project.name,
                    "confidence": project.confidence,
                    "reason": "The entry has no claims.",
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
    confidences = [project.confidence for project in projects] + [
        item.confidence for item in items
    ] or [0.0]
    confidence = round(sum(confidences) / len(confidences), 3)
    if not lines:
        confidence = 0.0
    if template:
        # A partially filled template is not a trustworthy source until a
        # human confirms it, however many sections happened to parse.
        confidence = min(confidence, 0.25)
    elif not name:
        confidence = min(confidence, 0.5)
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


def apply_extracted_projects(doc: ResumeDoc, payload: dict) -> ResumeDoc:
    """Add projects that a validated model reader found in an unstructured resume.

    The caller uses this when the deterministic parser found no project, or
    found only a low-confidence structure. Every claim already carries a
    verbatim quote checked by the model layer; its confidence is lower than a
    deterministic parse, and the warning says so. A model entry that duplicates
    a deterministic project (same name, same URL, or mostly the same claim
    quotes) is dropped, so the model can only add entries, never rewrite or
    remove them.
    """
    from .repository import normalize_repo_url

    entries = payload.get("projects") if isinstance(payload, dict) else None
    if not isinstance(entries, list):
        return doc
    had_projects = bool(doc.projects)

    def name_key(value: str) -> str:
        return re.sub(r"[^a-z0-9]+", "", normalize_ws(value or "").lower())

    def quote_key(value: str) -> str:
        return re.sub(r"\W+", "", (value or "").lower())

    existing_names = {name_key(project.name) for project in doc.projects}
    existing_urls = {normalize_repo_url(project.url) for project in doc.projects if project.url}
    existing_quotes = {
        quote_key(claim.quote) for project in doc.projects for claim in project.claims if claim.quote
    }
    source_lines = doc.text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    added: list[ResumeProject] = []
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        raw_name = normalize_ws(str(entry.get("name") or ""))
        if not raw_name:
            continue
        name, descriptor, dates = _split_title(raw_name)
        key = name_key(name)
        if key and key in existing_names:
            continue
        entry_url = normalize_repo_url(normalize_ws(str(entry.get("url") or "")))
        if entry_url and entry_url in existing_urls:
            continue
        claims: list[Claim] = []
        for item in entry.get("claims") or []:
            if not isinstance(item, dict):
                continue
            text = normalize_ws(str(item.get("text") or ""))
            quote = normalize_ws(str(item.get("quote") or ""))
            if not text or not quote:
                continue
            line_number = next(
                (number for number, line in enumerate(source_lines, 1) if quote in normalize_ws(line)),
                1,
            )
            kind, technologies = _classify(text)
            numbers = tuple(dict.fromkeys(NUMBER.findall(text)))
            claims.append(
                Claim(
                    text=text,
                    quote=quote,
                    order=len(claims),
                    kind=kind,
                    technologies=technologies,
                    numbers=tuple(int(value) for value in numbers),
                    confidence=0.7,
                    locator=Locator(source=doc.source, line=line_number),
                )
            )
        claim_keys = {quote_key(claim.quote) for claim in claims if claim.quote}
        if claim_keys and existing_quotes and len(claim_keys & existing_quotes) * 2 >= len(claim_keys):
            # Mostly the same quotes as a deterministic entry: the model
            # re-read an entry the parser already has under another name.
            continue
        technologies = _technologies(" ".join([name] + [claim.text for claim in claims]))
        added.append(
            ResumeProject(
                name=name,
                url=entry_url or None,
                descriptor=descriptor,
                dates=dates,
                claims=claims,
                section="projects",
                confidence=0.7,
                technologies=technologies,
            )
        )
        if key:
            existing_names.add(key)
        if entry_url:
            existing_urls.add(entry_url)
        existing_quotes.update(claim_keys)
    if not added:
        return doc
    start = len(doc.projects)
    doc.projects.extend(added)
    for offset, project in enumerate(doc.projects[start:]):
        project.order = start + offset
        project.id = "p%d" % (project.order + 1)
        for claim_order, claim in enumerate(project.claims):
            claim.order = claim_order
            claim.project = project.name
            claim.id = "%sc%d" % (project.id, claim_order + 1)
    if had_projects:
        doc.warnings.append(
            "the deterministic resume parse had low confidence; the local model added %d project(s) with a verbatim quote per claim"
            % len(added)
        )
    else:
        doc.warnings.append(
            "the deterministic resume parser found no project; %d project(s) were read by the local model with a verbatim quote per claim"
            % len(added)
        )
    doc.confidence = min(doc.confidence, 0.7)
    return doc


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
