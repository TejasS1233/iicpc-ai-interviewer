"""Resume and job-description facade for the engine.

The structured parser lives in `app.ingest.resume`; this module keeps the names
the rest of the engine imports, and adds job-description parsing, which is a
requirements problem rather than a resume problem.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from ..ingest.lexicon import SECTION_ALIASES
from ..ingest.resume import (
    SCHEMA_VERSION,
    Claim,
    Locator,
    ResumeDoc,
    ResumeProject,
    ReviewError,
    apply_extracted_projects,
    apply_review,
    parse,
    parse_with_fallback,
    read_text,
    review_payload,
)
from .util import content_terms, normalize_ws

__all__ = [
    "SCHEMA_VERSION",
    "Claim",
    "Locator",
    "Requirement",
    "ResumeDoc",
    "ResumeProject",
    "ReviewError",
    "apply_extracted_projects",
    "apply_review",
    "parse",
    "parse_with_fallback",
    "project_terms",
    "read_text",
    "requirement_lines",
    "review_payload",
    "skills_text",
]

BULLET = re.compile(r"^(?:[-*+\u2022\u2013\u2014\u25aa\u25cf\u25a0]|\(?\d{1,2}[.)]|\(?[a-zA-Z][.)])\s+(\S.*)")
REQUIREMENT_HEADING = re.compile(
    r"^(?:#+[ \t]+)?(?:"
    r"(?:key\s+)?(?:requirements?|qualifications?|competenc(?:y|ies))|"
    r"(?:requirements?|qualifications?)\s*(?:and|&)\s*(?:qualifications?|skills?)|"
    r"(?:(?:desired|desirable|required|preferred|minimum|basic|technical|core)\s+)?skills?"
    r"(?:\s*(?:and|&)\s*(?:experience|knowledge|qualifications?|abilities))?|"
    r"examples?\s+of\s+(?:desirable|desired|required)\s+(?:skills?|qualifications?|experience).*|"
    r"what\s+(?:we(?:'re| are)?|you(?:'ll| will)?)\s*(?:look(?:ing)? for|need|require|bring)|"
    r"what\s+(?:you|we)\s+(?:bring|need|require)|"
    r"who\s+(?:you are|we(?:'re| are) looking for)|your profile|"
    r"(?:minimum|basic|preferred|required)\s+qualifications|"
    r"must[- ]haves?|(?:nice|good)\s+to\s+have|bonus\s+points?|"
    r"you\s+(?:may|might)\s+be\s+(?:a\s+)?(?:good|great)\s+fit(?:\s+if)?"
    r")\b",
    re.IGNORECASE,
)
_PREFERRED_HEADING = re.compile(
    r"\b(?:desirable|desired|preferred|nice\s+to\s+have|good\s+to\s+have|bonus|plus|may\s+be\s+a\s+good\s+fit|might\s+be\s+a\s+great\s+fit)\b",
    re.IGNORECASE,
)
STOP_HEADING = re.compile(
    r"^(?:#+[ \t]+)?(?:about(?:\s+(?:us|the\s+(?:role|team|company)))?|"
    r"how to apply|benefits?|perks?|what we offer|why (?:join|work)|"
    r"compensation|salary|equal opportunity|our (?:team|company|mission)|"
    r"what makes\b.*\bspecial|life at\b|our (?:story|values|culture|benefits)|"
    r"the role|responsibilities|what you(?:'ll| will) do|day to day)"
    r"\b",
    re.IGNORECASE,
)
# Sentences that mention "require" but state employment law or logistics, not
# a job requirement. They are skipped so a legal footer never becomes an
# interview question about the candidate.
BOILERPLATE = re.compile(
    r"\b(?:equal\s+(?:employment\s+)?opportunity|reasonable\s+accommodation|"
    r"export\s+(?:control|administration|laws?|license)|without\s+sponsorship|"
    r"background\s+(?:check|screen)|drug\s+(?:screen|test)|e-?verify|"
    r"protected\s+veteran|veterans/disabled|privacy\s+(?:notice|policy)|"
    r"applicants?\s+who\s+progress|authorization\s+to\s+receive\s+software|"
    r"all\s+qualified\s+applicants\s+will\s+receive\s+consideration)\b",
    re.IGNORECASE,
)
CATEGORY = re.compile(
    r"^(must[- ]have|required|minimum|basic|nice[- ]to[- ]have|preferred|good[- ]to[- ]have|bonus|optional|plus)\b[\s:]*",
    re.IGNORECASE,
)
SECTION = re.compile(r"^(?:#+[ \t]+)?([A-Za-z][A-Za-z /&,-]{2,}):?[ \t]*$")
SENTENCE = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9])")
REQUIREMENT_CUE = re.compile(
    r"\b(?:must|should|need|needs|required|require|proficien\w*|experience\s+(?:with|in)|"
    r"familiar\w*|knowledge\s+of|ability\s+to|able\s+to|strong|solid|skilled|comfortable|"
    r"you (?:have|can|will|know)|we (?:need|want)|looking for|expertise|background in)\b",
    re.IGNORECASE,
)
HEADER_CELL = re.compile(r"^(?:requirement|requirements|skill|skills|qualification|qualifications|detail|details)$", re.IGNORECASE)
# A category label followed only by a generic heading word ("Bonus Points")
# is a heading, not a requirement.
CATEGORY_TAIL = re.compile(
    r"^(?:points?|skills?|qualifications?|requirements?|criteria|experience|summary|items?)$",
    re.IGNORECASE,
)


@dataclass
class Requirement:
    text: str
    quote: str
    id: str = ""
    category: str = "other"

    def to_dict(self) -> dict:
        return {"id": self.id, "text": self.text, "quote": self.quote, "category": self.category}


def project_terms(project: ResumeProject) -> set[str]:
    return content_terms(project.text())


def skills_text(resume: ResumeDoc) -> str:
    return "\n".join(resume.sections.get("skills", []))


def _category_value(label: str) -> str:
    key = re.sub(r"[^a-z]", "", label.lower())
    if key in ("musthave", "required", "minimum", "basic"):
        return "required"
    if key in ("nicetohave", "preferred", "goodtohave", "bonus", "optional", "plus"):
        return "preferred"
    return "other"


def _is_stop_heading(stripped: str) -> bool:
    """A section heading that ends the requirement list.

    It must look like a heading, not a wrapped sentence that happens to begin
    with "responsibilities" or "benefits" ("responsibilities and explain why.").
    """
    if STOP_HEADING.match(stripped) is None or len(stripped) > 60:
        return False
    if not stripped[:1].isupper():
        return False
    if stripped.endswith((".", "!", ";")):
        return False
    if stripped.endswith("?") and len(stripped.split()) > 8:
        return False
    return True


def _clean_bullet(text: str) -> str:
    match = BULLET.fullmatch(text.strip())
    if match is None:
        return ""
    return normalize_ws(match.group(1))


def _section_lines(lines: list[str]) -> tuple[list[tuple[str, str, bool]], bool]:
    """Return (line, category) pairs from requirement sections.

    The second value says whether a requirement heading was found at all.
    A line may itself change the category ("Must have:" / "Nice to have:") and
    the new category applies to the lines after it.
    """
    picked: list[tuple[str, str, bool]] = []
    has_section = False
    in_section = False
    level: int | None = None
    category = "other"
    for raw in lines:
        stripped = raw.strip()
        md = re.match(r"^(#+)[ \t]+(\S.*)$", stripped)
        heading_text = stripped
        heading_level = None
        if md is not None:
            heading_text = md.group(2).strip()
            heading_level = len(md.group(1))
        if BULLET.fullmatch(stripped) is None and len(stripped) <= 120:
            category_match = CATEGORY.match(heading_text)
            if category_match is not None:
                label = category_match.group(1)
                category = _category_value(label)
                in_section = True
                has_section = True
                # "Nice to have: experience with Terraform" carries its first
                # item on the same line.
                rest = heading_text[category_match.end() :].strip(" :")
                rest_no_paren = normalize_ws(re.sub(r"\([^)]*\)", " ", rest))
                if (
                    rest
                    and CATEGORY_TAIL.match(rest) is None
                    and CATEGORY_TAIL.match(rest_no_paren) is None
                    and REQUIREMENT_HEADING.match(rest_no_paren) is None
                ):
                    picked.append((rest, category, True))
                continue
        heading_like = len(stripped) <= 90 and (
            not stripped.endswith((".", "!", "?", ";", ",")) or _is_stop_heading(stripped)
        )
        if md is not None or (BULLET.fullmatch(stripped) is None and heading_like):
            if REQUIREMENT_HEADING.match(stripped) and len(stripped) <= 90:
                in_section = True
                has_section = True
                if heading_level is not None:
                    level = heading_level
                category = "preferred" if _PREFERRED_HEADING.search(stripped) else "required"
                continue
            if _is_stop_heading(stripped):
                in_section = False
                level = None
                continue
            if md is not None and in_section and level is not None and heading_level <= level:
                in_section = False
                level = None
                continue
            if md is not None and in_section:
                # A subheading inside the requirement section, e.g. "### Backend".
                picked.append(("", category, False))
                continue
        if in_section:
            picked.append((raw, category, False))
    return picked, has_section


def _paragraph_items(text: str) -> list[str]:
    """Split a paragraph into sentences that look like requirements."""
    out: list[str] = []
    for sentence in SENTENCE.split(normalize_ws(text)):
        sentence = sentence.strip(" -\t")
        if len(sentence.split()) < 4:
            continue
        if sentence.endswith("?"):
            continue
        if BOILERPLATE.search(sentence) is not None:
            continue
        if REQUIREMENT_CUE.search(sentence) is None:
            continue
        out.append(sentence)
    return out


def _items_from_lines(entries: list[tuple[str, str, bool]], allow_paragraphs: bool) -> list[tuple[str, str, str]]:
    """Turn (line, category) entries into (text, quote, category).

    Bullets can wrap across physical lines; the continuation is joined into the
    requirement text. The quote stays on the first physical line so it is a
    verbatim fragment of the document even when the text is wrapped.
    """
    items: list[tuple[str, str, str]] = []
    index = 0
    while index < len(entries):
        raw, category, explicit = entries[index]
        stripped = raw.strip()
        if not stripped:
            index += 1
            continue
        if explicit:
            items.append((normalize_ws(stripped), normalize_ws(stripped), category))
            index += 1
            continue
        inline = CATEGORY.match(stripped)
        if inline is not None and BULLET.fullmatch(stripped) is None:
            label = inline.group(1)
            rest = stripped[inline.end() :].strip(" :")
            new_category = _category_value(label)
            if rest and CATEGORY_TAIL.match(rest) is None:
                items.append((normalize_ws(rest), normalize_ws(stripped), new_category))
            index += 1
            continue
        # A markdown table row: cells act as one requirement line.
        if "|" in stripped and len(stripped) > 4:
            cells = [normalize_ws(cell) for cell in stripped.strip("|").split("|")]
            cells = [cell for cell in cells if cell and not re.fullmatch(r":?-{2,}:?", cell)]
            if cells and not all(HEADER_CELL.match(cell) for cell in cells):
                items.append((normalize_ws(" ".join(cells)), normalize_ws(stripped), category))
            index += 1
            continue
        match = BULLET.fullmatch(stripped)
        if match is None:
            if allow_paragraphs:
                # A plain paragraph with no bullets: each sentence that states a
                # requirement becomes an item, and its quote is the physical
                # line the sentence sits on.
                sentences = _paragraph_items(stripped)
                for sentence in sentences:
                    local_category = category
                    text = sentence
                    inline_in_sentence = CATEGORY.match(sentence)
                    if inline_in_sentence is not None:
                        local_category = _category_value(inline_in_sentence.group(1))
                        category = local_category
                        text = sentence[inline_in_sentence.end() :].strip(" :")
                    if len(text.split()) < 3:
                        continue
                    # Each sentence is a verbatim fragment of the physical line.
                    quote = normalize_ws(sentence)
                    if normalize_ws(text) not in quote.lower() and text not in quote:
                        quote = normalize_ws(stripped)
                    items.append((text, quote, local_category))
                index += 1
            else:
                index += 1
            continue
        text = normalize_ws(match.group(1))
        first_quote = normalize_ws(stripped)
        index += 1
        # Continuation lines: indented lines, or any non-bullet line directly
        # after a bullet that does not start a new category or heading.
        while index < len(entries):
            following_raw, _following_category, _following_explicit = entries[index]
            following = following_raw.strip()
            if not following:
                break
            if BULLET.fullmatch(following) is not None:
                break
            if CATEGORY.match(following) is not None and len(following) <= 40:
                break
            if REQUIREMENT_HEADING.match(following) or _is_stop_heading(following):
                break
            if "|" in following:
                break
            indented = following_raw[:1] in (" ", "\t")
            if indented or not following.endswith((".", "!", "?", ";")):
                text = normalize_ws(text + " " + following)
                index += 1
                continue
            break
        if text:
            items.append((text, first_quote, category))
    return items


def requirement_lines(path: str) -> list[Requirement]:
    """The concrete requirements of a job description, with the line they came from.

    Handles Markdown headings, plain headings, wrapped bullets, numbered and
    lettered lists, "Must have" / "Nice to have" categories (including inline
    ones), Markdown tables, and prose paragraphs under a requirement heading.
    If no requirement section is found, bullets from the whole document are
    used, and, if there are none, requirement-like sentences in prose.
    """
    raw = read_text(path)
    lines = raw.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    entries, has_section = _section_lines(lines)
    if not has_section:
        # Fallback 1: bulleted lines in the document, excluding offer/about text.
        entries = [(line, "other", False) for line in lines]
    has_bullets = any(BULLET.fullmatch(line.strip()) is not None for line, _category, _explicit in entries)
    items = _items_from_lines(entries, allow_paragraphs=True)
    if not has_section and not has_bullets:
        # Fallback 2: prose with requirement cues. Skip "about" and "offer" parts.
        prose: list[tuple[str, str]] = []
        skip = False
        for line in lines:
            stripped = line.strip()
            if _is_stop_heading(stripped):
                skip = True
                continue
            if re.match(r"^#+\s", stripped) and not _is_stop_heading(stripped):
                skip = False
            if not skip:
                prose.append((line, "other", False))
        items = _items_from_lines(prose, allow_paragraphs=True)
    # If the requirement section had only prose, bullets in the whole document
    # are still valid concrete requirements only when no prose item was found.
    requirements: list[Requirement] = []
    seen: set[str] = set()
    for text, quote, category in items:
        text = normalize_ws(text)
        if not text:
            continue
        if BOILERPLATE.search(text) is not None:
            continue
        key = re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()
        if not key or key in seen:
            continue
        seen.add(key)
        requirements.append(
            Requirement(
                text=text,
                quote=quote or text,
                id="r%d" % (len(requirements) + 1),
                category=category,
            )
        )
    return requirements


def resume_sections(resume: ResumeDoc) -> dict[str, list[str]]:
    return {key: list(value) for key, value in resume.sections.items()}


def alias_for_heading(text: str) -> str | None:
    return SECTION_ALIASES.get(re.sub(r"[^A-Z ]+", "", text.upper()).strip())
