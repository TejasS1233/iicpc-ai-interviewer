"""Resume parsing: projects, their links, and the claims each project makes.

The resumes in the kit are plain text with upper-case section headings. This
parser is deliberately tolerant: it looks for the PROJECTS section, treats a
non-bullet line as the start of a project, and keeps bulleted lines (including
wrapped continuations) as claims. It never invents a project.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .util import normalize_ws

BULLET = re.compile(r"[-*\u2022][ \t]+(\S.*)")
HEADING = re.compile(r"^(?:#+[ \t]+)?([A-Z][A-Z \t&/,-]{2,}):?[ \t]*$")
URL = re.compile(r"https?://[^\s)>\]]+")
TITLE_END = re.compile(r"\s+[-|\u2013\u2014]+(?:\s+|$)")
DATE = re.compile(
    r"\b(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s+\d{4}\b"
    r"|\b(?:19|20)\d{2}\b",
    re.IGNORECASE,
)

SECTION_ALIASES = {
    "PROJECTS": "projects",
    "PROJECT": "projects",
    "PERSONAL PROJECTS": "projects",
    "ACADEMIC PROJECTS": "projects",
    "SKILLS": "skills",
    "TECHNICAL SKILLS": "skills",
    "EDUCATION": "education",
    "EXPERIENCE": "experience",
    "WORK EXPERIENCE": "experience",
    "ACHIEVEMENTS": "achievements",
    "AWARDS": "achievements",
    "CERTIFICATIONS": "achievements",
}


@dataclass
class Claim:
    text: str
    quote: str
    order: int
    project: str = ""


@dataclass
class Requirement:
    text: str
    quote: str


@dataclass
class ResumeProject:
    name: str
    url: str | None
    descriptor: str
    dates: str
    claims: list[Claim] = field(default_factory=list)
    order: int = 0
    repo: str | None = None

    def text(self) -> str:
        parts = [self.name, self.descriptor] + [claim.text for claim in self.claims]
        return " ".join(part for part in parts if part)


@dataclass
class ResumeDoc:
    name: str
    contact: str
    projects: list[ResumeProject]
    sections: dict[str, list[str]]
    text: str

    def project_for_url(self, url: str) -> ResumeProject | None:
        wanted = url.rstrip("/").lower()
        for project in self.projects:
            if project.url and project.url.rstrip("/").lower() == wanted:
                return project
        return None

    def unmatched_projects(self) -> list[ResumeProject]:
        return [project for project in self.projects if project.repo is None]


def read_text(path: str) -> str:
    with open(path, "rb") as handle:
        return handle.read().decode("utf-8", "replace")


def parse(path: str) -> ResumeDoc:
    raw = read_text(path)
    lines = raw.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    name = ""
    contact = ""
    for line in lines:
        if line.strip():
            if not name:
                name = line.strip()
            elif not contact:
                contact = line.strip()
                break

    sections: dict[str, list[str]] = {}
    current: str | None = None
    for line in lines:
        heading = HEADING.match(line.strip())
        if heading is not None:
            title = normalize_ws(heading.group(1)).upper()
            current = SECTION_ALIASES.get(title)
            if current is not None:
                sections.setdefault(current, [])
                continue
            # An unknown upper-case heading ends the previous section.
            if line.strip().upper() == line.strip() and len(line.strip()) > 3:
                current = None
                continue
        if current is not None:
            sections[current].append(line)

    projects = _parse_projects(sections.get("projects", []))
    return ResumeDoc(
        name=name,
        contact=contact,
        projects=projects,
        sections=sections,
        text=raw,
    )


def _parse_projects(lines: list[str]) -> list[ResumeProject]:
    projects: list[ResumeProject] = []
    index = 0
    total = len(lines)
    while index < total:
        line = lines[index]
        stripped = line.strip()
        if not stripped or BULLET.fullmatch(stripped) or URL.fullmatch(stripped):
            index += 1
            continue
        # A title line. It may carry the URL on the same line.
        title_line = stripped
        url_match = URL.search(title_line)
        url = None
        if url_match is not None:
            url = url_match.group(0)
            title_line = (title_line[: url_match.start()] + " " + title_line[url_match.end() :]).strip()
        index += 1
        if url is None and index < total:
            following = lines[index].strip()
            next_url = URL.search(following)
            if next_url is not None and BULLET.fullmatch(following) is None:
                url = next_url.group(0)
                index += 1
        name, descriptor, dates = _split_title(title_line)
        claims: list[Claim] = []
        order = len(projects)
        while index < total:
            candidate = lines[index]
            text = candidate.strip()
            if not text:
                # A blank line ends the claim block only if a new title follows.
                look = index + 1
                while look < total and not lines[look].strip():
                    look += 1
                if look < total and _is_title(lines[look], look, total, lines):
                    break
                index += 1
                continue
            match = BULLET.fullmatch(text)
            if match is not None:
                quote = text
                index += 1
                while index < total and lines[index][:1] in (" ", "\t") and lines[index].strip() and BULLET.fullmatch(lines[index].strip()) is None:
                    quote += " " + lines[index].strip()
                    index += 1
                claims.append(
                    Claim(text=normalize_ws(quote.lstrip("-*\u2022 ").strip()), quote=normalize_ws(quote), order=len(claims), project=name)
                )
            elif URL.fullmatch(text):
                index += 1
            else:
                break
        if name:
            projects.append(
                ResumeProject(
                    name=name,
                    url=url,
                    descriptor=descriptor,
                    dates=dates,
                    claims=claims,
                    order=order,
                )
            )
        else:
            index += 1
    # Deduplicate by name, keeping the first (a resume sometimes repeats a heading).
    seen: set[str] = set()
    unique_projects: list[ResumeProject] = []
    for project in projects:
        if project.name.lower() in seen:
            continue
        seen.add(project.name.lower())
        unique_projects.append(project)
    return unique_projects


def _is_title(line: str, index: int, total: int, lines: list[str]) -> bool:
    text = line.strip()
    if not text or BULLET.fullmatch(text) or URL.fullmatch(text):
        return False
    # A title is followed by a URL, or by bullets, or by a blank line and another title.
    if URL.search(text):
        return True
    look = index + 1
    while look < total and not lines[look].strip():
        look += 1
    if look >= total:
        return False
    following = lines[look].strip()
    return URL.search(following) is not None or BULLET.fullmatch(following) is not None


def _split_title(line: str) -> tuple[str, str, str]:
    dates = ""
    date_match = DATE.search(line)
    if date_match is not None:
        # Keep everything from the first date-like token as the dates field.
        start = date_match.start()
        dates = line[start:].strip(" ()|-\t")
        line = line[:start].strip(" ()|-\t")
    match = TITLE_END.search(line)
    if match is not None:
        name = line[: match.start()].strip(" \t:(")
        descriptor = line[match.end() :].strip(" \t:(")
    else:
        name = line.strip(" \t:(")
        descriptor = ""
    if not name:
        name = line.strip()
    return normalize_ws(name), normalize_ws(descriptor), normalize_ws(dates)


def project_terms(project: ResumeProject) -> set[str]:
    from .util import content_terms

    return content_terms(project.text())


def skills_text(resume: ResumeDoc) -> str:
    return "\n".join(resume.sections.get("skills", []))


def requirement_lines(path: str) -> list[Requirement]:
    """The concrete requirements of a job description, with the line they came from."""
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
            if level is None and heading.group(2).lower().startswith("requirement"):
                level = len(heading.group(1))
                has_section = True
            section.append("")
            continue
        if level is not None:
            section.append(line)
    chosen = section if has_section else lines
    items: list[Requirement] = []
    seen: set[str] = set()
    for line in chosen:
        stripped = line.strip()
        match = BULLET.fullmatch(stripped)
        if match is not None:
            text = normalize_ws(match.group(1))
            if text in seen:
                continue
            seen.add(text)
            items.append(Requirement(text=text, quote=normalize_ws(stripped)))
    return items
