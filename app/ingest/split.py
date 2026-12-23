"""Detect and split a PDF that holds more than one resume.

University career centres publish combined sample packets, and a scanned
packet of several resumes arrives as one file. Treating every page as one
candidate silently merges different people, so this module looks at the top of
each page for a person name and proposes page segments. It is conservative:

* a new segment needs a readable, plausible name that differs from the
  current one;
* a page with no readable name is treated as a continuation of the current
  segment;
* when several pages look like resume headers but no name can be read, or the
  layout does not yield confident boundaries, the status is ``unsure`` and the
  caller must ask for a page range instead of guessing.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from . import names
from .lexicon import SECTION_ALIASES

TOP_LINES = 5

_COMPACT_HEADINGS = {
    key.replace(" ", "").replace("&", "AND").replace("AND", "") for key in SECTION_ALIASES
}


def _is_heading(text: str) -> bool:
    """A section heading such as "EDUCAT ION" is not a person's name."""
    compact = re.sub(r"[^A-Z0-9]", "", text.upper())
    return bool(compact) and compact in _COMPACT_HEADINGS


@dataclass(frozen=True)
class ResumeSegment:
    start_page: int
    end_page: int
    name: str


@dataclass
class SplitPlan:
    status: str
    segments: list[ResumeSegment] = field(default_factory=list)
    reason: str = ""
    page_count: int = 0

    def to_dict(self) -> dict:
        return {
            "status": self.status,
            "reason": self.reason,
            "pages": self.page_count,
            "segments": [
                {"start_page": item.start_page, "end_page": item.end_page, "name": item.name}
                for item in self.segments
            ],
        }


class NeedsPageRange(ValueError):
    """A PDF holds several resumes (or cannot be split safely); ask for a range."""

    def __init__(self, message: str, plan: SplitPlan | None = None, page_count: int = 0):
        super().__init__(message)
        self.plan = plan
        self.page_count = page_count or (plan.page_count if plan is not None else 0)


def page_groups(extracted) -> dict[int, list]:
    groups: dict[int, list] = {}
    for line in extracted.lines:
        groups.setdefault(int(line.page), []).append(line)
    return groups


def _top_texts(lines: list, limit: int = TOP_LINES) -> list[str]:
    texts: list[str] = []
    for line in lines:
        text = re.sub(r"\s+", " ", (line.text or "").replace("\u00a0", " ")).strip()
        if text:
            texts.append(text)
        if len(texts) >= limit:
            break
    return texts


