"""Claim verification: does the repository support what the resume says?

Each claim is decomposed into checks, and each check has a verdict:

- a technology the claim names must appear in source files or dependency
  manifests (a README that merely mentions it does not count);
- a number the claim gives (tests, coverage) is compared with what the git
  tree contains;
- the claim's distinctive terms must occur in the code, not only in the docs.

The result is `verified`, `contradicted` or `unverifiable`, with evidence that
points at the exact lines that decided it. No model is involved: this is the
part of the system that must be auditable.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

from ..ingest.lexicon import ITEM_CLAIM_KINDS, LANGUAGES, TECHNOLOGIES, UNVERIFIABLE_KINDS, form_in
from .build import BuildFacts
from .repo import RepoFacts
from .resume import Claim
from .util import content_terms, covered, normalize_ws

# A claim is "supported" when this share of its distinctive terms occurs in code.
COVERAGE_VERIFIED = 0.60
# At least this many term hits, so a two-word claim cannot pass on one coincidence.
MIN_TERM_HITS = 3
# A test-count claim is contradicted when it is this far above the real count.
TEST_TOLERANCE = 1.5
TEST_SLACK = 3

_NUMBER_TESTS = re.compile(
    r"(\d{1,4})\s+(?!(?:percent|%)\b)(?:[A-Za-z][A-Za-z-]*\s+){0,3}?(?:tests?|test cases?|test functions?)\b"
    r"(?!(?:\s+(?:data|set|sets|records|fixtures|environment|env|input|inputs)\b))",
    re.IGNORECASE,
)
_PERCENT = re.compile(r"(\d{1,3})\s*(?:%|percent)", re.IGNORECASE)
_NOT_STARTED = re.compile(
    r"not started|started yet|none of them started|not yet|planned|to do|todo|want to add"
    r"|wish|not implemented|left for later|future work|next steps",
    re.IGNORECASE,
)
_NEGATED_LIBRARY = re.compile(
    r"no (?:external |third[- ]party )?(?:libraries|dependencies|frameworks|packages)"
    r"|standard library only|only the standard library|without (?:any )?(?:external |third[- ]party )?(?:libraries|frameworks)"
    r"|no web framework|plain (?:java|javascript|python|c)",
    re.IGNORECASE,
)
_NEGATION = re.compile(
    r"\b(?:no|not|never|without|instead of|rather than|could not|cannot|weren't|wasn't)\b",
    re.IGNORECASE,
)

VERIFIED = "verified"
CONTRADICTED = "contradicted"
UNVERIFIABLE = "unverifiable"


@dataclass
class Check:
    kind: str
    label: str
    status: str
    detail: str
    evidence: list[dict] = field(default_factory=list)


@dataclass
class ClaimVerdict:
    claim: Claim
    status: str
    evidence: list[dict]
    checks: list[Check]
    explanation: str
    certificate: dict | None = None
    ablation: dict | None = None

    def to_brief(self) -> dict:
        payload = {"claim": self.claim.text, "status": self.status, "evidence": self.evidence}
        if self.certificate is not None:
            payload["certificate"] = self.certificate
        if self.ablation is not None:
            payload["ablation"] = self.ablation
        return payload


def code_evidence(repo: RepoFacts, path: str, start: int, end: int) -> dict:
    count = repo.line_count(path)
    start = max(1, min(start, count))
    end = max(start, min(end, count))
    return {"type": "code", "repo": repo.name, "path": path, "start_line": start, "end_line": end}


def commit_evidence(repo: RepoFacts, commit: str) -> dict:
    return {"type": "commit", "repo": repo.name, "commit": commit}


def declared_dependencies(repo: RepoFacts) -> list[str]:
    """Dependency names declared by the repository's manifests, sorted."""
    names: set[str] = set()
    for item in repo.manifests:
        path = item.path
        if path.endswith("package.json"):
            try:
                data = json.loads(item.text)
            except ValueError:
                continue
            for key in ("dependencies", "devDependencies"):
                block = data.get(key)
                if isinstance(block, dict):
                    names.update(str(name) for name in block)
        elif path.endswith("requirements.txt"):
            for line in item.lines:
                line = line.split("#", 1)[0].strip()
                if line and not line.startswith("-"):
                    names.add(re.split(r"[<>=!~\[]", line, 1)[0].strip())
        elif path.endswith("pyproject.toml"):
            match = re.search(r"(?ms)^\s*dependencies\s*=\s*\[(.*?)\]", item.text)
            if match is not None:
                for entry in re.findall(r"[\"']([^\"']+)[\"']", match.group(1)):
                    names.add(re.split(r"[<>=!~\s\[]", entry.strip(), 1)[0])
        elif path.endswith("pom.xml"):
            names.update(re.findall(r"<artifactId>([^<]+)</artifactId>", item.text))
        elif path.endswith("go.mod"):
            names.update(re.findall(r"(?m)^\s*(?:require\s+)?([a-z0-9.\-/]+\.[a-z]+/\S+)", item.text))
        elif path.endswith("Cargo.toml"):
            section = item.text.split("[dependencies]", 1)[-1]
            for line in section.split("[", 1)[0].splitlines():
                match = re.match(r"^([A-Za-z0-9_-]+)\s*=", line.strip())
                if match:
                    names.add(match.group(1))
        elif path.endswith("build.gradle") or path.endswith("build.gradle.kts"):
            names.update(re.findall(r"(?:implementation|api|testImplementation)\s*\(?['\"]([^'\"]+)['\"]", item.text))
    return sorted(name for name in names if name)


