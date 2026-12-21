"""Measure follow-up acceptance with the local model, if one is configured.

Run:
    INTERVIEW_MODEL_CMD='.venv/Scripts/python.exe scripts/model_bridge.py' \
        .venv/Scripts/python.exe scripts/check_followup.py
"""
from __future__ import annotations

import os
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from app.engine import llm  # noqa: E402

CASES = [
    {
        "question": "How does the cache store entries, and what decides expiry?",
        "answer": "It keeps a dict in memory.",
        "missing": ("expiry", "eviction"),
        "rubric": (("cache", "dict", "memory", "store"), ("expiry", "ttl", "evict")),
        "identifiers": ["CacheStore", "evict"],
    },
    {
        "question": "Which part of the parser do you own, and where is the entry point?",
        "answer": "The parser reads files.",
        "missing": ("ownership",),
        "rubric": (("wrote", "built", "own"), ("parse", "parser", "token")),
        "identifiers": ["parse_document", "tokenize"],
    },
    {
        "question": "Why did you choose the current retry design?",
        "answer": "We retry three times.",
        "missing": ("reason",),
        "rubric": (("because", "why", "trade"), ("retry", "backoff", "sleep")),
        "identifiers": ["retry_request", "backoff"],
    },
]


def main() -> int:
    accepted = 0
    times: list[float] = []
    config = llm.Config(
        command=os.environ.get("INTERVIEW_MODEL_CMD", "").strip() or None,
        timeout=60.0,
        cache_dir=tempfile.mkdtemp(prefix="followup-check-"),
    )
    if not config.enabled:
        print("set INTERVIEW_MODEL_CMD first")
        return 2
    for index, case in enumerate(CASES, 1):
        began = time.perf_counter()
        result = llm.follow_up(
            question=case["question"],
            answer=case["answer"],
            missing=case["missing"],
            rubric=case["rubric"],
            identifiers=case["identifiers"],
            asked=["What does the project do?"],
            config=config,
        )
        elapsed = time.perf_counter() - began
        times.append(elapsed)
        if result.used:
            accepted += 1
            print("case %d: OK %.2fs Q=%s" % (index, elapsed, result.payload["question"]))
        else:
            print("case %d: no %.2fs status=%s" % (index, elapsed, result.status))
    print("accepted %d/%d, mean %.2fs, max %.2fs" % (accepted, len(CASES), sum(times) / len(times), max(times)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
