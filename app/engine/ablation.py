"""Evidence-necessity ablation for claim verdicts.

A verdict lists evidence, but a list does not say which item actually decided
it. This module removes each cited evidence item in memory, one at a time,
re-runs the deterministic claim checks on the ablated world, and records what
changes:

- a **load-bearing** item changes at least one check (its status or the set of
  check statuses) when removed;
- a **redundant** item leaves the verdict unchanged, which means the decision
  does not depend on it;
- a **single point of failure** is one load-bearing item whose removal alone
  overturns a decisive verdict (``verified`` or ``contradicted``). Such a
  verdict is **fragile** and becomes a targeted probe asking the candidate to
  explain that exact artifact.

Ablation is literal about the citation. Removing a code evidence span blanks
those lines in a temporary copy of the repository facts (line numbers stay
stable, caches are rebuilt); removing a build quote drops the captured build
facts. Nothing on disk is touched and the original verdict is unchanged.
"""
from __future__ import annotations

import json
import re

from . import verify as verify_mod
from .probes import Probe
from .repo import CodeFile, RepoFacts, _read_identifiers
from .util import content_terms, normalize_ws, tokens
from .verify import CONTRADICTED, VERIFIED

SCHEMA = "ablation1"
METHOD = "evidence_necessity_ablation"
ENV_FLAG = "INTERVIEW_ABLATION"
MAX_ITEMS = 12
_IDENTIFIER = re.compile(r"[A-Za-z_][A-Za-z0-9_]{3,}")
_COMMON = {
    "self", "that", "this", "with", "from", "true", "false", "none", "return", "import",
    "class", "def", "for", "while", "else", "elif", "then", "than", "have", "will",
    "into", "when", "what", "which", "their", "there", "these", "those", "they",
}


