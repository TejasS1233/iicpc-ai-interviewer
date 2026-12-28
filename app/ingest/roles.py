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
# Stored role questions are asked without a project, so they use only the
# four areas the harness and report know. "adapt" belongs to project probes.
GENERAL_AREAS = ("understanding", "ownership", "design_reasoning", "job_fit")
PLACEHOLDERS = {"project", "focus"}
PLACEHOLDER_RE = re.compile(r"\{[a-z_]+\}")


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
class GeneralQuestion:
    """A stored role question that is asked without naming a project."""

    key: str
    area: str
    level: int
    question: str
    reason: str
    rubric: tuple[tuple[str, ...], ...]
    follow_up: str | None = None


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
    general_questions: tuple[GeneralQuestion, ...] = ()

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

    general_raw = raw.get("general_questions")
    _require(
        isinstance(general_raw, list) and general_raw,
        "%s: general_questions must be a non-empty list" % path.name,
    )
    general: list[GeneralQuestion] = []
    seen_general: set[str] = set()
    allowed_general = {"key", "area", "level", "question", "reason", "rubric", "follow_up"}
    for entry in general_raw:
        _require(isinstance(entry, dict), "%s: a general question is not an object" % path.name)
        extra = sorted(set(entry) - allowed_general)
        _require(not extra, "%s: unknown field(s) in general question: %s" % (path.name, ", ".join(extra)))
        key = str(entry.get("key") or "").strip()
        _require(
            re.fullmatch(r"[a-z][a-z0-9_]*", key) is not None,
            "%s: bad general question key %r" % (path.name, key),
        )
        _require(key not in seen_general, "%s: duplicate general question key %r" % (path.name, key))
        seen_general.add(key)
        area = str(entry.get("area") or "").strip()
        _require(area in GENERAL_AREAS, "%s: unknown general question area %r" % (path.name, area))
        level = entry.get("level")
        _require(
            isinstance(level, int) and not isinstance(level, bool) and 1 <= level <= 4,
            "%s: bad level in general question %s" % (path.name, key),
        )
        text = str(entry.get("question") or "").strip()
        reason = str(entry.get("reason") or "").strip()
        _require(bool(text) and len(text) <= 320, "%s: general question %s is empty or too long" % (path.name, key))
        _require("\n" not in text and "\r" not in text, "%s: general question %s is not one line" % (path.name, key))
        _require(text[-1] in "?.", "%s: general question %s must end with '?' or '.'" % (path.name, key))
        _require(
            not PLACEHOLDER_RE.search(text) and "{" not in text and "}" not in text,
            "%s: general question %s must not use placeholders" % (path.name, key),
        )
        _require(bool(reason) and len(reason) <= 220, "%s: general question %s needs a short reason" % (path.name, key))
        _require("\n" not in reason and "\r" not in reason, "%s: reason of %s is not one line" % (path.name, key))
        groups_raw = entry.get("rubric")
        _require(
            isinstance(groups_raw, list) and 1 <= len(groups_raw) <= 9,
            "%s: general question %s needs a rubric of one to nine groups" % (path.name, key),
        )
        groups: list[tuple[str, ...]] = []
        for group in groups_raw:
            _require(
                isinstance(group, list) and group,
                "%s: a rubric group in general question %s is empty" % (path.name, key),
            )
            cleaned = tuple(str(term).strip().lower() for term in group if str(term).strip())
            _require(bool(cleaned), "%s: a rubric group in general question %s is empty" % (path.name, key))
            groups.append(cleaned)
        follow_raw = entry.get("follow_up")
        follow: str | None = None
        if follow_raw is not None:
            _require(isinstance(follow_raw, str), "%s: follow_up of %s is not text" % (path.name, key))
            follow = follow_raw.strip()
            _require(
                bool(follow) and len(follow) <= 260 and "\n" not in follow and "\r" not in follow,
                "%s: follow_up of %s is empty, too long or not one line" % (path.name, key),
            )
            _require(follow[-1] in "?.", "%s: follow_up of %s must end with '?' or '.'" % (path.name, key))
            _require(
                not PLACEHOLDER_RE.search(follow) and "{" not in follow and "}" not in follow,
                "%s: follow_up of %s must not use placeholders" % (path.name, key),
            )
        general.append(
            GeneralQuestion(
                key=key,
                area=area,
                level=level,
                question=text,
                reason=reason,
                rubric=tuple(groups),
                follow_up=follow,
            )
        )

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
        general_questions=tuple(general),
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


