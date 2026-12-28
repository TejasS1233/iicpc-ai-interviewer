"""Canonical git author identity resolution and commit attribution.

Git records raw display strings (``%an`` / ``%ae``) per commit, so one person
who commits locally as ``rakheOmar <rakheomar@outlook.com>`` and via the GitHub
web UI as ``Omar Rakhe <rakheomar@outlook.com>`` looks like two separate
authors. Bots such as ``dependabot[bot]`` also appear as human contributors,
and ``Co-authored-by:`` trailers are invisible unless parsed from commit bodies.

Meanwhile, git **committer** metadata (``%cn`` / ``%ce``) records who applied
or merged a commit (often ``GitHub <noreply@github.com>`` for web edits and
squash merges), so it is kept strictly as provenance metadata and never folded
into authorship counts.

Nothing here calls a model, reads the clock, or touches the network.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .util import tokens

_GENERIC_EMAILS = frozenset(
    {
        "",
        "noreply@github.com",
        "none",
        "unknown",
        "root@localhost",
        "user@localhost",
    }
)

_GENERIC_NAMES = frozenset(
    {
        "",
        "unknown",
        "user",
        "admin",
        "root",
        "author",
        "developer",
        "github",
    }
)

_BOT_NAME = re.compile(
    r"\[bot\]$|(?:^|[-_\s])(?:dependabot|renovate|greenkeeper|snyk-bot|codecov|github-actions|pre-commit-ci|allcontributors|mergify)(?:$|[-_\s])",
    re.IGNORECASE,
)

_BOT_EMAIL = re.compile(
    r"\[bot\]@|^(?:dependabot|renovate|greenkeeper|snyk-bot|github-actions|pre-commit-ci|allcontributors|mergify)(?:[+-].*)?@|noreply@github\.com$",
    re.IGNORECASE,
)

_GH_NOREPLY = re.compile(
    r"^(?:(?P<id>\d+)\+)?(?P<login>[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?)@users\.noreply\.github\.com$",
    re.IGNORECASE,
)

_CO_AUTHOR = re.compile(
    r"(?im)^\s*co-authored-by:\s*(?P<name>[^<\r\n]+?)\s*<\s*(?P<email>[^>\r\n]+?)\s*>\s*$"
)

_REMOTE_OWNER = re.compile(
    r"^(?:https?://|ssh://|git://|git@)(?:[^@/]+@)?[^/:]+[:/](?P<owner>[^/]+)/[^/]+",
    re.IGNORECASE,
)


def is_bot(name: str, email: str = "") -> bool:
    """True when an author entry clearly represents an automation/bot account."""
    cleaned_name = (name or "").strip()
    cleaned_email = (email or "").strip().lower()
    if cleaned_name.lower() == "github" and cleaned_email == "noreply@github.com":
        return True
    if _BOT_NAME.search(cleaned_name):
        return True
    if cleaned_email and _BOT_EMAIL.search(cleaned_email):
        return True
    return False


def normalize_email(email: str) -> str:
    """Case-insensitive normalized email, or ``""`` for generic placeholders."""
    cleaned = (email or "").strip().lower()
    if cleaned in _GENERIC_EMAILS:
        return ""
    return cleaned


def github_noreply_parts(email: str) -> tuple[str, str] | None:
    """Return ``(numeric_id_or_empty, login_lower)`` for GitHub noreply emails."""
    match = _GH_NOREPLY.match((email or "").strip())
    if match is None:
        return None
    return match.group("id") or "", match.group("login").lower()


def extract_owner_handle(url: str | None) -> str:
    """Lower-cased owner/org slug from a git remote URL, or ``""``."""
    if not url:
        return ""
    match = _REMOTE_OWNER.match(url.strip())
    if match is None:
        return ""
    return match.group("owner").strip().lower()


def parse_co_authors(body: str) -> tuple[tuple[str, str], ...]:
    """Extract unique ``(name, email)`` pairs from ``Co-authored-by:`` trailers."""
    if not body:
        return ()
    found: list[tuple[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for match in _CO_AUTHOR.finditer(body):
        name = match.group("name").strip()
        email = match.group("email").strip()
        key = (name.lower(), email.lower())
        if not name and not email:
            continue
        if key in seen:
            continue
        seen.add(key)
        found.append((name, email))
    return tuple(found)


def _normalize_name(name: str) -> str:
    return re.sub(r"\s+", " ", (name or "").strip()).lower()


def _name_slug(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", (value or "").lower())


def _is_multi_word(name: str) -> bool:
    return len([part for part in name.strip().split() if part]) >= 2


@dataclass(frozen=True)
class CanonicalIdentity:
    key: str
    display_name: str
    names: tuple[str, ...] = ()
    emails: tuple[str, ...] = ()
    handles: tuple[str, ...] = ()
    authored_commits: int = 0
    co_authored_commits: int = 0
    commits: int = 0
    is_bot: bool = False


@dataclass
class IdentityMap:
    identities: tuple[CanonicalIdentity, ...]
    _by_signature: dict[tuple[str, str], str] = field(default_factory=dict)
    _by_key: dict[str, CanonicalIdentity] = field(default_factory=dict)

    def key_for(self, name: str, email: str = "") -> str | None:
        return self._by_signature.get((_normalize_name(name), normalize_email(email)))

    def author_counts(self, include_bots: bool = False) -> list[tuple[str, int]]:
        items = [
            (ident.display_name, ident.commits)
            for ident in self.identities
            if include_bots or not ident.is_bot
        ]
        items.sort(key=lambda pair: (-pair[1], pair[0].lower(), pair[0]))
        return items

    def human_commit_total(self) -> int:
        return sum(ident.commits for ident in self.identities if not ident.is_bot)

    def _matches_identity(
        self,
        ident: CanonicalIdentity,
        candidate_name: str,
        handles: tuple[str, ...] = (),
        repo_owner: str = "",
    ) -> bool:
        if ident.is_bot:
            return False
        wanted_lower = _normalize_name(candidate_name)
        wanted_tokens = {token for token in tokens((candidate_name or "").replace(".", " ")) if len(token) > 2}
        handle_set = {item.strip().lower().lstrip("@") for item in handles if item and item.strip()}
        if repo_owner:
            # Only treat repo_owner as a strong alias if it also matches the
            # candidate's handles or shares at least one name token/slug.
            owner_slug = _name_slug(repo_owner)
            if owner_slug and (
                repo_owner.lower() in handle_set
                or (wanted_tokens and any(tok in owner_slug for tok in wanted_tokens))
            ):
                handle_set.add(repo_owner.lower())

        for raw_name in ident.names:
            lowered = _normalize_name(raw_name)
            if wanted_lower and lowered == wanted_lower:
                return True
            if lowered in handle_set or _name_slug(raw_name) in {_name_slug(h) for h in handle_set if h}:
                return True
            have_tokens = {token for token in tokens(raw_name.replace(".", " ")) if len(token) > 2}
            if wanted_tokens and have_tokens and (wanted_tokens & have_tokens):
                return True
            # Handle concatenated single-token usernames when they contain all
            # substantive tokens of the candidate's full name (e.g. "rakheOmar"
            # contains both "rakhe" and "omar").
            if len(wanted_tokens) >= 2:
                slug = _name_slug(raw_name)
                if slug and all(tok in slug for tok in wanted_tokens):
                    return True
        for h in ident.handles:
            if h.lower() in handle_set:
                return True
        return False

    def match_candidate(
        self,
        candidate_name: str,
        handles: tuple[str, ...] = (),
        repo_owner: str = "",
    ) -> set[str]:
        """Return canonical keys belonging to the candidate."""
        return {
            ident.key
            for ident in self.identities
            if self._matches_identity(ident, candidate_name, handles=handles, repo_owner=repo_owner)
        }

    def commit_matches(
        self,
        commit,
        candidate_name: str,
        handles: tuple[str, ...] = (),
        repo_owner: str = "",
    ) -> bool:
        keys = self.match_candidate(candidate_name, handles=handles, repo_owner=repo_owner)
        if not keys:
            return False
        primary_key = self.key_for(commit.author, getattr(commit, "email", ""))
        if primary_key in keys:
            return True
        for co_name, co_email in getattr(commit, "co_authors", ()) or ():
            if self.key_for(co_name, co_email) in keys:
                return True
        return False


def resolve_identities(commits) -> IdentityMap:
    """Resolve commit author + co-author signatures into canonical identities."""
    signatures: list[tuple[str, str]] = []
    raw_names: dict[tuple[str, str], dict[str, int]] = {}
    authored_counts: dict[tuple[str, str], int] = {}
    co_authored_counts: dict[tuple[str, str], int] = {}
    commit_sets: dict[tuple[str, str], set[str]] = {}
    sig_bot: dict[tuple[str, str], bool] = {}

    def _register(name: str, email: str, sha: str, is_co: bool) -> None:
        norm_name = _normalize_name(name)
        norm_email = normalize_email(email)
        sig = (norm_name, norm_email)
        if sig not in raw_names:
            signatures.append(sig)
            raw_names[sig] = {}
            authored_counts[sig] = 0
            co_authored_counts[sig] = 0
            commit_sets[sig] = set()
            sig_bot[sig] = is_bot(name, email)
        label = (name or "").strip() or (email or "").strip() or "unknown"
        raw_names[sig][label] = raw_names[sig].get(label, 0) + 1
        if is_co:
            co_authored_counts[sig] += 1
        else:
            authored_counts[sig] += 1
        commit_sets[sig].add(sha)

    for commit in commits:
        sha = commit.sha
        _register(commit.author, getattr(commit, "email", ""), sha, is_co=False)
        for co_name, co_email in getattr(commit, "co_authors", ()) or ():
            _register(co_name, co_email, sha, is_co=True)

    if not signatures:
        return IdentityMap(identities=())

    parent = {sig: sig for sig in signatures}

    def find(sig: tuple[str, str]) -> tuple[str, str]:
        while parent[sig] != sig:
            parent[sig] = parent[parent[sig]]
            sig = parent[sig]
        return sig

    def union(a: tuple[str, str], b: tuple[str, str]) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    # Index non-bot signatures by strong identity anchors: email, GitHub
    # noreply numeric ID, GitHub noreply login, and exact non-generic name.
    by_email: dict[str, tuple[str, str]] = {}
    by_gh_id: dict[str, tuple[str, str]] = {}
    by_gh_login: dict[str, tuple[str, str]] = {}
    by_name: dict[str, tuple[str, str]] = {}

    for sig in signatures:
        if sig_bot[sig]:
            continue
        norm_name, norm_email = sig
        if norm_email:
            if norm_email in by_email:
                union(sig, by_email[norm_email])
            else:
                by_email[norm_email] = sig
            parts = github_noreply_parts(norm_email)
            if parts is not None:
                gh_id, gh_login = parts
                if gh_id:
                    if gh_id in by_gh_id:
                        union(sig, by_gh_id[gh_id])
                    else:
                        by_gh_id[gh_id] = sig
                if gh_login:
                    if gh_login in by_gh_login:
                        union(sig, by_gh_login[gh_login])
                    else:
                        by_gh_login[gh_login] = sig
        if norm_name and norm_name not in _GENERIC_NAMES:
            if norm_name in by_name:
                union(sig, by_name[norm_name])
            else:
                by_name[norm_name] = sig

    # Also link a display name that exactly matches a GitHub noreply login.
    for sig in signatures:
        if sig_bot[sig]:
            continue
        norm_name, _norm_email = sig
        if norm_name in by_gh_login:
            union(sig, by_gh_login[norm_name])

    groups: dict[tuple[str, str], list[tuple[str, str]]] = {}
    for sig in signatures:
        groups.setdefault(find(sig), []).append(sig)

    identities: list[CanonicalIdentity] = []
    by_signature: dict[tuple[str, str], str] = {}
    by_key: dict[str, CanonicalIdentity] = {}

    for _root, members in groups.items():
        name_counts: dict[str, int] = {}
        emails: set[str] = set()
        handles: set[str] = set()
        authored_shas: set[str] = set()
        co_shas: set[str] = set()
        all_shas: set[str] = set()
        bot_flag = all(sig_bot[sig] for sig in members)
        for sig in members:
            for label, count in raw_names[sig].items():
                name_counts[label] = name_counts.get(label, 0) + count
            if sig[1]:
                emails.add(sig[1])
                parts = github_noreply_parts(sig[1])
                if parts is not None and parts[1]:
                    handles.add(parts[1])
            all_shas.update(commit_sets[sig])
            if authored_counts[sig]:
                authored_shas.update(commit_sets[sig])
            if co_authored_counts[sig]:
                co_shas.update(commit_sets[sig])

        # Prefer a multi-word human name (e.g. "Omar Rakhe") over a handle
        # ("rakheOmar"), then highest frequency, then deterministic spelling.
        ranked_names = sorted(
            name_counts.items(),
            key=lambda pair: (not _is_multi_word(pair[0]), -pair[1], pair[0].lower(), pair[0]),
        )
        display_name = ranked_names[0][0]
        key = sorted(emails)[0] if emails else _normalize_name(display_name)
        if key in by_key:
            key = "%s:%s" % (key, _normalize_name(display_name))
        ident = CanonicalIdentity(
            key=key,
            display_name=display_name,
            names=tuple(sorted(name_counts)),
            emails=tuple(sorted(emails)),
            handles=tuple(sorted(handles)),
            authored_commits=sum(authored_counts[sig] for sig in members),
            co_authored_commits=sum(co_authored_counts[sig] for sig in members),
            commits=len(all_shas),
            is_bot=bot_flag,
        )
        identities.append(ident)
        by_key[key] = ident
        for sig in members:
            by_signature[sig] = key

    identities.sort(key=lambda ident: (ident.is_bot, -ident.commits, ident.display_name.lower(), ident.display_name))
    return IdentityMap(identities=tuple(identities), _by_signature=by_signature, _by_key=by_key)