def _technology_in_claim(text: str) -> list[str]:
    lowered = text.lower()
    found: list[str] = []
    for tech in sorted(TECHNOLOGIES):
        forms = TECHNOLOGIES[tech]
        if any(form_in(form, lowered) for form in forms):
            found.append(tech)
    return found


def _tech_evidence(repo: RepoFacts, tech: str) -> list[dict]:
    hit = repo.code_index().find(TECHNOLOGIES[tech])
    if hit is not None:
        _kind, path, number = hit
        return [code_evidence(repo, path, number, number)]
    found, item, number = repo.has_any(TECHNOLOGIES[tech], kind=None)
    if found and item is not None:
        if item.kind == "doc":
            return []
        return [code_evidence(repo, item.path, number, number)]
    return []


def _technology_in_source(repo: RepoFacts, tech: str) -> bool:
    """Whether a parser (or unindexed file text) finds this technology in code.

    For indexed languages the symbol index decides: comments and string
    literals do not count. Manifest files count, because a declared dependency
    is real code evidence. Languages the index does not parse fall back to a
    plain text search of source files.
    """
    from .codeindex import INDEXED_LANGUAGES

    forms = TECHNOLOGIES[tech]
    if repo.code_index().find(forms) is not None:
        return True
    for item in repo.files:
        if item.kind == "manifest":
            if any(form_in(form, item.text.lower()) for form in forms):
                return True
            continue
        if item.kind not in ("source", "test"):
            continue
        if item.language in INDEXED_LANGUAGES:
            continue
        lowered = item.text.lower()
        if any(form_in(form, lowered) for form in forms):
            return True
    return False


def _not_started_line(repo: RepoFacts, tech: str) -> tuple[str, int, str] | None:
    """A documentation line that says the technology is not implemented yet.

    The phrase and the technology are often on different lines ("Things I want
    to add, none of them started yet:" then a checklist), so a claim-like
    heading makes the following lines count as not-implemented. An unchecked
    checkbox is itself evidence of "not done".
    """
    forms = TECHNOLOGIES[tech]
    for item in repo.docs:
        open_block = 0
        for number, line in enumerate(item.lines, 1):
            stripped = line.strip()
            if _NOT_STARTED.search(line):
                open_block = 14
            if open_block > 0 and re.match(r"^#+\s", stripped):
                open_block = 0
            if open_block > 0 or "[ ]" in line:
                lowered = line.lower()
                if any(form_in(form, lowered) for form in forms):
                    return item.path, number, normalize_ws(line)
            if open_block > 0:
                open_block -= 1
    return None


def _missing_manifest_evidence(repo: RepoFacts) -> list[dict]:
    manifests = repo.manifests
    if manifests:
        item = sorted(manifests, key=lambda entry: entry.path)[0]
        return [code_evidence(repo, item.path, 1, min(4, len(item.lines)))]
    source = sorted(repo.source_files, key=lambda entry: (-len(entry.lines), entry.path))
    if source:
        item = source[0]
        return [code_evidence(repo, item.path, 1, min(3, len(item.lines)))]
    return []


