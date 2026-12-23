"""Person-name and template-line heuristics shared by resume readers.

Real resumes put a name on a line that also carries an email address, a phone
number, a template label ("Sample Resume 2") or a location. Forms put placeholder
names ("FirstName LastName", "John/Jane Doe") in the same position as a real
one. This module turns such a line into either a plausible person name or an
empty string, and recognises unfilled template placeholder lines so they are
never promoted to claims. When in doubt it returns nothing: the parser records
an open question instead of guessing who the candidate is.

It imports nothing from the rest of the package, so the PDF splitter, the DOCX
reader and the resume parser can all share it without cycles.
"""
from __future__ import annotations

import re
import unicodedata

EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
URL = re.compile(
    r"(?:https?://|www\.)[^\s)>\]]+|\b(?:github|linkedin|gitlab|bitbucket|behance|dribbble|medium)\.com/[^\s)>\]]+",
    re.IGNORECASE,
)
PHONE = re.compile(
    r"(?:\+\d{1,3}[\s.-]?)?(?:\(\d{2,4}\)[\s.-]?)?\d{3,4}[\s.-]\d{3,4}(?:[\s.-]\d{3,4})?"
    # International numbers written without brackets or with variable group
    # sizes: "+91 98765 43210", "+44 20 7946 0958", "+81 90-1234-5678".
    r"|(?<![\w+])\+\d{1,3}[\s.-]?(?:\(?\d{1,4}\)?[\s.-]?){2,4}\d{2,4}(?!\w)"
)
_DOMAIN_OR_PATH = re.compile(r"[/@]|\.(?:com|org|net|io|dev|edu|gov|me)\b", re.IGNORECASE)

# A name in a template, not a person. Matched against the whole normalised line
# as well as against individual tokens.
TEMPLATE_NAME_PATTERNS = (
    re.compile(r"\bsample\s+r[eé]sum[eé]?\b", re.IGNORECASE),
    re.compile(r"\br[eé]sum[eé]\s+outline\b", re.IGNORECASE),
    re.compile(r"\bcurriculum\s+vitae\b", re.IGNORECASE),
    re.compile(r"\bfirst\s*name\b", re.IGNORECASE),
    re.compile(r"\blast\s*name\b", re.IGNORECASE),
    re.compile(r"\bgiven\s+name\b", re.IGNORECASE),
    re.compile(r"\bfamily\s+name\b", re.IGNORECASE),
    re.compile(r"\byour\s+name\b", re.IGNORECASE),
    re.compile(r"\bname\s+surname\b", re.IGNORECASE),
    re.compile(r"\bfull\s+name\b", re.IGNORECASE),
    re.compile(r"\brstname\b", re.IGNORECASE),
    re.compile(r"\bjohn\s*/\s*jane\s+doe\b", re.IGNORECASE),
    re.compile(r"\b(?:john|jane)\s+doe\b", re.IGNORECASE),
)

# Template labels that can sit beside a real name on the same line
# ("Farah Bahar Sample Resume 2").
# Template descriptors that sit between a real name and the "Sample Resume"
# label ("Sarah J. Whitten Adult Learner Sample Resume") are stripped too.
_TEMPLATE_PHRASE = re.compile(
    r"\b(?:sample\s+r[eé]sum[eé]?|r[eé]sum[eé]\s+outline|r[eé]sum[eé]|curriculum\s+vitae)"
    r"(?:\s*[-–—:|]?\s*(?:outline\s*)?(?:adult\s+learner|former\s+military|veteran|career\s+changer|first\s+generation)?)?"
    r"\s*(?:[-–—:|]?\s*(?:outline\s*)?\d+)?",
    re.IGNORECASE,
)
_TEMPLATE_DESCRIPTOR = re.compile(
    r"\b(?:adult\s+learner|former\s+military|veteran|career\s+changer|first\s+generation)\b",
    re.IGNORECASE,
)
_PAGE_MARK = re.compile(r"\bpage\s+\d+\s+(?:of\s+\d+)?\b", re.IGNORECASE)
_YEAR_MARK = re.compile(r"\b(?:month|year)\b", re.IGNORECASE)

