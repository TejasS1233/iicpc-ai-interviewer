"""Deterministic facts about a git repository, read from branch `main` only.

Everything here is derived from `git` plumbing, not from the working tree, so a
fact is reproducible and citable: a file path plus a line range that exists on
`main`. Nothing in this module calls a model, reads the clock, or depends on
directory order.
"""
from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass, field

from ..ingest.lexicon import form_search
from .identity import IdentityMap, extract_owner_handle, parse_co_authors, resolve_identities
from .util import normalize_ws, tokens, unique

MAX_FILE_BYTES = 512 * 1024
BINARY_SNIFF = 8192
MAX_COMMITS = 4000
MAX_FILES = 12000
MAX_TOTAL_BYTES = 128 * 1024 * 1024


SOURCE_EXT = {
    ".py": "python",
    ".js": "javascript",
    ".mjs": "javascript",
    ".cjs": "javascript",
    ".ts": "typescript",
    ".tsx": "typescript",
    ".jsx": "javascript",
    ".java": "java",
    ".c": "c",
    ".h": "c",
    ".cpp": "cpp",
    ".cc": "cpp",
    ".cxx": "cpp",
    ".hpp": "cpp",
    ".hh": "cpp",
    ".go": "go",
    ".rs": "rust",
    ".rb": "ruby",
    ".php": "php",
    ".cs": "csharp",
    ".kt": "kotlin",
    ".swift": "swift",
    ".scala": "scala",
    ".sh": "shell",
    ".bash": "shell",
    ".sql": "sql",
}
DOC_EXT = {".md", ".markdown", ".txt", ".rst", ".adoc"}
DATA_EXT = {".json", ".csv", ".txt", ".yaml", ".yml", ".toml", ".ini", ".xml", ".ics", ".log"}

TEST_PATH = re.compile(
    r"(^|/)(tests?|spec|specs|__tests__)(/|$)|[._-](test|spec)s?\.|(^|/)(test_[^/]*|[^/]*_test\.\w+)$",
    re.IGNORECASE,
)

_IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]{2,}")

# Words that are identifiers in every codebase and therefore identify nothing.
COMMON_IDENTIFIERS = frozenset(
    """
    the and for with from that this into return none true false null self class def import
    public private static void main function const let var new error print file line data value
    name index size count test tests testing run running code project app tool tooling
    string number object array list dict set tuple bool int float str args kwargs init
    get set put add remove update create delete read write open close start stop init
    len range type key item items node next prev head tail result results output input
    server client request response handler config context state status message text body
    user users page pages path paths level style form input label button click event
    true false null undefined string number boolean function return const class import
    println printf std cout endl include define namespace using struct enum typedef
    buffer length offset stream reader writer parse format encode decode build
    """.split()
)

# Technology names worth checking a claim against live in app/ingest/lexicon.py,
# shared with the resume parser so the two can never disagree.


