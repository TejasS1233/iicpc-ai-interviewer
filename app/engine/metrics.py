"""Deterministic repository metrics for deeper, evidence-anchored questions.

These metrics follow the shape used by repository-health dashboards (commit
shape, rework hotspots, bus factor, test coverage by line ratio, declared
dependencies, code smells, tags and project hygiene). Every value is derived
from `RepoFacts` on the branch that was read. Nothing calls a model, reads the
clock, or touches the network. GitHub issue and pull-request counts are not
available offline, so they are not reported and never guessed.
"""
from __future__ import annotations

import re

from .repo import RepoFacts
from .verify import declared_dependencies

_TODO = re.compile(r"\b(?:TODO|FIXME|HACK|XXX)\b")
_DEBUG = re.compile(
    r"\bconsole\.(?:log|debug|info|warn|error)\b|\bprint\s*\(|\bprintln\s*\(|\bSystem\.out\.println\b|\bdebugger\s*;"
)
_LICENSE_PATH = re.compile(r"^(?:licen[cs]e|copying)(?:\.|$)", re.IGNORECASE)
_HYGIENE_CI = re.compile(r"^\.github/workflows/", re.IGNORECASE)
_NON_PRODUCT = re.compile(
    r"(?:^|/)(?:demo|demos|example|examples|sample|samples|bench|benchmark|fixture|fixtures)(?:/|\.|$)"
    r"|(?:^|/)(?:demo|example|sample)[\w.-]*\.\w+$",
    re.IGNORECASE,
)


def _source_files(repo: RepoFacts):
    return [item for item in repo.files if item.kind == "source"]


def _test_files(repo: RepoFacts):
    return [item for item in repo.files if item.kind == "test"]


def _commit_shape(repo: RepoFacts) -> dict:
    commits = repo.commits
    if not commits:
        return {
            "commits": 0,
            "mean_files": 0.0,
            "max_files": 0,
            "bulk_share": 0.0,
            "single_file_commits": 0,
            "multi_file_commits": 0,
            "first_date": "",
            "last_date": "",
        }
    sizes = [commit.size for commit in commits]
    largest = repo.largest_commit()
    first = repo.first_commit()
    last = repo.latest_commit()
    return {
        "commits": len(commits),
        "mean_files": round(sum(sizes) / len(sizes), 2),
        "max_files": largest.size if largest is not None else 0,
        "bulk_share": min(1.0, round(repo.bulk_ratio(), 2)),
        "single_file_commits": sum(1 for size in sizes if size <= 1),
        "multi_file_commits": sum(1 for size in sizes if size >= 2),
        "first_date": first.date if first is not None else "",
        "last_date": last.date if last is not None else "",
    }


def _rework(repo: RepoFacts) -> dict:
    touches: dict[str, list[str]] = {}
    churn = 0
    for commit in repo.commits:
        churn += commit.added + commit.deleted
        for path in commit.files:
            touches.setdefault(path, []).append(commit.sha)
    ranked = sorted(touches.items(), key=lambda pair: (-len(pair[1]), pair[0]))
    repeated = [path for path, shas in ranked if len(shas) >= 3]
    total_changes = sum(len(shas) for shas in touches.values())
    repeated_changes = sum(len(touches[path]) for path in repeated)
    top_file, top_shas = ranked[0] if ranked else ("", [])
    source_paths = {item.path for item in repo.files if item.kind == "source"}
    source_ranked = [(path, len(shas)) for path, shas in ranked if path in source_paths and len(shas) >= 2]
    source_top = source_ranked[0] if source_ranked else ("", 0)
    return {
        "files_changed": len(touches),
        "repeated_files": len(repeated),
        "top_file": top_file,
        "top_changes": len(top_shas),
        "top_source_file": source_top[0],
        "top_source_changes": source_top[1],
        "rework_share": round(repeated_changes / total_changes, 2) if total_changes else 0.0,
        "churn": churn,
    }


