"""Information-gain question selection (Bayesian active interviewing).

The fixed planner gives a narrative order: what, how, ownership, why, tests,
job fit. This module keeps the same probe pool and chooses the next probe by
expected information gain over a small explicit belief state:

- one categorical belief per area over the candidate's level ``theta`` in
  ``{0, 1, 2, 3, 4}``, where ``theta`` is the highest probe level the candidate
  can currently answer in that area;
- a monotone response model: a probe at level ``L`` is answered at level
  ``L`` ("met"), one level below ("partial") or not at all ("fail"), with
  probabilities that depend only on ``theta - L``;
- after every graded turn the belief in that turn's area is updated by Bayes'
  rule, and the next probe maximises
  ``H(theta) - E_o[H(theta | outcome)]``.

Two constraints keep the policy sane. The first question is the warm-up
"what" probe, and while a repository-linked project has not been asked about
at all, the policy chooses among probes for that project first. Extras
(resume-only probes) do not count as projects for the coverage constraint, so
they cannot steal the opening questions. Ties break by the fixed queue order,
which makes the whole selector deterministic.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from .probes import Probe

AREAS = ("ownership", "understanding", "design_reasoning", "job_fit")
LEVELS = (0, 1, 2, 3, 4)
OUTCOMES = ("met", "partial", "fail")
PRIOR = {0: 0.2, 1: 0.2, 2: 0.2, 3: 0.2, 4: 0.2}
# Response model parameters. A candidate at or above the probe level usually
# meets it but can still miss; one level below more often lands on partial
# credit; lower levels almost always fail. The numbers are a declared prior,
# not fitted to answers, and are reported with every selection.
RESPONSE = {
    "meet": 0.85,
    "meet_partial": 0.10,
    "near_meet": 0.15,
    "near_partial": 0.50,
    "far_partial": 0.08,
}


def entropy(distribution: dict[int, float]) -> float:
    total = 0.0
    for value in distribution.values():
        if value > 1e-12:
            total -= value * math.log(value)
    return total


def normalize(weights: dict[int, float]) -> dict[int, float]:
    total = sum(weights.values())
    if total <= 0:
        return dict(PRIOR)
    return {key: value / total for key, value in weights.items()}


def response_distribution(
    theta: int, level: int, params: dict[str, float] | None = None
) -> dict[str, float]:
    """P(outcome | theta, probe level). Monotone in theta and in level.

    ``params`` defaults to the declared ``RESPONSE`` so every existing caller
    is unchanged. Alternative parameter sets are used by the robust selector to
    score a probe under several plausible response models.
    """
    values = RESPONSE if params is None else params
    level = max(1, min(4, int(level)))
    theta = max(0, min(4, int(theta)))
    if theta >= level:
        met = values["meet"]
        partial = values["meet_partial"] if level > 1 else 0.0
    elif theta == level - 1 and level > 1:
        met = values["near_meet"]
        partial = values["near_partial"]
    else:
        met = 0.0
        partial = values["far_partial"] if level > 1 else 0.0
    return {"met": met, "partial": partial, "fail": max(0.0, 1.0 - met - partial)}


def update(belief: dict[int, float], level: int, outcome: str) -> dict[int, float]:
    """Posterior after observing one outcome for a probe at ``level``."""
    weights = {}
    for theta in LEVELS:
        likelihood = response_distribution(theta, level).get(outcome, 0.0)
        weights[theta] = belief.get(theta, 0.0) * likelihood
    if sum(weights.values()) <= 1e-15:
        # An outcome with zero likelihood under the model is not evidence
        # against the declared support; keep the belief instead of dividing by
        # zero. This can happen for a level-1 "partial" that the model has no
        # mass for.
        return dict(belief)
    return normalize(weights)


def expected_information_gain(belief: dict[int, float], level: int) -> float:
    before = entropy(belief)
    outcomes: dict[str, float] = {}
    posteriors: dict[str, dict[int, float]] = {}
    for outcome in OUTCOMES:
        posterior = update(belief, level, outcome)
        probability = 0.0
        for theta in LEVELS:
            probability += belief.get(theta, 0.0) * response_distribution(theta, level)[outcome]
        if probability > 1e-12:
            outcomes[outcome] = probability
            posteriors[outcome] = posterior
    expected_after = sum(outcomes[outcome] * entropy(posteriors[outcome]) for outcome in outcomes)
    return max(0.0, before - expected_after)


def outcome_for(level: int | None, probe_level: int) -> str:
    """Map a graded turn level to the selector's outcome vocabulary."""
    if level is None:
        return "fail"
    return "met" if level >= probe_level else "partial"


@dataclass
class Selection:
    key: str
    project: str
    area: str
    level: int
    information_gain: float
    entropy_before: float
    entropy_after: float
    coverage_forced: bool = False

    def to_dict(self) -> dict:
        return {
            "key": self.key,
            "project": self.project,
            "area": self.area,
            "level": self.level,
            "information_gain": round(self.information_gain, 4),
            "entropy_before": round(self.entropy_before, 4),
            "entropy_after": round(self.entropy_after, 4),
            "coverage_forced": self.coverage_forced,
        }