def _check_technologies(repo: RepoFacts, claim: Claim) -> list[Check]:
    checks: list[Check] = []
    for tech in _technology_in_claim(claim.text):
        negated = _technology_negated(claim.text, tech)
        real = _technology_in_source(repo, tech)
        label = "Uses %s" % tech
        if real and not negated:
            checks.append(
                Check("technology", label, VERIFIED, "%s occurs in source code or a manifest." % tech, _tech_evidence(repo, tech))
            )
            continue
        if real and negated:
            checks.append(
                Check(
                    "technology",
                    label,
                    CONTRADICTED,
                    "The claim says %s was not used, but it does occur in the code." % tech,
                    _tech_evidence(repo, tech),
                )
            )
            continue
        if negated and not real:
            checks.append(
                Check(
                    "technology",
                    label,
                    VERIFIED,
                    "The claim says %s was not used, and no source file or manifest uses it." % tech,
                    _missing_manifest_evidence(repo),
                )
            )
            continue
        stopped = _not_started_line(repo, tech)
        if stopped is not None:
            path, number, line = stopped
            checks.append(
                Check(
                    "technology",
                    label,
                    CONTRADICTED,
                    "The repository says %s is not implemented yet: %s" % (tech, line),
                    [code_evidence(repo, path, number, number)],
                )
            )
        else:
            checks.append(
                Check(
                    "technology",
                    label,
                    CONTRADICTED,
                    "%s is named in the resume but appears in no source file or dependency manifest." % tech,
                    _missing_manifest_evidence(repo),
                )
            )
    return checks


def _technology_negated(text: str, tech: str) -> bool:
    """Whether the claim says this technology was *not* used.

    A sentence-wide "no" is not enough: "using sqlite3, with no web framework"
    negates the framework, not SQLite. Negation must be tied to the technology
    by one of a few English patterns.
    """
    lowered = text.lower()
    for form in TECHNOLOGIES[tech]:
        needle = re.escape(form.lower())
        patterns = (
            r"\b(?:no|without|not|cannot|never|avoid(?:ed|ing)?)\s+(?:\w+\s+){0,2}%s" % needle,
            r"%s\b\s+(?:\w+\s+){0,4}(?:not\s+(?:used|allowed|included|required|present|available)|(?:was|were|could)\s+not|cannot)" % needle,
            r"instead of\s+(?:\w+\s+){0,2}%s" % needle,
            r"did not (?:use|need|add|include)\s+(?:\w+\s+){0,2}%s" % needle,
        )
        if any(re.search(pattern, lowered) for pattern in patterns):
            return True
    return False


_CONTEXT_LANGUAGES = {
    "go": (
        r"\b(?:in|using|with|via|built\s+in|written\s+in|written\s+with|implemented\s+in|plain)\s+go\b",
        r"\bgo\s+(?:language|service|server|program|module|backend|code)\b",
        r"\bgolang\b",
    ),
    "c": (
        r"\b(?:in|using|with|via|written\s+in|implemented\s+in|plain|ansi)\s+c\b(?!\+)",
        r"\bc\s*(?:99|11|17)\b",
        r"\bc\s+language\b",
    ),
    "r": (
        r"\b(?:in|using|with|via|written\s+in)\s+r\b(?!\w)",
        r"\br\s+(?:language|studio|shiny)\b",
    ),
    "swift": (
        r"\bswift\s*(?:ui|5|6)?\b(?=.*\b(?:app|ios|language|code|project)\b)",
    ),
}


def _languages_in_claim(text: str) -> list[str]:
    """Languages explicitly named in a claim, with C++ preferred over C.

    Short names that are also common English words (go, c, r) only count when
    the sentence uses them as a language, so "paise go to a roommate" is not a
    claim about Go.
    """
    lowered = text.lower()
    found: list[str] = []
    if any(form_in(form, lowered) for form in ("c++", "cpp")):
        found.append("cpp")
    for language in sorted(LANGUAGES):
        if language == "c" and "cpp" in found:
            continue
        if language == "cpp":
            continue
        if language in _CONTEXT_LANGUAGES:
            if any(re.search(pattern, lowered) for pattern in _CONTEXT_LANGUAGES[language]):
                found.append(language)
            continue
        if language == "bash":
            if form_in("bash", lowered) or form_in("shell script", lowered):
                found.append("bash")
            continue
        if any(form_in(form, lowered) for form in LANGUAGES[language]):
            found.append(language)
    return found


