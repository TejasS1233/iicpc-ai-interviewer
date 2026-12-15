"""Role configuration: what counts as evidence, and what to ask, per role family.

A single probe plan tuned on backend projects does not generalise to a data
role, a product role or a research role. This module loads versioned JSON
configs and validates them strictly, so a malformed config fails at load time
instead of producing a quietly worse interview.

A role config declares:

- `detect.keywords`: how a job description is matched to the role, with weights;
- `evidence`: which evidence types the role can use at all, and whether a
  repository is expected;
- `concepts`: the requirement ontology. Each concept maps to surface forms so
  "REST API", "HTTP service" and "endpoint" all resolve to `api_design`;
- `rubrics`: per-area synonym groups used when a probe has to be built from a
  resume claim rather than from code;
- `constraints`: realistic "what if" constraints for adaptation questions;
- `probes`: role-specific question templates.

Everything is data. Adding a role is one JSON file plus its tests.
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from pathlib import Path

from .lexicon import form_in, form_variants

ROLES_DIR = Path(__file__).resolve().parent.parent / "roles"

AREAS = ("understanding", "ownership", "design_reasoning", "job_fit", "adapt")
PLACEHOLDERS = {"project", "focus"}


class RoleConfigError(ValueError):
    """A role config is missing, malformed or internally inconsistent."""


@dataclass(frozen=True)
class RoleProbeTemplate:
    key: str
    area: str
    level: int
    template: str
    reason: str


@dataclass(frozen=True)
class RoleConfig:
    id: str
    title: str
    family: str
    keywords: tuple[tuple[str, int], ...]
    required_evidence: tuple[str, ...]
    preferred_evidence: tuple[str, ...]
    code_expected: bool
    concepts: dict[str, tuple[str, ...]]
    rubrics: dict[str, tuple[tuple[str, ...], ...]]
    constraints: tuple[str, ...]
    probes: dict[str, tuple[RoleProbeTemplate, ...]]

    def concept_for(self, text: str) -> tuple[str, ...]:
        lowered = text.lower()
        found = []
        for name, forms in self.concepts.items():
            if any(
                form_in(variant, lowered)
                for form in forms
                for variant in form_variants(form)
            ):
                found.append(name)
        return tuple(found)

    def expand(self, concepts) -> tuple[str, ...]:
        """Every surface form of the named concepts, for a rubric."""
        out: list[str] = []
        for concept in concepts:
            out.extend(self.concepts.get(concept, (concept.replace("_", " "),)))
        return tuple(dict.fromkeys(out))

    def templates_for(self, area: str) -> tuple[RoleProbeTemplate, ...]:
        return self.probes.get(area, ())

    def rubric(self, area: str) -> tuple[tuple[str, ...], ...]:
        return self.rubrics.get(area, ())


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise RoleConfigError(message)


def _parse_config(path: Path) -> RoleConfig:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise RoleConfigError("%s: %s" % (path.name, error)) from error
    _require(isinstance(raw, dict), "%s: the config is not an object" % path.name)
    _require(raw.get("version") == 1, "%s: unsupported version" % path.name)
    identifier = str(raw.get("id") or "").strip()
    _require(bool(identifier), "%s: missing id" % path.name)
    _require(re.fullmatch(r"[a-z][a-z0-9_]*", identifier) is not None, "%s: bad id %r" % (path.name, identifier))
    title = str(raw.get("title") or "").strip()
    family = str(raw.get("family") or "").strip()
    _require(bool(title), "%s: missing title" % path.name)
    _require(bool(family), "%s: missing family" % path.name)

    detect = raw.get("detect")
    _require(isinstance(detect, dict), "%s: missing detect" % path.name)
    raw_keywords = detect.get("keywords")
    _require(isinstance(raw_keywords, list) and raw_keywords, "%s: detect.keywords is empty" % path.name)
    keywords: list[tuple[str, int]] = []
    for item in raw_keywords:
        _require(isinstance(item, dict), "%s: a keyword is not an object" % path.name)
        word = str(item.get("word") or "").strip().lower()
        weight = item.get("weight", 1)
        _require(bool(word), "%s: a keyword has no word" % path.name)
        _require(isinstance(weight, int) and 1 <= weight <= 5, "%s: bad keyword weight" % path.name)
        keywords.append((word, weight))

    evidence = raw.get("evidence")
    _require(isinstance(evidence, dict), "%s: missing evidence" % path.name)
    required = evidence.get("required", [])
    preferred = evidence.get("preferred", [])
    _require(isinstance(required, list) and isinstance(preferred, list), "%s: evidence lists are malformed" % path.name)
    allowed = {"code", "commit", "tests", "build", "resume", "artifact", "publication", "job_description"}
    for kind in [*required, *preferred]:
        _require(kind in allowed, "%s: unknown evidence type %r" % (path.name, kind))
    _require(bool(required), "%s: at least one required evidence type is needed" % path.name)
    code_expected = bool(evidence.get("code_expected", "code" in required))

    concepts_raw = raw.get("concepts")
    _require(isinstance(concepts_raw, dict) and concepts_raw, "%s: concepts are empty" % path.name)
    concepts: dict[str, tuple[str, ...]] = {}
    for name, forms in concepts_raw.items():
        _require(re.fullmatch(r"[a-z][a-z0-9_]*", str(name)) is not None, "%s: bad concept name %r" % (path.name, name))
        _require(isinstance(forms, list) and forms, "%s: concept %s has no surface forms" % (path.name, name))
        cleaned = tuple(str(form).strip().lower() for form in forms if str(form).strip())
        _require(bool(cleaned), "%s: concept %s has no usable forms" % (path.name, name))
        concepts[name] = cleaned

    rubrics_raw = raw.get("rubrics")
    _require(isinstance(rubrics_raw, dict), "%s: missing rubrics" % path.name)
    rubrics: dict[str, tuple[tuple[str, ...], ...]] = {}
    for area, groups in rubrics_raw.items():
        _require(area in AREAS, "%s: unknown rubric area %r" % (path.name, area))
        _require(isinstance(groups, list) and groups, "%s: rubric %s is empty" % (path.name, area))
        parsed_groups: list[tuple[str, ...]] = []
        for group in groups:
            _require(isinstance(group, list) and group, "%s: a rubric group in %s is empty" % (path.name, area))
            parsed_groups.append(tuple(str(term).strip().lower() for term in group if str(term).strip()))
        rubrics[area] = tuple(parsed_groups)

    constraints_raw = raw.get("constraints", [])
    _require(isinstance(constraints_raw, list), "%s: constraints are malformed" % path.name)
    constraints = tuple(str(item).strip() for item in constraints_raw if str(item).strip())
    _require(bool(constraints), "%s: at least one adaptation constraint is needed" % path.name)

    probes_raw = raw.get("probes")
    _require(isinstance(probes_raw, dict) and probes_raw, "%s: probes are empty" % path.name)
    probes: dict[str, tuple[RoleProbeTemplate, ...]] = {}
    for area, templates in probes_raw.items():
        _require(area in AREAS, "%s: unknown probe area %r" % (path.name, area))
        _require(isinstance(templates, list) and templates, "%s: probe area %s is empty" % (path.name, area))
        parsed: list[RoleProbeTemplate] = []
        for template in templates:
            _require(isinstance(template, dict), "%s: a probe template is not an object" % path.name)
            key = str(template.get("key") or "").strip()
            text = str(template.get("template") or "").strip()
            reason = str(template.get("reason") or "").strip()
            level = template.get("level", 2)
            _require(re.fullmatch(r"[a-z][a-z0-9_]*", key) is not None, "%s: bad probe key %r" % (path.name, key))
            _require(bool(text) and "{project}" in text, "%s: probe %s must mention {project}" % (path.name, key))
            _require(isinstance(level, int) and 1 <= level <= 4, "%s: bad probe level in %s" % (path.name, key))
            for placeholder in re.findall(r"\{([a-z_]+)\}", text):
                _require(placeholder in PLACEHOLDERS, "%s: unknown placeholder {%s}" % (path.name, placeholder))
            _require(bool(reason), "%s: probe %s needs a reason" % (path.name, key))
            parsed.append(RoleProbeTemplate(key=key, area=area, level=level, template=text, reason=reason))
        probes[area] = tuple(parsed)

    return RoleConfig(
        id=identifier,
        title=title,
        family=family,
        keywords=tuple(keywords),
        required_evidence=tuple(required),
        preferred_evidence=tuple(preferred),
        code_expected=code_expected,
        concepts=concepts,
        rubrics=rubrics,
        constraints=constraints,
        probes=probes,
    )


_CACHE: dict[str, dict[str, RoleConfig]] = {}


def load_roles(directory: str | os.PathLike | None = None) -> dict[str, RoleConfig]:
    folder = Path(directory) if directory is not None else ROLES_DIR
    key = str(folder.resolve())
    if key in _CACHE:
        return _CACHE[key]
    if not folder.is_dir():
        raise RoleConfigError("the role config folder does not exist: %s" % folder)
    roles: dict[str, RoleConfig] = {}
    for path in sorted(folder.glob("*.json")):
        config = _parse_config(path)
        if config.id in roles:
            raise RoleConfigError("duplicate role id: %s" % config.id)
        if config.id != path.stem:
            raise RoleConfigError("%s declares id %r" % (path.name, config.id))
        roles[config.id] = config
    if not roles:
        raise RoleConfigError("no role configs were found in %s" % folder)
    _CACHE[key] = roles
    return roles


def get_role(identifier: str, directory: str | os.PathLike | None = None) -> RoleConfig:
    roles = load_roles(directory)
    if identifier not in roles:
        raise RoleConfigError("unknown role: %s" % identifier)
    return roles[identifier]


def score_role(text: str, role: RoleConfig) -> int:
    lowered = text.lower()
    score = 0
    for word, weight in role.keywords:
        if any(form_in(variant, lowered) for variant in form_variants(word)):
            score += weight
    return score


def detect_role(text: str, directory: str | os.PathLike | None = None) -> RoleConfig:
    """The role with the strongest keyword evidence; ties break by config id.

    `general` is a real fallback, not a failure: a vague job description still
    gets a defensible, auditable question plan.
    """
    roles = load_roles(directory)
    scored = [(score_role(text, role), role.id, role) for role in roles.values()]
    best_score = max(score for score, _id, _role in scored)
    if best_score <= 0:
        if "general" in roles:
            return roles["general"]
        return sorted(roles.values(), key=lambda role: role.id)[0]
    winners = sorted((item for item in scored if item[0] == best_score), key=lambda item: item[1])
    return winners[0][2]


def role_payload(role: RoleConfig) -> dict:
    """A compact, auditable description of the role used for one interview."""
    return {
        "id": role.id,
        "title": role.title,
        "family": role.family,
        "required_evidence": list(role.required_evidence),
        "preferred_evidence": list(role.preferred_evidence),
        "code_expected": role.code_expected,
        "concepts": sorted(role.concepts),
    }
