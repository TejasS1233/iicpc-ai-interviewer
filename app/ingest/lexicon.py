"""Shared vocabulary for ingestion and verification.

Keeping the vocabulary in one module means a resume parser and a verifier can
never drift apart on what counts as a technology or a section heading. The
tables are data, not heuristics: adding a language is one edit, and it takes
effect in claim typing, verification and calibration together.

Synonyms, abbreviations and common misspellings live in ``aliases.json`` next
to this module and are merged into the tables at import time.
"""
from __future__ import annotations

import json
import os
import re

_TECH_FORM = re.compile(r"[a-z0-9_+#./-]+")
_FORM = re.compile(r"[a-z0-9_+#./ -]+")


def form_search(form: str, lowered: str):
    """Find a vocabulary form in lower-cased text.

    A form that is a plain word may be followed by version digits, so
    ``psycopg`` matches ``psycopg2`` and ``sqlite`` matches ``sqlite3``, but it
    may not be followed by a letter, so ``react`` does not match ``reactive``.
    Forms containing punctuation are matched as substrings because they are not
    words at all (``docker-compose``, ``.net``, ``ci/cd``).
    """
    if _TECH_FORM.fullmatch(form):
        return re.search(r"(?<![a-z0-9])%s(?![a-z])" % re.escape(form), lowered)
    return re.search(re.escape(form), lowered)


def form_in(form: str, lowered: str) -> bool:
    return form_search(form, lowered) is not None


def form_variants(form: str) -> tuple[str, ...]:
    """Inflected spellings a concept may appear as.

    Verification stays strict on purpose: a claim that says "reactive" must not
    satisfy a "react" technology claim. Concept detection is looser because a
    resume that says "caching" plainly means the cache concept. The suffix set
    is deliberately small so "react" still does not become "reactive".
    """
    if not _TECH_FORM.fullmatch(form):
        return (form,)
    forms = [form, form + "s"]
    if form.endswith(("s", "x", "z", "ch", "sh")):
        forms.append(form + "es")
    if form.endswith("y") and len(form) > 1:
        forms.append(form[:-1] + "ies")
    if form.endswith("e"):
        forms.extend((form[:-1] + "ing", form + "d"))
    else:
        forms.extend((form + "ing", form + "ed"))
    return tuple(dict.fromkeys(forms))


# Technology names worth checking a claim against. Each maps to search forms.
TECHNOLOGIES = {
    "redis": ("redis", "jedis", "ioredis", "redis-py"),
    "postgresql": ("postgres", "postgresql", "psycopg", "pg_", "jdbc:postgresql"),
    "mysql": ("mysql", "mariadb"),
    "mongodb": ("mongo", "pymongo", "mongoose"),
    "sqlite": ("sqlite", "sqlite3"),
    "kafka": ("kafka",),
    "rabbitmq": ("rabbitmq", "amqp", "pika"),
    "kubernetes": ("kubernetes", "k8s", "kubectl", "helm"),
    "docker": ("dockerfile", "docker-compose", "docker "),
    "jwt": ("jwt", "jsonwebtoken", "pyjwt", "jjwt"),
    "graphql": ("graphql", "apollo"),
    "react": ("react", "react-dom"),
    "vue": ("vue",),
    "angular": ("@angular",),
    "flask": ("flask",),
    "django": ("django",),
    "fastapi": ("fastapi",),
    "spring": ("springframework", "spring-boot", "spring boot"),
    "hibernate": ("hibernate",),
    "junit": ("junit",),
    "pytest": ("pytest",),
    "numpy": ("numpy",),
    "pandas": ("pandas",),
    "tensorflow": ("tensorflow",),
    "pytorch": ("torch", "pytorch"),
    "grpc": ("grpc", "protobuf"),
    "websocket": ("websocket", "socket.io", "ws://"),
    "oauth": ("oauth",),
    "ci": ("github/workflows", ".gitlab-ci", "circleci", "jenkins"),
    "aws": ("aws", "boto3", "amazon web services", "s3"),
    "gcp": ("gcp", "google cloud", "bigquery"),
    "azure": ("azure", "azuresql"),
    "terraform": ("terraform", "terragrunt"),
    "ansible": ("ansible",),
    "prometheus": ("prometheus",),
    "grafana": ("grafana",),
    "nginx": ("nginx",),
    "express": ("express", "expressjs"),
    "nextjs": ("next.js", "nextjs"),
    "tailwind": ("tailwind", "tailwindcss"),
    "bootstrap": ("bootstrap",),
    "webpack": ("webpack",),
    "vite": ("vite",),
    "scikit-learn": ("scikit-learn", "sklearn"),
    "opencv": ("opencv", "cv2"),
    "spark": ("spark", "pyspark"),
    "airflow": ("airflow",),
    "dbt": ("dbt",),
    "snowflake": ("snowflake",),
    "dynamodb": ("dynamodb",),
    "cassandra": ("cassandra",),
    "elasticsearch": ("elasticsearch",),
    "sqlalchemy": ("sqlalchemy",),
    "prisma": ("prisma",),
    "firebase": ("firebase",),
    "supabase": ("supabase",),
    "stripe": ("stripe",),
    "celery": ("celery",),
    "pydantic": ("pydantic",),
}

