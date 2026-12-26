"""Mutation-grounded counterfactual probes.

A generic interview asks "how does this work?" and grades the answer against
keywords from a role template. This module makes the repository itself supply
the answer key:

1. Pick load-bearing lines in the candidate's source: conditions, guards and
   numeric constants that are referenced by the test suite.
2. Apply a small deterministic mutant (negate a comparison, swap ``and``/``or``,
   perturb a constant).
3. Run the repository's own test command in a temporary copy. If a test now
   fails, the line is causally tied to a tested behaviour ("test-kill"). The
   failing test name and the line's identifiers become the rubric.
4. Ask a counterfactual question about that exact line: what breaks if it is
   changed, and why? The question cannot be answered from a resume template;
   it is unique to this repository and its tests.

Running tests is opt-in (``INTERVIEW_COUNTERFACTUAL=1``) because it executes
candidate code. The runner is limited to an allowlist of test commands, runs
in a disposable copy with a timeout and a size cap, and caches each result by
content. When execution is not available, the module falls back to a static
mutant: a line whose identifiers are referenced by tests, marked as
``oracle=static`` so the weaker basis is visible in the probe.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path

from .probes import Probe
from .repo import CodeFile, RepoFacts
from .verify import code_evidence

ENV_FLAG = "INTERVIEW_COUNTERFACTUAL"
MAX_MUTANTS = 3
RUN_TIMEOUT = 12.0
COPY_MAX_FILES = 2000
COPY_MAX_BYTES = 40 * 1024 * 1024
IGNORE_DIRS = {
    ".git",
    ".hg",
    ".svn",
    "node_modules",
    ".venv",
    "venv",
    "env",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".cache",
    "dist",
    "build",
    "target",
    ".next",
    ".nuxt",
    "coverage",
    "htmlcov",
}
KEYWORDS = {
    "and", "or", "not", "if", "elif", "else", "for", "while", "return", "def", "class",
    "import", "from", "as", "in", "is", "none", "true", "false", "const", "let", "var",
    "function", "func", "package", "public", "private", "static", "void", "int", "str",
    "bool", "self", "this", "raise", "try", "except", "with", "pass", "break", "continue",
    "assert", "new", "nil", "null", "export", "default", "async", "await",
}


def enabled() -> bool:
    return os.environ.get(ENV_FLAG, "").strip().lower() in ("1", "true", "yes", "on")


@dataclass
class Mutant:
    path: str
    line: int
    original: str
    mutated: str
    operator: str
    score: int = 0
    killed: bool | None = None
    oracle: str = "static"
    failing: list[str] = field(default_factory=list)
    detail: str = ""
    seconds: float = 0.0

    def to_dict(self) -> dict:
        return {
            "path": self.path,
            "line": self.line,
            "operator": self.operator,
            "killed": self.killed,
            "oracle": self.oracle,
            "failing": list(self.failing),
            "detail": self.detail,
        }


def _clip(text: str, limit: int = 110) -> str:
    text = re.sub(r"\s+", " ", text).strip().replace("`", "'")
    return text if len(text) <= limit else text[: limit - 3].rstrip() + "..."


def _identifiers(line: str) -> list[str]:
    seen: list[str] = []
    for name in re.findall(r"[A-Za-z_][A-Za-z0-9_]{2,}", line):
        lowered = name.lower()
        if lowered in KEYWORDS or lowered.isdigit() or name in seen:
            continue
        seen.append(name)
    return seen


# ------------------------------------------------------------------ mutation
_CONDITION_PATTERNS = (
    ("is not None", "is None"),
    ("is None", "is not None"),
    ("==", "!="),
    ("!=", "=="),
    (">=", "<"),
    ("<=", ">"),
    (">", "<="),
    ("<", ">="),
)


def negate_condition(line: str) -> str | None:
    """Return one deterministic negation of a condition line, or None."""
    stripped = line.strip()
    if not stripped or stripped.startswith(("#", "//", "/*", "*")):
        return None
    lowered = stripped.lower()
    if lowered.startswith(("import ", "from ", "def ", "class ", "function ", "func ", "package ")):
        return None
    indent = line[: len(line) - len(line.lstrip())]
    code = line.strip()
    # Swap a boolean connective when there is one; otherwise negate a
    # comparison or prefix the expression of an if/elif/while.
    for old, new in _CONDITION_PATTERNS:
        if old in code:
            return indent + code.replace(old, new, 1)
    if " and " in code:
        return indent + code.replace(" and ", " or ", 1)
    if " or " in code:
        return indent + code.replace(" or ", " and ", 1)
    match = re.match(r"^((?:elif|if|while)\b[^\n]*?)(\s*:\s*(?:#.*)?)$", code)
    if match is not None:
        expression = match.group(1).split(None, 1)
        if len(expression) == 2:
            return indent + "%s not (%s)%s" % (expression[0], expression[1].strip(), match.group(2))
    return None


def perturb_constant(line: str) -> str | None:
    """Return one deterministic perturbation of a numeric literal, or None."""
    stripped = line.strip()
    if not stripped or stripped.startswith(("#", "//", "/*", "*")):
        return None
    if re.match(r"^(?:import|from|def|class|function|func|package|export)\b", stripped):
        return None
    # Skip docstring-ish lines and lines that are only a string.
    if stripped.startswith(('"""', "'''")):
        return None
    for match in re.finditer(r"(?<![\w.])(\d+(?:\.\d+)?)(?![\w.])", line):
        raw = match.group(1)
        try:
            value = float(raw) if "." in raw else int(raw)
        except ValueError:
            continue
        if value in (0, 1):
            continue
        if "." in raw:
            replacement = ("%g" % (value * 2.0)) if value < 100 else ("%g" % (value + 1.0))
        else:
            if 1900 <= value <= 2100:
                continue
            replacement = str(value + 1)
        return line[: match.start(1)] + replacement + line[match.end(1) :]
    return None


