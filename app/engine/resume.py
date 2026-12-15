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
    "apply_review",
    "parse",
    "parse_with_fallback",
    "project_terms",
    "read_text",
    "requirement_lines",
    "review_payload",
    "skills_text",
]

BULLET = re.compile(r"^(?:[-*\u2022\u2013\u2014\u25aa\u25cf]|\(?\d{1,2}[.)])\s+(\S.*)")
REQUIREMENT_HEADING = re.compile(r"^(?:#+[ \t]+)?(?:requirements?|qualifications?|what we (?:are )?look(?:ing)? for)\b", re.IGNORECASE)
CATEGORY = re.compile(r"^(must[- ]have|required|nice[- ]to[- ]have|preferred|bonus|optional)\b[\s:]*$", re.IGNORECASE)
SECTION = re.compile(r"^(?:#+[ \t]+)?([A-Za-z][A-Za-z /&,-]{2,}):?[ \t]*$")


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


def requirement_lines(path: str) -> list[Requirement]:
    """The concrete requirements of a job description, with the line they came from.

    It handles Markdown headings, plain upper-case headings, bullet styles and
    the common "Must have" / "Nice to have" split. If no requirement section is
    found, bulleted lines of the whole document are used, which is the safest
    fallback for a short or unusually formatted description.
    """
    raw = read_text(path)
    lines = raw.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    level: int | None = None
    has_section = False
    section: list[str] = []
    for line in lines:
        stripped = line.strip()
        heading = re.match(r"^(#+)[ \t]+(\S.*)$", stripped)
        if heading is not None:
            if level is not None and len(heading.group(1)) <= level:
                level = None
            if level is None and REQUIREMENT_HEADING.match(stripped):
                level = len(heading.group(1))
                has_section = True
            section.append("")
            continue
        if level is not None:
            section.append(line)
    if not has_section:
        for index, line in enumerate(lines):
            if REQUIREMENT_HEADING.match(line.strip()) and not line.strip().startswith("#"):
                block: list[str] = []
                for following in lines[index + 1 :]:
                    stripped_following = following.strip()
                    if not stripped_following:
                        block.append("")
                        continue
                    if SECTION.match(stripped_following) and SECTION.match(stripped_following).group(1).lower().startswith(("how to apply", "about", "benefits")):
                        break
                    block.append(following)
                if any(BULLET.fullmatch(item.strip()) for item in block):
                    section = block
                    has_section = True
                    break
    chosen = section if has_section else lines
    items: list[Requirement] = []
    seen: set[str] = set()
    category = "other"
    for line in chosen:
        stripped = line.strip()
        if not stripped:
            continue
        category_match = CATEGORY.match(stripped)
        if category_match is not None and BULLET.fullmatch(stripped) is None:
            label = category_match.group(1).lower().replace("-", " ").replace(" ", "")
            category = "required" if label in ("musthave", "required") else "preferred"
            continue
        match = BULLET.fullmatch(stripped)
        if match is None:
            continue
        text = normalize_ws(match.group(1))
        if text in seen:
            continue
        seen.add(text)
        items.append(
            Requirement(
                text=text,
                quote=normalize_ws(stripped),
                id="r%d" % (len(items) + 1),
                category=category,
            )
        )
    return items


def resume_sections(resume: ResumeDoc) -> dict[str, list[str]]:
    return {key: list(value) for key, value in resume.sections.items()}


def alias_for_heading(text: str) -> str | None:
    return SECTION_ALIASES.get(re.sub(r"[^A-Z ]+", "", text.upper()).strip())