# Lines that are unfilled template furniture. They are ignored, with a warning,
# instead of being turned into education entries or claims.
PLACEHOLDER_PATTERNS = (
    re.compile(r"^email address here\b", re.IGNORECASE),
    re.compile(r"^xxx-xxx-xxxx\b", re.IGNORECASE),
    re.compile(r"^(?:\(?xxx\)?[\s.-]*){2,}", re.IGNORECASE),
    re.compile(r"^your city\b", re.IGNORECASE),
    re.compile(r"^city,\s*(?:st|state|country)\b", re.IGNORECASE),
    re.compile(r"^name of (?:skill|expertise|language)\b", re.IGNORECASE),
    re.compile(r"^title of role\b", re.IGNORECASE),
    re.compile(r"^organization name\b", re.IGNORECASE),
    re.compile(r"^organization\s*$", re.IGNORECASE),
    re.compile(r"^city,\s*st\s*$", re.IGNORECASE),
    re.compile(r"^athletic team or group\b", re.IGNORECASE),
    re.compile(r"^bullet point of\b", re.IGNORECASE),
    re.compile(r"^minor\s*\|\s*minor name\b", re.IGNORECASE),
    re.compile(r"^bachelor of arts\s*\|\s*major\s*$", re.IGNORECASE),
    re.compile(r"\bmonth\s+year\b", re.IGNORECASE),
    re.compile(r"^name\s*$", re.IGNORECASE),
    re.compile(r"^job title\s*$", re.IGNORECASE),
    re.compile(r"^company name\s*$", re.IGNORECASE),
    re.compile(r"^university name\s*$", re.IGNORECASE),
)

_SECTION_WORDS = frozenset(
    """
    education experience skills projects project languages certifications certification
    publications publication awards honors honours achievements summary profile objective
    activities leadership volunteer volunteering interests references coursework
    service involvement expertise training courses contact
    """.split()
)
_INSTITUTIONS = frozenset({"university", "college", "school", "institute", "academy", "polytechnic", "ltd", "inc", "llc"})
_NAME_PARTICLES = frozenset(
    {
        "van", "von", "de", "del", "della", "der", "den", "la", "le", "bin", "al", "da", "di",
        "dos", "das", "ten", "ter", "st", "binti", "binte", "ibn", "abu", "abdul", "abd", "ben",
        "el", "y", "e",
    }
)
_NOT_NAME_WORDS = frozenset(
    """
    request access download format follow must guide instructions template example placeholder
    insert replace edit resume outline here page email phone address linkedin github portfolio
    available open apply applynow hiring position candidate job role title company organization
    team group bullet point skill expertise language month year city state country
    engineer developer manager designer analyst consultant architect scientist intern
    specialist director student researcher teacher professor officer assistant associate
    coordinator representative gpa cum laude magna summa honors honours dean's dean’s
    deans list scholarship distinction expected
    """.split()
)
_US_STATES = frozenset(
    """
    AL AK AZ AR CA CO CT DE FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY DC
    ON BC AB QC NS MB SK NB NL PE YT NT NU
    """.split()
)
_COUNTRIES = (
    "usa", "u.s.a", "united states", "united kingdom", "uk", "india", "canada", "australia", "germany",
    "france", "singapore", "korea", "s.korea", "s. korea", "n.korea", "n. korea", "republic of korea", "japan", "china", "brazil", "mexico", "ireland",
    "netherlands", "spain", "italy", "sweden", "switzerland", "new zealand", "south africa", "nigeria",
    "pakistan", "bangladesh", "sri lanka", "nepal", "indonesia", "malaysia", "philippines", "vietnam",
    "thailand", "turkey", "türkiye", "poland", "portugal", "belgium", "austria", "denmark", "norway",
    "finland", "greece", "israel", "egypt", "kenya", "ghana", "argentina", "chile", "colombia", "peru",
    "russia", "ukraine", "czech republic", "czechia", "romania", "hungary", "hong kong", "taiwan",
    "united arab emirates", "uae", "saudi arabia", "qatar", "iran", "iraq", "morocco", "tunisia",
)
_LOCATION_LINE = re.compile(
    r"^[A-Z][A-Za-z.'-]+(?:\s+[A-Z][A-Za-z.'-]+){0,3},\s*(?:[A-Z]{2}\b|%s\b)" % "|".join(re.escape(item) for item in sorted(_COUNTRIES, key=len, reverse=True))
)
_LOCATION_WORDS = re.compile(r"\[optional\]|\byour city\b|\bcity,\s*(?:st|state|country)\b", re.IGNORECASE)
_ORG_WORDS = frozenset(
    """
    arts council foundation association society department ministry agency corp corporation bank
    hospital clinic center centre services solutions technologies systems labs laboratory
    laboratories studio studios media press publications consulting enterprises holdings
    partners firm
    """.split()
)
_MONTHS = frozenset(
    "january february march april may june july august september october november december".split()
)
def _is_cased(token: str) -> bool:
    """True when the script distinguishes upper and lower case (Latin, Greek...)."""
    return any(char.isupper() or char.islower() for char in token)