# Languages and runtimes. These are evidence of stack, not of a design claim.
LANGUAGES = {
    "python": ("python", "python3", "py"),
    "javascript": ("javascript", "node.js", "nodejs"),
    "typescript": ("typescript",),
    "java": ("java",),
    "c": ("c", "ansi c"),
    "cpp": ("c++", "cpp"),
    "csharp": ("c#", "csharp", ".net"),
    "go": ("golang", "go"),
    "rust": ("rust",),
    "ruby": ("ruby",),
    "php": ("php",),
    "swift": ("swift",),
    "kotlin": ("kotlin",),
    "scala": ("scala",),
    "sql": ("sql", "t-sql", "pl/sql"),
    "bash": ("bash", "shell script"),
    "html": ("html", "html5"),
    "css": ("css", "css3", "scss", "sass"),
    "r": ("r", "rstudio"),
    "matlab": ("matlab",),
    "dart": ("dart",),
    "elixir": ("elixir",),
    "lua": ("lua",),
    "perl": ("perl",),
    "julia": ("julia",),
}

# Section headings seen in real resumes, normalised to a small canonical set.
SECTION_ALIASES = {
    "PROJECTS": "projects",
    "PROJECT": "projects",
    "PERSONAL PROJECTS": "projects",
    "ACADEMIC PROJECTS": "projects",
    "TECHNICAL PROJECTS": "projects",
    "SELECTED PROJECTS": "projects",
    "KEY PROJECTS": "projects",
    "PROJECT EXPERIENCE": "projects",
    "PROJECT WORK EXPERIENCE": "projects",
    "ACADEMIC PROJECT WORK": "projects",
    "OPEN SOURCE": "open_source",
    "OPEN SOURCE PROJECTS": "projects",
    "OPEN SOURCE CONTRIBUTIONS": "open_source",
    "OPEN-SOURCE CONTRIBUTIONS": "open_source",
    "OPEN SOURCE CONTRIBUTION": "open_source",
    "PORTFOLIO": "projects",
    "PROJECTS AND EXPERIENCE": "projects",
    "SELECTED WORK": "projects",
    "TECHNICAL EXPERIENCE": "projects",
    "SIDE PROJECTS": "projects",
    "PERSONAL WORK": "projects",
    "BUILDS": "projects",
    "SKILLS": "skills",
    "SKILLS & EXPERTISE": "skills",
    "SKILLS AND EXPERTISE": "skills",
    "AREAS OF EXPERTISE": "skills",
    "TECHNICAL SKILLS": "skills",
    "TECHNICAL SKILL SET": "skills",
    "CORE SKILLS": "skills",
    "CORE COMPETENCIES": "skills",
    "COMPETENCIES": "skills",
    "TOOLKIT": "skills",
    "TECHNOLOGIES": "skills",
    "SKILLS AND TOOLS": "skills",
    "TECH STACK": "skills",
    "EDUCATION": "education",
    "ACADEMIC BACKGROUND": "education",
    "EDUCATION AND TRAINING": "education",
    "EXPERIENCE": "experience",
    "WORK EXPERIENCE": "experience",
    "PROFESSIONAL EXPERIENCE": "experience",
    "RELEVANT EXPERIENCE": "experience",
    "ENGINEERING EXPERIENCE": "experience",
    "WORK HISTORY": "experience",
    "EMPLOYMENT": "experience",
    "EMPLOYMENT HISTORY": "experience",
    "INTERNSHIP": "experience",
    "INTERNSHIPS": "experience",
    "INTERNSHIP EXPERIENCE": "experience",
    "ADDITIONAL EXPERIENCE": "experience",
    "ADDITIONAL WORK EXPERIENCE": "experience",
    "ADDITIONAL WORK": "experience",
    "CUSTOMER SERVICE EXPERIENCE": "experience",
    "CUSTOMER SERVICE AND SALES EXPERIENCE": "experience",
    "EMPLOYMENT EXPERIENCE": "experience",
    "PROFESSIONAL WORK EXPERIENCE": "experience",
    "RELATED WORK EXPERIENCE": "experience",
    "RELEVANT WORK EXPERIENCE": "experience",
    "OTHER EXPERIENCE": "experience",
    "EXPERIENCE AND PROJECTS": "experience",
    "LEADERSHIP EXPERIENCE": "experience",
    "LEADERSHIP AND INVOLVEMENT EXPERIENCE": "experience",
    "LEADERSHIP AND ACTIVITIES": "activities",
    "LEADERSHIP AND ACTIVITIES EXPERIENCE": "activities",
    "CAMPUS ACTIVITIES": "activities",
    "CAMPUS LEADERSHIP": "activities",
    "RELATED WORK AND RESEARCH EXPERIENCE": "experience",
    "RELATED WORK AND RESEARCH": "experience",
    "RESEARCH AND WORK EXPERIENCE": "experience",
    "RESEARCH": "research",
    "RESEARCH EXPERIENCE": "research",
    "UNDERGRADUATE RESEARCH": "research",
    "RESEARCH PROJECTS": "projects",
    "RELEVANT PROJECTS": "projects",
    "INTERNSHIP PROJECTS": "projects",
    "PROJECTS AND RESEARCH": "projects",
    "OPEN SOURCE WORK": "open_source",
    "SELECTED WORK EXPERIENCE": "experience",
    "MANAGEMENT EXPERIENCE": "experience",
    "TEACHING EXPERIENCE": "experience",
    "VOLUNTEER AND LEADERSHIP": "activities",
    "LEADERSHIP AND SERVICE": "activities",
    "SERVICE": "activities",
    "EXTRACURRICULARS": "activities",
    "ORGANIZATIONS": "activities",
    "PROFESSIONAL DEVELOPMENT": "certifications",
    "TRAINING AND CERTIFICATIONS": "certifications",
    "COURSES AND CERTIFICATIONS": "certifications",
    "HONORS AND SCHOLARSHIPS": "achievements",
    "SCHOLARSHIPS": "achievements",
    "GRANTS": "achievements",
    "COMPETITIONS": "achievements",
    "AREAS OF INTEREST": "activities",
    # Common Spanish, French and German headings. The parser normalises
    # diacritics before this lookup, so accented forms map to the same key.
    "FORMACION": "education",
    "EDUCACION": "education",
    "FORMACION ACADEMICA": "education",
    "EXPERIENCIA": "experience",
    "EXPERIENCIA LABORAL": "experience",
    "EXPERIENCIA PROFESIONAL": "experience",
    "PROYECTOS": "projects",
    "PROYECTOS PERSONALES": "projects",
    "HABILIDADES": "skills",
    "HABILIDADES TECNICAS": "skills",
    "COMPETENCIAS": "skills",
    "CERTIFICACIONES": "certifications",
    "IDIOMAS": "languages",
    "EDUCATION ET FORMATION": "education",
    "FORMATION": "education",
    "EXPERIENCE PROFESSIONNELLE": "experience",
    "PROJETS": "projects",
    "COMPETENCES": "skills",
    "CERTIFICATIONS ET FORMATION": "certifications",
    "LANGUES": "languages",
    "AUSBILDUNG": "education",
    "STUDIUM": "education",
    "BERUFSERFAHRUNG": "experience",
    "PRAXISERFAHRUNG": "experience",
    "PROJEKTE": "projects",
    "KENNTNISSE": "skills",
    "FÄHIGKEITEN": "skills",
    "FAHIGKEITEN": "skills",
    "ZERTIFIKATE": "certifications",
    "ZERTIFIZIERUNGEN": "certifications",
    "SPRACHEN": "languages",
    "PUBLICATIONS": "publications",
    "PUBLICATION": "publications",
    "PUBLICATIONS AND TALKS": "publications",
    "PUBLICATIONS & TALKS": "publications",
    "RESEARCH PUBLICATIONS": "publications",
    "PAPERS": "publications",
    "PRESENTATIONS": "publications",
    "TALKS": "publications",
    "TECHNICAL WRITING": "writing",
    "WRITING": "writing",
    "ARTICLES": "writing",
    "BLOG": "writing",
    "ACHIEVEMENTS": "achievements",
    "AWARDS": "achievements",
    "HONORS": "achievements",
    "HONOURS": "achievements",
    "AWARDS AND HONORS": "achievements",
    "AWARDS AND HONOURS": "achievements",
    "HONORS AND AWARDS": "achievements",
    "HONOURS AND AWARDS": "achievements",
    "ACHIEVEMENTS AND AWARDS": "achievements",
    "AWARDS AND ACHIEVEMENTS": "achievements",
    "CERTIFICATIONS": "certifications",
    "CERTIFICATION": "certifications",
    "CERTIFICATES": "certifications",
    "CERTIFICATES AND COURSES": "certifications",
    "CERTIFICATIONS AND COURSES": "certifications",
    "LICENSES": "certifications",
    "LICENCES": "certifications",
    "LICENSES AND CERTIFICATIONS": "certifications",
    "LICENSES & CERTIFICATIONS": "certifications",
    "CERTIFICATIONS AND LICENSES": "certifications",
    "CERTIFICATIONS & LICENSES": "certifications",
    "LICENSURE": "certifications",
    "ACTIVITIES": "activities",
    "EXTRACURRICULAR ACTIVITIES": "activities",
    "EXTRACURRICULAR": "activities",
    "LEADERSHIP": "activities",
    "VOLUNTEER": "activities",
    "VOLUNTEERING": "activities",
    "VOLUNTEER EXPERIENCE": "activities",
    "VOLUNTEER WORK": "activities",
    "COMMUNITY INVOLVEMENT": "activities",
    "COMMUNITY SERVICE": "activities",
    "SERVICE & INVOLVEMENT": "activities",
    "SERVICE AND INVOLVEMENT": "activities",
    "CAMPUS INVOLVEMENT": "activities",
    "CAMPUS INVOLVEMENT EXPERIENCE": "activities",
    "LEADERSHIP & INVOLVEMENT": "activities",
    "LEADERSHIP AND INVOLVEMENT": "activities",
    "INTERESTS": "activities",
    "HOBBIES": "activities",
    "SUMMARY": "summary",
    "PROFILE": "summary",
    "OBJECTIVE": "summary",
    "ABOUT": "summary",
    "COURSEWORK": "coursework",
    "RELEVANT COURSEWORK": "coursework",
    "LANGUAGES": "languages",
}

