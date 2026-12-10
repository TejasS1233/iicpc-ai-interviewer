"""Shared fixtures: the sample candidate bundles, cloned once per session.

The harness clones each bundle into its run folder. The tests do the same, but
into a temporary directory, so a test can never modify the starter kit.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
KIT = ROOT / "starter-kit"
CANDIDATES = KIT / "candidates"

sys.path.insert(0, str(ROOT))


def git(*args: str, cwd: Path | None = None) -> str:
    done = subprocess.run(
        ["git", "-c", "safe.directory=*", *args],
        cwd=str(cwd) if cwd else None,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    if done.returncode != 0:
        raise RuntimeError(done.stderr.decode("utf-8", "replace"))
    return done.stdout.decode("utf-8", "replace")


class Corpus:
    """A read-only view of the six sample candidates."""

    def __init__(self, root: Path):
        self.root = root

    def candidates(self) -> list[str]:
        return sorted(item.name for item in CANDIDATES.iterdir() if item.is_dir())

    def manifest(self, candidate: str) -> dict:
        return json.loads((CANDIDATES / candidate / "candidate.json").read_text(encoding="utf-8"))

    def resume(self, candidate: str) -> Path:
        return CANDIDATES / candidate / self.manifest(candidate)["resume"]["text"]

    def job(self, candidate: str) -> Path:
        return CANDIDATES / candidate / self.manifest(candidate)["job_description"]

    def repo_path(self, candidate: str, repo: str) -> Path:
        return self.root / candidate / repo

    def repo_names(self, candidate: str) -> list[str]:
        return [item["name"] for item in self.manifest(candidate)["repos"]]

    def build_results(self, candidate: str) -> list[dict]:
        folder = CANDIDATES / candidate
        results = []
        for item in self.manifest(candidate)["build_results"]:
            copy = dict(item)
            for key in ("build_log", "run_output"):
                relative = copy.pop(key, None)
                if relative:
                    copy[key + "_path"] = str((folder / relative).resolve())
            results.append(copy)
        return results


@pytest.fixture(scope="session")
def corpus(tmp_path_factory) -> Corpus:
    if shutil.which("git") is None:
        pytest.skip("git is not available")
    root = tmp_path_factory.mktemp("repos")
    for candidate in sorted(item.name for item in CANDIDATES.iterdir() if item.is_dir()):
        manifest = json.loads((CANDIDATES / candidate / "candidate.json").read_text(encoding="utf-8"))
        for repo in manifest["repos"]:
            bundle = CANDIDATES / candidate / repo["bundle"]
            dest = root / candidate / repo["name"]
            dest.parent.mkdir(parents=True, exist_ok=True)
            git(
                "-c",
                "core.logAllRefUpdates=false",
                "clone",
                "--template=",
                "-c",
                "core.logAllRefUpdates=false",
                str(bundle),
                str(dest),
            )
            git("-C", str(dest), "remote", "remove", "origin")
    return Corpus(root)


@pytest.fixture(scope="session")
def facts_for(corpus):
    from app.engine.repo import RepoFacts

    cache = {}

    def load(candidate: str, repo: str):
        key = (candidate, repo)
        if key not in cache:
            cache[key] = RepoFacts.load(repo, str(corpus.repo_path(candidate, repo)))
        return cache[key]

    return load