def _name_token_ok(token: str) -> bool:
    """A person-name token in any script.

    Latin and other cased scripts need ``_NAME_TOKEN``. Caseless scripts (CJK,
    Hangul, Arabic, Devanagari, Thai...) may carry combining vowel marks, so
    any letter, mark or the usual name punctuation is accepted.
    """
    core = token.strip(".'\u2019")
    if not core or not core[0].isalpha():
        return False
    for char in core:
        if char.isalpha() or char in ".'\u2019-":
            continue
        if unicodedata.category(char).startswith("M"):
            continue
        return False
    return True


def is_placeholder(text: str) -> bool:
    """True for an unfilled template line such as "Bullet point of ..."."""
    stripped = re.sub(r"\s+", " ", (text or "").replace("\u00a0", " ")).strip()
    if not stripped:
        return False
    # A template often prints its instruction as a bullet: "• Bullet point of
    # transferable skills ...". The marker is formatting, not content.
    stripped = re.sub(r"^(?:[-\u2022\u2013\u2014*+\u25aa\u25cf]|\(?\d{1,2}[.)])\s+", "", stripped)
    if "name of skill" in stripped.lower() and "expertise" in stripped.lower():
        return True
    return any(pattern.search(stripped) for pattern in PLACEHOLDER_PATTERNS)


def is_template_name(text: str) -> bool:
    """True when the line is template furniture in a name position."""
    stripped = re.sub(r"\s+", " ", (text or "")).strip()
    if not stripped:
        return False
    return any(pattern.search(stripped) for pattern in TEMPLATE_NAME_PATTERNS)


def looks_like_location(text: str) -> bool:
    stripped = re.sub(r"\s+", " ", (text or "")).strip()
    if not stripped:
        return False
    if _LOCATION_WORDS.search(stripped):
        return True
    if _LOCATION_LINE.match(stripped):
        return True
    # "Aizawl, Mizoram | email | url" and "Mapo-gu, Seoul, Republic of Korea"
    # are location lines even when the region is not a US state or country in
    # the small table above. A person's name in a header does not take a comma
    # directly after the first word.
    if looks_like_contact(stripped) and re.match(
        r"^[A-Z][\w.'-]*(?:\s+[A-Z][\w.'-]*){0,2},\s*[A-Z][\w.'-]*", stripped
    ):
        if "," in stripped.split("|")[0] and not URL.search(stripped.split(",")[0]):
            return True
    lowered = stripped.lower()
    if any(lowered.endswith(", " + country) or (", " + country + " ") in lowered for country in _COUNTRIES):
        return True
    return False


def looks_like_contact(text: str) -> bool:
    stripped = text or ""
    return bool(EMAIL.search(stripped) or URL.search(stripped) or PHONE.search(stripped))


def _strip_contact(text: str) -> str:
    cleaned = URL.sub(" ", text)
    cleaned = EMAIL.sub(" ", cleaned)
    cleaned = PHONE.sub(" ", cleaned)
    cleaned = re.sub(r"\([^)]*\)", " ", cleaned)
    return cleaned


def strip_template_phrases(text: str) -> str:
    cleaned = _TEMPLATE_PHRASE.sub(" ", text or "")
    if _TEMPLATE_DESCRIPTOR.search(text or ""):
        cleaned = _TEMPLATE_DESCRIPTOR.sub(" ", cleaned)
    cleaned = _PAGE_MARK.sub(" ", cleaned)
    return re.sub(r"\s+", " ", cleaned).strip(" -–—:|,;")