def _language_aliases(language: str) -> set[str]:
    if language in ("javascript", "typescript"):
        return {"javascript", "typescript"}
    if language in ("c", "cpp"):
        return {"c", "cpp"}
    if language == "bash":
        return {"bash", "shell"}
    if language == "csharp":
        return {"csharp"}
    return {language}


def _check_languages(repo: RepoFacts, claim: Claim) -> list[Check]:
    """D2: compare a named language with the repository's actual source stack."""
    if not repo.source_files:
        return []
    counts = repo.languages()
    checks: list[Check] = []
    markup = {"html": (".html", ".htm"), "css": (".css", ".scss", ".sass")}
    for language in _languages_in_claim(claim.text):
        aliases = _language_aliases(language)
        if language in markup:
            # Markup and style files are not in SOURCE_EXT, so a repository can
            # contain index.html or a stylesheet without them counting as source.
            matches = [
                item for item in repo.files if item.path.lower().endswith(markup[language])
            ]
        else:
            matches = [item for item in repo.source_files if item.language in aliases]
        label = "Uses %s" % language
        if matches:
            files = sorted(matches, key=lambda item: (-len(item.lines), item.path))
            checks.append(
                Check(
                    "stack",
                    label,
                    VERIFIED,
                    "%d file(s) use %s." % (len(matches), language),
                    [code_evidence(repo, files[0].path, 1, min(3, len(files[0].lines)))],
                )
            )
        else:
            stack = ", ".join("%s (%d lines)" % pair for pair in counts[:4])
            checks.append(
                Check(
                    "stack",
                    label,
                    CONTRADICTED,
                    "The claim names %s, but no source file in the repository is %s (the source stack is %s)."
                    % (language, language, stack),
                    _missing_manifest_evidence(repo),
                )
            )
    return checks


ITEM_KIND_LABELS = {
    "credential": "Claims a certification, licence or credential",
    "publication": "Claims a publication, paper or talk",
    "education": "Claims an educational qualification",
    "activity": "Claims a volunteer, leadership or extracurricular role",
    "contribution": "Claims an open-source contribution",
    "language": "Claims a spoken language",
    "coursework": "Claims coursework or training",
}
ITEM_KIND_DETAILS = {
    "credential": "A repository cannot hold or confirm a certification record, so it is recorded as unverifiable and asked about in the interview.",
    "publication": "A repository cannot confirm authorship or peer review of a publication, so it is recorded as unverifiable and asked about in the interview.",
    "education": "A repository cannot confirm a degree or enrolment, so it is recorded as unverifiable and asked about in the interview.",
    "activity": "A repository cannot confirm volunteering or leadership, so it is recorded as unverifiable and asked about in the interview.",
    "contribution": "A supplied repository does not prove contributions to external projects, so it is recorded as unverifiable and asked about in the interview.",
    "language": "A repository cannot confirm spoken-language ability, so it is recorded as unverifiable and asked about in the interview.",
    "coursework": "A repository cannot confirm coursework or training, so it is recorded as unverifiable and asked about in the interview.",
}


def _check_unverifiable_kinds(repo: RepoFacts, claim: Claim) -> list[Check]:
    """D1: name claims that code alone cannot confirm or refute."""
    kind = claim.kind
    if kind in ITEM_CLAIM_KINDS:
        evidence = [{"type": "resume", "quote": claim.quote}] if claim.quote else []
        return [
            Check(
                kind,
                ITEM_KIND_LABELS.get(kind, "Non-project resume item"),
                UNVERIFIABLE,
                ITEM_KIND_DETAILS.get(kind, "This item cannot be confirmed from code."),
                evidence,
            )
        ]
    if kind not in UNVERIFIABLE_KINDS:
        return []
    labels = {
        "usage": "Claims about real users or production use",
        "award": "Claims about an award or publication",
        "collaboration": "Claims about teamwork or another person's work",
        "deployment": "Claims about an external deployment or release",
        "metric": "Claims about a performance number",
    }
    details = {
        "usage": "The git tree contains no traffic or user data, so this claim cannot be confirmed from code.",
        "award": "The git tree contains no award or publication record, so this claim cannot be confirmed from code.",
        "collaboration": "The git tree does not show who contributed an idea; ownership is probed in the interview instead.",
        "deployment": "The git tree does not show a live deployment or store listing, so this claim cannot be confirmed from code.",
        "metric": "The git tree contains no reproducible benchmark result, so this performance claim cannot be confirmed from code.",
    }
    evidence = [{"type": "resume", "quote": claim.quote}] if claim.quote else []
    return [Check(kind, labels[kind], UNVERIFIABLE, details[kind], evidence)]