def git(repo_path: str, *args: str) -> bytes:
    """Run a git plumbing command. Never touches the network or the work tree."""
    done = subprocess.run(
        ["git", "-c", "safe.directory=*", "-C", repo_path, *args],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    if done.returncode != 0:
        message = done.stderr.decode("utf-8", "replace").strip()
        raise RuntimeError("git %s failed in %s: %s" % (args[0], repo_path, message))
    return done.stdout


def text_of(data: bytes) -> str:
    return data.decode("utf-8", "replace")


def resolve_branch(path: str, preferred: str | None = "main") -> str:
    """The ref to read, resolved without assuming the branch is called main.

    The harness guarantees `main`; real remotes often use `master` or another
    default. A missing preferred branch falls back to the repository's own
    default rather than failing the whole interview.
    """
    candidates: list[str] = []
    if preferred and preferred != "auto":
        candidates.append(preferred)
    candidates.extend(["main", "master", "HEAD"])
    seen: set[str] = set()
    for candidate in candidates:
        if candidate in seen:
            continue
        seen.add(candidate)
        try:
            git(path, "rev-parse", "--verify", "%s^{commit}" % candidate)
        except RuntimeError:
            continue
        return candidate
    raise RuntimeError("no readable branch was found in %s" % path)


def _clean_scope(scope: str | None) -> str | None:
    if scope is None:
        return None
    cleaned = scope.replace("\\", "/").strip().strip("/")
    while cleaned.startswith("./"):
        cleaned = cleaned[2:]
    if not cleaned or cleaned == "." or ".." in cleaned.split("/"):
        return None
    return cleaned


def split_lines(text: str) -> list[str]:
    """Lines as the harness counts them: split on \\n, a trailing \\n adds nothing."""
    lines = text.split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    return lines


@dataclass(frozen=True)
class Commit:
    sha: str
    author: str
    email: str
    date: str
    subject: str
    files: tuple[str, ...] = ()
    added: int = 0
    deleted: int = 0
    committer: str = ""
    committer_email: str = ""
    co_authors: tuple[tuple[str, str], ...] = ()

    @property
    def size(self) -> int:
        return len(self.files)


@dataclass
class CodeFile:
    path: str
    text: str
    lines: list[str]
    kind: str  # "source" | "doc" | "test" | "manifest" | "data"
    language: str


@dataclass
class RepoFacts:
    name: str
    path: str
    head: str = ""
    branch: str = "main"
    scope: str | None = None
    truncated: bool = False
    commits: list[Commit] = field(default_factory=list)
    tags: tuple[str, ...] = ()
    files: list[CodeFile] = field(default_factory=list)
    origin_url: str = ""
    candidate_handles: tuple[str, ...] = ()
    _by_path: dict[str, CodeFile] = field(default_factory=dict)
    _source_terms: set[str] = field(default_factory=set)
    _identifiers: set[str] = field(default_factory=set)
    _index: object | None = None
    _identity_map: IdentityMap | None = None

    # ---------------------------------------------------------------- reading
    @classmethod
    def load(
        cls,
        name: str,
        path: str,
        branch: str = "main",
        scope: str | None = None,
        max_commits: int = MAX_COMMITS,
        max_files: int = MAX_FILES,
        origin_url: str = "",
        candidate_handles: tuple[str, ...] = (),
    ) -> "RepoFacts":
        branch = resolve_branch(path, branch)
        scope = _clean_scope(scope)
        facts = cls(
            name=name,
            path=path,
            branch=branch,
            scope=scope,
            origin_url=origin_url or "",
            candidate_handles=tuple(candidate_handles or ()),
        )
        facts.head = text_of(git(path, "rev-parse", "%s^{commit}" % branch)).strip()
        facts.commits, commit_cut = _read_commits(path, branch, scope, max_commits)
        facts.tags = _read_tags(path)
        facts.files, files_cut = _read_files(path, branch, scope, max_files)
        facts.truncated = commit_cut or files_cut
        facts._by_path = {item.path: item for item in facts.files}
        facts._source_terms = set()
        for item in facts.files:
            if item.kind in ("source", "test"):
                facts._source_terms |= set(tokens(item.text))
        facts._identifiers = _read_identifiers(facts.files)
        return facts

    # ------------------------------------------------------------ key access
    def file(self, path: str) -> CodeFile | None:
        return self._by_path.get(path)

    def line_count(self, path: str) -> int:
        item = self.file(path)
        return len(item.lines) if item is not None else 0

    @property
    def paths(self) -> list[str]:
        return [item.path for item in self.files]

    def with_ext(self, *exts: str, kind: str | None = None) -> list[CodeFile]:
        wanted = {ext.lower() for ext in exts}
        found = [
            item
            for item in self.files
            if _suffix(item.path) in wanted and (kind is None or item.kind == kind)
        ]
        return sorted(found, key=lambda item: item.path)

    @property
    def source_files(self) -> list[CodeFile]:
        return [item for item in self.files if item.kind in ("source", "test")]

    @property
    def docs(self) -> list[CodeFile]:
        return [item for item in self.files if item.kind == "doc"]

    @property
    def readme(self) -> CodeFile | None:
        candidates = [item for item in self.docs if "/" not in item.path and item.path.lower().startswith("readme")]
        candidates.sort(key=lambda item: (len(item.path), item.path))
        return candidates[0] if candidates else None

    @property
    def manifests(self) -> list[CodeFile]:
        return [item for item in self.files if item.kind == "manifest"]

    @property
    def total_lines(self) -> int:
        return sum(len(item.lines) for item in self.source_files)

    def languages(self) -> list[tuple[str, int]]:
        counts: dict[str, int] = {}
        for item in self.source_files:
            counts[item.language] = counts.get(item.language, 0) + len(item.lines)
        return sorted(counts.items(), key=lambda pair: (-pair[1], pair[0]))

    # ------------------------------------------------------------------ terms
    def source_terms(self) -> set[str]:
        return set(self._source_terms)

    def code_index(self):
        """The deterministic symbol/import index, built once per repository."""
        if self._index is None:
            from .codeindex import build_index

            self._index = build_index(self.files)
        return self._index

    def identifiers(self) -> set[str]:
        return set(self._identifiers)

    def distinctive_identifiers(self) -> set[str]:
        """Identifiers that are specific to this repository, not general English."""
        return {
            item
            for item in self._identifiers
            if len(item) >= 4 and item.lower() not in COMMON_IDENTIFIERS
        }

    def find_term_lines(self, terms: set[str], limit: int = 6) -> list[tuple[str, int, int]]:
        """Ranked (path, start_line, end_line) blocks where `terms` occur.

        A line scores by how many distinct terms it contains; consecutive hits are
        merged into one block so a citation reads naturally.
        """
        wanted = {term for term in terms if len(term) >= 3}
        if not wanted:
            return []
        per_file: list[tuple[int, str, list[int]]] = []
        for item in self.source_files:
            hits: list[int] = []
            for number, line in enumerate(item.lines, 1):
                lowered = line.lower()
                if any(term in lowered for term in wanted):
                    hits.append(number)
            if hits:
                per_file.append((len(hits), item.path, hits))
        per_file.sort(key=lambda row: (-row[0], row[1]))
        blocks: list[tuple[str, int, int]] = []
        for _score, path, hits in per_file[:limit]:
            start = hits[0]
            end = start
            for number in hits[1:]:
                if number <= end + 3:
                    end = number
                else:
                    break
            blocks.append((path, start, end))
        return blocks

    def word_lines(self, pattern: re.Pattern[str], limit: int = 6, kind: str | None = None, kinds: tuple[str, ...] | None = None) -> list[tuple[str, int, str]]:
        """Lines matching a compiled pattern, in path order then line order."""
        found: list[tuple[str, int, str]] = []
        for item in self.files:
            if kind is not None and item.kind != kind:
                continue
            if kinds is not None and item.kind not in kinds:
                continue
            for number, line in enumerate(item.lines, 1):
                if pattern.search(line):
                    found.append((item.path, number, normalize_ws(line)))
                    if len(found) >= limit:
                        return found
        return found

    def has_any(self, forms: tuple[str, ...], kind: str | None = None) -> tuple[bool, CodeFile | None, int]:
        """Whether any form occurs in the given kinds of file, and where it first does.

        The matcher is shared with the resume parser and the verifier, so the
        files this method reports and the files the verifier accepts cannot
        disagree on package names such as ``psycopg2``.
        """
        for item in sorted(self.files, key=lambda entry: entry.path):
            if kind is not None and item.kind != kind:
                continue
            lowered = item.text.lower()
            for form in forms:
                match = form_search(form, lowered)
                if match is not None:
                    number = lowered.count("\n", 0, match.start()) + 1
                    return True, item, number
        return False, None, 0

    # -------------------------------------------------------------- history
    @property
    def commit_count(self) -> int:
        return len(self.commits)

    def identity_map(self) -> IdentityMap:
        """Canonical author identities resolved across email, handles, and co-authors."""
        if self._identity_map is None:
            self._identity_map = resolve_identities(self.commits)
        return self._identity_map

    def author_counts(self) -> list[tuple[str, int]]:
        """Canonical human author commit counts (bots excluded, co-authors included)."""
        return self.identity_map().author_counts(include_bots=False)

    def author_share(self, name: str) -> float:
        """Fraction of human-authored commits belonging to `name` (canonical identity)."""
        if not self.commits:
            return 0.0
        identities = self.identity_map()
        total = identities.human_commit_total()
        if total <= 0:
            return 0.0
        repo_owner = extract_owner_handle(self.origin_url)
        mine = sum(
            1
            for commit in self.commits
            if identities.commit_matches(
                commit,
                name,
                handles=self.candidate_handles,
                repo_owner=repo_owner,
            )
        )
        return mine / total

    def committer_summary(self) -> dict:
        """Committer provenance summary (never folded into author counts)."""
        total = len(self.commits)
        if not total:
            return {"commits": 0, "github_web_or_merge": 0, "third_party_committer": 0}
        github_committed = 0
        third_party = 0
        for commit in self.commits:
            c_email = (commit.committer_email or "").strip().lower()
            c_name = (commit.committer or "").strip().lower()
            if not c_email and not c_name:
                continue
            if c_email == "noreply@github.com" or c_name == "github":
                github_committed += 1
            elif c_email and (commit.email or "").strip().lower() and c_email != commit.email.strip().lower():
                third_party += 1
        return {
            "commits": total,
            "github_web_or_merge": github_committed,
            "third_party_committer": third_party,
        }

    def largest_commit(self) -> Commit | None:
        ranked = sorted(self.commits, key=lambda commit: (-commit.size, commit.sha))
        return ranked[0] if ranked else None

    def bulk_ratio(self) -> float:
        """Files in the largest commit as a fraction of all files on main."""
        largest = self.largest_commit()
        if largest is None or not self.files:
            return 0.0
        return largest.size / len(self.files)

    def first_commit(self) -> Commit | None:
        return self.commits[-1] if self.commits else None

    def latest_commit(self) -> Commit | None:
        return self.commits[0] if self.commits else None

    def files_touched_by(self, author: str) -> set[str]:
        identities = self.identity_map()
        repo_owner = extract_owner_handle(self.origin_url)
        found: set[str] = set()
        for commit in self.commits:
            if identities.commit_matches(
                commit,
                author,
                handles=self.candidate_handles,
                repo_owner=repo_owner,
            ):
                found.update(commit.files)
        return found

    # ---------------------------------------------------------- build facts
    def tests(self) -> tuple[int, list[CodeFile]]:
        files = [item for item in self.files if item.kind == "test"]
        return len(files), files

    def test_function_count(self) -> int:
        count = 0
        for item in self.files:
            if item.kind != "test":
                continue
            text = item.text
            language = item.language
            if language == "python":
                count += len(re.findall(r"(?m)^\s*def\s+test[_A-Za-z0-9]*\s*\(", text))
                count += len(re.findall(r"(?m)^\s*async\s+def\s+test[_A-Za-z0-9]*\s*\(", text))
            elif language == "java":
                count += len(re.findall(r"(?m)\bvoid\s+test[_A-Za-z0-9]*\s*\(", text))
            elif language in ("javascript", "typescript"):
                count += len(re.findall(r"(?m)\b(?:it|test)\s*\(\s*['\"`]", text))
            elif language in ("c", "cpp", "csharp", "go", "rust"):
                count += len(re.findall(r"(?mi)^\s*(?:TEST|TEST_F|TEST_CASE|CHECK|ASSERT_TEST)\s*\(", text))
                count += len(re.findall(r"(?m)\b(?:void|bool)\s+test[_A-Za-z0-9]*\s*\(", text))
            else:
                count += len(re.findall(r"(?m)^\s*(?:def|function|void|static\s+void)\s+test[_A-Za-z0-9]*\s*\(", text))
        return count

    def has_test_runner(self, forms: tuple[str, ...]) -> bool:
        for item in self.manifests:
            lowered = item.text.lower()
            if any(form in lowered for form in forms):
                return True
        return False

    def build_commands(self) -> list[str]:
        found: list[str] = []
        for item in self.manifests:
            if item.path.endswith("package.json"):
                found.extend(re.findall(r'"(?:build|check|test)"\s*:\s*"([^"]+)"', item.text))
            elif item.path.endswith("Makefile"):
                found.extend(re.findall(r"(?m)^([A-Za-z0-9_.-]+)\s*:", item.text))
        return unique(found)


def _read_tags(path: str) -> tuple[str, ...]:
    try:
        raw = text_of(git(path, "tag", "--list", "--sort=refname"))
    except RuntimeError:
        return ()
    return tuple(line.strip() for line in raw.split("\n") if line.strip())


def _suffix(path: str) -> str:
    dot = path.rfind(".")
    return path[dot:].lower() if dot >= 0 else ""


def _kind(path: str) -> str:
    ext = _suffix(path)
    if TEST_PATH.search(path):
        return "test"
    if path.endswith("package.json") or path.endswith("pyproject.toml") or path.endswith("pom.xml") or path.endswith("build.gradle") or path.endswith("go.mod") or path.endswith("Cargo.toml") or path.endswith("requirements.txt") or path.endswith("Makefile") or path.endswith("Dockerfile") or path.endswith("docker-compose.yml") or path.endswith(".dockerignore"):
        return "manifest"
    if ext in SOURCE_EXT:
        return "source"
    if ext in DOC_EXT:
        return "doc"
    if ext in DATA_EXT:
        return "data"
    return "data"


def _read_commits(
    path: str, branch: str = "main", scope: str | None = None, limit: int = MAX_COMMITS
) -> tuple[list[Commit], bool]:
    raw = text_of(
        git(
            path,
            "log",
            "-n",
            str(limit + 1),
            "--format=%x1e%H%x1f%an%x1f%ae%x1f%cn%x1f%ce%x1f%ad%x1f%s%x1f%b",
            "--date=short",
            branch,
        )
    )
    records = [chunk for chunk in raw.split("\x1e") if chunk.strip()]
    truncated = len(records) > limit
    records = records[:limit]
    stats: dict[str, tuple[tuple[str, ...], int, int]] = {}
    number_raw = text_of(git(path, "log", "--numstat", "-n", str(limit + 1), "--format=%x1e%H", branch))
    current = ""
    files: list[str] = []
    added = 0
    deleted = 0
    for line in number_raw.split("\n"):
        if line.startswith("\x1e"):
            if current:
                stats[current] = (tuple(files), added, deleted)
            current = line[1:].strip()
            files, added, deleted = [], 0, 0
            continue
        if not current or not line.strip():
            continue
        parts = line.split("\t")
        if len(parts) != 3:
            continue
        first, second, name = parts
        if scope is not None and not (name == scope or name.startswith(scope + "/")):
            continue
        files.append(name)
        try:
            added += int(first)
            deleted += int(second)
        except ValueError:
            pass  # binary files report "-"
    if current:
        stats[current] = (tuple(files), added, deleted)
    commits: list[Commit] = []
    for record in records:
        parts = record.split("\x1f", 7)
        if len(parts) < 7:
            continue
        sha, author, email, committer, committer_email, date, subject = parts[:7]
        body = parts[7] if len(parts) >= 8 else ""
        sha = sha.strip()
        touched, plus, minus = stats.get(sha, ((), 0, 0))
        commits.append(
            Commit(
                sha=sha,
                author=author,
                email=email,
                date=date,
                subject=subject,
                files=tuple(sorted(touched)),
                added=plus,
                deleted=minus,
                committer=committer,
                committer_email=committer_email,
                co_authors=parse_co_authors(body),
            )
        )
    commits.sort(key=lambda commit: (tuple(-part for part in _date_key(commit.date)), commit.sha))
    return commits, truncated


def _date_key(value: str) -> tuple[int, int, int]:
    parts = value.split("-")
    try:
        return (int(parts[0]), int(parts[1]), int(parts[2]))
    except (IndexError, ValueError):
        return (0, 0, 0)


def _read_files(
    path: str, branch: str = "main", scope: str | None = None, limit: int = MAX_FILES
) -> tuple[list[CodeFile], bool]:
    args = ["ls-tree", "-r", "-z", branch]
    if scope is not None:
        args += ["--", scope]
    names: list[str] = []
    truncated = False
    for entry in git(path, *args).split(b"\0"):
        meta, _tab, name = entry.partition(b"\t")
        if not name:
            continue
        mode = meta.split(b" ")[0]
        if mode not in (b"100644", b"100755"):
            continue
        try:
            names.append(name.decode("utf-8"))
        except UnicodeDecodeError:
            continue  # cannot be written into a JSON reply, so it is never cited
        if len(names) > limit:
            truncated = True
            break
    if not names:
        return [], truncated
    names = sorted(names)
    request = "".join("%s:%s\n" % (branch, name) for name in names).encode("utf-8")
    done = subprocess.run(
        ["git", "-c", "safe.directory=*", "-C", path, "cat-file", "--batch"],
        input=request,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    if done.returncode != 0:
        raise RuntimeError("git cat-file failed in %s" % path)
    files: list[CodeFile] = []
    total = 0
    blob = done.stdout
    cursor = 0
    for name in names:
        newline = blob.find(b"\n", cursor)
        if newline < 0:
            break
        header = blob[cursor:newline].decode("utf-8", "replace")
        parts = header.split(" ")
        cursor = newline + 1
        if len(parts) < 3 or parts[-1] == "missing":
            continue
        try:
            size = int(parts[2])
        except ValueError:
            size = 0
        body = blob[cursor : cursor + size]
        cursor += size + 1  # skip the trailing newline after the body
        if size > MAX_FILE_BYTES:
            continue
        if total + size > MAX_TOTAL_BYTES:
            truncated = True
            break
        total += size
        if b"\0" in body[:BINARY_SNIFF]:
            continue
        text = body.decode("utf-8", "replace")
        if not text.strip():
            continue
        language = SOURCE_EXT.get(_suffix(name), "text")
        files.append(
            CodeFile(
                path=name,
                text=text,
                lines=split_lines(text),
                kind=_kind(name),
                language=language,
            )
        )
    return files, truncated


def _read_identifiers(files: list[CodeFile]) -> set[str]:
    found: set[str] = set()
    for item in files:
        if item.kind not in ("source", "test"):
            continue
        for match in _IDENT.findall(item.text):
            if len(match) >= 4:
                found.add(match)
    return found