def candidate_name(text: str) -> str:
    """A plausible person name from a resume header line, or an empty string.

    The function is deliberately conservative. It strips contact details and
    template labels, rejects locations, headings, placeholder names,
    institutions and acronyms, and returns nothing when the result is not a
    short sequence of name-like tokens.
    """
    original = re.sub(r"\s+", " ", (text or "").replace("\u00a0", " ")).strip()
    if not original or is_placeholder(original):
        return ""
    if looks_like_location(original):
        return ""
    # The line must contain more than contact data.
    if is_template_name(original):
        # "Farah Bahar Sample Resume 2" carries a name beside the label;
        # "Sample Resume 2" and "FirstName LastName" do not.
        cleaned = strip_template_phrases(original)
        if not cleaned or is_template_name(cleaned):
            return ""
    else:
        cleaned = strip_template_phrases(original)
    if not cleaned:
        return ""
    if looks_like_location(cleaned):
        return ""
    # Remove separators and contact fragments before tokenising.
    cleaned = re.sub(r"\([^)]*\)", " ", cleaned)
    cleaned = cleaned.replace("|", " ").replace("•", " ").replace("·", " ").replace("–", " ").replace("—", " ")
    cleaned = re.sub(r"^[#*\s]+|[#*\s]+$", "", cleaned)
    if cleaned.rstrip().endswith(".") and not re.fullmatch(r"(?:[A-Za-z]\.\s*){2,}", cleaned.strip()):
        return ""
    raw_tokens = cleaned.split()
    tokens: list[str] = []
    for token in raw_tokens:
        token = token.strip(",;:()[]{}\"'")
        if not token:
            continue
        if token.lower() == "x" or token in {"-", "&", "+"}:
            continue
        if any(char.isdigit() for char in token):
            if tokens:
                break
            return ""
        if _DOMAIN_OR_PATH.search(token):
            # Contact fragments are common at the end of the line; a line that
            # begins with one is not a name line.
            if tokens:
                break
            return ""
        lowered = token.lower().strip(".")
        if (
            lowered in _SECTION_WORDS
            or lowered in _INSTITUTIONS
            or lowered in _NOT_NAME_WORDS
            or lowered in _ORG_WORDS
            or lowered in _MONTHS
        ):
            return ""
        if not _name_token_ok(token):
            if tokens:
                break
            return ""
        bare = token.rstrip(".")
        if len(bare) > 20:
            # Product names and institutions run together in PDF templates
            # ("FinancialAlproLaboratories"); a person's name token is shorter.
            return ""
        if len(bare) >= 11 and re.search(r"[a-z][A-Z]", bare):
            # Camel-cased product names and headings ("SoftwareDeveloper").
            # Normal surnames with an internal capital ("McMullen") are shorter.
            return ""
        first = token[0]
        is_initial = len(token.rstrip(".")) == 1 or (len(token) <= 3 and token.replace(".", "").isupper() and token.count(".") >= 1)
        # Only cased scripts need a capital first letter; "李", "홍길동" and
        # "محمد" have no upper case to check.
        if _is_cased(token) and not first.isupper() and token.lower() not in _NAME_PARTICLES and not is_initial:
            return ""
        tokens.append(token)
    if not tokens or len(tokens) > 6:
        return ""
    letters = sum(1 for char in "".join(tokens) if char.isalpha())
    if letters < 2:
        return ""
    meaningful = [token for token in tokens if len(token.rstrip(".")) > 1]
    if not meaningful:
        return ""
    joined = "".join(tokens)
    if joined.isupper() and len(tokens) == 1 and len(joined) <= 4:
        # An acronym or initials ("RR", "IUG") is not a name.
        return ""
    if all(len(token.rstrip(".")) == 1 for token in tokens):
        return ""
    # A single lowercase word is not a name; particles only work with a surname.
    if len(tokens) == 1 and tokens[0].lower() in _NAME_PARTICLES:
        return ""
    if len(tokens) == 1 and len(tokens[0].rstrip(".")) <= 2 and _is_cased(tokens[0]):
        # Short Latin tokens ("Al", "Ed", "JD") are usually initials, acronyms
        # or clipped headings. Two-character CJK names ("李伟") are full names.
        return ""
    if len(tokens) == 1:
        # A lone title-case word at the top of a page is usually a section
        # heading ("Community") or a product, not a person. One-word names
        # are accepted only when they are written as all capitals or camel
        # case (a second resume in a packet often lost its spaces:
        # "EMILIALOPEZ"), or when the script has no case at all (CJK names
        # are commonly a single token of two to four characters).
        only = tokens[0]
        caseless = not _is_cased(only)
        if not caseless and not (only.isupper() or any(char.isupper() for char in only[1:])):
            return ""
        if caseless and len(only) > 6:
            return ""
    return " ".join(tokens)


def combine_name_lines(name: str, following: str) -> str:
    """Join a name that a DOCX template split over two paragraphs."""
    if not name or not following:
        return ""
    first = re.sub(r"\s+", " ", name).strip()
    second = re.sub(r"\s+", " ", following).strip()
    if not first or not second or not (first.isupper() and second.isupper()):
        return ""
    second_candidate = candidate_name(second)
    if not second_candidate or second_candidate != second:
        return ""
    if len(second.split()) > 2:
        return ""
    combined = first + " " + second
    if len(combined.split()) > 5:
        return ""
    return combined
