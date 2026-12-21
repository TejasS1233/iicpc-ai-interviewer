"""Fetch two small public repositories to check remote acquisition.

Run with network enabled:
    .venv/Scripts/python.exe scripts/check_fetch.py
"""
from __future__ import annotations

import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from app.ingest.repository import RepositoryError, RepositoryService, RepositorySource  # noqa: E402

TARGETS = [
    ("hello-github", "https://github.com/octocat/Hello-World.git"),
    ("gitlab-test", "https://gitlab.com/gitlab-org/gitlab-test.git"),
]


def main() -> int:
    service = RepositoryService(cache_dir=tempfile.mkdtemp(prefix="fetch-check-"), allow_network=True)
    failed = 0
    for name, url in TARGETS:
        try:
            first = service.acquire(RepositorySource(name=name, url=url))
            second = service.acquire(RepositorySource(name=name, url=url))
            cached = second.source_kind == "cache" and second.commit == first.commit
            print("%s: %s %s %s cached=%s" % (name, first.branch, first.commit[:10], first.source_kind, cached))
        except (RepositoryError, OSError) as error:
            failed += 1
            print("%s: FAILED %s" % (name, error))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
