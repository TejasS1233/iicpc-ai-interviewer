"""Repository acquisition: branch fallback, fork detection, redaction, fences."""
from __future__ import annotations

import subprocess

import pytest

from app.ingest.repository import (
    RepositoryError,
    RepositoryService,
    RepositorySource,
    classify_fork,
    redact_url,
    validate_url,
)


def git(*args: str, cwd=None) -> str:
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


def make_repo(tmp_path, branch="main", remote=None):
    path = tmp_path / "repo"
    path.mkdir()
    git("init", "-b", branch, cwd=path)
    git("config", "user.name", "Candidate", cwd=path)
    git("config", "user.email", "candidate@mailbox.example", cwd=path)
    (path / "app.py").write_text("def handle(payload):\n    return payload\n", encoding="utf-8")
    git("add", "-A", cwd=path)
    git("commit", "-m", "initial", cwd=path)
    if remote:
        git("remote", "add", "origin", remote, cwd=path)
    return path


def test_local_acquisition_reports_a_citable_commit(tmp_path):
    path = make_repo(tmp_path)
    service = RepositoryService(cache_dir=str(tmp_path / "cache"), allow_network=False)
    acquired = service.acquire(RepositorySource(name="app", path=str(path)))
    assert acquired.branch == "main"
    assert len(acquired.commit) == 40
    assert acquired.source_kind == "local"
    assert acquired.fork is None
    assert acquired.to_dict()["origin"] == ""


def test_master_repository_falls_back_from_main(tmp_path):
    path = make_repo(tmp_path, branch="master")
    service = RepositoryService(cache_dir=str(tmp_path / "cache"), allow_network=False)
    acquired = service.acquire(RepositorySource(name="app", path=str(path), ref="main"))
    assert acquired.branch == "master"


def test_scope_is_carried_into_the_acquired_facts(tmp_path):
    path = make_repo(tmp_path)
    service = RepositoryService(cache_dir=str(tmp_path / "cache"), allow_network=False)
    acquired = service.acquire(RepositorySource(name="app", path=str(path), scope="services/api"))
    assert acquired.scope == "services/api"


def test_a_remote_owned_by_someone_else_is_a_fork(tmp_path):
    path = make_repo(tmp_path, remote="https://gitforge.example/mentor-labs/app")
    service = RepositoryService(cache_dir=str(tmp_path / "cache"), allow_network=False)
    acquired = service.acquire(
        RepositorySource(name="app", path=str(path), handles=("candidate",))
    )
    assert acquired.fork is True
    assert acquired.upstream == "mentor-labs"
    assert acquired.warnings


def test_a_remote_owned_by_the_candidate_is_not_a_fork(tmp_path):
    path = make_repo(tmp_path, remote="https://gitforge.example/candidate/app")
    service = RepositoryService(cache_dir=str(tmp_path / "cache"), allow_network=False)
    acquired = service.acquire(
        RepositorySource(name="app", path=str(path), handles=("candidate",))
    )
    assert acquired.fork is False
    assert acquired.upstream is None


def test_classify_fork_without_a_known_handle_is_unknown():
    assert classify_fork("https://gitforge.example/someone/app", ())[0] is None
    assert classify_fork("https://gitforge.example/someone/app", ("candidate",))[0] is True
    assert classify_fork("https://gitforge.example/candidate/app", ("candidate",))[0] is False


def test_network_is_off_by_default_in_the_ingestion_service(tmp_path):
    service = RepositoryService(cache_dir=str(tmp_path / "cache"), allow_network=False)
    with pytest.raises(RepositoryError):
        service.acquire(RepositorySource(name="app", url="https://gitforge.example/o/r"))


def test_forbidden_and_relative_urls_are_rejected():
    for url in ("file:///etc/passwd", "ext::sh -c whoami", "-uhttps://evil.example/x", "not-a-url"):
        with pytest.raises(RepositoryError):
            validate_url(url)


def test_tokens_are_redacted_from_reported_origins():
    assert "secret" not in redact_url("https://user:secret@gitforge.example/o/r")
    assert redact_url("https://gitforge.example/o/r") == "https://gitforge.example/o/r"
    assert "hunter2" not in redact_url("https://gitforge.example/o/r?token=hunter2")


def test_missing_path_and_missing_name_fail_loudly(tmp_path):
    service = RepositoryService(cache_dir=str(tmp_path / "cache"), allow_network=False)
    with pytest.raises(RepositoryError):
        service.acquire(RepositorySource(name="app", path=str(tmp_path / "absent")))
    with pytest.raises(RepositoryError):
        service.acquire(RepositorySource(name="", path=str(make_repo(tmp_path))))


def test_clone_size_helper_counts_files(tmp_path):
    from app.ingest.repository import _dir_bytes

    (tmp_path / "a.bin").write_bytes(b"x" * 10)
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "b.bin").write_bytes(b"y" * 5)
    assert _dir_bytes(str(tmp_path)) == 15


def test_git_timeout_becomes_a_repository_error(monkeypatch):
    import subprocess

    from app.ingest import repository

    def fake_run(*args, **kwargs):
        raise subprocess.TimeoutExpired(cmd="git", timeout=kwargs.get("timeout", 1))

    monkeypatch.setattr(repository.subprocess, "run", fake_run)
    with pytest.raises(RepositoryError, match="did not finish"):
        repository._run_git(["status"], timeout=1.0)


@pytest.mark.skipif(
    __import__("os").environ.get("INTERVIEW_NETWORK_TEST") != "1",
    reason="set INTERVIEW_NETWORK_TEST=1 to fetch real public repositories",
)
def test_public_github_and_gitlab_clone_and_reuse_cache(tmp_path):
    service = RepositoryService(cache_dir=str(tmp_path / "cache"), allow_network=True)
    for name, url in (
        ("hello", "https://github.com/octocat/Hello-World.git"),
        ("gitlab-test", "https://gitlab.com/gitlab-org/gitlab-test.git"),
    ):
        first = service.acquire(RepositorySource(name=name, url=url))
        second = service.acquire(RepositorySource(name=name, url=url))
        assert len(first.commit) == 40
        assert second.source_kind == "cache"
        assert second.commit == first.commit