def _check_test_count(repo: RepoFacts, claim: Claim, build: BuildFacts | None = None) -> list[Check]:
    checks: list[Check] = []
    actual = repo.test_function_count()
    count, files = repo.tests()
    observed = build.test_count if build is not None else None
    build_quote = build.quote() if build is not None and observed is not None else None
    for match in _NUMBER_TESTS.finditer(claim.text):
        claimed = int(match.group(1))
        if claimed < 3:
            continue
        label = "Test count: %d claimed" % claimed
        if actual == 0 and observed is None:
            checks.append(
                Check(
                    "number",
                    label,
                    CONTRADICTED,
                    "The resume claims %d tests but no test function is present on main." % claimed,
                    _missing_manifest_evidence(repo),
                )
            )
            continue
        evidence = [code_evidence(repo, item.path, 1, min(3, len(item.lines))) for item in files[:2]]
        if build_quote is not None:
            evidence.append({"type": "build", "repo": repo.name, "quote": build_quote})
        # The captured run is the strongest evidence, when it exists.
        reference = observed if observed is not None else actual
        if claimed > reference * TEST_TOLERANCE + TEST_SLACK:
            what = (
                "the captured run reports %d test(s)" % observed
                if observed is not None
                else "main contains %d test function(s) across %d test file(s)" % (actual, len(files))
            )
            checks.append(
                Check(
                    "number",
                    label,
                    CONTRADICTED,
                    "The resume claims %d tests; %s." % (claimed, what),
                    evidence,
                )
            )
        elif reference >= claimed * 0.8:
            what = (
                "the captured run reports %d test(s)" % observed
                if observed is not None
                else "main contains %d test functions" % actual
            )
            checks.append(
                Check(
                    "number",
                    label,
                    VERIFIED,
                    "%s, which matches the claim of %d." % (what[:1].upper() + what[1:], claimed),
                    evidence,
                )
            )
        else:
            checks.append(
                Check(
                    "number",
                    label,
                    UNVERIFIABLE,
                    "The resume claims %d tests; %d were counted, which is close but not exact."
                    % (claimed, reference),
                    evidence,
                )
            )
    for match in _PERCENT.finditer(claim.text):
        value = int(match.group(1))
        if value <= 100 and "coverage" in claim.text.lower():
            checks.append(
                Check(
                    "number",
                    "Coverage: %d%% claimed" % value,
                    UNVERIFIABLE,
                    "Coverage cannot be measured from the git tree; %d test function(s) exist, but no coverage report is committed."
                    % actual,
                    [code_evidence(repo, item.path, 1, min(3, len(item.lines))) for item in files[:1]],
                )
            )
    return checks


def _check_no_libraries(repo: RepoFacts, claim: Claim) -> list[Check]:
    if _NEGATED_LIBRARY.search(claim.text) is None:
        return []
    deps = declared_dependencies(repo)
    heavies = [
        name
        for name in deps
        if re.search(r"flask|django|fastapi|express|spring|react|vue|angular|rails|laravel|hibernate|junit|pytest|jest|mocha|chai", name, re.IGNORECASE)
    ]
    if heavies:
        return [
            Check(
                "negation",
                "Claims no external libraries",
                CONTRADICTED,
                "The claim says no external libraries, but the manifest declares %s."
                % ", ".join(heavies[:4]),
                _missing_manifest_evidence(repo),
            )
        ]
    return [
        Check(
            "negation",
            "Claims no external libraries",
            VERIFIED,
            "No external framework or library is declared in the manifests (%d declared dependency/ies)."
            % len(deps),
            _missing_manifest_evidence(repo),
        )
    ]


