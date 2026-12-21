"""Synthetic unseen-style personas, built from scratch in a temp folder.

The six sample candidates are not enough to trust a judge. This script builds
a new project, resume and job description that the engine has never seen, then
interviews four personas on it:

    fluent     a fluent author who states the facts
    nervous    the same facts, broken English, lower case, no articles
    bot        fluent, long, confident, no code facts (an AI answer)
    readme     repeats what a README would say, names no code

Run:  .venv/Scripts/python.exe scripts/personas.py
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.copilot import Interviewer  # noqa: E402
from app.engine import llm  # noqa: E402

LEDGER = '''"""LedgerLite: split group expenses in paise without rounding drift."""
import json
import os

MAX_MEMBERS = 200
TEMP_SUFFIX = ".tmp"


def split_amount(total_paise, weights):
    """Split total_paise by weights; the largest remainder keeps the sum exact."""
    # why: integer paise avoid float drift, and the remainder goes to the largest weight
    total_weight = sum(weights) or 1
    shares = [total_paise * weight // total_weight for weight in weights]
    left = total_paise - sum(shares)
    order = sorted(range(len(weights)), key=lambda index: (-weights[index], index))
    for index in order[:left]:
        shares[index] += 1
    return shares


def load_ledger(path):
    """Read one JSON object per line; a torn last line is skipped."""
    rows = []
    with open(path, "r", encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            try:
                rows.append(json.loads(line))
            except ValueError:
                continue
    return rows


def save_ledger(path, row):
    """Append one row, then fsync, because a crash must not lose a paid entry."""
    with open(path, "a", encoding="utf-8") as handle:
        handle.write(json.dumps(row, sort_keys=True) + "\\n")
        handle.flush()
        os.fsync(handle.fileno())
'''

TESTS = '''import unittest
from ledgerlite.ledger import split_amount, load_ledger


class SplitTests(unittest.TestCase):
    def test_split_keeps_the_total(self):
        shares = split_amount(100, [1, 1, 1])
        self.assertEqual(sum(shares), 100)

    def test_a_zero_weight_member_gets_nothing(self):
        shares = split_amount(100, [3, 0, 1])
        self.assertEqual(shares[1], 0)
'''

README = """# ledgerlite

A Python command-line tool that splits group expenses in paise.
Run `python -m ledgerlite split 100 1 1 1` to split an amount.
"""

RESUME = """Asha Devi
Guwahati, Assam | asha.devi@mailbox.example | https://gitforge.example/asha-devi

SKILLS
Languages: Python, SQL

PROJECTS
ledgerlite - expense splitting tool (Jan 2026 - Mar 2026)
https://gitforge.example/asha-devi/ledgerlite
- Wrote a Python command-line tool that splits group expenses in paise with exact integer arithmetic.
- Added unittest tests for split_amount and save_ledger.
- Stored entries in a JSON-lines ledger file with fsync.
"""

JOB = """# Software Engineer Intern

## Requirements

Must have:

- Python: write clear, tested scripts that read and transform data files.
- Testing: write automated tests and say what behaviour they protect.

Nice to have:

- SQL: write queries with joins.
"""


def _git(repo: str, *args: str, env: dict) -> None:
    done = subprocess.run(
        ["git", "-c", "user.name=Asha Devi", "-c", "user.email=asha.devi@mailbox.example", *args],
        cwd=repo,
        env=env,
        capture_output=True,
        text=True,
    )
    if done.returncode != 0:
        raise RuntimeError(done.stderr)


def build_scene(root: str) -> dict:
    """Create a git repository, a resume and a job description in `root`."""
    repo = os.path.join(root, "ledgerlite")
    os.makedirs(os.path.join(repo, "ledgerlite"), exist_ok=True)
    package = os.path.join(repo, "ledgerlite")
    with open(os.path.join(package, "ledger.py"), "w", encoding="utf-8") as handle:
        handle.write(LEDGER)
    with open(os.path.join(package, "__init__.py"), "w", encoding="utf-8") as handle:
        handle.write("")
    with open(os.path.join(repo, "test_ledger.py"), "w", encoding="utf-8") as handle:
        handle.write(TESTS)
    with open(os.path.join(repo, "README.md"), "w", encoding="utf-8") as handle:
        handle.write(README)
    with open(os.path.join(repo, "pyproject.toml"), "w", encoding="utf-8") as handle:
        handle.write('[project]\nname = "ledgerlite"\nversion = "0.1.0"\nrequires-python = ">=3.11"\n')

    env = dict(
        os.environ,
        GIT_AUTHOR_DATE="2026-02-01T10:00:00+0000",
        GIT_COMMITTER_DATE="2026-02-01T10:00:00+0000",
    )
    _git(repo, "init", "-b", "main", env=env)
    _git(repo, "add", "-A", env=env)
    _git(repo, "commit", "-m", "Add ledger split and save", env=env)

    env2 = dict(
        os.environ,
        GIT_AUTHOR_DATE="2026-02-03T10:00:00+0000",
        GIT_COMMITTER_DATE="2026-02-03T10:00:00+0000",
    )
    with open(os.path.join(repo, "test_ledger.py"), "a", encoding="utf-8") as handle:
        handle.write("\n    def test_load_skips_a_torn_line(self):\n        self.assertTrue(callable(load_ledger))\n")
    _git(repo, "add", "-A", env=env2)
    _git(repo, "commit", "-m", "Cover a torn ledger line", env=env2)

    resume = os.path.join(root, "resume.txt")
    job = os.path.join(root, "job.md")
    with open(resume, "w", encoding="utf-8") as handle:
        handle.write(RESUME)
    with open(job, "w", encoding="utf-8") as handle:
        handle.write(JOB)
    return {
        "resume": {"text_path": resume},
        "repos": [{"name": "ledgerlite", "url": "", "path": repo}],
        "job_description": {"path": job},
        "build_results": [],
    }


def _labels(probe) -> list[str]:
    return [group[0] for group in probe.rubric if group and group[0]]


def fluent(probe, interviewer) -> str:
    labels = _labels(probe)
    names = labels[:3]
    if probe.area == "ownership":
        return (
            "I wrote ledgerlite first as a single module, then I added the tests after save_ledger "
            "lost an entry in a crash. The commits show %s in the history."
            % ", ".join(names)
        ).strip()
    if probe.area == "design_reasoning":
        return (
            "It uses %s because the trade-off was exact integer paise instead of floats; "
            "the alternative would drift and the limit is a cheap cost." % ", ".join(names)
        ).strip()
    if "tests" in probe.tags:
        return (
            "The test in test_ledger.py asserts that %s keeps the total, and it would fail if "
            "the remainder went to the wrong member." % ", ".join(names)
        ).strip()
    return (
        "ledgerlite is a Python tool I built. It works in steps: %s reads the input, the split step "
        "updates the shares, and the save step returns the result." % ", ".join(names)
    ).strip()


def nervous(probe, interviewer) -> str:
    # Same facts, broken English: lower case, no articles, short phrases.
    return fluent(probe, interviewer).lower().replace("the ", "").replace(" i ", " me ")


def bot(probe, interviewer) -> str:
    return (
        "I designed and implemented a comprehensive, scalable solution with strong attention "
        "to detail and industry best practices. I collaborated effectively with stakeholders "
        "and delivered high quality results in a fast paced environment. "
        "My approach focused on robustness, maintainability and clear communication throughout."
    )


def readme(probe, interviewer) -> str:
    return (
        "It is a command-line tool that splits group expenses in paise. "
        "A user runs it to split an amount. It is written in Python."
    )


PERSONAS = {"fluent": fluent, "nervous": nervous, "bot": bot, "readme": readme}


def interview(scene: dict, persona: str, mode: str = "ai_only") -> tuple[dict, list[str], list]:
    interviewer = Interviewer()
    interviewer.start(scene["resume"], scene["repos"], scene["job_description"], scene["build_results"], mode)
    answerer = PERSONAS[persona]
    questions: list[str] = []
    for _ in range(10):
        suggestion = interviewer.suggest()
        if not suggestion.get("question"):
            break
        questions.append(suggestion["question"])
        probe = interviewer.last_suggested
        interviewer.asked(suggestion["question"])
        interviewer.record(answerer(probe, interviewer))
    report = interviewer.report()
    return report, questions, interviewer.turns


def shape(report: dict) -> dict:
    return {
        "verdict": report["verdict"],
        "skills": {area: skill["level"] for area, skill in report["skills"].items()},
        "job_fit": [entry["level"] for entry in report["job_fit"]],
        "projects": [(project["name"], project["verdict"]) for project in report["projects"]],
    }


def main() -> int:
    root = tempfile.mkdtemp(prefix="personas-")
    scene = build_scene(root)
    results = {}
    for name in PERSONAS:
        report, questions, _turns = interview(scene, name)
        results[name] = shape(report)
        personal = [q for q in questions if llm.PERSONAL.search(q)]
        print("%-8s verdict=%-12s skills=%s personal_q=%d" % (
            name, results[name]["verdict"], results[name]["skills"], len(personal)))
    same = results["fluent"] == results["nervous"]
    print("fluent == nervous:", same)
    print("bot is not Author:", results["bot"]["verdict"] != "Author")
    print("readme is not Author:", results["readme"]["verdict"] != "Author")
    return 0 if same and results["bot"]["verdict"] != "Author" and results["readme"]["verdict"] != "Author" else 1


if __name__ == "__main__":
    sys.exit(main())