SENIORITY = (
    ("intern", re.compile(r"\b(?:intern|internship|trainee|placement student|graduate)\b", re.IGNORECASE)),
    ("junior", re.compile(r"\b(?:junior|jr\.?|entry[- ]level|associate)\b", re.IGNORECASE)),
    ("senior", re.compile(r"\b(?:senior|sr\.?|experienced|specialist)\b", re.IGNORECASE)),
    ("lead", re.compile(r"\b(?:lead|staff|principal|architect|head of)\b", re.IGNORECASE)),
    ("manager", re.compile(r"\b(?:manager|director|vp|chief)\b", re.IGNORECASE)),
    ("mid", re.compile(r"\b(?:mid[- ]level|mid|intermediate)\b", re.IGNORECASE)),
)


def title_line(text: str) -> str:
    """The first non-empty line, which is the job title in most descriptions."""
    for line in text.splitlines():
        cleaned = line.strip().lstrip("#").strip()
        if cleaned:
            return cleaned
    return ""


def detect_seniority(text: str) -> str:
    """Read seniority from the title first, then from the description."""
    title = title_line(text)
    for label, pattern in SENIORITY:
        if pattern.search(title):
            return label
    for label, pattern in SENIORITY:
        if pattern.search(text):
            return label
    return "unspecified"


def score_role(text: str, role: RoleConfig) -> int:
    """Keyword score, with extra weight when a keyword is in the job title."""
    lowered = text.lower()
    title = title_line(text).lower()
    score = 0
    for word, weight in role.keywords:
        variants = form_variants(word)
        if any(form_in(variant, lowered) for variant in variants):
            score += weight
            if any(form_in(variant, title) for variant in variants):
                # A keyword in the title describes the job itself, not an
                # incidental mention in the body.
                score += weight + 2
    return score


def detect_roles(
    text: str, directory: str | os.PathLike | None = None, max_roles: int = 2
) -> list[tuple[RoleConfig, int]]:
    """All roles with evidence, strongest first. Ties break by config id."""
    roles = load_roles(directory)
    scored = sorted(
        ((role, score_role(text, role)) for role in roles.values()),
        key=lambda item: (-item[1], item[0].id),
    )
    positive = [(role, score) for role, score in scored if score > 0]
    if not positive:
        if "general" in roles:
            return [(roles["general"], 0)]
        return [(sorted(roles.values(), key=lambda role: role.id)[0], 0)]
    primary = positive[0]
    selected = [primary]
    # C3: a mixed job description can legitimately need two roles. Add a
    # second role only when its score is close to the strongest one.
    if max_roles > 1 and len(positive) > 1 and primary[0].id != "general":
        threshold = max(5, int(primary[1] * 0.65))
        for role, score in positive[1:]:
            if role.id == "general":
                continue
            if score >= threshold and role.id != primary[0].id:
                selected.append((role, score))
                break
    return selected


def detect_role(text: str, directory: str | os.PathLike | None = None) -> RoleConfig:
    """The role with the strongest keyword evidence; ties break by config id.

    `general` is a real fallback, not a failure: a vague job description still
    gets a defensible, auditable question plan.
    """
    return detect_roles(text, directory, max_roles=1)[0][0]


