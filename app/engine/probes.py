"""Probe generation: turn code facts into interview questions with rubrics.

A probe is a question plus the evidence it is based on plus the concepts a
good answer should contain. The question and the rubric are generated
together, from the same artifact, so grading never has to ask "what was the
candidate supposed to say?".
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from ..ingest.roles import RoleConfig
from . import metrics as metrics_mod
from .repo import CodeFile, RepoFacts
from .resume import Requirement, ResumeProject
from .util import STOPWORDS, content_terms, normalize_ws, stem, unique
from .verify import UNVERIFIABLE, code_evidence, commit_evidence, declared_dependencies

MECHANISM = ("step", "loop", "call", "function", "update", "check", "read", "write", "return", "store", "send", "parse")
REASONING = ("because", "reason", "chose", "trade", "instead", "faster", "slower", "memory", "simple", "cost", "alternative", "limit", "cheaper")
OWNERSHIP = ("wrote", "built", "first", "then", "start", "change", "add", "fix", "test", "refactor", "commit", "rewrite")
SCALING = ("break", "bottleneck", "scale", "memory", "cpu", "disk", "cache", "index", "lock", "queue", "batch", "limit", "slow", "grow")

# Job descriptions are mostly boilerplate. These words describe how a
# requirement is phrased, not what the project must do, so they are not
# evidence that a repository meets the requirement.
REQUIREMENT_WORDS = frozenset(
    """
    experience design check quality ability knowledge familiar familiarity understanding strong
    solid good excellent plus bonus nice must want wants wanted need needs required requirement
    requirements year years team teams product products software developer development engineer
    engineering system systems service services write writing build building maintain maintaining
    work working collaborate collaboration communication ownership own ensure ensuring include
    including example examples tool tools technology technologies project projects own yourself
    one least more able comfortable ease later
    """.split()
)

# Words that describe how a requirement or resume line is phrased rather than
# what a project or answer must show. They are dropped before stemmed so junk
# stems ("solid", "grasp", "acros", "s") never become rubric points.
_GENERIC_RUBRIC_WORDS = REQUIREMENT_WORDS | frozenset(
    """
    across along around behind below beneath beside beyond during through throughout
    within without toward towards upon per via etc eg ie vs also just really very
    thing things stuff lot lots kind kinds type types part parts way ways
    solid grasp clear comfort comfortable hands-on one more least able ease
    amd s t d ll ve re
    developed develop developing designed designing create created creating
    implemented implementing shipped shipping leverage leveraged using utilized
    orchestrated orchestrate simulating simulated validated validate auditing
    programming programm skill skills language languages
    """.split()
)

# Two-letter (or one-letter) technology names that must not be mistaken for
# noise by the minimum-length check in _ordered_terms.
_SHORT_TECH_WORDS = frozenset("go js ts ai ml ui ux db qa os ci cd c r".split())

# Extra words that are too generic to count as a description of what a project
# is or does (README prose filler, not requirement vocabulary).
_WHAT_NOISE_WORDS = _GENERIC_RUBRIC_WORDS | frozenset(
    """
    against submit submits compiles compile compil builds build repo project
    system systems data layer layers demo single began evolved understand
    subscriber subscribers node nodes record records reference results result
    code codes fast live real-time started start
    """.split()
)


def _ordered_terms(text: str, limit: int | None = None) -> list[str]:
    """Distinctive, stemmed terms in order of first appearance.

    Function words, job-description boilerplate and short filler are dropped
    before stemming; compounds such as ``z-score`` or ``rust-wasm`` and
    symbols such as ``c++`` or ``c#`` stay intact.
    """
    seen: set[str] = set()
    out: list[str] = []
    for raw in re.findall(r"[A-Za-z0-9_+#][A-Za-z0-9_+#.\-/]*", text or ""):
        word = raw.lower().strip(".-/")
        if not word or word in STOPWORDS or word in _GENERIC_RUBRIC_WORDS:
            continue
        alnum = re.sub(r"[^a-z0-9]", "", word)
        if alnum.isdigit():
            continue
        if len(alnum) < 3 and word not in _SHORT_TECH_WORDS and not any(mark in word for mark in "+#"):
            continue
        if "." in word:
            term = ".".join(stem(part) for part in word.split(".") if part)
        else:
            term = stem(word)
        if not term or term in seen or term in _GENERIC_RUBRIC_WORDS:
            continue
        seen.add(term)
        out.append(term)
        if limit is not None and len(out) >= limit:
            break
    return out


TOPICS = (
    ("persistence", re.compile(r"\b(?:fsync|flush|write[- ]ahead|\bwal\b|journal|checkpoint|recover|snapshot|commit)\b", re.IGNORECASE),
     "what happens to data that is being written when the process stops"),
    ("hashing", re.compile(r"\b(?:hash|bucket|probe|tombstone|load factor|collision)\b", re.IGNORECASE),
     "how lookups stay fast as the table fills up"),
    ("concurrency", re.compile(r"\b(?:mutex|lock|semaphore|thread|atomic|channel|goroutine|async|await|worker)\b", re.IGNORECASE),
     "what happens when two requests touch the same data at once"),
    ("networking", re.compile(r"\b(?:socket|listen|route|router|request|response|http|endpoint)\b", re.IGNORECASE),
     "how a request is routed and answered"),
    ("parsing", re.compile(r"\b(?:parse|token|lexer|split|csv|json|regex)\b", re.IGNORECASE),
     "how malformed input is detected and handled"),
    ("graphics", re.compile(r"\b(?:canvas|render|sprite|draw|animation|frame)\b", re.IGNORECASE),
     "how a frame is updated and drawn"),
    ("money", re.compile(r"\b(?:paise|cent|amount|balance|round|decimal)\b", re.IGNORECASE),
     "how rounding is handled so totals stay exact"),
    ("ordering", re.compile(r"\b(?:position|rank|sort|index|order)\b", re.IGNORECASE),
     "how the ordering stays consistent when an item moves"),
)

TOPIC_PHRASE = {
    "persistence": "durability and crash recovery",
    "hashing": "the hash table and its probe sequence",
    "concurrency": "concurrent access to shared state",
    "networking": "the request path",
    "parsing": "input parsing and bad input",
    "graphics": "the render loop",
    "money": "exact money arithmetic",
    "ordering": "the ordering scheme",
}


@dataclass
class Probe:
    key: str
    area: str
    level: int
    project: str
    question: str
    reason: str
    evidence: tuple[dict, ...]
    rubric: tuple[tuple[str, ...], ...]
    follow_up: str | None = None
    tags: tuple[str, ...] = ()
    asked: bool = False
    metrics: dict = field(default_factory=dict)

    def to_suggestion(self) -> dict:
        reply = {
            "question": self.question,
            "reason": self.reason,
            "area": self.area,
            "project": self.project,
        }
        if self.evidence:
            reply["evidence"] = list(self.evidence)
        if self.metrics:
            reply["metrics"] = self.metrics
        return reply


def _block(repo: RepoFacts, path: str, start: int = 1, end: int = 3) -> dict:
    return code_evidence(repo, path, start, end)


def _symbol_block(repo: RepoFacts, path: str, max_lines: int = 6) -> dict:
    """Anchor evidence to a real symbol definition span instead of blind lines 1..3."""
    item = repo.file(path)
    if item is None or not item.lines:
        return _block(repo, path, 1, 1)
    primary = repo.code_index().primary_symbol(path)
    if primary is not None and 1 <= primary.line <= len(item.lines):
        end = primary.end_line if primary.end_line >= primary.line else primary.line
        end = min(len(item.lines), primary.line + max_lines - 1, max(primary.line, end))
        return _block(repo, path, primary.line, end)
    return _block(repo, path, 1, min(3, len(item.lines)))


def _ident_frequency(file: CodeFile, repo: RepoFacts | None = None) -> list[tuple[int, str]]:
    """Distinctive identifiers from parsed code (comments/strings excluded when indexed)."""
    counts: dict[str, int] = {}
    if repo is not None:
        indexed = repo.code_index().file_identifiers.get(file.path)
        if indexed:
            counts = dict(indexed)
    if not counts:
        for match in re.findall(r"[A-Za-z_][A-Za-z0-9_]{3,}", file.text):
            counts[match] = counts.get(match, 0) + 1
    from .repo import COMMON_IDENTIFIERS

    ranked = [
        (count, name)
        for name, count in counts.items()
        if name.lower() not in COMMON_IDENTIFIERS and not name.isupper()
    ]
    ranked.sort(key=lambda pair: (-pair[0], pair[1]))
    return ranked


def _identifier_groups(file: CodeFile, limit: int = 4, repo: RepoFacts | None = None) -> tuple[tuple[str, ...], ...]:
    names = unique(name for _count, name in _ident_frequency(file, repo=repo))
    groups: list[tuple[str, ...]] = []
    for name in names[:limit]:
        stemmed = stem(name.lower())
        if stemmed != name.lower() and len(stemmed) >= 4:
            groups.append((name, stemmed))
        else:
            groups.append((name,))
    return tuple(groups)


def _frequent_terms(text: str, limit: int) -> list[str]:
    counts: dict[str, int] = {}
    for word in re.findall(r"[A-Za-z0-9_+#][A-Za-z0-9_+#.\-/]*", text):
        lowered = word.lower()
        if len(lowered) < 4 or lowered.isdigit():
            continue
        for term in content_terms(lowered):
            counts[term] = counts.get(term, 0) + 1
    ranked = sorted(counts.items(), key=lambda pair: (-pair[1], pair[0]))
    return [term for term, _count in ranked[:limit]]


_LANGUAGE_ALIASES = {
    "javascript": ("javascript", "js", "node"),
    "typescript": ("typescript", "ts"),
    "python": ("python",),
    "java": ("java",),
    "go": ("go", "golang"),
    "rust": ("rust",),
    "ruby": ("ruby",),
    "php": ("php",),
    "csharp": ("c#", "csharp", "c sharp"),
    "cpp": ("c++", "cpp"),
    "c": ("c",),
}


def _language_group(language: str) -> tuple[str, ...]:
    return _LANGUAGE_ALIASES.get(language.lower(), (language.lower(),))


_NON_PRODUCT_PATHS = re.compile(
    r"(?:^|/)(?:demo|demos|example|examples|sample|samples|bench|benchmark|fixture|fixtures|exception|exceptions)(?:/|\.|$)"
    r"|(?:^|/)(?:demo|example|sample|exception)[\w.-]*\.\w+$",
    re.IGNORECASE,
)


def _is_product_file(path: str) -> bool:
    return _NON_PRODUCT_PATHS.search(path) is None


def core_file(repo: RepoFacts, project_terms: set[str]) -> CodeFile | None:
    """The file a candidate should be able to explain: largest, claim-relevant."""
    candidates = [item for item in repo.source_files if item.kind == "source" and len(item.lines) >= 15]
    if not candidates:
        candidates = [item for item in repo.source_files if item.kind == "source"] or repo.source_files
    if not candidates:
        return None

    def score(item: CodeFile) -> tuple[int, int, str]:
        name_terms = content_terms(item.path.replace("/", " ").replace(".", " "))
        relevance = len(name_terms & project_terms)
        return (-relevance, -len(item.lines), item.path)

    return sorted(candidates, key=score)[0]


def _topic(repo: RepoFacts) -> tuple[str, re.Pattern[str], str, tuple[str, int, int]] | None:
    """The strongest topic that occurs in source files, not only in the docs.

    Counted per tag, so a game with one incidental "request" in a comment does
    not get a networking question. Ties keep the TOPICS order, which is stable.
    """
    best = None
    best_score = 0
    for tag, pattern, _label in TOPICS:
        lines = [row for row in repo.word_lines(pattern, limit=8, kinds=("source", "test")) if _is_product_file(row[0])][:1]
        if not lines:
            continue
        score = len([row for row in repo.word_lines(pattern, limit=40, kinds=("source", "test")) if _is_product_file(row[0])])
        if score > best_score:
            best_score = score
            path, number, _text = lines[0]
            end = min(number + 2, repo.line_count(path))
            best = (tag, pattern, TOPIC_PHRASE[tag], (path, number, max(number, end)))
    return best if best_score >= 3 else None


def _literal(repo: RepoFacts) -> tuple[str, int, str, str] | None:
    """A genuine module- or class-scoped numeric constant worth asking about.

    Reads structured constants from ``repo.code_index()`` instead of regexing
    raw lines, so local throwaway expressions (such as ``a = 1 / 0`` inside
    ``if __name__ == '__main__':``) can never become design trade-off probes.
    Requires a real design signal (config-like path, tuning name, ratio, or
    nearby rationale comment); otherwise returns ``None``.
    """
    candidates = []
    for const in repo.code_index().constants:
        if not _is_product_file(const.path):
            continue
        item = repo.file(const.path)
        if item is None or item.kind != "source":
            continue
        config_like = bool(re.search(r"config|constant|setting|tuning|params", const.path, re.IGNORECASE))
        context = " ".join(item.lines[max(0, const.line - 4) : const.line + 4]).lower()
        explained = const.has_comment or bool(
            re.search(r"\bwhy\b|\bbecause\b|\bso that\b|\btune|\btrade|\botherwise\b|\bworst case\b", context)
        )
        tuning = bool(
            re.search(
                r"^(?:MAX|MIN|STEP|TICK|RATE|SPEED|TIMEOUT|LIMIT|RETRY|CAP|SIZE|THRESHOLD|BATCH|WINDOW|TTL|PORT|POOL|BUFFER)",
                const.name,
                re.IGNORECASE,
            )
        )
        score = 0
        score += 3 if config_like else 0
        score += 2 if explained else 0
        score += 2 if const.is_ratio else 0
        score += 2 if tuning else 0
        score += 1 if const.name.isupper() else 0
        score += 1 if const.scope == "module" else 0
        if score < 2:
            continue
        candidates.append((-score, const.path, const.line, const.value, const.name))
    if not candidates:
        return None
    candidates.sort()
    _score, path, number, value, name = candidates[0]
    return path, number, value, name


def _readme_overview(lines: list[str], limit_lines: int = 24) -> str:
    """The intro paragraph of a README, stopping at the first section heading.

    Taking only the opening block keeps install commands, code fences and
    later implementation detail out of the level-1 "what is this" rubric.
    """
    out: list[str] = []
    seen_title = False
    for line in lines[:limit_lines]:
        stripped = line.strip()
        if stripped.startswith("```"):
            break
        if stripped.startswith("#"):
            if stripped.startswith("# ") and not seen_title and not out:
                seen_title = True
                out.append(line)
                continue
            break
        out.append(line)
    return " ".join(out)


def _what_domain_terms(project: ResumeProject, overview: str, language_terms: set[str]) -> list[str]:
    """Distinctive description terms for the level-1 "what does it do" rubric.

    Terms are ranked by how many independent sources mention them (descriptor,
    each resume claim, and the README intro, weighted double) so a project's
    central ideas beat incidental words. The project identifier and language
    are covered by their own rubric groups and are excluded here.
    """
    identifier = set(_ordered_terms(project.name, limit=1))
    scores: dict[str, int] = {}

    def add(text: str, weight: int) -> None:
        for term in _ordered_terms(text):
            if term in identifier or term in language_terms or term in _WHAT_NOISE_WORDS:
                continue
            if len(term) < 4:
                continue
            scores[term] = scores.get(term, 0) + weight

    add(project.descriptor or "", 1)
    for claim in project.claims:
        add(claim.text or claim.quote or "", 1)
    add(overview, 2)
    ranked = sorted(scores.items(), key=lambda pair: (-pair[1], -len(pair[0]), pair[0]))
    return [term for term, _score in ranked[:4]]


def build_probes(
    repo: RepoFacts,
    project: ResumeProject,
    requirements: list[Requirement],
    candidate_name: str,
    role: RoleConfig | None = None,
) -> list[Probe]:
    probes: list[Probe] = []
    terms = content_terms(project.text())
    core = core_file(repo, terms)
    languages = repo.languages()
    language_name = languages[0][0] if languages else "code"

    # 1. Level 1: what it does. The baseline every interview needs.
    readme = repo.readme
    if readme is not None:
        what_evidence = (_block(repo, readme.path, 1, min(6, len(readme.lines))),)
    elif core is not None:
        what_evidence = (_block(repo, core.path, 1, min(3, len(core.lines))),)
    else:
        what_evidence = ()
    overview = _readme_overview(readme.lines if readme is not None else [])
    if not overview and core is not None:
        overview = " ".join(core.lines[:8])
    language_terms = set(_language_group(language_name))
    # Level 1 asks for two things: what the project is (its identifier, and
    # distinctive things it does) and what it was built with (the language).
    # Each group is one idea; synonyms inside a group count once. Duplicated
    # single-word groups used to double-count the project name and let a bare
    # restatement pass, so identifier, language and domain terms are disjoint.
    identifier = _ordered_terms(project.name, limit=1) or [project.name.lower()]
    what_groups: list[tuple[str, ...]] = [
        tuple(identifier),
        _language_group(language_name),
        *((term,) for term in _what_domain_terms(project, overview, language_terms)),
    ]
    probes.append(
        Probe(
            key="what",
            area="understanding",
            level=1,
            project=project.name,
            question="In a few sentences, what does %s do, and what did you build it with?" % project.name,
            reason="Level 1 of the skill scale: describe what the project does. This is the baseline every later answer is compared with.",
            evidence=what_evidence,
            rubric=tuple(what_groups[:6]),
            follow_up="Name one thing a user can do with it that the code makes possible.",
            tags=("what",),
        )
    )

    # 2. Level 2: how it works, anchored to one concrete file.
    if core is not None:
        probes.append(
            Probe(
                key="how",
                area="understanding",
                level=2,
                project=project.name,
                question="Walk me through what happens inside %s, from the input it receives to the output it produces." % core.path,
                reason="Level 2 of the skill scale: explain how the cited file works. It is the largest claim-relevant source file.",
                evidence=(_symbol_block(repo, core.path),),
                rubric=(*_identifier_groups(core, repo=repo), MECHANISM),
                follow_up="Which function in that file is called first, and which one decides the result?",
                tags=("how",),
            )
        )

    # 3. Level 3: why a specific decision was made.
    if core is not None:
        literal = _literal(repo)
        if literal is not None:
            literal_path, number, value, const_name = literal
            literal_file = repo.file(literal_path) or core
            literal_groups = ((const_name,), *_identifier_groups(literal_file, 2, repo=repo))
            probes.append(
                Probe(
                    key="why_literal",
                    area="design_reasoning",
                    level=3,
                    project=project.name,
                    question="In %s, line %d uses the value %s. Why that value, and what would change if it were halved?"
                    % (literal_path, number, value),
                    reason="Level 3 of the skill scale: a trade-off with a concrete alternative. The value is cited from the code.",
                    evidence=(_block(repo, literal_path, number, number),),
                    rubric=(*literal_groups, REASONING),
                    follow_up="What would you need to measure to know that value is right?",
                    tags=("why", "literal"),
                )
            )
        topic = _topic(repo)
        if topic is not None:
            tag, _pattern, phrase, (path, start, end) = topic
            topic_file = repo.file(path) or core
            probes.append(
                Probe(
                    key="why_topic_%s" % tag,
                    area="design_reasoning",
                    level=3,
                    project=project.name,
                    question="You built %s around %s. Why this approach rather than the simpler alternative, and what did it cost you?"
                    % (project.name, phrase),
                    reason="Level 3 of the skill scale: the design decision behind a concrete part of the code.",
                    evidence=(_block(repo, path, start, end),),
                    rubric=(*_identifier_groups(topic_file, 3, repo=repo), REASONING),
                    follow_up="What is the weakest part of that design today?",
                    tags=("why", "topic", tag),
                )
            )

    # 4. Level 4: extend or adapt under a new constraint.
    if core is not None:
        constraint = _constraint(repo, role, terms)
        probes.append(
            Probe(
                key="adapt",
                area="design_reasoning",
                level=4,
                project=project.name,
                question="Suppose %s. What breaks first in %s, and what would you change?" % (constraint, project.name),
                reason="Level 4 of the skill scale: extend the project under a constraint it was not built for.",
                evidence=(_symbol_block(repo, core.path),),
                rubric=(*_identifier_groups(core, 3, repo=repo), SCALING),
                follow_up="Which change would you make first, and how would you know it helped?",
                tags=("adapt",),
            )
        )

    # 5. Ownership: history shape. Cite the commits, ask what only an author knows.
    largest = repo.largest_commit()
    authors = repo.author_counts()
    share = repo.author_share(candidate_name)
    if largest is not None:
        if len(authors) > 1 and share < 0.6:
            detail = "The history has %d authors, and your name is on %d%% of the commits. Which files did you write yourself, and how did you divide the work?" % (
                len(authors),
                round(share * 100),
            )
            reason = "Ownership: the repository is shared, so the candidate's own contribution has to be stated."
            evidence = tuple(commit_evidence(repo, commit.sha) for commit in _commits_by(repo, candidate_name)[:3])
        elif largest.size >= max(5, int(len(repo.files) * 0.5)) and repo.commit_count <= 6:
            detail = "The largest commit adds %d files in one go. What did you build first, and what did you change before that commit?" % largest.size
            reason = "Ownership: a single bulk commit means the history cannot show the order of work, so the candidate must."
            evidence = (commit_evidence(repo, largest.sha),)
        else:
            detail = "The history has %d commits over %s to %s. Which part took the longest, and what did the first commits get wrong?" % (
                repo.commit_count,
                repo.first_commit().date if repo.first_commit() else "?",
                repo.latest_commit().date if repo.latest_commit() else "?",
            )
            reason = "Ownership: an author can describe where the time went and what changed after the first attempt."
            evidence = (commit_evidence(repo, repo.commits[0].sha),) if repo.commits else ()
        probes.append(
            Probe(
                key="ownership_history",
                area="ownership",
                level=3,
                project=project.name,
                question=detail,
                reason=reason,
                evidence=evidence,
                rubric=(*(_identifier_groups(core, 3) if core is not None else ()), OWNERSHIP),
                follow_up="Name a file you changed more than once, and say what changed.",
                tags=("ownership", "history"),
            )
        )

    # 6. Tests: what one test protects, tied to a named test file.
    count, files = repo.tests()
    if files:
        test_file = sorted(files, key=lambda item: (-len(item.lines), item.path))[0]
        groups = _identifier_groups(test_file, 3)
        probes.append(
            Probe(
                key="tests",
                area="understanding",
                level=2,
                project=project.name,
                question="Pick one test in %s. What behaviour does it protect, and what change to the code would make it fail?" % test_file.path,
                reason="Understanding: tests state behaviour. The cited file is the largest test file in the repository.",
                evidence=(_block(repo, test_file.path, 1, min(3, len(test_file.lines))),),
                rubric=(*groups, ("fail", "break", "assert", "expect", "error")),
                follow_up="Which behaviour in this project has no test at all?",
                tags=("tests",),
            )
        )

    # 7. Job fit: one probe per requirement that this repository can evidence.
    for index, requirement in enumerate(requirements):
        matched = _requirement_match(repo, requirement, role)
        if matched is None:
            continue
        path, start, end = matched
        probes.append(
            Probe(
                key="job_%d" % index,
                area="job_fit",
                level=3,
                project=project.name,
                question="The job asks for %s. Which part of %s shows that, and why is it built that way?"
                % (_requirement_phrase(requirement.text), project.name),
                reason="Job fit: the requirement is matched to a concrete part of the candidate's own code.",
                evidence=(_block(repo, path, start, end),),
                rubric=_requirement_rubric(requirement, role),
                follow_up="Where does that part of the code stop being enough for the job's requirement?",
                tags=("job_fit",),
            )
        )

    # 8. Deeper probes from deterministic repository metrics. They are appended
    # after the core narrative and fill only the slots the planner has left.
    if core is not None:
        probes.extend(_metric_probes(repo, project, core))
        trace = _trace_probe(repo, project, core)
        if trace is not None:
            probes.append(trace)
        numeric = _numeric_probe(repo, project, core)
        if numeric is not None:
            probes.append(numeric)

    return probes


def _metric_probes(repo: RepoFacts, project: ResumeProject, core: CodeFile) -> list[Probe]:
    """One probe per repository metric that has a concrete value to ask about."""
    data = metrics_mod.repo_metrics(repo)
    base_ids = _identifier_groups(core, 3)
    probes: list[Probe] = []
    shape = data["commit_shape"]
    largest = repo.largest_commit()
    if shape["commits"] and largest is not None:
        if shape["bulk_share"] >= 0.5 and shape["commits"] <= 6:
            question = (
                "The history has %d commit(s), and the largest adds %d of the repository's files in one go. "
                "What did you build first, and how did you plan that change before committing it?"
            ) % (shape["commits"], shape["max_files"])
        else:
            question = (
                "The history has %d commit(s), averaging %.1f file(s) per commit, with a largest change of %d file(s). "
                "Which change was hardest to split into smaller commits, and why?"
            ) % (shape["commits"], shape["mean_files"], shape["max_files"])
        probes.append(
            Probe(
                key="metric_commit_shape",
                area="ownership",
                level=3,
                project=project.name,
                question=question,
                reason=(
                    "Repository metric (commit shape): %d commit(s), %.2f files per commit on average, "
                    "largest change %d file(s) (%.0f%% of files)."
                    % (shape["commits"], shape["mean_files"], shape["max_files"], shape["bulk_share"] * 100)
                ),
                evidence=(commit_evidence(repo, largest.sha),),
                rubric=(("commit", "commits", "split", "plan"), ("first", "because", "reason", "why"), *base_ids),
                follow_up="Which commit would you squash, and which one would you keep separate?",
                tags=("metric", "commit_shape"),
                metrics={"commit_shape": shape},
            )
        )

    rework = data["rework"]
    hotspot = rework.get("top_source_file") or ""
    hotspot_changes = rework.get("top_source_changes", 0) if hotspot else 0
    if not hotspot and rework["top_file"] and rework["top_changes"] >= 2:
        hotspot, hotspot_changes = rework["top_file"], rework["top_changes"]
    if hotspot and hotspot_changes >= 2:
        target = repo.file(hotspot)
        evidence = ()
        if target is not None:
            evidence = (_block(repo, target.path, 1, min(3, len(target.lines))),)
        else:
            for commit in repo.commits:
                if hotspot in commit.files:
                    evidence = (commit_evidence(repo, commit.sha),)
                    break
        if evidence:
            ids = _identifier_groups(target, 3) if target is not None else base_ids
            probes.append(
                Probe(
                    key="metric_rework",
                    area="design_reasoning",
                    level=3,
                    project=project.name,
                    question=(
                        "%s changed in %d commit(s), the most of any file. What kept changing there, "
                        "and which change settled the design?"
                    )
                    % (_short_path(hotspot), hotspot_changes),
                    reason=(
                        "Repository metric (rework): %d file(s) changed three or more times; %s has %d change(s)."
                        % (rework["repeated_files"], _short_path(hotspot), hotspot_changes)
                    ),
                    evidence=evidence,
                    rubric=(("changed", "change", "commit", "rewrote"), REASONING, *ids),
                    follow_up="Which of those changes was a fix, and which was a redesign?",
                    tags=("metric", "rework"),
                    metrics={"rework": dict(rework, top_file=hotspot, top_changes=hotspot_changes)},
                )
            )

    bus = data["bus_factor"]
    if shape["commits"]:
        top_commit = None
        for commit in repo.commits:
            if bus["top_author"] and commit.author == bus["top_author"]:
                top_commit = commit
                break
        top_commit = top_commit or repo.commits[0]
        if bus["authors"] > 1:
            question = (
                "The history has %d authors, and %s wrote %d%% of the commits (bus factor %d). "
                "If that author left, which file would block the project first, and why?"
            ) % (bus["authors"], bus["top_author"], round(bus["top_author_share"] * 100), bus["bus_factor"])
        else:
            question = (
                "One author wrote all %d commits. Which file would a new contributor break first, and why?"
                % shape["commits"]
            )
        probes.append(
            Probe(
                key="metric_bus_factor",
                area="design_reasoning",
                level=3,
                project=project.name,
                question=question,
                reason=(
                    "Repository metric (bus factor): %d author(s); the top author has %d%% of commits."
                    % (bus["authors"], round(bus["top_author_share"] * 100))
                ),
                evidence=(commit_evidence(repo, top_commit.sha),),
                rubric=(("first", "break", "block", "why"), REASONING, *base_ids),
                follow_up="What one document or test would reduce that risk most?",
                tags=("metric", "bus_factor"),
                metrics={"bus_factor": bus},
            )
        )

    tests = data["tests"]
    target_path = tests["untested_file"] or core.path
    target = repo.file(target_path)
    if target is not None and tests["source_files"]:
        if tests["test_lines"]:
            question = (
                "The repository has %d source line(s) and %d test line(s). Which source file has no matching test, "
                "and what bug would slip through it?"
            ) % (tests["source_lines"], tests["test_lines"])
        else:
            question = (
                "The repository has %d source line(s) and no test lines. Which file is riskiest to change, "
                "and what would you test first?"
            ) % tests["source_lines"]
        probes.append(
            Probe(
                key="metric_untested",
                area="understanding",
                level=3,
                project=project.name,
                question=question,
                reason=(
                    "Repository metric (tests): %d source line(s), %d test line(s), %d untested source file(s); "
                    "%s has no matching test."
                    % (
                        tests["source_lines"],
                        tests["test_lines"],
                        tests["untested_count"],
                        _short_path(target.path),
                    )
                ),
                evidence=(_block(repo, target.path, 1, min(3, len(target.lines))),),
                rubric=(("test", "tests", "cover", "coverage"), ("fail", "bug", "break", "risk"), *_identifier_groups(target, 2)),
                follow_up="Which test would catch the most serious of those bugs?",
                tags=("metric", "untested"),
                metrics={"tests": tests},
            )
        )

    deps = data["dependencies"]
    if deps["count"] and deps["names"]:
        dep = deps["names"][0]
        location = metrics_mod.manifest_line(repo, dep)
        evidence = ()
        if location is not None:
            evidence = (_block(repo, location[0], location[1], location[2]),)
        elif repo.manifests:
            item = sorted(repo.manifests, key=lambda entry: entry.path)[0]
            evidence = (_block(repo, item.path, 1, min(3, len(item.lines))),)
        if evidence:
            probes.append(
                Probe(
                    key="metric_dependencies",
                    area="design_reasoning",
                    level=3,
                    project=project.name,
                    question=(
                        "The project declares %d external dependenc(ies), including %s. "
                        "Why %s rather than the standard library, and what would replacing it cost?"
                    )
                    % (deps["count"], dep, dep),
                    reason="Repository metric (dependencies): %d declared dependenc(ies) in the manifests." % deps["count"],
                    evidence=evidence,
                    rubric=((dep.lower(),), ("because", "why", "reason", "instead"), ("cost", "replace", "remove", "trade", "library", "package")),
                    follow_up="Which dependency would you remove first if you had to?",
                    tags=("metric", "dependencies"),
                    metrics={"dependencies": deps},
                )
            )
    elif repo.manifests:
        item = sorted(repo.manifests, key=lambda entry: entry.path)[0]
        probes.append(
            Probe(
                key="metric_dependencies",
                area="design_reasoning",
                level=3,
                project=project.name,
                question="The manifests declare no external dependencies. Why keep it standard-library only, and what did that cost?",
                reason="Repository metric (dependencies): the manifests declare zero external dependenc(ies).",
                evidence=(_block(repo, item.path, 1, min(3, len(item.lines))),),
                rubric=(("because", "why", "reason"), ("cost", "trade", "library", "package", "standard")),
                follow_up="Which part would be easier with a library, and which part is better without one?",
                tags=("metric", "dependencies"),
                metrics={"dependencies": deps},
            )
        )

    smells = data["smells"]
    first = smells.get("first") or {}
    if smells["todo"] or smells["debug"] or smells["long_lines"]:
        evidence = ()
        target = repo.file(first.get("path", "")) if first.get("path") else None
        if target is not None and first.get("line", 0) >= 1:
            line = min(first["line"], len(target.lines))
            evidence = (_block(repo, target.path, line, line),)
        if not evidence:
            evidence = (_block(repo, core.path, 1, min(3, len(core.lines))),)
        probes.append(
            Probe(
                key="metric_smells",
                area="design_reasoning",
                level=3,
                project=project.name,
                question=(
                    "The source has %d TODO/FIXME marker(s), %d debug statement(s) and %d line(s) over 120 characters. "
                    "Which of these is real debt for %s, and what would you fix first?"
                )
                % (smells["todo"], smells["debug"], smells["long_lines"], project.name),
                reason=(
                    "Repository metric (code smells): %d TODO/FIXME, %d debug statement(s), %d long line(s)."
                    % (smells["todo"], smells["debug"], smells["long_lines"])
                ),
                evidence=evidence,
                rubric=(("fix", "refactor", "remove", "clean"), ("debt", "todo", "because", "why"), *base_ids),
                follow_up="Which smell would hurt a new contributor most?",
                tags=("metric", "smells"),
                metrics={"smells": smells},
            )
        )
    return probes


def _short_path(path: str, limit: int = 72) -> str:
    cleaned = normalize_ws(path or "")
    if len(cleaned) <= limit:
        return cleaned
    return "..." + cleaned[-(limit - 3) :]


def _trace_probe(repo: RepoFacts, project: ResumeProject, core: CodeFile) -> Probe | None:
    """A trace question from the deterministic code index."""
    index = repo.code_index()
    symbols = sorted(
        (
            symbol
            for symbol in index.symbols
            if symbol.path == core.path and symbol.kind in ("function", "method")
        ),
        key=lambda symbol: (symbol.line, symbol.name),
    )
    if not symbols:
        return None
    entry = symbols[0]
    callee = None
    end_line = core.lines.__len__()
    for other in symbols:
        if other.line > entry.line:
            end_line = other.line - 1
            break
    region = "\n".join(core.lines[entry.line - 1 : end_line])
    for other in symbols:
        if other.line == entry.line:
            continue
        if re.search(r"\b%s\s*\(" % re.escape(other.name), region):
            callee = other
            break
    if callee is not None:
        question = (
            "In %s, %s (line %d) calls %s (line %d). Trace what passes between them, "
            "and what the caller does with the result."
        ) % (_short_path(core.path), entry.name, entry.line, callee.name, callee.line)
        metrics = {"trace": {"file": core.path, "from": entry.name, "to": callee.name, "line": entry.line}}
        rubric = ((entry.name,), (callee.name,), MECHANISM)
    else:
        question = (
            "In %s, starting at %s (line %d), trace what input it receives and how it builds its return value."
        ) % (_short_path(core.path), entry.name, entry.line)
        metrics = {"trace": {"file": core.path, "from": entry.name, "to": "", "line": entry.line}}
        rubric = ((entry.name,), MECHANISM, *_identifier_groups(core, 2))
    return Probe(
        key="trace",
        area="understanding",
        level=3,
        project=project.name,
        question=question,
        reason="Code index: %s starts at line %d in %s; trace questions check whether the candidate can follow one call path."
        % (entry.name, entry.line, _short_path(core.path)),
        evidence=(_block(repo, core.path, entry.line, min(entry.line + 2, len(core.lines))),),
        rubric=rubric,
        follow_up="What would change in that path if the input were empty?",
        tags=("trace",),
        metrics=metrics,
    )


def _numeric_probe(repo: RepoFacts, project: ResumeProject, core: CodeFile) -> Probe | None:
    """A reasoning question grounded in a repository metric, with the metric stored on the probe."""
    data = metrics_mod.repo_metrics(repo)
    tests = data["tests"]
    if tests["test_functions"]:
        count = tests["test_functions"]
        _files_count, test_files = repo.tests()
        largest = sorted(test_files, key=lambda item: (-len(item.lines), item.path))[0]
        return Probe(
            key="numeric",
            area="understanding",
            level=2,
            project=project.name,
            question=(
                "In %s, %d test functions cover the project, with the largest set in %s. "
                "Which behaviour would fail first if the main module changed, and why?"
            )
            % (project.name, count, _short_path(largest.path)),
            reason=(
                "Reasoning question grounded in the test files on main: the exact test-function "
                "count is %d and the largest test file is %s." % (count, _short_path(largest.path))
            ),
            evidence=(_block(repo, largest.path, 1, min(3, len(largest.lines))),),
            rubric=((str(count),), ("test", "tests", "suite"), *_identifier_groups(largest, 2)),
            follow_up="Which test function would fail first if the main module changed?",
            tags=("numeric",),
            metrics={"numeric": {"fact": "test_functions", "value": count}},
        )
    if data["commit_shape"]["commits"]:
        count = data["commit_shape"]["commits"]
        commit = repo.commits[0]
        latest_path = _short_path(sorted(commit.files)[0]) if commit.files else _short_path(core.path)
        return Probe(
            key="numeric",
            area="understanding",
            level=2,
            project=project.name,
            question=(
                "In %s, the branch records %d commits including the latest change touching %s. "
                "Which change mattered most to the design, and how do you know?"
            )
            % (project.name, count, latest_path),
            reason=(
                "Reasoning question from git log on main: the exact commit count is %d; "
                "the candidate explains which change mattered and why." % count
            ),
            evidence=(commit_evidence(repo, commit.sha),),
            rubric=((str(count),), ("commit", "commits", "latest", "change"), *_identifier_groups(core, 2)),
            follow_up="Which change was the hardest to get right, and why?",
            tags=("numeric",),
            metrics={"numeric": {"fact": "commits", "value": count}},
        )
    return None


def build_cross_project_probe(
    primary_repo: RepoFacts,
    primary_project: ResumeProject,
    secondary_repo: RepoFacts,
    secondary_project: ResumeProject,
) -> Probe | None:
    """One probe that connects two projects by a shared dependency or language."""
    deps = set(declared_dependencies(primary_repo)) & set(declared_dependencies(secondary_repo))
    shared = sorted(deps)
    kind = "dependency"
    evidence: list[dict] = []
    if shared:
        topic = shared[0]
        for repo in (primary_repo, secondary_repo):
            location = metrics_mod.manifest_line(repo, topic)
            if location is not None:
                evidence.append(_block(repo, location[0], location[1], location[2]))
            elif repo.manifests:
                item = sorted(repo.manifests, key=lambda entry: entry.path)[0]
                evidence.append(_block(repo, item.path, 1, min(3, len(item.lines))))
    else:
        kind = "language"
        langs = {name.lower() for name, _lines in primary_repo.languages()} & {
            name.lower() for name, _lines in secondary_repo.languages()
        }
        topic = sorted(langs)[0] if langs else ""
        if topic:
            for repo in (primary_repo, secondary_repo):
                candidates = [item for item in repo.source_files if item.language.lower() == topic]
                if candidates:
                    item = sorted(candidates, key=lambda entry: (-len(entry.lines), entry.path))[0]
                    evidence.append(_block(repo, item.path, 1, min(3, len(item.lines))))
    primary_name = _short_name(primary_project.name)
    secondary_name = _short_name(secondary_project.name)
    primary_core = core_file(primary_repo, content_terms(primary_project.text()))
    secondary_core = core_file(secondary_repo, content_terms(secondary_project.text()))
    if len(evidence) < 2:
        # No shared dependency or language: still compare the two projects by
        # their largest source files, without claiming a shared technology.
        kind = "portfolio"
        topic = ""
        evidence = []
        for repo, core in ((primary_repo, primary_core), (secondary_repo, secondary_core)):
            if core is None:
                sources = sorted(repo.source_files, key=lambda entry: (-len(entry.lines), entry.path))
                core = sources[0] if sources else None
            if core is not None:
                evidence.append(_block(repo, core.path, 1, min(3, len(core.lines))))
        if len(evidence) < 2:
            return None
    ids: list[tuple[str, ...]] = []
    if primary_core is not None:
        ids.extend(_identifier_groups(primary_core, 2))
    if secondary_core is not None:
        ids.extend(_identifier_groups(secondary_core, 2))
    groups: list[tuple[str, ...]] = []
    if topic:
        groups.append((topic.lower(),))
    groups.extend([("because", "different", "changed", "carried"), *ids])
    if topic:
        question = (
            "Both %s and %s use %s. What did you carry from %s into %s, "
            "and what did you change because the second project needed something different?"
        ) % (primary_name, secondary_name, topic, primary_name, secondary_name)
        reason = "Cross-project design: both repositories share the %s %s." % (kind, topic)
    else:
        question = (
            "You built both %s and %s. Which design choice from %s did you reuse in %s, "
            "and which one did you reject after seeing the result?"
        ) % (primary_name, secondary_name, primary_name, secondary_name)
        reason = "Cross-project design: the two repositories have no shared dependency or language, so the question compares the design choices across them."
    return Probe(
        key="cross",
        area="design_reasoning",
        level=4,
        project=primary_project.name,
        question=question,
        reason=reason,
        evidence=tuple(evidence[:2]),
        rubric=tuple(groups),
        follow_up="Which part of the design is better in the older project, and why?",
        tags=("cross_project", kind),
        metrics={"cross": {"shared": topic, "kind": kind, "primary": primary_repo.name, "secondary": secondary_repo.name}},
    )


def _short_name(name: str, limit: int = 32) -> str:
    cleaned = normalize_ws(name)
    if len(cleaned) <= limit:
        return cleaned
    return cleaned[: limit - 3].rstrip() + "..."


def build_unverified_probes(
    project: ResumeProject,
    verdicts: list,
    role: RoleConfig | None = None,
    limit: int = 2,
) -> list[Probe]:
    """Probes for claims that the code could not confirm, built from the claim text."""
    probes: list[Probe] = []
    for index, verdict in enumerate(verdicts):
        if len(probes) >= limit:
            break
        if getattr(verdict, "status", "") != UNVERIFIABLE:
            continue
        claim = getattr(verdict, "claim", None)
        quote = normalize_ws(getattr(claim, "quote", "") or "")
        text = normalize_ws(getattr(claim, "text", "") or "")
        if not quote or len(text.split()) < 3:
            continue
        shown = quote if len(quote) <= 120 else quote[:117].rstrip() + "..."
        groups: list[tuple[str, ...]] = [(term,) for term in sorted(content_terms(text))[:4]]
        groups.append(OWNERSHIP)
        if role is not None:
            groups.extend(list(role.rubric("ownership"))[:2])
        if not groups:
            groups.append(("wrote", "built", "changed", "first"))
        probes.append(
            Probe(
                key="claim_unverified_%d" % index,
                area="ownership",
                level=3,
                project=project.name,
                question=(
                    'Your resume says: "%s". The code does not confirm that. '
                    "Which file or commit shows it, and what was your part?"
                )
                % shown,
                reason=(
                    "Unverified claim: no file, dependency or test on main confirms it, so the interview "
                    "asks for the missing artefact."
                ),
                evidence=({"type": "resume", "quote": quote},),
                rubric=tuple(groups[:8]),
                follow_up="Which commit would show that work, and what did it change?",
                tags=("unverified_claim",),
                metrics={"claim": {"status": UNVERIFIABLE, "terms": sorted(content_terms(text))[:6]}},
            )
        )
    return probes


def _requirement_rubric(requirement: Requirement, role: RoleConfig | None) -> tuple[tuple[str, ...], ...]:
    """Rubric points for one job requirement: its own distinctive terms plus
    the role ontology's synonyms for concepts the requirement really names.

    Boilerplate such as "solid", "grasp" or "one" is dropped, and concept
    synonyms are added only when the requirement matches at least two surface
    forms of the concept (or names the concept itself). A phrase that merely
    brushes an unrelated concept ("end-to-end" touching testing) does not
    dilute the rubric.
    """
    groups: list[tuple[str, ...]] = [(term,) for term in _ordered_terms(requirement.text)]
    if not groups:
        # Every word was boilerplate ("Strong communication skills"): fall
        # back to the content words so the requirement is still answerable.
        fallback = sorted(content_terms(requirement.text) - _GENERIC_RUBRIC_WORDS)
        groups = [(term,) for term in fallback[:4]]
    if role is not None:
        lowered = requirement.text.lower()
        for concept in role.concept_for(requirement.text):
            forms = role.expand((concept,))
            if not forms:
                continue
            label = concept.replace("_", " ")
            hits = {
                form.lower()
                for form in forms
                if len(form) >= 2 and re.search(r"(?<![a-z0-9])%s(?![a-z0-9])" % re.escape(form.lower()), lowered)
            }
            if label in lowered or len(hits) >= 2:
                groups.append(forms)
    out: list[tuple[str, ...]] = []
    seen: set[str] = set()
    for group in groups:
        if not group or group[0] in seen:
            continue
        seen.add(group[0])
        out.append(group)
        if len(out) >= 8:
            break
    return tuple(out)


def build_jd_probes(
    requirements: list[Requirement],
    role: RoleConfig | None = None,
) -> list[Probe]:
    """One question per job-description requirement, with no repository anchor.

    These replace stored per-role questions: the job description is the
    company's own definition of the role, so the questions follow its
    requirement lines. Each probe uses ``jd_<index>`` so the planner can skip a
    requirement already asked as a repository job-fit probe. They cite the
    requirement quote as evidence, use `Job description` as the project label
    and stay out of project verdicts and project notes.
    """
    probes: list[Probe] = []
    for index, requirement in enumerate(requirements):
        text = normalize_ws(requirement.text)
        if not text or _NON_CODE_REQUIREMENT.match(text):
            continue
        phrase = _requirement_phrase(text)
        if not phrase:
            continue
        rubric = _requirement_rubric(requirement, role)
        if not rubric:
            continue
        probes.append(
            Probe(
                key="jd_%d" % index,
                area="job_fit",
                level=2,
                project="Job description",
                question=(
                    "The job asks for %s. Describe a project or task where you did that, and what your own part was."
                    % phrase
                ),
                reason=(
                    "Job fit: this question comes directly from the job description, so it matches this "
                    "company's definition of the role."
                ),
                evidence=({"type": "job_description", "quote": requirement.quote},),
                rubric=rubric,
                follow_up="What is one concrete detail from your own work that proves that?",
                tags=("jd", "job_fit"),
            )
        )
    return probes


def _claim_evidence(project: ResumeProject, limit: int = 2) -> tuple[dict, ...]:
    out: list[dict] = []
    for claim in project.claims[:limit]:
        if claim.quote:
            out.append({"type": "resume", "quote": claim.quote})
    return tuple(out)


def _claim_terms(project: ResumeProject, limit: int = 4) -> tuple[tuple[str, ...], ...]:
    """Distinctive terms from the project's name, descriptor and claims.

    Name and descriptor terms come first (the candidate should at least be
    able to say what the project is and what it is built with), then the
    distinctive technology and domain words from the resume claims in the
    order they appear. Boilerplate and short filler are dropped.
    """
    header = _ordered_terms("%s %s" % (project.name or "", project.descriptor or ""))
    claims = " ".join((claim.text or claim.quote or "") for claim in project.claims)
    ordered = header + [term for term in _ordered_terms(claims) if term not in set(header)]
    return tuple((term,) for term in ordered[:limit])


def _claim_rubric(project: ResumeProject, area: str, role: RoleConfig | None) -> tuple[tuple[str, ...], ...]:
    groups: list[tuple[str, ...]] = []
    name_terms = _ordered_terms(project.name, limit=3)
    if name_terms:
        groups.append(tuple(name_terms))
    descriptor = [term for term in _ordered_terms(project.descriptor or "") if term not in set(name_terms)]
    if descriptor:
        groups.append(tuple(descriptor[:3]))
    if role is not None:
        groups.extend(list(role.rubric(area)))
    known = {group[0] for group in groups}
    groups.extend(group for group in _claim_terms(project) if group and group[0] not in known)
    if not groups:
        groups.append(tuple(AREA_FALLBACK.get(area, ("because", "then", "result"))))
    out: list[tuple[str, ...]] = []
    seen: set[str] = set()
    for group in groups:
        if not group or group[0] in seen:
            continue
        seen.add(group[0])
        out.append(group)
        if len(out) >= 9:
            break
    return tuple(out)


AREA_FALLBACK = {
    "understanding": ("step", "first", "result", "because"),
    "ownership": ("wrote", "built", "changed", "first"),
    "design_reasoning": ("because", "chose", "trade", "alternative"),
    "job_fit": ("project", "skill", "work", "result"),
    "adapt": ("change", "first", "because", "limit"),
}


def build_claim_probes(
    project: ResumeProject,
    requirements: list[Requirement],
    role: RoleConfig,
    candidate_name: str,
) -> list[Probe]:
    """Probes for work that has no repository to cite: design, product, writing.

    The question set is the same narrative as the code path, so the planner and
    the report do not need a second mode. What changes is the evidence: each
    probe cites the resume claim it is built from, and the rubric combines the
    role's own vocabulary with terms from the candidate's claim, so an answer
    cannot pass by repeating the question.
    """
    evidence = _claim_evidence(project)
    templates: dict[str, list[Probe]] = {}
    mapping = {
        "understanding": ("what", "how"),
        "ownership": ("ownership_history",),
        "design_reasoning": ("why_choice",),
        "adapt": ("adapt",),
    }
    for area, keys in mapping.items():
        for template, key in zip(role.templates_for(area), keys):
            templates.setdefault(key, []).append(
                Probe(
                    key=key,
                    area=area,
                    level=template.level,
                    project=project.name,
                    question=_fill(template.template, project, role, area),
                    reason=template.reason,
                    evidence=evidence,
                    rubric=_claim_rubric(project, area, role),
                    follow_up=_claim_follow_up(key, project),
                    tags=("claim_only", role.id),
                )
            )
    probes: list[Probe] = []
    for key in ("what", "how", "ownership_history", "why_choice", "adapt"):
        probes.extend(templates.get(key, []))
    if not any(probe.key == "tests" for probe in probes):
        probes.append(
            Probe(
                key="tests",
                area="understanding",
                level=2,
                project=project.name,
                question="How did you check that %s worked, and what would make that check fail?" % project.name,
                reason="Understanding: validation is part of the work even when there is no test file to cite.",
                evidence=evidence,
                rubric=_claim_rubric(project, "understanding", role) + (("test", "check", "review", "feedback"),),
                follow_up="Which part of the work has no check at all?",
                tags=("claim_only", role.id),
            )
        )

    anchors = content_terms(project.text())
    for index, requirement in enumerate(requirements):
        needed = content_terms(requirement.text) - REQUIREMENT_WORDS
        if len(needed) < 2:
            continue
        share = len(needed & anchors) / len(needed)
        concepts = role.concept_for(requirement.text) if role is not None else ()
        if share < 0.34 and not concepts:
            continue
        probes.append(
            Probe(
                key="job_%d" % index,
                area="job_fit",
                level=3,
                project=project.name,
                question="The job asks for %s. Which part of %s shows that, and how?" % (_requirement_phrase(requirement.text), project.name),
                reason="Job fit: the requirement overlaps this project's own description, so the link can be probed.",
                evidence=evidence,
                rubric=_requirement_rubric(requirement, role),
                follow_up="Where does %s stop being enough for the job's requirement?" % project.name,
                tags=("job_fit", "claim_only", role.id),
            )
        )
    return probes


ITEM_QUESTION = {
    "certifications": (
        "ownership",
        3,
        "You list {name} as a certification. Who issued it, what did you have to do to earn it, "
        "and where have you used it?",
        ("issued", "issuer", "exam", "course", "training", "learn", "used", "project", "renew", "expire", "valid", "lab"),
        "Which part of {name} did you actually apply in a project or at work, and what changed as a result?",
    ),
    "publications": (
        "ownership",
        3,
        "You list {name} as a publication. What was your contribution, what did it find, and how was "
        "it reviewed or presented?",
        ("wrote", "author", "led", "contribution", "review", "peer", "editor", "method", "dataset", "result", "finding", "presented"),
        "Which claim in {name} was your own work, and how would you check it?",
    ),
    "education": (
        "understanding",
        2,
        "You list {name}. Which part of that programme is most relevant to this role, and what did you "
        "build or study that shows it?",
        ("coursework", "project", "thesis", "capstone", "learned", "studied", "built", "grade", "gpa", "semester", "relevant"),
        "Which course or project in {name} was the hardest, and why?",
    ),
    "activities": (
        "ownership",
        2,
        "You list {name}. What did you personally do there, and what was the result?",
        ("led", "organised", "organized", "ran", "built", "managed", "volunteer", "team", "result", "members", "event", "hours"),
        "Which part of {name} was your own work rather than the group's?",
    ),
    "achievements": (
        "ownership",
        2,
        "You list {name}. What did you do to earn it, and what was your part in it?",
        ("won", "award", "selected", "ranked", "built", "led", "submitted", "project", "competition", "result", "team"),
        "What did {name} require that most other people did not do?",
    ),
    "open_source": (
        "ownership",
        2,
        "You list {name}. Which contribution are you most proud of, what did you change, and how was it reviewed or merged?",
        ("contributed", "merged", "pull", "commit", "review", "maintained", "published", "package", "upstream", "issue", "tested", "repository"),
        "Which part of that {name} work was your own change rather than a teammate's or a maintainer's?",
    ),
    "languages": (
        "understanding",
        2,
        "You list these languages: {name}. Which are you strongest in, and how have you used one in a "
        "real project, job or conversation?",
        ("speak", "spoken", "fluent", "native", "conversation", "used", "work", "project", "translate", "read", "write", "certified"),
        "Which language have you used in a professional setting, and what did you do in it?",
    ),
    "coursework": (
        "understanding",
        2,
        "You list {name}. Which course or training item is most relevant to this role, and what did you "
        "build or practise with it?",
        ("course", "learned", "built", "project", "practised", "practiced", "assignment", "training", "lab", "used", "relevant"),
        "Which piece of work from {name} shows that skill best?",
    ),
}


def _display_name(item: ResumeProject, limit: int = 78) -> str:
    name = normalize_ws(item.name)
    if len(name) <= limit:
        return name
    cut = name[: limit - 3].rstrip()
    if " " in cut:
        cut = cut.rsplit(" ", 1)[0]
    return cut + "..."


def _item_rubric(
    item: ResumeProject, area: str, role: RoleConfig | None, core: tuple[str, ...]
) -> tuple[tuple[str, ...], ...]:
    groups: list[tuple[str, ...]] = [tuple(core)]
    groups.extend(_claim_terms(item, limit=3))
    if role is not None:
        groups.extend(list(role.rubric(area))[:4])
    if not groups:
        groups.append(tuple(AREA_FALLBACK.get(area, ("because", "then", "result"))))
    # Drop duplicate labels while preserving order.
    out: list[tuple[str, ...]] = []
    seen: set[str] = set()
    for group in groups:
        if not group or group[0] in seen:
            continue
        seen.add(group[0])
        out.append(tuple(group))
    return tuple(out[:9])


def build_item_probes(
    item: ResumeProject,
    requirements: list[Requirement],
    role: RoleConfig,
    candidate_name: str,
) -> list[Probe]:
    """Resume-only probes for a tiered non-project item.

    Every probe cites the item's own resume line as evidence, so the answer
    and the claim it is about travel together. No repository is involved and
    none is required: the question tests whether the candidate can explain
    the credential, publication, degree or activity in their own words.
    """
    section = item.section if item.section in ITEM_QUESTION else "activities"
    area, level, template, core, follow = ITEM_QUESTION[section]
    display = _display_name(item)
    evidence = _claim_evidence(item, limit=3)
    if not evidence:
        return []
    tier = getattr(item, "tier", 0) or 3
    tags = ("resume_item", section, "tier%d" % tier, role.id)
    question = template.format(name=display)
    probes = [
        Probe(
            key="item_%s" % section,
            area=area,
            level=level,
            project=item.name,
            question=question,
            reason="Resume item (%s, tier %d): code cannot confirm it, so the interview is where it is tested."
            % (section, tier),
            evidence=evidence,
            rubric=_item_rubric(item, area, role, core),
            follow_up=follow.format(name=display),
            tags=tags,
        )
    ]
    anchors = content_terms(item.text())
    for index, requirement in enumerate(requirements):
        needed = content_terms(requirement.text) - REQUIREMENT_WORDS
        if len(needed) < 2:
            continue
        share = len(needed & anchors) / len(needed)
        if share < 0.34:
            continue
        probes.append(
            Probe(
                key="job_%d" % index,
                area="job_fit",
                level=2,
                project=item.name,
                question="The job asks for %s. How does your %s show that, and what did you produce?"
                % (_requirement_phrase(requirement.text), display),
                reason="Job fit: the requirement overlaps this resume item, and code cannot confirm it.",
                evidence=evidence,
                rubric=_requirement_rubric(requirement, role),
                follow_up="What part of %s would you show an employer first?" % display,
                tags=tags + ("job_fit",),
            )
        )
        if len(probes) >= 3:
            break
    return probes


def _fill(template: str, project: ResumeProject, role: RoleConfig, area: str) -> str:
    constraint = role.constraints[project.order % len(role.constraints)] if role.constraints else "the scope doubles"
    return template.replace("{project}", project.name).replace("{focus}", normalize_ws(constraint))


def _claim_follow_up(key: str, project: ResumeProject) -> str:
    """A concrete follow-up prompt tied to the project's own claims.

    The interview layer quotes the candidate's actual answer in front of this
    prompt, so the wording name-checks the project and leaves room for the
    answer to be referenced rather than repeating one static sentence.
    """
    subject = _short_name(project.name, 48)
    if key == "what":
        return "For %s, which single feature matters most to a user, and what in your own work makes it work?" % subject
    if key == "how":
        return "For %s, which step of that process took the most attempts, and what changed on the last try?" % subject
    if key == "ownership_history":
        return "In %s, which part did you write yourself, and what did someone else contribute?" % subject
    if key == "why_choice":
        return "In %s, what did the alternative cost, and how did you know to reject it?" % subject
    return "In %s, what would you keep exactly as it is, and why?" % subject


def _commits_by(repo: RepoFacts, name: str):
    from .identity import extract_owner_handle

    identities = repo.identity_map()
    repo_owner = extract_owner_handle(repo.origin_url)
    return [
        commit
        for commit in repo.commits
        if identities.commit_matches(
            commit,
            name,
            handles=repo.candidate_handles,
            repo_owner=repo_owner,
        )
    ]


def _constraint(repo: RepoFacts, role: RoleConfig | None = None, terms: set[str] | None = None) -> str:
    if role is not None and terms:
        concepts = role.concept_for(" ".join(sorted(terms)))
        if concepts and role.constraints:
            return role.constraints[len(concepts) % len(role.constraints)]
        if role.constraints:
            return role.constraints[0]
    tags = {tag for tag, pattern, _label in TOPICS if repo.word_lines(pattern, limit=1, kinds=("source", "test"))}
    if "persistence" in tags:
        return "the process is killed in the middle of a write"
    if "networking" in tags:
        return "ten times as many requests arrive at once"
    if "graphics" in tags:
        return "the game has to run on a phone at 60 frames per second"
    if "money" in tags:
        return "the group has a thousand members instead of five"
    return "the input grows ten times larger"


def _requirement_phrase(text: str) -> str:
    lowered = text.strip().rstrip(".")
    for prefix in ("must have:", "nice to have:", "must have", "nice to have"):
        if lowered.lower().startswith(prefix):
            lowered = lowered[len(prefix) :].strip(" :")
    if ":" in lowered:
        label, rest = lowered.split(":", 1)
        label, rest = label.strip(), rest.strip()
        if label and rest and len(rest) > 12 and len(label.split()) <= 6:
            # A requirement of the form "Python: you can write ..." reads best
            # as the short label in "The job asks for Python."
            return label
    words = lowered.split()
    if len(words) > 14:
        lowered = " ".join(words[:14])
    trailing = {"and", "or", "with", "including", "include", "the", "a", "an", "of", "to", "in", "for", "as", "at", "by", "such", "that", "which", "on", "from"}
    words = lowered.split()
    while words and words[-1].lower().strip(".,;:") in trailing:
        words.pop()
    return " ".join(words).rstrip(".,;:")


_NON_CODE_REQUIREMENT = re.compile(
    r"^\s*(?:education|degree|academic|qualification|certification|prior\s+(?:ai/)?(?:software\s+)?internship|years?\s+of\s+experience|work\s+authorization|location|visa)\b",
    re.IGNORECASE,
)


def _anchor_in_text(anchor: str, lowered_text: str) -> bool:
    if len(anchor) <= 3:
        return re.search(r"(?<![a-z0-9])%s(?![a-z0-9])" % re.escape(anchor), lowered_text) is not None
    return anchor in lowered_text


def _requirement_match(repo: RepoFacts, requirement: Requirement, role: RoleConfig | None = None) -> tuple[str, int, int] | None:
    """The source file that best evidences a requirement, if any does.

    The anchors are the requirement's content terms minus job-description
    boilerplate, plus the role ontology's surface forms for any concept the
    requirement names. A match needs at least two anchors in the *same* source
    file (with word-boundary checks for short anchors so "it"/"ai"/"sc" do not
    match substrings inside unrelated words). Non-code requirements such as
    degrees or prior internships never match source files.
    """
    if _NON_CODE_REQUIREMENT.match(requirement.text):
        return None
    direct = content_terms(requirement.text) - REQUIREMENT_WORDS
    expanded: set[str] = set()
    if role is not None:
        for concept in role.concept_for(requirement.text):
            expanded |= set(content_terms(" ".join(role.expand((concept,)))))
    anchors = direct | expanded
    if len(anchors) < 2:
        return None
    lang_names = {lang.lower() for lang, _count in repo.languages()}
    manifest_deps = {dep.lower() for dep in declared_dependencies(repo)}
    best: tuple[int, str, int] | None = None
    for item in repo.source_files:
        if item.kind != "source":
            continue
        lowered = item.text.lower()
        present = {anchor for anchor in anchors if _anchor_in_text(anchor, lowered)}
        # A file's own language counts when the requirement names it directly
        # (e.g. a Python FastAPI service satisfies "Python" without writing the
        # word "python" inside a .py file).
        if item.language and item.language.lower() in direct and item.language.lower() in lang_names:
            present.add(item.language.lower())
        # Declared manifest dependencies count only when already referenced or
        # co-occurring with at least one real code anchor in this file.
        if present:
            for dep in manifest_deps:
                if dep in direct and dep not in present and _anchor_in_text(dep, lowered):
                    present.add(dep)
        if len(present) < 2:
            continue
        if not _match_is_strong(present, direct, anchors):
            continue
        first_line = 0
        for number, line in enumerate(item.lines, 1):
            if any(_anchor_in_text(anchor, line.lower()) for anchor in present):
                first_line = number
                break
        if not first_line:
            first_line = 1
        candidate = (len(present), item.path, first_line)
        if best is None or (-candidate[0], candidate[1], candidate[2]) < (-best[0], best[1], best[2]):
            best = candidate
    if best is None:
        return None
    path, start = best[1], best[2]
    return path, start, min(start + 2, repo.line_count(path))


def _match_is_strong(present: set[str], direct: set[str], anchors: set[str]) -> bool:
    """A match is strong when enough of the requirement's own words are in one file.

    The role ontology adds synonyms ("pandas", "pipeline") that make a job
    requirement findable in code that uses other words. Those synonyms must not
    dilute the share: a file that states three of the requirement's own words
    is a match even when the ontology added fifteen more anchors. The combined
    share is still accepted for requirements that are mostly synonyms.
    """
    if len(present) / len(anchors) >= 0.34:
        return True
    direct_present = present & direct
    return len(direct) >= 2 and len(direct_present) >= 2 and len(direct_present) / len(direct) >= 0.34