@dataclass
class ActiveSelector:
    """Deterministic expected-information-gain choice over a fixed probe pool."""

    pool: list[Probe]
    projects: list[str] = field(default_factory=list)
    beliefs: dict[str, dict[int, float]] = field(
        default_factory=lambda: {area: dict(PRIOR) for area in AREAS}
    )
    used: set[tuple[str, str]] = field(default_factory=set)
    observed_projects: set[str] = field(default_factory=set)
    observed_areas: set[str] = field(default_factory=set)
    selections: list[Selection] = field(default_factory=list)
    observations: list[dict] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.projects = list(dict.fromkeys(name for name in self.projects if name))

    @staticmethod
    def _key(probe: Probe) -> tuple[str, str]:
        return probe.project, probe.key

    def total_entropy(self) -> float:
        return sum(entropy(self.beliefs[area]) for area in AREAS)

    def posterior(self, area: str) -> dict[int, float]:
        return dict(self.beliefs.get(area, PRIOR))

    def expected_gain_after_observation(self, area: str, level: int) -> float:
        """Expected remaining entropy in ``area`` after asking a probe."""
        if area not in self.beliefs:
            return 0.0
        belief = self.beliefs[area]
        remaining = 0.0
        for outcome in OUTCOMES:
            probability = sum(
                belief.get(theta, 0.0) * response_distribution(theta, level)[outcome]
                for theta in LEVELS
            )
            if probability > 1e-12:
                remaining += probability * entropy(update(belief, level, outcome))
        return remaining

    def choose(self) -> Probe | None:
        candidates = [
            probe
            for probe in self.pool
            if self._key(probe) not in self.used and not probe.key.endswith("_follow")
        ]
        if not candidates:
            return None
        # Warm-up: the first question is the project overview, as in the fixed
        # planner, so the interview still opens with orientation.
        if not self.selections and not self.observations:
            warm = next((probe for probe in candidates if probe.key == "what"), candidates[0])
            return self._take(warm, 0.0, True)
        # Coverage: a repository-linked project with no observed turn yet goes
        # before any second question about an already visited project.
        missing = [name for name in self.projects if name not in self.observed_projects]
        forced = False
        if missing:
            for name in missing:
                project_candidates = [probe for probe in candidates if probe.project == name]
                if project_candidates:
                    candidates = project_candidates
                    forced = True
                    break
        best_probe = None
        best_score = None
        for index, probe in enumerate(candidates):
            area = probe.area if probe.area in self.beliefs else "understanding"
            before = entropy(self.beliefs[area]) if probe.area in self.beliefs else 0.0
            after = self.expected_gain_after_observation(area, probe.level)
            gain = max(0.0, before - after)
            # Small novelty bonus for an area not yet asked, then fixed order.
            novelty = 0.02 if probe.area not in self.observed_areas else 0.0
            score = (gain + novelty, -index)
            if best_score is None or score > best_score:
                best_score = score
                best_probe = probe
        assert best_probe is not None
        area = best_probe.area if best_probe.area in self.beliefs else "understanding"
        before = entropy(self.beliefs[area]) if best_probe.area in self.beliefs else 0.0
        gain = max(0.0, before - self.expected_gain_after_observation(area, best_probe.level))
        return self._take(best_probe, gain, forced)

    def _take(self, probe: Probe, gain: float, forced: bool) -> Probe:
        area = probe.area if probe.area in self.beliefs else "understanding"
        before = entropy(self.beliefs[area]) if probe.area in self.beliefs else 0.0
        after_value = self.expected_gain_after_observation(area, probe.level)
        self.used.add(self._key(probe))
        self.selections.append(
            Selection(
                key=probe.key,
                project=probe.project,
                area=probe.area,
                level=probe.level,
                information_gain=gain,
                entropy_before=before,
                entropy_after=after_value,
                coverage_forced=forced,
            )
        )
        return probe

    def observe(self, probe: Probe, outcome: str) -> None:
        """Update beliefs after a graded turn for ``probe``."""
        if outcome not in OUTCOMES:
            return
        self.observed_projects.add(probe.project)
        self.observed_areas.add(probe.area)
        before = entropy(self.beliefs.get(probe.area, PRIOR))
        if probe.area in self.beliefs:
            self.beliefs[probe.area] = update(self.beliefs[probe.area], probe.level, outcome)
        after = entropy(self.beliefs.get(probe.area, PRIOR))
        self.observations.append(
            {
                "key": probe.key,
                "project": probe.project,
                "area": probe.area,
                "level": probe.level,
                "outcome": outcome,
                "entropy_before": round(before, 4),
                "entropy_after": round(after, 4),
            }
        )

    def snapshot(self) -> dict:
        return {
            "method": "expected_information_gain",
            "prior": {str(key): value for key, value in PRIOR.items()},
            "response_model": dict(RESPONSE),
            "total_entropy": round(self.total_entropy(), 4),
            "posteriors": {
                area: {str(key): round(value, 4) for key, value in belief.items()}
                for area, belief in self.beliefs.items()
            },
            "selections": [selection.to_dict() for selection in self.selections],
            "observations": list(self.observations),
        }


__all__ = [
    "AREAS",
    "LEVELS",
    "OUTCOMES",
    "PRIOR",
    "RESPONSE",
    "ActiveSelector",
    "Selection",
    "entropy",
    "expected_information_gain",
    "outcome_for",
    "response_distribution",
    "update",
]