@dataclass(frozen=True)
class RoleSet:
    """The primary role plus an optional secondary role for a mixed job description."""

    primary: RoleConfig
    secondary: tuple[RoleConfig, ...] = ()
    seniority: str = "unspecified"
    scores: tuple[tuple[str, int], ...] = ()

    @property
    def roles(self) -> tuple[RoleConfig, ...]:
        return (self.primary, *self.secondary)

    @property
    def id(self) -> str:
        return self.primary.id

    @property
    def title(self) -> str:
        return self.primary.title

    @property
    def family(self) -> str:
        return self.primary.family

    @property
    def required_evidence(self) -> tuple[str, ...]:
        return tuple(dict.fromkeys(kind for role in self.roles for kind in role.required_evidence))

    @property
    def preferred_evidence(self) -> tuple[str, ...]:
        return tuple(dict.fromkeys(kind for role in self.roles for kind in role.preferred_evidence))

    @property
    def code_expected(self) -> bool:
        return any(role.code_expected for role in self.roles)

    @property
    def concepts(self) -> dict[str, tuple[str, ...]]:
        merged: dict[str, tuple[str, ...]] = {}
        for role in self.roles:
            for name, forms in role.concepts.items():
                if name not in merged:
                    merged[name] = forms
                else:
                    merged[name] = tuple(dict.fromkeys((*merged[name], *forms)))
        return merged

    @property
    def constraints(self) -> tuple[str, ...]:
        return tuple(dict.fromkeys(item for role in self.roles for item in role.constraints))

    @property
    def general_questions(self) -> tuple[GeneralQuestion, ...]:
        merged: list[GeneralQuestion] = []
        seen: set[tuple[str, str]] = set()
        for role in self.roles:
            for item in role.general_questions:
                tag = (role.id, item.key)
                if tag in seen:
                    continue
                seen.add(tag)
                merged.append(item)
        return tuple(merged)

    def concept_for(self, text: str) -> tuple[str, ...]:
        found: list[str] = []
        for name, forms in self.concepts.items():
            if any(form_in(variant, text.lower()) for form in forms for variant in form_variants(form)):
                found.append(name)
        return tuple(found)

    def expand(self, concepts) -> tuple[str, ...]:
        merged = self.concepts
        out: list[str] = []
        for concept in concepts:
            out.extend(merged.get(concept, (concept.replace("_", " "),)))
        return tuple(dict.fromkeys(out))

    def templates_for(self, area: str) -> tuple[RoleProbeTemplate, ...]:
        return self.primary.templates_for(area)

    def rubric(self, area: str) -> tuple[tuple[str, ...], ...]:
        groups: list[tuple[str, ...]] = []
        seen: set[str] = set()
        for role in self.roles:
            for group in role.rubric(area):
                label = group[0] if group else ""
                if label and label not in seen:
                    seen.add(label)
                    groups.append(group)
        return tuple(groups)


def detect_profile(text: str, directory: str | os.PathLike | None = None) -> RoleSet:
    selected = detect_roles(text, directory)
    primary = selected[0][0]
    secondary = tuple(role for role, _score in selected[1:])
    scores = tuple((role.id, score) for role, score in selected)
    return RoleSet(
        primary=primary,
        secondary=secondary,
        seniority=detect_seniority(text),
        scores=scores,
    )


def role_payload(role: RoleConfig | RoleSet) -> dict:
    """A compact, auditable description of the role used for one interview."""
    questions = [
        {"key": item.key, "area": item.area, "level": item.level, "question": item.question}
        for item in role.general_questions
    ]
    if isinstance(role, RoleSet):
        return {
            "id": role.id,
            "title": role.title,
            "family": role.family,
            "required_evidence": list(role.required_evidence),
            "preferred_evidence": list(role.preferred_evidence),
            "code_expected": role.code_expected,
            "concepts": sorted(role.concepts),
            "seniority": role.seniority,
            "secondary": [item.id for item in role.secondary],
            "scores": [{"role": identifier, "score": score} for identifier, score in role.scores],
            "general_questions": questions,
        }
    return {
        "id": role.id,
        "title": role.title,
        "family": role.family,
        "required_evidence": list(role.required_evidence),
        "preferred_evidence": list(role.preferred_evidence),
        "code_expected": role.code_expected,
        "concepts": sorted(role.concepts),
        "seniority": "unspecified",
        "secondary": [],
        "general_questions": questions,
    }
