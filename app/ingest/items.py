"""First-class non-project resume items: education, certifications, publications,
activities, achievements, languages and coursework.

Most resume parsers only see projects and jobs. Real resumes from students and
career changers are often carried by credentials: a cloud certification, a
conference paper, a published article, a leadership role, a degree. This module
turns those sections into structured entries with the same shape as projects
(claims with verbatim quotes) plus a deterministic tier so the interview can
spend its limited question budget on the items that matter most:

* tier 1: a strong external credential (a recognised certification issuer, a
  peer-reviewed publication, a national or international award);
* tier 2: a supporting detail (other certifications or publications, degrees,
  ordinary awards);
* tier 3: context (activities, languages, coursework, high-school entries).

Tiering is data-driven. The vocabulary lives in ``lexicon.py`` so adding an
issuer or a venue is one line and takes effect in parsing, probing and
reporting together. A repository can never confirm or refute a credential or a
publication, so every item claim is verified as ``unverifiable`` and becomes an
interview question instead of a contradiction.
"""
from __future__ import annotations

import re

from .lexicon import (
    CERTIFICATION_WORDS,
    DEGREE_WORDS,
    PEER_REVIEWED_VENUE_WORDS,
    RECOGNIZED_ISSUERS,
)

ITEM_SECTIONS = (
    "education",
    "certifications",
    "publications",
    "activities",
    "achievements",
    "open_source",
    "languages",
    "coursework",
)

SECTION_CLAIM_KIND = {
    "education": "education",
    "certifications": "credential",
    "publications": "publication",
    "activities": "activity",
    "achievements": "award",
    "open_source": "contribution",
    "languages": "language",
    "coursework": "coursework",
}

TIER_LABELS = {1: "primary credential", 2: "supporting detail", 3: "context"}
TIER_WEIGHT = {1: 3.0, 2: 2.0, 3: 1.0}

_IN_PROGRESS = re.compile(r"\b(?:in\s+progress|pursuing|expected|candidate|scheduled|ongoing)\b", re.IGNORECASE)
_PREPRINT = re.compile(r"\b(?:arxiv|preprint|pre-print|submitted|under\s+review|in\s+preparation)\b", re.IGNORECASE)
_HIGH_SCHOOL = re.compile(r"\b(?:high\s+school|secondary\s+school|class\s+(?:x|xii|ix|8|9|10|11|12)|higher\s+secondary|hsc|ssc)\b", re.IGNORECASE)
_DEGREE = re.compile(
    r"\b(?:bachelor|master|b\.?\s?tech|m\.?\s?tech|b\.?\s?sc|m\.?\s?sc|b\.?\s?a\b|m\.?\s?a\b|b\.?\s?e\b|m\.?\s?e\b|"
    r"[bm]\.\s?[a-z]{1,4}\b|mba|ph\.?\s?d|doctorate|diploma|associates?|degree)\b",
    re.IGNORECASE,
)
_INSTITUTION = re.compile(
    r"\b(?:university|college|institute|institution|school|academy|polytechnic|iit|nit|iiit|mit|stanford|"
    r"harvard|oxford|cambridge|eth|epfl|caltech)\b",
    re.IGNORECASE,
)
_PRESTIGE = re.compile(
    r"\b(?:international|national|global|world)\s+(?:award|competition|contest|challenge|championship|"
    r"olympiad|medal|rank\w*|winner|finalist|scholarship|fellowship|hackathon|conference|symposium)\b|"
    r"\b(?:olympiad|scholarship|fellowship|gold\s+medal|silver\s+medal|bronze\s+medal|first\s+place|"
    r"1st\s+place|second\s+place|2nd\s+place|third\s+place|3rd\s+place|winner|champion|best\s+paper|"
    r"best\s+poster|finalist|top\s+\d+\b|ranked\b|secured\s+(?:top|first|second|third|\d))",
    re.IGNORECASE,
)
_COURSE_COMPLETION = re.compile(
    r"\b(?:certificate\s+of\s+(?:completion|participation|attendance|achievement)|course\s+completion|"
    r"completed\s+the\s+course)\b",
    re.IGNORECASE,
)
_DATE_RANGE = re.compile(
    r"(?:(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?\s*)?\b(?:19|20)[0-9xX]{2}\b"
    r"(?:\s*(?:-|-|-|to|-)\s*(?:(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?\s*)?(?:(?:19|20)[0-9xX]{2}|present|current))?",
    re.IGNORECASE,
)
_LEADING_DATE = re.compile(r"^(?:\d{1,2}/)?(?:19|20)[0-9xX]{2}\s*[-\u2013\u2014:|]\s*")
_LEADING_BULLET = re.compile(r"^(?:[-*\u2022\u2013\u2014\u25aa\u25cf\u25e6\u00b7]+|[xX\u0192\u00a3\u203a](?=\s)|\(?\d{1,2}[.)])\s*")
_TRAILING_PUNCT = " .;,|-\u2013\u2014"