def _body_size(lines: list) -> float:
    sizes = sorted(float(line.size) for line in lines if getattr(line, "size", 0))
    if not sizes:
        return 0.0
    return sizes[len(sizes) // 2]


def _title_like(text: str) -> bool:
    return bool(
        re.search(r"\b(?:sample\s+)?r[eé]sum[eé]|curriculum\s+vitae|\bcv\b", text, re.IGNORECASE)
        and (names.is_template_name(text) or re.search(r"\b(?:sample|outline|template)\b", text, re.IGNORECASE))
    )


def page_identity(lines: list) -> str:
    """The candidate name a page header announces, or an empty string.

    A name at the top of a *continuation* page is unusual, but the top lines
    of later pages do hold job titles, employers, award lines and section
    headings that can look like names ("Kasa Seoul, S.Korea", "Community").
    A page is only read as the start of a resume when the name is announced:
    it sits beside contact details, in a font much larger than the page body,
    next to a "Sample Resume N" label, or below a resume title in the first
    two lines.
    """
    visible = [line for line in lines if (line.text or "").strip()]
    visible = visible[:TOP_LINES]
    if not visible:
        return ""
    body = _body_size(lines)
    top_texts = _top_texts(lines, 2)
    titled = any(_title_like(text) for text in top_texts)
    template_named = any(
        names.is_template_name(text) and names.strip_template_phrases(text) != text for text in top_texts
    )
    for position, line in enumerate(visible):
        text = re.sub(r"\s+", " ", (line.text or "").replace("\u00a0", " ")).strip()
        if _is_heading(text):
            continue
        candidate = names.candidate_name(text)
        if not candidate:
            continue
        size = float(getattr(line, "size", 0) or 0)
        next_text = visible[position + 1].text if position + 1 < len(visible) else ""
        contact_below = bool(next_text and names.looks_like_contact(next_text))
        announced = (
            names.looks_like_contact(text)
            or (body and size >= max(11.0, body * 1.3))
            or template_named
            or (titled and position < 3)
            or (position < 2 and (size >= max(10.5, body * 1.15) or contact_below))
        )
        if announced:
            return candidate
    return ""


def _same_person(left: str, right: str) -> bool:
    def tokens(value: str) -> set[str]:
        return {
            token.strip(".").lower()
            for token in re.split(r"[\s,]+", value)
            if len(token.strip(".")) >= 2
        }

    a, b = tokens(left), tokens(right)
    if not a or not b:
        return left.strip().lower() == right.strip().lower()
    if a == b or a <= b or b <= a:
        return True
    return len(a & b) >= min(2, len(a), len(b))


def _looks_like_resume_header(lines: list) -> bool:
    return any(re.search(r"r[eé]sum[eé]|curriculum\s+vitae|\bcv\b", text, re.IGNORECASE) for text in _top_texts(lines, 2))


def detect(extracted) -> SplitPlan:
    page_count = extracted.pages or max((line.page for line in extracted.lines), default=0)
    groups = page_groups(extracted)
    identities: dict[int, str] = {}
    header_pages: list[int] = []
    header_texts: dict[int, str] = {}
    for page in range(1, page_count + 1):
        lines = groups.get(page, [])
        identities[page] = page_identity(lines)
        if lines and _looks_like_resume_header(lines):
            header_pages.append(page)
            header_texts[page] = _top_texts(lines, 1)[0].lower()

    named = [page for page in range(1, page_count + 1) if identities[page]]
    if not named:
        # One identical title repeated on every page is a running header on an
        # anonymous document (e.g. a public template). Several different
        # top-of-page resume titles with no readable name means the packet
        # probably holds more than one person and cannot be split safely.
        if len(header_pages) >= 2 and len(set(header_texts.values())) >= 2:
            reason = (
                "several pages (%s) carry different resume titles but no candidate name could be read; "
                "the PDF may be a packet of template resumes" % ", ".join(str(page) for page in header_pages[:10])
            )
            return SplitPlan(status="unsure", reason=reason, page_count=page_count)
        return SplitPlan(status="single", reason="no candidate name was readable on any page", page_count=page_count)

    starts: list[tuple[int, str]] = []
    for page in named:
        name = identities[page]
        if not starts:
            starts.append((page, name))
            continue
        current = starts[-1][1]
        if _same_person(current, name):
            continue
        starts.append((page, name))

    segments: list[ResumeSegment] = []
    for index, (start, name) in enumerate(starts):
        end = (starts[index + 1][0] - 1) if index + 1 < len(starts) else page_count
        # A first named page after an unnamed cover page starts at page 1.
        if index == 0:
            start = 1
        segments.append(ResumeSegment(start_page=start, end_page=end, name=name))

    if len(segments) > 1:
        unnamed_after = [page for page in header_pages if not identities.get(page)]
        reason = "names differ at page starts on pages %s" % ", ".join(str(item.start_page) for item in segments)
        if unnamed_after:
            reason += "; unnamed template/header pages: %s" % ", ".join(str(page) for page in unnamed_after[:6])
        return SplitPlan(status="multiple", segments=segments, reason=reason, page_count=page_count)

    return SplitPlan(status="single", segments=segments, reason=reason_for_single(segments), page_count=page_count)


def reason_for_single(segments: list[ResumeSegment]) -> str:
    if segments:
        return "one readable name (%s) across %d page(s)" % (segments[0].name, segments[0].end_page - segments[0].start_page + 1)
    return "one resume"


def message_for(plan: SplitPlan) -> str:
    if plan.status == "multiple":
        shown = ", ".join(
            "%d-%d %s" % (item.start_page, item.end_page, item.name) for item in plan.segments[:6]
        )
        if len(plan.segments) > 6:
            shown += ", and %d more" % (len(plan.segments) - 6)
        return (
            "the PDF contains %d resumes (%s). Pass pages='start-end' to choose one; "
            "the parser will not guess which candidate you mean." % (len(plan.segments), shown)
        )
    return (
        "%s. Pass pages='start-end' to choose one resume, or split the PDF; "
        "the parser did not guess because merging different people would corrupt every check." % plan.reason
    )


def parse_page_spec(spec, page_count: int) -> list[int]:
    """Turn "2-4", "2,4" or a page number into sorted valid page numbers."""
    if spec is None:
        return []
    pages: list[int] = []
    if isinstance(spec, int):
        pages = [spec]
    elif isinstance(spec, (tuple, list)):
        if len(spec) == 2 and all(isinstance(item, int) for item in spec):
            start, end = spec
            if start > end:
                start, end = end, start
            pages = list(range(start, end + 1))
        else:
            pages = [int(item) for item in spec]
    elif isinstance(spec, str):
        text = spec.strip().lower().replace("pages", "").strip(" =:")
        if not text:
            raise ValueError("the page range is empty")
        for part in re.split(r"[,;]+", text):
            part = part.strip()
            if not part:
                continue
            match = re.fullmatch(r"(\d+)\s*[-–:]+\s*(\d+)", part)
            if match is not None:
                start, end = int(match.group(1)), int(match.group(2))
                if start > end:
                    start, end = end, start
                pages.extend(range(start, end + 1))
                continue
            match = re.fullmatch(r"(\d+)", part)
            if match is None:
                raise ValueError("the page range %r is not a number or a range like 2-4" % spec)
            pages.append(int(match.group(1)))
    else:
        raise ValueError("pages must be a page number, a 'start-end' string or a pair of numbers")
    if not pages:
        raise ValueError("the page range is empty")
    pages = sorted(set(pages))
    if pages[0] < 1 or pages[-1] > page_count:
        raise ValueError("the page range %s-%s is outside the PDF (%d page(s))" % (pages[0], pages[-1], page_count))
    return pages