def _check_terms(repo: RepoFacts, claim: Claim) -> Check:
    terms = content_terms(claim.text)
    source = repo.source_terms()
    if not terms:
        return Check("terms", "Distinctive terms", UNVERIFIABLE, "The claim has no distinctive term to look for.", [])
    hits = sorted(covered(terms, source))
    share = len(hits) / len(terms)
    evidence: list[dict] = []
    blocks = repo.find_term_lines(set(hits), limit=3)
    for path, start, end in blocks:
        evidence.append(code_evidence(repo, path, start, end))
    if share >= COVERAGE_VERIFIED and len(hits) >= MIN_TERM_HITS:
        return Check(
            "terms",
            "Distinctive terms",
            VERIFIED,
            "%d of %d distinctive terms occur in the code: %s."
            % (len(hits), len(terms), ", ".join(hits[:6])),
            evidence,
        )
    if hits and share >= 0.35:
        return Check(
            "terms",
            "Distinctive terms",
            UNVERIFIABLE,
            "Only %d of %d distinctive terms occur in the code (%s); the rest are not visible on main."
            % (len(hits), len(terms), ", ".join(hits[:5])),
            evidence,
        )
    return Check(
        "terms",
        "Distinctive terms",
        UNVERIFIABLE,
        "The claim's wording does not appear in the code: %d of %d distinctive terms matched."
        % (len(hits), len(terms)),
        evidence,
    )


def history_checks(repo: RepoFacts | None, candidate_name: str) -> list[Check]:
    """Project-level authorship signals. These are not claim verdicts: they say
    where ownership needs to be probed, not that a claim is false."""
    if repo is None or not repo.commits:
        return []
    checks: list[Check] = []
    share = repo.author_share(candidate_name)
    authors = repo.author_counts()
    if len(authors) > 1:
        checks.append(
            Check(
                "history",
                "Commit authorship",
                UNVERIFIABLE if share < 0.5 else VERIFIED,
                "The history has %d authors; the candidate's name is on %d%% of commits (%s)."
                % (len(authors), round(share * 100), ", ".join("%s: %d" % pair for pair in authors[:4])),
                [commit_evidence(repo, commit.sha) for commit in repo.commits[:3]],
            )
        )
    ratio = repo.bulk_ratio()
    if ratio >= 0.5 and repo.commit_count <= 6:
        largest = repo.largest_commit()
        checks.append(
            Check(
                "history",
                "Commit granularity",
                UNVERIFIABLE,
                "The largest commit adds %d of %d files, and the history has %d commits."
                % (largest.size if largest else 0, len(repo.files), repo.commit_count),
                [commit_evidence(repo, largest.sha)] if largest else [],
            )
        )
    return checks


_CLAIMS_PASSING = re.compile(
    r"\b(?:build\s+(?:passes|succeeds|works|is\s+green)"
    r"|builds?\s+(?:successfully|cleanly|without\s+errors)"
    r"|compiles?\s+(?:successfully|cleanly)"
    r"|all\s+(?:\d+\s+)?tests?\s+pass(?:es)?"
    r"|tests?\s+(?:all\s+)?pass(?:es|ing)?"
    r"|test\s+suite\s+pass(?:es)?)\b",
    re.IGNORECASE,
)
_CLAIM_ADMITS_FAILURE = re.compile(
    r"\b(?:does\s+not|doesn't|did\s+not|didn't|never|cannot|can't|failed|failing|broken)\b",
    re.IGNORECASE,
)
_CLAIMS_COVERAGE = re.compile(r"\bcoverage\b|\bcovered\b", re.IGNORECASE)