def _evidence_key(item: dict) -> str:
    return json.dumps(item, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def _blank_repo(repo: RepoFacts, path: str, ranges: list[tuple[int, int]]) -> RepoFacts | None:
    """A repository-facts copy with the cited line ranges blanked in one file."""
    target = repo.file(path)
    if target is None:
        return None
    lines = list(target.lines)
    for start, end in ranges:
        low = max(1, int(start))
        high = min(len(lines), int(end))
        for number in range(low, high + 1):
            lines[number - 1] = ""
    replacement = CodeFile(
        path=target.path,
        text="\n".join(lines),
        lines=lines,
        kind=target.kind,
        language=target.language,
    )
    files = [replacement if item.path == path else item for item in repo.files]
    source_terms: set[str] = set()
    for item in files:
        if item.kind in ("source", "test"):
            source_terms |= set(tokens(item.text))
    return RepoFacts(
        name=repo.name,
        path=repo.path,
        head=repo.head,
        branch=repo.branch,
        scope=repo.scope,
        truncated=repo.truncated,
        commits=repo.commits,
        files=files,
        _by_path={item.path: item for item in files},
        _source_terms=source_terms,
        _identifiers=_read_identifiers(files),
        _index=None,
    )


def _items(verdict) -> list[dict]:
    """Unique cited evidence items from the verdict's checks, in check order."""
    found: list[dict] = []
    seen: set[str] = set()
    for check in getattr(verdict, "checks", []) or []:
        for item in check.evidence:
            if not isinstance(item, dict) or item.get("type") == "resume":
                continue
            key = _evidence_key(item)
            if key in seen:
                continue
            seen.add(key)
            found.append(item)
            if len(found) >= MAX_ITEMS:
                return found
    return found


def _signature(verdict) -> list[tuple[str, str]]:
    return [(check.kind, check.status) for check in verdict.checks]


def analyze_verdict(repo: RepoFacts | None, verdict, candidate_name: str, build=None) -> dict:
    """Ablate every cited evidence item of one verdict and report the effect."""
    tested = 0
    records: list[dict] = []
    skipped: list[str] = []
    if repo is None:
        return {
            "schema": SCHEMA,
            "method": METHOD,
            "verdict": verdict.status,
            "tested": 0,
            "skipped": ["no repository attached"],
            "load_bearing": [],
            "redundant": 0,
            "fragile": False,
            "single_point": None,
            "status_changing": 0,
        }
    original_signature = _signature(verdict)
    for item in _items(verdict):
        kind = item.get("type")
        ablated_repo = repo
        ablated_build = build
        if kind == "code":
            if item.get("repo") not in (None, repo.name):
                skipped.append("evidence names another repository")
                continue
            path = str(item.get("path", ""))
            start = int(item.get("start_line", 1) or 1)
            end = int(item.get("end_line", start) or start)
            ablated_repo = _blank_repo(repo, path, [(start, end)])
            if ablated_repo is None:
                skipped.append("cited path %s is not in the repository" % path)
                continue
        elif kind == "build":
            if build is None:
                skipped.append("build evidence has no captured build facts")
                continue
            ablated_build = None
        elif kind == "commit":
            skipped.append("commit evidence is not used by claim checks")
            continue
        else:
            skipped.append("evidence type %r is not ablatable" % kind)
            continue
        checked = verify_mod.verify_claim(ablated_repo, verdict.claim, candidate_name, ablated_build)
        status_changed = checked.status != verdict.status
        checks_changed = _signature(checked) != original_signature
        load_bearing = status_changed or checks_changed
        effect = "%s -> %s" % (verdict.status, checked.status)
        if not status_changed and checks_changed:
            before = dict(original_signature)
            after = dict(_signature(checked))
            changed = sorted(kind for kind in set(before) | set(after) if before.get(kind) != after.get(kind))
            effect = "checks changed: %s" % ", ".join(changed)
        record = {
            "evidence": item,
            "load_bearing": load_bearing,
            "status_changed": status_changed,
            "checks_changed": checks_changed,
            "effect": effect,
        }
        tested += 1
        records.append(record)
    load_bearing = [record for record in records if record["load_bearing"]]
    status_changing = [record for record in records if record["status_changed"]]
    decisive = verdict.status in (VERIFIED, CONTRADICTED)
    fragile = bool(decisive and len(status_changing) == 1)
    single = None
    if fragile:
        only = status_changing[0]
        single = {
            "evidence": only["evidence"],
            "effect": only["effect"],
            "detail": _load_bearing_detail(verdict, only["evidence"]),
        }
    return {
        "schema": SCHEMA,
        "method": METHOD,
        "verdict": verdict.status,
        "tested": tested,
        "skipped": skipped,
        "load_bearing": [
            {"evidence": record["evidence"], "effect": record["effect"]} for record in load_bearing
        ],
        "redundant": tested - len(load_bearing),
        "status_changing": len(status_changing),
        "fragile": fragile,
        "single_point": single,
    }


def _load_bearing_detail(verdict, evidence: dict) -> str:
    """The check detail attached to the evidence item, for probe wording."""
    key = _evidence_key(evidence)
    for check in getattr(verdict, "checks", []) or []:
        if any(_evidence_key(item) == key for item in check.evidence):
            return check.detail
    return verdict.explanation


def _describe_evidence(evidence: dict) -> str:
    if evidence.get("type") == "code":
        path = evidence.get("path", "")
        start = evidence.get("start_line")
        end = evidence.get("end_line")
        if start and end and start != end:
            return "%s lines %d-%d" % (path, int(start), int(end))
        if start:
            return "%s line %d" % (path, int(start))
        return str(path)
    if evidence.get("type") == "build":
        return "the captured build log"
    return "the cited evidence"


def _claim_excerpt(text: str, limit: int = 150) -> str:
    cleaned = normalize_ws(text)
    if len(cleaned) <= limit:
        return cleaned
    return cleaned[: limit - 3].rstrip() + "..."


def _rubric_for(verdict, repo: RepoFacts, evidence: dict) -> tuple[tuple[str, ...], ...]:
    values: list[str] = []
    if evidence.get("type") == "code":
        item = repo.file(str(evidence.get("path", "")))
        if item is not None:
            start = max(1, int(evidence.get("start_line", 1) or 1))
            end = min(len(item.lines), int(evidence.get("end_line", start) or start))
            for line in item.lines[start - 1 : end]:
                for match in _IDENTIFIER.findall(line):
                    if match.lower() in _COMMON or match in values:
                        continue
                    values.append(match)
                    if len(values) >= 3:
                        break
                if len(values) >= 3:
                    break
    if not values:
        values = [term for term in sorted(content_terms(verdict.claim.text)) if len(term) >= 3][:3]
    groups: list[tuple[str, ...]] = [(value,) for value in values]
    groups.append(("because", "explain", "reason", "why"))
    groups.append(("supports", "breaks", "fails", "works", "changed"))
    return tuple(groups)


def build_ablation_probes(
    project, verdicts, repo: RepoFacts, limit: int = 2
) -> list[Probe]:
    """Turn fragile verdicts into targeted probes about the single cited artifact."""
    probes: list[Probe] = []
    for verdict in verdicts:
        if len(probes) >= limit:
            break
        result = getattr(verdict, "ablation", None)
        if not isinstance(result, dict) or not result.get("fragile"):
            continue
        single = result.get("single_point") or {}
        evidence = single.get("evidence")
        if not isinstance(evidence, dict):
            continue
        description = _describe_evidence(evidence)
        excerpt = _claim_excerpt(verdict.claim.text)
        detail = normalize_ws(str(single.get("detail", "")))
        if verdict.status == VERIFIED:
            question = (
                'Your resume says "%s". The repository check supporting it rests on a single cited '
                "artifact, %s. Walk me through what that does and why it supports the claim."
                % (excerpt, description)
            )
            area = "ownership"
        else:
            question = (
                'Your resume says "%s". A single check, %s, contradicts it: %s. What in the code or '
                "your own work supports the claim, and what actually happened there?"
                % (excerpt, description, detail or "the cited line disagrees with the claim")
            )
            area = "understanding"
        probes.append(
            Probe(
                key="claim_ablation_%d" % len(probes),
                area=area,
                level=3,
                project=project.name,
                question=question,
                reason=(
                    "Evidence-necessity ablation: removing the cited %s on its own changes the verdict (%s), "
                    "so the %s verdict rests on one point. This probe asks the candidate to explain that artifact."
                    % (evidence.get("type", "evidence"), single.get("effect", "status changed"), verdict.status)
                ),
                evidence=(evidence,),
                rubric=_rubric_for(verdict, repo, evidence),
                follow_up="What would change in the code if that line or log were different?",
                tags=("ablation", "fragile", verdict.status),
            )
        )
    return probes


def summarize(verdicts_by_project: dict[str, list]) -> dict:
    """Counts for report and methods cards."""
    analyzed = 0
    fragile = 0
    load_bearing = 0
    names: list[str] = []
    for name, verdicts in verdicts_by_project.items():
        for verdict in verdicts:
            result = getattr(verdict, "ablation", None)
            if not isinstance(result, dict):
                continue
            analyzed += 1
            load_bearing += len(result.get("load_bearing", []))
            if result.get("fragile"):
                fragile += 1
                names.append("%s: %s" % (name, _claim_excerpt(verdict.claim.text, 70)))
    return {
        "schema": SCHEMA,
        "method": METHOD,
        "claims_analyzed": analyzed,
        "fragile_verdicts": fragile,
        "load_bearing_items": load_bearing,
        "fragile_claims": names[:12],
    }


__all__ = [
    "ENV_FLAG",
    "MAX_ITEMS",
    "METHOD",
    "SCHEMA",
    "analyze_verdict",
    "build_ablation_probes",
    "summarize",
]