def _candidate_mutants(repo: RepoFacts, limit: int = MAX_MUTANTS) -> list[Mutant]:
    test_text = "\n".join(item.text for item in repo.files if item.kind == "test").lower()
    if not test_text.strip():
        return []
    source_files = [item for item in repo.files if item.kind == "source" and 6 <= len(item.lines) <= 700]
    source_files.sort(key=lambda item: (-len(item.lines), item.path))
    scored: list[Mutant] = []
    for item in source_files[:40]:
        for number, line in enumerate(item.lines, 1):
            if len(line) > 220 or not line.strip():
                continue
            identifiers = _identifiers(line)
            overlap = sum(1 for name in identifiers if name.lower() in test_text)
            score = overlap * 2
            score += 2 if line[:1].isspace() else 0
            score += 2 if re.search(r"\b(?:if|elif|while)\b", line) else 0
            score += 1 if re.search(r"[=<>!]=?|\bis\b|\band\b|\bor\b", line) else 0
            for operator, maker in (("condition", negate_condition), ("constant", perturb_constant)):
                mutated = maker(line)
                if mutated is None or mutated.strip() == line.strip():
                    continue
                scored.append(
                    Mutant(
                        path=item.path,
                        line=number,
                        original=line,
                        mutated=mutated,
                        operator=operator,
                        score=score + (1 if operator == "condition" else 0),
                    )
                )
    scored.sort(key=lambda mutant: (-mutant.score, mutant.path, mutant.line, mutant.operator))
    chosen: list[Mutant] = []
    seen_lines: set[tuple[str, int]] = set()
    per_file: dict[str, int] = {}
    for mutant in scored:
        key = (mutant.path, mutant.line)
        if key in seen_lines or per_file.get(mutant.path, 0) >= 2:
            continue
        seen_lines.add(key)
        per_file[mutant.path] = per_file.get(mutant.path, 0) + 1
        chosen.append(mutant)
        if len(chosen) >= limit:
            break
    return chosen


