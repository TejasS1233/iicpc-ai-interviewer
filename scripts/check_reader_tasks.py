"""Check all seven reader tasks against a real local model, if one is configured.

Run:
    INTERVIEW_MODEL_CMD='.venv/Scripts/python.exe scripts/model_bridge.py' \
        .venv/Scripts/python.exe scripts/check_reader_tasks.py

Each task gets a small, valid input. The script prints whether the reply was
accepted, cached or replaced by the deterministic fallback, and how long the
call took. It makes no verdicts and changes no code.
"""
from __future__ import annotations

import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from app.engine import llm  # noqa: E402
from app.engine.resume import Requirement  # noqa: E402


def run(name: str, call) -> bool:
    started = time.monotonic()
    try:
        result = call()
    except Exception as exc:  # report, never hide
        print("%-24s ERROR  %s: %s" % (name, type(exc).__name__, exc))
        return False
    took = time.monotonic() - started
    status = getattr(result, "status", "unknown")
    used = getattr(result, "used", None)
    if used is None:
        # refine() returns a Refinement with a state and a source.
        accepted = bool(getattr(result, "used_model", False))
        detail = "%s / %s" % (getattr(result, "status", ""), getattr(result, "source", ""))
    else:
        accepted = bool(used)
        detail = status
    print("%-24s %-7s %.2fs  %s" % (name, "ok" if accepted else "fallback", took, detail))
    return accepted


def main() -> int:
    config = llm.task_config()
    if not config.enabled:
        print("no model configured; set INTERVIEW_MODEL_CMD first")
        return 2

    job_lines = (
        "- Must write clean Python and use PostgreSQL for persistent data\n"
        "- Must add unit tests with pytest for new code\n"
    )
    base = [
        Requirement(text="Write clean Python and use PostgreSQL for persistent data.", quote=job_lines.splitlines()[0], id="r1", category="must"),
        Requirement(text="Add unit tests with pytest for new code.", quote=job_lines.splitlines()[1], id="r2", category="must"),
    ]
    prose_jd = (
        "We are looking for a backend engineer. You must build APIs in Python and "
        "store data in PostgreSQL. You must write tests for every endpoint."
    )
    resume_text = (
        "Projects\n"
        "Cache Service\n"
        "- Built a cache in Python with Redis and unit tests in pytest.\n"
        "- Reduced lookup time by 40 percent.\n"
    )
    rubric = (("cache", "memory", "dict"), ("expiry", "ttl", "evict"))
    terms = ["cache", "expiry", "eviction", "tests", "postgresql", "python"]
    result = True

    result &= run("1 refine", lambda: llm.refine(base, job_lines, config))
    result &= run("2 paragraph_requirements", lambda: llm.paragraph_requirements(prose_jd, config))
    result &= run("3 resume_structure", lambda: llm.resume_structure(resume_text, "text", config))
    result &= run(
        "4 follow_up",
        lambda: llm.follow_up(
            question="How does the cache store entries, and what decides expiry?",
            answer="It keeps a dictionary in memory.",
            missing=("expiry", "eviction"),
            rubric=rubric,
            identifiers=("CacheStore", "evict"),
            asked=("What does the project do?",),
            config=config,
        ),
    )
    result &= run(
        "5 classify_question",
        lambda: llm.classify_question(
            "Why does the cache use expiry, and what happens on eviction?",
            terms,
            ("Cache Service",),
            config,
        ),
    )
    result &= run(
        "6 judge_answer",
        lambda: llm.judge_answer(
            "How does the cache work?",
            "It copies the table into RAM every second because a crash loses nothing.",
            rubric,
            config,
        ),
    )
    result &= run(
        "7 judge_answer_options",
        lambda: llm.judge_answer_options(
            "How does the cache store entries, and what decides expiry?",
            "It keeps a dictionary in memory and drops an entry when its TTL expires.",
            rubric,
            config,
        ),
    )
    print("all seven accepted" if result else "one or more tasks fell back to deterministic")
    return 0 if result else 1


if __name__ == "__main__":
    raise SystemExit(main())
