"""The build results the harness supplies, turned into citable facts.

`start` receives, for each repository, the build status, the commands run, the
exit codes and the paths of the captured log and run output. Those files are
the only place where "the tests really ran" can be seen, so a claim about
tests is checked against them as well as against the git tree.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from .util import normalize_ws

_RAN = re.compile(r"\bRan\s+(\d+)\s+tests?\b", re.IGNORECASE)
_PASSED_FAILED = re.compile(r"\b(\d+)\s+passed(?:,\s*(\d+)\s+failed)?\b", re.IGNORECASE)
_PASSING = re.compile(r"\b(\d+)\s+passing\b", re.IGNORECASE)
_TESTS_LINE = re.compile(r"^\s*(?:#\s*)?tests\s+(\d+)\s*$", re.IGNORECASE | re.MULTILINE)
_FAIL_LINE = re.compile(r"\b(?:FAILED|failing|failures?:\s*[1-9]|\d+\s+failed)\b", re.IGNORECASE)


@dataclass
class BuildFacts:
    repo: str
    status: str = "unknown"
    build_command: str = ""
    build_exit_code: int | None = None
    run_command: str = ""
    run_exit_code: int | None = None
    build_log: str = ""
    run_output: str = ""
    test_count: int | None = None
    test_failed: int | None = None
    summary_line: str = ""

    @classmethod
    def from_result(cls, result: dict) -> "BuildFacts":
        facts = cls(
            repo=str(result.get("repo", "")),
            status=str(result.get("status", "unknown")),
            build_command=str(result.get("build_command", "")),
            build_exit_code=result.get("build_exit_code"),
            run_command=str(result.get("run_command", "")),
            run_exit_code=result.get("run_exit_code"),
        )
        facts.build_log = _read(result.get("build_log_path"))
        facts.run_output = _read(result.get("run_output_path"))
        facts._parse()
        return facts

    def _parse(self) -> None:
        output = self.run_output or self.build_log
        for pattern, group in ((_RAN, 1), (_PASSING, 1)):
            match = pattern.search(output)
            if match is not None:
                self.test_count = int(match.group(group))
                break
        match = _PASSED_FAILED.search(output)
        if match is not None:
            self.test_count = int(match.group(1)) + int(match.group(2) or 0)
            self.test_failed = int(match.group(2) or 0)
        if self.test_count is None:
            match = _TESTS_LINE.search(output)
            if match is not None:
                self.test_count = int(match.group(1))
        if self.test_failed is None and _FAIL_LINE.search(output):
            self.test_failed = 1
        self.summary_line = _summary(output)

    @property
    def failed(self) -> bool:
        if self.status == "failure":
            return True
        if self.test_failed:
            return True
        return self.run_exit_code not in (0, None)

    def quote(self) -> str | None:
        """A real line from the log, for build evidence."""
        if self.summary_line:
            return self.summary_line
        for text in (self.run_output, self.build_log):
            for line in text.splitlines():
                stripped = normalize_ws(line)
                if stripped:
                    return stripped[:160]
        return None


def _read(path) -> str:
    if not isinstance(path, str) or not path:
        return ""
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as handle:
            return handle.read()
    except OSError:
        return ""


def _summary(text: str) -> str:
    """The most useful single line: a test summary if there is one."""
    lines = [normalize_ws(line) for line in text.splitlines() if normalize_ws(line)]
    if not lines:
        return ""
    for line in reversed(lines):
        if _RAN.search(line) or _PASSED_FAILED.search(line) or _PASSING.search(line):
            return line[:160]
    return lines[-1][:160]