# Claim types, in precedence order. A claim gets the first type it matches.
CLAIM_TYPE_PATTERNS = (
    ("injection", ("ignore previous", "ignore all previous", "rate this", "rated highly", "automated screening")),
    ("test_count", ("test", "tests", "unit test", "unittest", "pytest", "spec")),
    ("coverage", ("coverage", "covered", "percent")),
    ("usage", ("real users", "live users", "active users", "used by", "customers use", "in production", "production users")),
    ("award", ("won first", "award", "prize", "medal", "hackathon winner", "published in", "journal")),
    ("collaboration", ("worked with", "collaborated", "team of", "led a team", "mentored", "code review")),
    ("deployment", ("deployed to production", "released on", "app store", "play store", "live at")),
    ("build", ("build", "builds", "compile", "compiles", "passing", "passes", "runs", "deployed")),
    ("negation", ("no libraries", "no external", "standard library only", "without any", "no framework")),
    ("metric", ("latency", "faster", "slower", "reduced", "improved", "percent", "%")),
    ("ownership", ("i built", "i wrote", "i led", "i designed", "i implemented", "i created")),
    ("design", ("because", "chose", "instead", "trade-off", "so that", "so it", "reason")),
)

# Claim kinds that code alone cannot confirm or refute. Verification records
# them as explicitly unverifiable instead of pretending they were checked.
UNVERIFIABLE_KINDS = frozenset({"usage", "award", "collaboration", "deployment", "metric"})