def _bus_factor(repo: RepoFacts) -> dict:
    authors = repo.author_counts()
    total = sum(count for _name, count in authors)
    if not authors or not total:
        return {
            "authors": 0,
            "top_author": "",
            "top_author_share": 0.0,
            "bus_factor": 0,
            "author_counts": [],
            "committer_provenance": repo.committer_summary(),
        }
    needed = total * 0.5
    covered = 0
    factor = 0
    for _name, count in authors:
        covered += count
        factor += 1
        if covered >= needed:
            break
    top_name, top_count = authors[0]
    return {
        "authors": len(authors),
        "top_author": top_name,
        "top_author_share": round(top_count / total, 2),
        "bus_factor": factor,
        "author_counts": [{"author": name, "commits": count} for name, count in authors[:5]],
        "committer_provenance": repo.committer_summary(),
    }


def _tests(repo: RepoFacts) -> dict:
    test_files = _test_files(repo)
    source_files = _source_files(repo)
    source_lines = sum(len(item.lines) for item in source_files)
    test_lines = sum(len(item.lines) for item in test_files)
    test_text = "\n".join(item.text for item in test_files).lower()
    untested: list[str] = []
    for item in source_files:
        stem = item.path.rsplit("/", 1)[-1].rsplit(".", 1)[0].lower()
        if len(stem) < 3:
            continue
        if stem not in test_text and item.path.lower() not in test_text:
            untested.append(item.path)
    untested.sort(key=lambda path: (-repo.line_count(path), path))
    return {
        "test_files": len(test_files),
        "test_functions": repo.test_function_count(),
        "source_files": len(source_files),
        "source_lines": source_lines,
        "test_lines": test_lines,
        "test_to_source": round(test_lines / source_lines, 2) if source_lines else 0.0,
        "untested_file": untested[0] if untested else "",
        "untested_count": len(untested),
    }


def _smells(repo: RepoFacts) -> dict:
    todo = 0
    debug = 0
    long_lines = 0
    max_line = 0
    worst: dict = {"kind": "", "path": "", "line": 0}
    for item in _source_files(repo):
        if _NON_PRODUCT.search(item.path):
            continue
        for number, line in enumerate(item.lines, 1):
            length = len(line)
            if length > max_line:
                max_line = length
            if length > 120:
                long_lines += 1
                if not worst["kind"]:
                    worst = {"kind": "long_line", "path": item.path, "line": number}
            if _TODO.search(line):
                todo += 1
                if not worst["kind"]:
                    worst = {"kind": "todo", "path": item.path, "line": number}
            if _DEBUG.search(line):
                debug += 1
                if not worst["kind"]:
                    worst = {"kind": "debug", "path": item.path, "line": number}
    return {
        "todo": todo,
        "debug": debug,
        "long_lines": long_lines,
        "max_line_length": max_line,
        "first": worst,
    }


def _dependencies(repo: RepoFacts) -> dict:
    names = declared_dependencies(repo)
    return {"count": len(names), "names": names[:12]}


def _hygiene(repo: RepoFacts) -> dict:
    paths = repo.paths
    return {
        "tags": len(repo.tags),
        "tag_names": list(repo.tags[:5]),
        "has_license": any(_LICENSE_PATH.search(path) is not None for path in paths),
        "has_ci": any(_HYGIENE_CI.search(path) is not None for path in paths),
        "has_readme": repo.readme is not None,
        "has_manifest": bool(repo.manifests),
    }


def repo_metrics(repo: RepoFacts) -> dict:
    """All deterministic repository metrics, in one JSON-ready dictionary."""
    return {
        "commit_shape": _commit_shape(repo),
        "rework": _rework(repo),
        "bus_factor": _bus_factor(repo),
        "tests": _tests(repo),
        "smells": _smells(repo),
        "dependencies": _dependencies(repo),
        "hygiene": _hygiene(repo),
    }


def manifest_line(repo: RepoFacts, dependency: str) -> tuple[str, int, int] | None:
    """The first manifest line that names a dependency, as a code block."""
    lowered = dependency.lower()
    for item in sorted(repo.manifests, key=lambda entry: entry.path):
        for number, line in enumerate(item.lines, 1):
            if lowered in line.lower():
                return item.path, number, number
    return None