def _check_build(repo: RepoFacts, claim: Claim, build: BuildFacts | None) -> list[Check]:
    """The harness ran the repository. If that run failed, a claim that it works
    is contradicted by the run itself, not by a guess about the tree.

    Two kinds of claim are in scope. A claim that the build passes or the tests
    pass is falsified by a failed run. A coverage figure is falsified only when
    the build failed before any test executed, because a coverage number cannot
    exist if the suite never ran. A claim that tests *exist* ("wrote 9 unit
    tests") is not falsified by a failing run; that is the test-count check's
    job.
    """
    if build is None or not build.failed:
        return []
    asserts_success = _CLAIMS_PASSING.search(claim.text) is not None
    coverage_unmeasurable = (
        _CLAIMS_COVERAGE.search(claim.text) is not None and build.test_count is None
    )
    if not asserts_success and not coverage_unmeasurable:
        return []
    if _CLAIM_ADMITS_FAILURE.search(claim.text) is not None:
        return []
    quote = build.quote()
    if quote is None:
        return []
    if build.test_failed:
        detail = "The captured run reports %d failing test(s)" % build.test_failed
    elif build.build_exit_code not in (0, None):
        detail = "The build exited with code %d" % build.build_exit_code
    else:
        detail = "The run exited with code %d" % (build.run_exit_code or 0)
    if coverage_unmeasurable and not asserts_success:
        conclusion = "so the tests never ran and the coverage figure was never measured."
    else:
        conclusion = "so the repository does not build or pass its tests as claimed."
    return [
        Check(
            "build",
            "Build and run",
            CONTRADICTED,
            "%s, %s" % (detail, conclusion),
            [{"type": "build", "repo": repo.name, "quote": quote}],
        )
    ]


def verify_claim(
    repo: RepoFacts | None, claim: Claim, candidate_name: str, build: BuildFacts | None = None
) -> ClaimVerdict:
    if claim.kind in ITEM_CLAIM_KINDS:
        # A credential, publication, degree or activity is never a project
        # claim: code can neither confirm nor contradict it. It stays
        # unverifiable even if a repository happens to be attached.
        evidence = [{"type": "resume", "quote": claim.quote}] if claim.quote else []
        detail = ITEM_KIND_DETAILS.get(claim.kind, "This item cannot be confirmed from code.")
        check = Check(
            claim.kind,
            ITEM_KIND_LABELS.get(claim.kind, "Non-project resume item"),
            UNVERIFIABLE,
            detail,
            evidence,
        )
        return ClaimVerdict(
            claim=claim,
            status=UNVERIFIABLE,
            evidence=evidence,
            checks=[check],
            explanation=detail,
        )
    if repo is None:
        return ClaimVerdict(
            claim=claim,
            status=UNVERIFIABLE,
            evidence=[{"type": "resume", "quote": claim.quote}],
            checks=[],
            explanation="This project has no repository, so the claim cannot be checked against code.",
        )
    checks: list[Check] = []
    checks.extend(_check_technologies(repo, claim))
    checks.extend(_check_languages(repo, claim))
    checks.extend(_check_unverifiable_kinds(repo, claim))
    checks.extend(_check_test_count(repo, claim, build))
    checks.extend(_check_no_libraries(repo, claim))
    checks.extend(_check_build(repo, claim, build))
    checks.append(_check_terms(repo, claim))

    evidence: list[dict] = [{"type": "resume", "quote": claim.quote}]
    seen = set()
    for check in checks:
        for item in check.evidence:
            key = json.dumps(item, sort_keys=True)
            if key in seen:
                continue
            seen.add(key)
            evidence.append(item)

    contradicted = [check for check in checks if check.status == CONTRADICTED]
    verified = [check for check in checks if check.status == VERIFIED]
    if contradicted:
        status = CONTRADICTED
        explanation = " ".join(check.detail for check in contradicted[:2])
    elif verified:
        status = VERIFIED
        explanation = " ".join(check.detail for check in verified[:2])
    else:
        status = UNVERIFIABLE
        explanation = "No check could confirm or refute this claim from the code."

    return ClaimVerdict(claim=claim, status=status, evidence=evidence, checks=checks, explanation=explanation)


def verify_project(
    repo: RepoFacts | None, project, candidate_name: str, build: BuildFacts | None = None
) -> list[ClaimVerdict]:
    from .certificates import certify

    verdicts = [verify_claim(repo, claim, candidate_name, build) for claim in project.claims]
    # PCV: every verdict carries a proof or refutation certificate. This is
    # additive: the status, evidence, checks and explanation are unchanged.
    for verdict in verdicts:
        if verdict.certificate is None:
            verdict.certificate = certify(verdict)
    return verdicts
