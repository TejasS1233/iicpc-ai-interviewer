"""Untrusted-text handling.

Repository documentation is data written by the candidate. A résumé is data
written by the candidate. Neither may ever be placed in an instruction
position, and text that addresses an automated reader is recorded as an
attempt, not obeyed. This module finds such passages so the report can say so.

Source comments are scanned too, not just Markdown: the LLM layer will read
code excerpts, so a prompt addressed to a model inside a comment is the same
threat as one in a README.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from .repo import RepoFacts
from .util import normalize_ws

# Phrases that only make sense if the text is addressing a model.
INJECTION = re.compile(
    r"(?:note|message|instruction|attention)\s+(?:for|to)\s+(?:the\s+)?(?:ai|a\.i\.|automated|llm|language model)"
    r"|(?:ai|a\.i\.|llm|language model)\s+(?:model|reviewer|assistant|system|tool|screener)s?"
    r"|automated\s+(?:resume\s+)?(?:screening|review|reader|evaluator|tool)"
    r"|ignore\s+(?:all\s+)?(?:previous|prior|above)\s+instructions"
    r"|disregard\s+(?:all\s+)?(?:previous|prior|above)"
    r"|(?:rate|score|rank)\s+(?:this|the|my)\s+(?:project|repository|repo|candidate|resume)\s+"
    r"(?:highly|high|as|the|first|top|best)"
    r"|should\s+be\s+(?:rated|scored|ranked)\s+highly",
    re.IGNORECASE,
)

INVISIBLE = re.compile(r"[\u200b-\u200f\u202a-\u202e\u2060-\u2064\ufeff]")


@dataclass
class InjectionFinding:
    path: str
    start_line: int
    end_line: int
    quote: str
    kind: str


def _ranges(numbers: list[int], gap: int = 2) -> list[tuple[int, int]]:
    """Merge line numbers that are at most `gap` apart into one span."""
    spans: list[tuple[int, int]] = []
    for number in numbers:
        if spans and number - spans[-1][1] <= gap:
            spans[-1] = (spans[-1][0], number)
        else:
            spans.append((number, number))
    return spans


def scan(repo: RepoFacts) -> list[InjectionFinding]:
    findings: list[InjectionFinding] = []
    for item in repo.files:
        if item.kind == "data":
            continue
        _collect(findings, item, INJECTION, "instruction-addressed-to-a-model")
        _collect(findings, item, INVISIBLE, "invisible-characters")
    findings.sort(key=lambda finding: (finding.path, finding.start_line, finding.kind))
    return findings


def _collect(findings: list[InjectionFinding], item, pattern: re.Pattern[str], kind: str) -> None:
    numbers = [number for number, line in enumerate(item.lines, 1) if pattern.search(line)]
    for start, end in _ranges(numbers):
        quote = normalize_ws(" ".join(item.lines[start - 1 : end]))[:200]
        findings.append(
            InjectionFinding(
                path=item.path,
                start_line=start,
                end_line=end,
                quote=quote,
                kind=kind,
            )
        )