def _lower(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip().lower()


def _contains_any(lowered: str, words) -> bool:
    return any(word in lowered for word in words)


def tier_for(section: str, text: str) -> int:
    """Deterministic tier (1 best, 3 context) for a non-project item."""
    lowered = _lower(text)
    if section == "certifications":
        if _IN_PROGRESS.search(lowered) or _COURSE_COMPLETION.search(lowered):
            return 2
        if _contains_any(lowered, RECOGNIZED_ISSUERS):
            return 1
        if _contains_any(lowered, CERTIFICATION_WORDS) and "certificate" not in lowered.replace("certification", ""):
            return 1
        return 2
    if section == "publications":
        if _PREPRINT.search(lowered):
            return 2
        if _contains_any(lowered, PEER_REVIEWED_VENUE_WORDS):
            return 1
        return 2
    if section == "education":
        if _HIGH_SCHOOL.search(lowered):
            return 3
        if _DEGREE.search(lowered) or any(word in lowered for word in DEGREE_WORDS):
            return 2
        return 3
    if section == "achievements":
        return 1 if _PRESTIGE.search(lowered) else 2
    if section == "open_source":
        return 2 if ("merged" in lowered or "maintained" in lowered or "published" in lowered) else 3
    # activities, languages, coursework
    return 3


def extract_dates(text: str) -> str:
    match = _DATE_RANGE.search(text or "")
    return match.group(0).strip() if match else ""


def _clean_line(text: str) -> str:
    cleaned = _LEADING_BULLET.sub("", (text or "").strip())
    return re.sub(r"\s+", " ", cleaned).strip()


def _clip(text: str, limit: int = 92) -> str:
    cleaned = re.sub(r"\s+", " ", text or "").strip(_TRAILING_PUNCT)
    if len(cleaned) <= limit:
        return cleaned
    cut = cleaned[: limit - 1].rstrip()
    if " " in cut:
        cut = cut.rsplit(" ", 1)[0]
    return cut.rstrip(_TRAILING_PUNCT) + "…"


def _is_education_degree(text: str) -> bool:
    return bool(_DEGREE.search(text) or _HIGH_SCHOOL.search(text))


def _new_education_entry(line: str, blank_before: bool, block_text: str) -> bool:
    """Whether ``line`` starts a new education entry rather than continuing one.

    A degree line and its institution are usually printed together, in either
    order ("B.Tech, Computer Science" then "Delhi Technological University", or
    the reverse), so only a second degree, a second institution or a blank
    line between complete entries starts a new block.
    """
    cleaned = _clean_line(line)
    lowered = cleaned.lower()
    if not cleaned:
        return False
    if _LEADING_BULLET.match(line.strip()):
        return False
    if lowered.startswith(
        (
            "cgpa",
            "gpa",
            "relevant coursework",
            "coursework",
            "minor",
            "honors",
            "honours",
            "thesis",
            "percentage",
            "fifth semester",
            "expected",
            "current",
        )
    ):
        return False
    previous_degree = _is_education_degree(block_text)
    previous_institution = bool(_INSTITUTION.search(block_text))
    degree_line = _is_education_degree(cleaned)
    # A line that starts with the degree ("High School Diploma", "Bachelor of
    # Science ...") is a degree line even if the degree's name contains a
    # school word. Only count an institution on it when there is a school
    # name beyond the degree phrase.
    starts_with_degree = bool(
        re.match(
            r"^(?:high\s+school\s+diploma|diploma|bachelor|master|associate|doctor|ph\.?\s?d|mba|"
            r"b\.?\s?[a-z]{1,4}\b|m\.?\s?[a-z]{1,4}\b)",
            lowered,
        )
    )
    institution_line = bool(_INSTITUTION.search(cleaned))
    if degree_line and starts_with_degree and not re.search(r",|\b(?:university|college|institute|academy|polytechnic)\b", lowered.replace("high school", "")):
        institution_line = False
    if degree_line:
        # A line that carries its own institution ("Bachelor of Science in X,
        # Oregon State University, June 20XX") starts a new entry once the
        # block above is complete. A degree printed under its institution line
        # belongs to that line: two degrees at one school ("Master of Science"
        # then "Bachelor of Science") are one entry, not two.
        if institution_line:
            return previous_institution and previous_degree
        return blank_before and (previous_degree or previous_institution)
    if institution_line:
        return previous_institution and (previous_degree or blank_before)
    if blank_before and (previous_degree or previous_institution):
        return True
    return False


def _blocks(section: str, lines: list) -> list[list]:
    """Group a section's physical lines into one block per entry."""
    blocks: list[list] = []
    blank_before = False
    for line in lines:
        text = (line.text or "").strip()
        if not text:
            blank_before = True
            continue
        bullet = _LEADING_BULLET.match(text) is not None
        current = blocks[-1] if blocks else None
        if current is None:
            blocks.append([line])
            blank_before = False
            continue
        make_new = False
        if section == "publications":
            current_text = " ".join(_clean_line(item.text) for item in current)
            # A title and its venue/date are usually adjacent lines. A new
            # entry starts at a bullet, after a blank line, or once the current
            # entry already carries a year (so a one-line citation is one entry).
            make_new = bullet or (blank_before and bool(current_text)) or bool(_DATE_RANGE.search(current_text))
        elif section == "certifications":
            lowered = text.lower()
            continuation = (
                lowered.startswith(
                    ("issued", "expires", "valid", "credential", "certificate id", "cert id", "id ", "score", "date")
                )
                or bool(re.fullmatch(r"(?:19|20)\d{2}", text.strip(" .,;")))
                or (text[0].islower() and not bullet)
            )
            make_new = not continuation
        elif section == "education":
            block_text = " ".join(_clean_line(item.text) for item in current)
            make_new = _new_education_entry(text, blank_before, block_text)
            if not make_new and bullet:
                # A bulleted degree (for example "Bachelor of Science ...")
                # belongs to the entry above it, not to a new block.
                make_new = False
        elif section == "open_source":
            # Open-source sections are prose bullets; a wrapped continuation
            # can start with an acronym ("AMD GAIA ...") and is not a new entry.
            current_text = " ".join(_clean_line(item.text) for item in current)
            make_new = blank_before and current_text.rstrip().endswith((".", ";"))
        else:
            # activities and achievements: a bullet describes the entry above.
            if bullet:
                make_new = False
            elif text[0].islower() or text.startswith(("•", "-", "*", "–", "—")):
                make_new = False
            else:
                make_new = True
        if make_new:
            blocks.append([line])
        else:
            current.append(line)
        blank_before = False
    return blocks


def _base_name(section: str, block: list) -> str:
    if section == "languages":
        return "Languages"
    if section == "coursework":
        return "Coursework"
    if section == "open_source":
        return "Open Source Contributions"
    first = _clean_line(block[0].text).replace("\xad", "-")
    cleaned = _LEADING_DATE.sub("", first).strip()
    if section == "publications":
        # Drop a leading author list only when a year or title separator makes
        # it obvious; otherwise the clipped line is the searchable name.
        cleaned = re.sub(r"^\W+", "", cleaned)
    return _clip(cleaned) or ("%s entry" % section.rstrip("s").capitalize())


def _unique_name(base: str, seen: set[str]) -> str:
    name = base
    counter = 2
    while name.casefold() in seen:
        name = "%s (%d)" % (base, counter)
        counter += 1
    seen.add(name.casefold())
    return name


def build_items(sections: dict, warnings: list[str]):
    """Build tiered entries for every non-project section that has content."""
    # Imported lazily: resume.py imports this module while defining the parser.
    from . import resume

    items = []
    seen: set[str] = set()
    for section in ITEM_SECTIONS:
        lines = sections.get(section) or []
        if not any((line.text or "").strip() for line in lines):
            continue
        if section in ("languages", "coursework"):
            nonempty = [line for line in lines if (line.text or "").strip()]
            blocks = [nonempty] if nonempty else []
        else:
            blocks = _blocks(section, lines)
        for block in blocks:
            base = _base_name(section, block)
            name = _unique_name(base, seen)
            block_text = " ".join(_clean_line(line.text) for line in block)
            tier = tier_for(section, block_text)
            claims = []
            for order, line in enumerate(block):
                text = _clean_line(line.text)
                quote = (line.text or "").strip()
                if not text or not quote:
                    continue
                claims.append(
                    resume.Claim(
                        text=text,
                        quote=quote,
                        order=order,
                        kind=SECTION_CLAIM_KIND[section],
                        technologies=resume._technologies(text),
                        locator=resume._locator(line),
                    )
                )
            if not claims:
                continue
            item = resume.ResumeProject(
                name=name,
                url=None,
                descriptor=_clip(block_text, 140),
                dates=extract_dates(block_text),
                claims=claims,
                section=section,
                tier=tier,
                confidence=1.0,
                locator=resume._locator(block[0]),
                technologies=tuple(
                    dict.fromkeys(tech for claim in claims for tech in claim.technologies)
                ),
            )
            items.append(item)
    for index, item in enumerate(items, 1):
        item.id = "i%d" % index
        item.order = index - 1
        for claim_order, claim in enumerate(item.claims):
            claim.order = claim_order
            claim.id = "%sc%d" % (item.id, claim_order + 1)
            claim.project = item.name
    if items:
        tiers = {tier: sum(1 for item in items if item.tier == tier) for tier in (1, 2, 3)}
        warnings.append(
            "extracted %d non-project item(s): %d tier 1, %d tier 2, %d tier 3"
            % (len(items), tiers[1], tiers[2], tiers[3])
        )
    return items


def item_summary(item) -> dict:
    """A compact, display-friendly view of one item for the brief and report."""
    return {
        "id": item.id,
        "name": item.name,
        "section": item.section,
        "tier": item.tier,
        "tier_label": TIER_LABELS.get(item.tier, "context"),
        "dates": item.dates,
        "claims": [claim.text for claim in item.claims],
        "quotes": [claim.quote for claim in item.claims if claim.quote],
    }