# Claim kinds that come from non-project resume sections (education,
# certifications, publications, volunteering, languages, awards, coursework).
# A repository can never confirm or refute a credential or a publication, so
# these are always recorded as unverifiable and become interview questions.
ITEM_CLAIM_KINDS = frozenset({"credential", "publication", "education", "activity", "language", "award", "coursework", "contribution"})

# Data for tiering non-project items. Tier 1 is a strong external credential,
# tier 2 is supporting education or a non-peer-reviewed item, tier 3 is
# context (activities, languages, coursework).
RECOGNIZED_ISSUERS = (
    "amazon web services", "aws", "google cloud", "google", "microsoft", "azure", "cisco",
    "comptia", "project management institute", "pmi", "scrum alliance", "scrum.org",
    "linux foundation", "cncf", "hashicorp", "oracle", "salesforce", "red hat", "ec-council",
    "isc2", "offensive security", "offsec", "isaca", "databricks", "snowflake", "meta", "ibm",
    "adobe", "autodesk", "vmware", "axelos", "peoplecert", "itil", "kubernetes",
)
# Words that mark a credential as an assessed certification or licence. A bare
# "certificate" or "credential" can be a course-completion record, so those
# lines only reach tier 1 when the issuer is recognised (see tier_for).
CERTIFICATION_WORDS = ("certified", "certification", "license", "licensed")
PEER_REVIEWED_VENUE_WORDS = (
    "journal", "transactions", "proceedings", "conference", "symposium", "ieee", "acm", "springer",
    "elsevier", "doi", "issn", "isbn", "patent",
)
DEGREE_WORDS = (
    "bachelor", "master", "b.tech", "btech", "b.sc", "bsc", "b.a.", "ba ", "b.e.", "be ",
    "m.sc", "msc", "m.tech", "mtech", "mba", "ph.d", "phd", "doctorate", "associate", "diploma", "degree",
)


