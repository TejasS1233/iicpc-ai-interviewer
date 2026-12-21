"""Repository acquisition: one service for local clones, remotes and monorepos.

The interview engine reads facts from a git object database, but a real product
cannot assume the candidate handed it a local clone. This service resolves the
source, picks the right branch, records where the code came from, detects a fork
of someone else's project, scopes a monorepo, caps what it will read, and caches
the result by content-addressed source key.

Design rules:

- The hot path is offline. Remote acquisition is an explicit, bounded step; a
  cached clone is reused without touching the network.
- A token is never placed in a URL or a log line. It is passed as one git
  header and redacted from every error message.
- Anything that narrows the evidence (shallow history, file cap, subdirectory)
  is recorded on the result so the report can say so.
- A fork is a fact about the remote owner, not a guess from the code. When the
  remote is unknown (the harness removes it), the result says unknown.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import shutil
import subprocess
import time
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from ..engine.repo import resolve_branch

REMOTE_SCHEMES = ("https://", "http://", "ssh://", "git://", "git@")
FORBIDDEN_SCHEMES = ("file://", "ext::", "fd::")
SAFE_NAME = re.compile(r"[^a-z0-9._-]+")


class RepositoryError(RuntimeError):
    """The source cannot be acquired safely or at all."""


@dataclass(frozen=True)
class RepositoryLimits:
    max_commits: int = 500
    max_files: int = 12000
    max_total_bytes: int = 128 * 1024 * 1024
    max_file_bytes: int = 512 * 1024
    timeout: float = 300.0


@dataclass(frozen=True)
class RepositorySource:
    name: str
    path: str | None = None
    url: str | None = None
    ref: str | None = None
    scope: str | None = None
    handles: tuple[str, ...] = ()

    def validate(self) -> None:
        if not self.name.strip():
            raise RepositoryError("the repository has no name")
        if not self.path and not self.url:
            raise RepositoryError("give a path or a url for %s" % self.name)
        if self.url and not self.path:
            validate_url(self.url)


@dataclass
class Acquired:
    name: str
    path: str
    branch: str
    commit: str
    scope: str | None = None
    source_kind: str = "local"
    origin_url: str = ""
    fork: bool | None = None
    upstream: str | None = None
    warnings: list[str] = field(default_factory=list)
    cache_key: str = ""
    shallow: bool = False
    truncated: bool = False

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "branch": self.branch,
            "commit": self.commit,
            "scope": self.scope,
            "source": self.source_kind,
            "origin": redact_url(self.origin_url),
            "fork": self.fork,
            "upstream": self.upstream,
            "shallow": self.shallow,
            "truncated": self.truncated,
            "warnings": list(self.warnings),
        }


def validate_url(url: str) -> None:
    lowered = url.strip().lower()
    if not lowered:
        raise RepositoryError("the repository URL is empty")
    if any(lowered.startswith(scheme) for scheme in FORBIDDEN_SCHEMES):
        raise RepositoryError("the repository URL uses a forbidden scheme")
    if lowered.startswith("-") or "\n" in lowered or "\r" in lowered:
        raise RepositoryError("the repository URL is not a valid remote")
    if not lowered.startswith(REMOTE_SCHEMES):
        raise RepositoryError("the repository URL must be https, ssh or git")


def normalize_repo_url(url: str | None) -> str:
    """A stable key for comparing project links with repository remotes.

    Scheme and host are lower-cased, a missing scheme is treated as https,
    a trailing ``.git`` and a trailing slash are removed, and ``git@host:owner/repo``
    becomes ``https://host/owner/repo``. Only URLs are normalised; an empty or
    non-link value returns an empty string.
    """
    if not url:
        return ""
    cleaned = url.strip().strip("<>()[],.;")
    if not cleaned:
        return ""
    cleaned = re.sub(r"[?#].*$", "", cleaned)
    ssh = re.match(r"^(?:[\w.-]+@)?([\w.-]+):(.+)$", cleaned)
    if ssh is not None and "://" not in cleaned:
        cleaned = "https://%s/%s" % (ssh.group(1), ssh.group(2).lstrip("/"))
    if "://" not in cleaned:
        cleaned = "https://" + cleaned
    parts = urlsplit(cleaned)
    if not parts.hostname:
        return ""
    path = re.sub(r"/+", "/", parts.path).strip("/")
    path = re.sub(r"\.git$", "", path, flags=re.IGNORECASE)
    if not path:
        return ""
    host = parts.hostname.lower()
    if parts.port:
        host += ":%d" % parts.port
    return "%s://%s/%s" % (parts.scheme.lower(), host, path.lower())


def repo_slug(url: str | None) -> str:
    """The lower-cased ``owner/repo`` or ``repo`` tail of a repository link."""
    normalized = normalize_repo_url(url)
    if not normalized:
        return ""
    path = urlsplit(normalized).path.strip("/")
    return path.lower()


def split_remote(url: str) -> tuple[str, str, str] | None:
    """Return (host, owner, repo) for the remote URL forms git accepts."""
    cleaned = url.strip()
    if cleaned.endswith(".git"):
        cleaned = cleaned[:-4]
    if "://" in cleaned:
        parts = urlsplit(cleaned)
        path = parts.path.strip("/")
        pieces = [piece for piece in path.split("/") if piece]
        if len(pieces) >= 2:
            return (parts.hostname or "").lower(), pieces[-2], pieces[-1]
        return None
    match = re.match(r"^(?:[\w.-]+@)?([\w.-]+):(.+)$", cleaned)
    if match is None:
        return None
    pieces = [piece for piece in match.group(2).strip("/").split("/") if piece]
    if len(pieces) < 2:
        return None
    return match.group(1).lower(), pieces[-2], pieces[-1]


def redact_url(url: str) -> str:
    if not url:
        return ""
    if "://" in url:
        parts = urlsplit(url)
        host = parts.hostname or ""
        if parts.port:
            host += ":%d" % parts.port
        return "%s://%s%s" % (parts.scheme, host, parts.path)
    return re.sub(r"(?i)(token|password|secret)=[^&@\s]+", r"\1=REDACTED", url)


def classify_fork(remote_url: str, handles: tuple[str, ...]) -> tuple[bool | None, str | None, str | None]:
    """Whether the remote owner is someone other than the candidate.

    Returns (is_fork, upstream_owner, host). Unknown stays None: a removed
    remote is not evidence of a fork.
    """
    remote = split_remote(remote_url)
    if remote is None:
        return None, None, None
    host, owner, _repo = remote
    if not handles:
        return None, owner, host
    wanted = {handle.casefold().lstrip("@") for handle in handles if handle.strip()}
    if owner.casefold() in wanted:
        return False, None, host
    return True, owner, host


class RepositoryService:
    def __init__(
        self,
        cache_dir: str,
        limits: RepositoryLimits | None = None,
        allow_network: bool = True,
        token_env: str = "GIT_TOKEN",
    ):
        self.cache_dir = cache_dir
        self.limits = limits or RepositoryLimits()
        self.allow_network = allow_network
        self.token_env = token_env

    def acquire(self, source: RepositorySource) -> Acquired:
        source.validate()
        if source.path:
            return self._local(source)
        return self._remote(source)

    # ------------------------------------------------------------------ local
    def _local(self, source: RepositorySource) -> Acquired:
        path = os.path.abspath(source.path or "")
        if not os.path.isdir(path):
            raise RepositoryError("the repository folder does not exist: %s" % path)
        _git(path, "rev-parse", "--is-inside-work-tree")
        branch = resolve_branch(path, source.ref or "main")
        commit = _git(path, "rev-parse", "%s^{commit}" % branch).strip()
        origin = _optional_git(path, "config", "--get", "remote.origin.url") or ""
        is_fork, upstream, _host = classify_fork(origin, source.handles)
        warnings: list[str] = []
        if is_fork:
            warnings.append("the remote owner is %s, not the candidate; ownership is probed explicitly" % upstream)
        return Acquired(
            name=source.name,
            path=path,
            branch=branch,
            commit=commit,
            scope=source.scope,
            source_kind="local",
            origin_url=origin,
            fork=is_fork,
            upstream=upstream,
            warnings=warnings,
            cache_key=_cache_key(source.url or path, source.ref or branch),
        )

    # ----------------------------------------------------------------- remote
    def _remote(self, source: RepositorySource) -> Acquired:
        if not self.allow_network:
            raise RepositoryError("network acquisition is disabled; provide a local clone")
        validate_url(source.url or "")
        key = _cache_key(source.url or "", source.ref or "HEAD")
        target = os.path.join(self.cache_dir, "%s-%s" % (_safe_name(source.name), key[:12]))
        lock = target + ".lock"
        os.makedirs(self.cache_dir, exist_ok=True)
        with _Lock(lock, self.limits.timeout):
            metadata = self._cached(target)
            if metadata is not None:
                return self._restore(source, metadata)
            shutil.rmtree(target, ignore_errors=True)
            self._clone(source, target)
            total = _dir_bytes(target)
            if total > self.limits.max_total_bytes:
                shutil.rmtree(target, ignore_errors=True)
                raise RepositoryError(
                    "the clone is %.1f MB, above the %d MB limit for a repository"
                    % (total / (1024 * 1024), self.limits.max_total_bytes // (1024 * 1024))
                )
            branch = resolve_branch(target, source.ref or "main")
            commit = _git(target, "rev-parse", "%s^{commit}" % branch).strip()
            origin = source.url or ""
            is_fork, upstream, _host = classify_fork(origin, source.handles)
            shallow = _optional_git(target, "rev-parse", "--is-shallow-repository") == "true"
            warnings: list[str] = []
            if shallow:
                warnings.append(
                    "history is shallow (at most %d commits); authorship share is a lower bound" % self.limits.max_commits
                )
            if is_fork:
                warnings.append("the remote owner is %s, not the candidate; ownership is probed explicitly" % upstream)
            acquired = Acquired(
                name=source.name,
                path=target,
                branch=branch,
                commit=commit,
                scope=source.scope,
                source_kind="remote",
                origin_url=origin,
                fork=is_fork,
                upstream=upstream,
                warnings=warnings,
                cache_key=key,
                shallow=shallow,
            )
            self._write_metadata(target, acquired)
            return acquired

    def _cached(self, target: str) -> dict | None:
        manifest = os.path.join(target, "acquisition.json")
        if not os.path.exists(manifest):
            return None
        try:
            with open(manifest, "r", encoding="utf-8") as handle:
                data = json.load(handle)
        except (OSError, json.JSONDecodeError):
            return None
        if not isinstance(data, dict) or data.get("version") != 1:
            return None
        try:
            _git(target, "rev-parse", "--is-bare-repository")
        except (OSError, RepositoryError):
            return None
        return data

    def _restore(self, source: RepositorySource, metadata: dict) -> Acquired:
        target = os.path.join(self.cache_dir, "%s-%s" % (_safe_name(source.name), str(metadata["key"])[:12]))
        branch = resolve_branch(target, metadata.get("branch") or source.ref or "main")
        commit = _git(target, "rev-parse", "%s^{commit}" % branch).strip()
        if commit != metadata.get("commit"):
            # A cached branch has moved or the cache was tampered with. The
            # clone is still usable, but the recorded commit must not be
            # reported as the one read.
            metadata = dict(metadata)
            metadata["commit"] = commit
        warnings = list(metadata.get("warnings") or [])
        return Acquired(
            name=source.name,
            path=target,
            branch=branch,
            commit=commit,
            scope=source.scope,
            source_kind="cache",
            origin_url=metadata.get("origin", ""),
            fork=metadata.get("fork"),
            upstream=metadata.get("upstream"),
            warnings=warnings,
            cache_key=str(metadata.get("key") or ""),
            shallow=bool(metadata.get("shallow")),
        )

    def _clone(self, source: RepositorySource, target: str) -> None:
        args = [
            "clone",
            "--bare",
            "--no-tags",
            "--single-branch",
            "--depth",
            str(self.limits.max_commits),
            "--filter=blob:limit=%d" % self.limits.max_file_bytes,
        ]
        if source.ref and source.ref not in ("HEAD", "auto"):
            args.extend(["--branch", source.ref])
        args.extend([source.url or "", target])
        token = os.environ.get(self.token_env, "").strip()
        env = _git_env()
        if token and (source.url or "").lower().startswith("https://"):
            header = "Authorization: Basic " + base64.b64encode(("x-access-token:" + token).encode("utf-8")).decode("ascii")
            env["GIT_CONFIG_COUNT"] = "1"
            env["GIT_CONFIG_KEY_0"] = "http.extraHeader"
            env["GIT_CONFIG_VALUE_0"] = header
        try:
            _run_git(args, env=env, timeout=self.limits.timeout)
        except RepositoryError as error:
            shutil.rmtree(target, ignore_errors=True)
            raise RepositoryError("could not clone %s: %s" % (redact_url(source.url or ""), error))

    def _write_metadata(self, target: str, acquired: Acquired) -> None:
        payload = {
            "version": 1,
            "name": acquired.name,
            "key": acquired.cache_key,
            "branch": acquired.branch,
            "commit": acquired.commit,
            "origin": redact_url(acquired.origin_url),
            "fork": acquired.fork,
            "upstream": acquired.upstream,
            "shallow": acquired.shallow,
            "warnings": acquired.warnings,
        }
        path = os.path.join(target, "acquisition.json")
        temporary = path + ".tmp"
        with open(temporary, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, sort_keys=True)
        os.replace(temporary, path)


# ------------------------------------------------------------------- helpers
class _Lock:
    def __init__(self, path: str, timeout: float):
        self.path = path
        self.timeout = timeout
        self.fd: int | None = None

    def __enter__(self):
        began = time.monotonic()
        while True:
            try:
                self.fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                os.write(self.fd, str(os.getpid()).encode("ascii"))
                return self
            except FileExistsError:
                try:
                    age = time.monotonic() - os.path.getmtime(self.path)
                except OSError:
                    age = 0.0
                if age > self.timeout:
                    try:
                        os.remove(self.path)
                    except OSError:
                        pass
                    continue
                if time.monotonic() - began > self.timeout:
                    raise RepositoryError("timed out waiting for the repository cache lock")
                time.sleep(0.05)

    def __exit__(self, *_exc):
        if self.fd is not None:
            try:
                os.close(self.fd)
            except OSError:
                pass
        try:
            os.remove(self.path)
        except OSError:
            pass


def _git_env() -> dict:
    env = dict(os.environ)
    env["GIT_TERMINAL_PROMPT"] = "0"
    env["GIT_ASKPASS"] = "echo"
    env["GIT_LFS_SKIP_SMUDGE"] = "1"
    env.pop("GIT_CONFIG_COUNT", None)
    env.pop("GIT_CONFIG_KEY_0", None)
    env.pop("GIT_CONFIG_VALUE_0", None)
    return env


def _dir_bytes(path: str) -> int:
    total = 0
    for root, _dirs, files in os.walk(path):
        for name in files:
            try:
                total += os.path.getsize(os.path.join(root, name))
            except OSError:
                continue
    return total


def _run_git(args: list[str], env: dict | None = None, timeout: float = 300.0) -> str:
    command = ["git", "-c", "safe.directory=*", "-c", "core.hooksPath=/dev/null", *args]
    try:
        done = subprocess.run(
            command,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=env or _git_env(),
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired:
        raise RepositoryError("git did not finish within %.0f s" % timeout)
    if done.returncode != 0:
        message = done.stderr.decode("utf-8", "replace").strip().replace("\n", " ")
        raise RepositoryError(redact_url(message)[:500] or "git exited %d" % done.returncode)
    return done.stdout.decode("utf-8", "replace")


def _git(path: str, *args: str) -> str:
    return _run_git(["-C", path, *args], timeout=60.0)


def _optional_git(path: str, *args: str) -> str | None:
    try:
        return _git(path, *args).strip()
    except (OSError, RepositoryError, subprocess.TimeoutExpired):
        return None


def _cache_key(url: str, ref: str) -> str:
    return hashlib.sha256(("%s\0%s" % (url.strip(), ref.strip())).encode("utf-8")).hexdigest()


def _safe_name(name: str) -> str:
    cleaned = SAFE_NAME.sub("-", name.lower()).strip("-")
    return cleaned[:40] or "repo"