# --------------------------------------------------------------- test runner
def infer_test_command(repo: RepoFacts, test_files: list[CodeFile]) -> list[str] | None:
    """An allowlisted test command for the repository, or None."""
    languages = {item.language for item in test_files}
    if "python" in languages:
        if any("unittest" in item.text for item in test_files):
            has_tests_dir = any(item.path.startswith("tests/") for item in test_files)
            command = [sys.executable, "-m", "unittest", "discover", "-q"]
            if has_tests_dir:
                command = [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-q"]
            return command
        return [sys.executable, "-m", "pytest", "-q", "--disable-warnings"]
    if "go" in languages and shutil.which("go"):
        return ["go", "test", "./..."]
    if languages & {"javascript", "typescript"}:
        package = repo.file("package.json")
        if package is not None and '"test"' in package.text and shutil.which("npm"):
            return ["npm", "test", "--silent"]
    return None


def _copy_repo(source: str, target: str) -> bool:
    count = 0
    size = 0
    try:
        for root, dirs, files in os.walk(source):
            dirs[:] = [
                name
                for name in dirs
                if name not in IGNORE_DIRS and not os.path.islink(os.path.join(root, name))
            ]
            relative = os.path.relpath(root, source)
            for name in files:
                if name.endswith((".pyc", ".pyo")):
                    continue
                path = os.path.join(root, name)
                if os.path.islink(path):
                    continue
                try:
                    info = os.stat(path)
                except OSError:
                    continue
                count += 1
                size += info.st_size
                if count > COPY_MAX_FILES or size > COPY_MAX_BYTES:
                    return False
                destination = os.path.join(target, relative, name)
                os.makedirs(os.path.dirname(destination), exist_ok=True)
                shutil.copyfile(path, destination)
    except OSError:
        return False
    return True


def _failing_tests(output: str) -> list[str]:
    names: list[str] = []
    for line in output.splitlines():
        match = re.match(r"^(?:FAIL|ERROR):\s+([A-Za-z_][A-Za-z0-9_]*)", line.strip())
        if match is None:
            match = re.match(r"^FAILED\s+\S+::([A-Za-z_][A-Za-z0-9_]*)", line.strip())
        if match is None:
            match = re.match(r"^--- FAIL:\s+([A-Za-z_][A-Za-z0-9_]*)", line.strip())
        if match is not None and match.group(1) not in names:
            names.append(match.group(1))
        if len(names) >= 4:
            break
    return names


def _cache_root() -> str:
    root = os.environ.get("INTERVIEW_CACHE_DIR", "").strip()
    if root:
        return os.path.join(root, "mutation")
    base = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    return os.path.join(base, ".cache", "mutation")


def _cache_key(repo: RepoFacts, mutant: Mutant, command: list[str]) -> str:
    body = {
        "version": 1,
        "head": repo.head,
        "path": mutant.path,
        "line": mutant.line,
        "mutated": mutant.mutated,
        "command": command,
    }
    encoded = json.dumps(body, sort_keys=True, ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _cache_read(key: str) -> dict | None:
    path = os.path.join(_cache_root(), key + ".json")
    try:
        with open(path, "r", encoding="utf-8") as handle:
            value = json.load(handle)
    except (OSError, json.JSONDecodeError):
        return None
    return value if isinstance(value, dict) else None


def _cache_write(key: str, value: dict) -> None:
    folder = _cache_root()
    try:
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, key + ".json")
        temporary = path + ".tmp"
        with open(temporary, "w", encoding="utf-8") as handle:
            json.dump(value, handle, ensure_ascii=False)
        os.replace(temporary, path)
    except OSError:
        pass


def _baseline_key(repo: RepoFacts, command: list[str]) -> str:
    body = {"version": 1, "head": repo.head, "command": command, "baseline": True}
    encoded = json.dumps(body, sort_keys=True, ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _run_baseline(work: str, command: list[str], timeout: float) -> dict:
    """Run the unmutated suite first. A red baseline cannot witness a kill."""
    environment = dict(os.environ)
    environment["PYTHONDONTWRITEBYTECODE"] = "1"
    started = time.monotonic()
    try:
        done = subprocess.run(
            command,
            cwd=work,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            env=environment,
        )
    except subprocess.TimeoutExpired:
        return {"ok": False, "detail": "baseline test command timed out after %.0f s" % timeout, "seconds": round(time.monotonic() - started, 3)}
    except OSError as error:
        return {"ok": False, "detail": "baseline test command could not run: %s" % error, "seconds": round(time.monotonic() - started, 3)}
    return {
        "ok": done.returncode == 0,
        "detail": "baseline test command exited %d" % done.returncode,
        "seconds": round(time.monotonic() - started, 3),
    }


def _run_one(work: str, mutant: Mutant, command: list[str], timeout: float) -> dict:
    target = os.path.join(work, *mutant.path.split("/"))
    try:
        original_text = Path(target).read_text(encoding="utf-8", errors="replace")
    except OSError as error:
        return {"killed": None, "failing": [], "detail": "mutant file missing: %s" % error, "seconds": 0.0}
    lines = original_text.splitlines(keepends=True)
    if mutant.line > len(lines):
        return {"killed": None, "failing": [], "detail": "line no longer exists", "seconds": 0.0}
    old = lines[mutant.line - 1]
    ending = "\n" if old.endswith("\n") else ""
    lines[mutant.line - 1] = mutant.mutated.rstrip("\r\n") + ending
    environment = dict(os.environ)
    environment["PYTHONDONTWRITEBYTECODE"] = "1"
    started = time.monotonic()
    try:
        Path(target).write_text("".join(lines), encoding="utf-8")
        done = subprocess.run(
            command,
            cwd=work,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            env=environment,
        )
        output = (done.stdout or "") + "\n" + (done.stderr or "")
        killed = done.returncode != 0
        detail = "test command exited %d" % done.returncode
        failing = _failing_tests(output)
    except subprocess.TimeoutExpired:
        killed = None
        failing = []
        detail = "test command timed out after %.0f s" % timeout
    except OSError as error:
        killed = None
        failing = []
        detail = "test command could not run: %s" % error
    finally:
        try:
            Path(target).write_text(original_text, encoding="utf-8")
        except OSError:
            pass
    return {
        "killed": killed,
        "failing": failing,
        "detail": detail,
        "seconds": round(time.monotonic() - started, 3),
    }


def analyze(
    repo: RepoFacts,
    max_mutants: int = MAX_MUTANTS,
    run_tests: bool = True,
    timeout: float | None = None,
) -> list[Mutant]:
    """Generate mutants and decide which are load-bearing.

    Test execution is attempted only when ``run_tests`` is true, the repo path
    exists, tests exist, and an allowlisted command is available. Every failure
    falls back to the static oracle; it never raises into the interview.
    """
    count, test_files = repo.tests()
    if not test_files:
        return []
    mutants = _candidate_mutants(repo, limit=max_mutants)
    if not mutants:
        return []
    command = infer_test_command(repo, test_files) if run_tests else None
    work = None
    if command is not None and repo.path and os.path.isdir(repo.path):
        try:
            work = tempfile.mkdtemp(prefix="interview-mutation-")
            if not _copy_repo(repo.path, work):
                shutil.rmtree(work, ignore_errors=True)
                work = None
        except OSError:
            work = None
    seconds = RUN_TIMEOUT if timeout is None else max(1.0, float(timeout))
    baseline_note = "tests were not executed; identifiers on the line are referenced by tests"
    if work is not None and command is not None:
        key = _baseline_key(repo, command)
        baseline = _cache_read(key)
        if baseline is None:
            baseline = _run_baseline(work, command, seconds)
            _cache_write(key, baseline)
        if not baseline.get("ok"):
            # A suite that is already failing cannot tell us whether a mutant
            # broke anything. Throw the copy away and use the static oracle.
            shutil.rmtree(work, ignore_errors=True)
            work = None
            baseline_note = "the baseline test suite did not pass (%s)" % baseline.get("detail", "unknown")
    try:
        for mutant in mutants:
            if work is None or command is None:
                mutant.oracle = "static"
                mutant.killed = None
                mutant.detail = baseline_note
                continue
            key = _cache_key(repo, mutant, command)
            cached = _cache_read(key)
            if cached is None:
                cached = _run_one(work, mutant, command, seconds)
                _cache_write(key, cached)
            mutant.killed = cached.get("killed")
            mutant.failing = list(cached.get("failing") or [])
            mutant.detail = str(cached.get("detail") or "")
            mutant.seconds = float(cached.get("seconds") or 0.0)
            mutant.oracle = "test-kill" if mutant.killed is True else (
                "test-survived" if mutant.killed is False else "test-error"
            )
    finally:
        if work is not None:
            shutil.rmtree(work, ignore_errors=True)
    return mutants


# -------------------------------------------------------------------- probes
def _rubric(mutant: Mutant, repo: RepoFacts) -> tuple[tuple[str, ...], ...]:
    groups: list[tuple[str, ...]] = []
    seen: set[str] = set()
    for name in _identifiers(mutant.original):
        lowered = name.lower()
        if lowered in seen:
            continue
        seen.add(lowered)
        groups.append((name,))
        if len(groups) >= 3:
            break
    if len(groups) < 2:
        for token in re.findall(r"[A-Za-z_][A-Za-z0-9_]{2,}", mutant.path):
            lowered = token.lower()
            if lowered in seen or lowered in KEYWORDS or len(token) < 3:
                continue
            seen.add(lowered)
            groups.append((token,))
            if len(groups) >= 3:
                break
    groups.append(("fail", "break", "error", "raise", "crash", "assert"))
    groups.append(("because", "would", "without", "guard", "invariant", "condition", "otherwise"))
    return tuple(groups)


def _question(mutant: Mutant, project_name: str) -> str:
    original = _clip(mutant.original)
    mutated = _clip(mutant.mutated)
    if mutant.operator == "condition":
        return (
            "In %s, line %d is `%s`. If that condition were changed to `%s`, "
            "what behaviour in %s would fail first, and why?"
            % (mutant.path, mutant.line, original, mutated, project_name)
        )
    return (
        "In %s, line %d is `%s`. If that line became `%s`, what would break in %s, "
        "and which test would catch it?"
        % (mutant.path, mutant.line, original, mutated, project_name)
    )


def probe_from_mutant(repo: RepoFacts, project_name: str, mutant: Mutant, index: int) -> Probe:
    identifiers = _identifiers(mutant.original)
    tests = ", ".join(mutant.failing[:2])
    if mutant.oracle == "test-kill":
        reason = (
            "Counterfactual probe from mutation testing: changing %s line %d makes the "
            "repository's own tests fail%s." % (mutant.path, mutant.line, " (%s)" % tests if tests else "")
        )
    else:
        overlap = [name for name in identifiers if name.lower() in " ".join(
            item.text for item in repo.files if item.kind == "test"
        ).lower()]
        reason = (
            "Counterfactual probe from a static mutant at %s line %d: the test suite references "
            "%s, so reverting this line is expected to change behaviour."
            % (mutant.path, mutant.line, ", ".join(overlap[:3]) if overlap else "this code")
        )
    start = max(1, mutant.line - 1)
    end = min(repo.line_count(mutant.path), mutant.line + 1)
    return Probe(
        key="why_counterfactual_%d" % index,
        area="design_reasoning",
        level=3,
        project=project_name,
        question=_question(mutant, project_name),
        reason=reason,
        evidence=(code_evidence(repo, mutant.path, start, end),),
        rubric=_rubric(mutant, repo),
        follow_up="Which other behaviour depends on that line, and how would you test it?",
        tags=("why", "counterfactual", mutant.operator, mutant.oracle),
    )


def build_counterfactual_probes(
    repo: RepoFacts,
    project_name: str,
    max_probes: int = 2,
    run_tests: bool = True,
    timeout: float | None = None,
    max_mutants: int | None = None,
) -> list[Probe]:
    """Synthesize counterfactual probes for a repository-linked project.

    ``max_mutants`` defaults to the small interview budget
    ``max(MAX_MUTANTS, max_probes)``. A caller that can wait, or a benchmark
    against a real repository, can raise it to scan more candidate lines when
    the first few mutants are not killed by the test suite.
    """
    if repo is None:
        return []
    limit = max(MAX_MUTANTS, max_probes) if max_mutants is None else max(1, int(max_mutants))
    mutants = analyze(repo, max_mutants=limit, run_tests=run_tests, timeout=timeout)
    probes: list[Probe] = []
    for mutant in mutants:
        if mutant.killed is False or mutant.oracle in ("test-survived", "test-error"):
            continue
        if mutant.oracle == "static":
            identifiers = {name.lower() for name in _identifiers(mutant.original)}
            test_text = " ".join(item.text for item in repo.files if item.kind == "test").lower()
            if not any(name in test_text for name in identifiers):
                continue
        if len(_rubric(mutant, repo)) < 3:
            continue
        probes.append(probe_from_mutant(repo, project_name, mutant, len(probes)))
        if len(probes) >= max_probes:
            break
    return probes


__all__ = [
    "ENV_FLAG",
    "Mutant",
    "analyze",
    "build_counterfactual_probes",
    "enabled",
    "infer_test_command",
    "negate_condition",
    "perturb_constant",
    "probe_from_mutant",
]