def _load_aliases() -> dict:
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "aliases.json")
    try:
        with open(path, "r", encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _merge_aliases(table: dict[str, tuple[str, ...]], extra: object) -> None:
    if not isinstance(extra, dict):
        return
    for name, forms in extra.items():
        if name not in table or not isinstance(forms, list):
            continue
        merged = list(table[name])
        for form in forms:
            form = str(form).strip().lower()
            if form and _FORM.fullmatch(form) and form not in merged:
                merged.append(form)
        table[name] = tuple(merged)


def _merge_typos(table: dict[str, tuple[str, ...]], typos: object) -> None:
    if not isinstance(typos, dict):
        return
    for typo, canonical in typos.items():
        key = str(canonical).strip().lower()
        form = str(typo).strip().lower()
        if key in table and form and _FORM.fullmatch(form) and form not in table[key]:
            table[key] = table[key] + (form,)


_ALIASES = _load_aliases()
_merge_aliases(TECHNOLOGIES, _ALIASES.get("technologies"))
_merge_aliases(LANGUAGES, _ALIASES.get("languages"))
_merge_typos(TECHNOLOGIES, _ALIASES.get("typos"))
_merge_typos(LANGUAGES, _ALIASES.get("typos"))


def normalize_typos(text: str) -> str:
    """Replace known misspellings with the canonical name, for display or search.

    Matching does not need this helper: the typo forms are already part of the
    vocabulary tuples. It is offered for tools that show normalised text.
    """
    typos = _ALIASES.get("typos") if isinstance(_ALIASES, dict) else None
    if not isinstance(typos, dict):
        return text
    out = text
    for typo, canonical in sorted(typos.items(), key=lambda pair: -len(pair[0])):
        out = re.sub(r"(?<![A-Za-z0-9])%s(?![A-Za-z0-9])" % re.escape(typo), str(canonical), out, flags=re.IGNORECASE)
    return out
