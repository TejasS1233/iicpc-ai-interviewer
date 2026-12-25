"""Robust, cost-aware adaptive interviewing.

The first active selector (``active.py``) maximises expected information gain
under one declared response model and asks until the probe pool is exhausted.
This module keeps the same probe pool and belief vocabulary but changes the
decision in three ways:

1. **Model ambiguity.** Four plausible monotone response models are carried
   side by side. The state per area is a joint belief over ``(model, theta)``.
   Every graded answer updates both the latent level and the model weights by
   Bayes' rule.
2. **Worst-case information gain.** A probe's information gain is the minimum,
   over the response models that still carry mass, of the expected entropy
   reduction about ``theta`` under that model's conditional belief. A probe
   that looks informative only under an optimistic model is not preferred.
3. **Cost-aware stopping.** Each probe has a declared cost (a base cost plus a
   step for deeper levels). The selector ranks by robust gain per unit cost
   and stops when the best remaining robust gain or gain per unit cost falls
   below a declared threshold. Forced warm-up and project coverage still run
   first, so stopping can never skip an unvisited repository-linked project.

It changes question order only. Levels, verdicts and ranking keys stay in
``scoring.py``. The report's ``planner`` snapshot records the model weights,
both robust and model-averaged gains, costs and the stopping decision.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from . import active as active_mod
from .probes import Probe

ENV_FLAG = "INTERVIEW_ROBUST_ACTIVE"
METHOD = "robust_cost_aware_eig"
AREAS = active_mod.AREAS
LEVELS = active_mod.LEVELS
OUTCOMES = active_mod.OUTCOMES
PRIOR = active_mod.PRIOR

# Four monotone response models. The first is the declared model from
# active.py; the others vary how often a near-level answer earns full or
# partial credit and how often a far-below answer earns partial credit. They
# are declared priors, not fitted parameters.
RESPONSE_MODELS = {
    "declared": dict(active_mod.RESPONSE),
    "lenient": {
        "meet": 0.92,
        "meet_partial": 0.05,
        "near_meet": 0.30,
        "near_partial": 0.48,
        "far_partial": 0.15,
    },
    "strict": {
        "meet": 0.78,
        "meet_partial": 0.12,
        "near_meet": 0.08,
        "near_partial": 0.42,
        "far_partial": 0.05,
    },
    "flat": {
        "meet": 0.55,
        "meet_partial": 0.20,
        "near_meet": 0.35,
        "near_partial": 0.25,
        "far_partial": 0.22,
    },
}
MODEL_NAMES = tuple(RESPONSE_MODELS)
MODEL_PRIOR = {name: 1.0 / len(MODEL_NAMES) for name in MODEL_NAMES}

# Expected information gain is in nats. These two thresholds are the stopping
# rule: ask only while the next probe is worth its cost.
MIN_EIG = 0.03
MIN_GAIN_PER_COST = 0.025
NOVELTY_BONUS = 0.02
COST_MODEL = {"base": 1.0, "per_level": 0.25}


def probe_cost(probe: Probe) -> float:
    """Declared cost of asking a probe: base plus a step for depth."""
    level = max(1, int(getattr(probe, "level", 1) or 1))
    return COST_MODEL["base"] + COST_MODEL["per_level"] * (level - 1)


def _initial_joint() -> dict[str, dict[int, float]]:
    return {
        name: {theta: MODEL_PRIOR[name] * PRIOR[theta] for theta in LEVELS}
        for name in MODEL_NAMES
    }


def _normalise_joint(joint: dict[str, dict[int, float]]) -> dict[str, dict[int, float]]:
    total = sum(value for row in joint.values() for value in row.values())
    if total <= 1e-15:
        return _initial_joint()
    return {name: {theta: row[theta] / total for theta in LEVELS} for name, row in joint.items()}


def _marginal_theta(joint: dict[str, dict[int, float]]) -> dict[int, float]:
    return {theta: sum(joint[name][theta] for name in MODEL_NAMES) for theta in LEVELS}


def _model_weights(joint: dict[str, dict[int, float]]) -> dict[str, float]:
    return {name: sum(joint[name][theta] for theta in LEVELS) for name in MODEL_NAMES}


def _conditional(joint: dict[str, dict[int, float]], model: str) -> dict[int, float]:
    row = joint[model]
    total = sum(row.values())
    if total <= 1e-15:
        return dict(PRIOR)
    return {theta: row[theta] / total for theta in LEVELS}


def _outcome_probability(
    belief: dict[int, float], level: int, outcome: str, model: str
) -> float:
    params = RESPONSE_MODELS[model]
    return sum(
        belief.get(theta, 0.0) * active_mod.response_distribution(theta, level, params)[outcome]
        for theta in LEVELS
    )


def _posterior_under_model(
    belief: dict[int, float], level: int, outcome: str, model: str
) -> dict[int, float]:
    params = RESPONSE_MODELS[model]
    weights = {
        theta: belief.get(theta, 0.0) * active_mod.response_distribution(theta, level, params)[outcome]
        for theta in LEVELS
    }
    total = sum(weights.values())
    if total <= 1e-15:
        return dict(belief)
    return {theta: value / total for theta, value in weights.items()}


def information_gain_for_model(
    belief: dict[int, float], level: int, model: str
) -> float:
    """Expected entropy reduction in ``belief`` when ``model`` is true."""
    before = active_mod.entropy(belief)
    expected_after = 0.0
    for outcome in OUTCOMES:
        probability = _outcome_probability(belief, level, outcome, model)
        if probability <= 1e-12:
            continue
        posterior = _posterior_under_model(belief, level, outcome, model)
        expected_after += probability * active_mod.entropy(posterior)
    return max(0.0, before - expected_after)


def model_averaged_gain(joint: dict[str, dict[int, float]], level: int) -> float:
    """Expected entropy reduction of the marginal theta belief under the mixture.

    Each possible outcome first updates the joint ``(model, theta)`` belief,
    which moves the model weights as well as the latent level; the gain is
    the entropy drop of the induced marginal theta belief, averaged over the
    mixture's predictive distribution. This is the quantity reported next to
    the worst-case gain; the selector ranks by the worst case.
    """
    before = active_mod.entropy(_marginal_theta(joint))
    total_mass = sum(value for row in joint.values() for value in row.values())
    if total_mass <= 1e-15:
        return 0.0
    expected_after = 0.0
    for outcome in OUTCOMES:
        outcome_probability = 0.0
        updated: dict[int, float] = {theta: 0.0 for theta in LEVELS}
        for name in MODEL_NAMES:
            params = RESPONSE_MODELS[name]
            for theta in LEVELS:
                mass = (
                    joint[name].get(theta, 0.0)
                    * active_mod.response_distribution(theta, level, params)[outcome]
                )
                outcome_probability += mass
                updated[theta] += mass
        if outcome_probability <= 1e-12:
            continue
        posterior = {
            theta: value / outcome_probability for theta, value in updated.items()
        }
        expected_after += outcome_probability * active_mod.entropy(posterior)
    return max(0.0, before - expected_after)


def update_joint(
    joint: dict[str, dict[int, float]], level: int, outcome: str
) -> dict[str, dict[int, float]]:
    """Bayes update of the joint ``(model, theta)`` belief after one outcome."""
    if outcome not in OUTCOMES:
        return _normalise_joint(joint)
    weights: dict[str, dict[int, float]] = {}
    total = 0.0
    for name in MODEL_NAMES:
        params = RESPONSE_MODELS[name]
        row = {}
        for theta in LEVELS:
            value = joint[name].get(theta, 0.0) * active_mod.response_distribution(theta, level, params)[outcome]
            row[theta] = value
            total += value
        weights[name] = row
    if total <= 1e-15:
        return _normalise_joint(joint)
    return _normalise_joint(weights)


@dataclass
class RobustSelection:
    key: str
    project: str
    area: str
    level: int
    information_gain: float
    mean_gain: float
    cost: float
    gain_per_cost: float
    entropy_before: float
    entropy_after: float
    gain_by_model: dict[str, float] = field(default_factory=dict)
    coverage_forced: bool = False
    selected: bool = True

    def to_dict(self) -> dict:
        return {
            "key": self.key,
            "project": self.project,
            "area": self.area,
            "level": self.level,
            "information_gain": round(self.information_gain, 4),
            "mean_gain": round(self.mean_gain, 4),
            "cost": round(self.cost, 4),
            "gain_per_cost": round(self.gain_per_cost, 4),
            "entropy_before": round(self.entropy_before, 4),
            "entropy_after": round(self.entropy_after, 4),
            "gain_by_model": {name: round(value, 4) for name, value in self.gain_by_model.items()},
            "coverage_forced": self.coverage_forced,
            "selected": self.selected,
        }


@dataclass
class RobustActiveSelector:
    """Cost-aware worst-case EIG over a finite set of response models."""

    pool: list[Probe]
    projects: list[str] = field(default_factory=list)
    beliefs: dict[str, dict[str, dict[int, float]]] = field(default_factory=dict)
    used: set[tuple[str, str]] = field(default_factory=set)
    observed_projects: set[str] = field(default_factory=set)
    observed_areas: set[str] = field(default_factory=set)
    selections: list[RobustSelection] = field(default_factory=list)
    observations: list[dict] = field(default_factory=list)
    stopped: bool = False
    stop_reason: str = ""

    def __post_init__(self) -> None:
        self.projects = list(dict.fromkeys(name for name in self.projects if name))
        if not self.beliefs:
            self.beliefs = {area: _initial_joint() for area in AREAS}

    @staticmethod
    def _key(probe: Probe) -> tuple[str, str]:
        return probe.project, probe.key

    def marginal(self, area: str) -> dict[int, float]:
        joint = self.beliefs.get(area)
        if joint is None:
            return dict(PRIOR)
        return _marginal_theta(joint)

    def model_weights(self, area: str) -> dict[str, float]:
        joint = self.beliefs.get(area)
        if joint is None:
            return {
                name: MODEL_PRIOR[name] * sum(PRIOR.values()) for name in MODEL_NAMES
            }
        return _model_weights(joint)

    def total_entropy(self) -> float:
        return sum(active_mod.entropy(self.marginal(area)) for area in AREAS)

    def gains_for(self, area: str, level: int) -> tuple[dict[str, float], float, float]:
        """(gain by model, worst-case gain, model-averaged gain)."""
        joint = self.beliefs.get(area)
        if joint is None:
            return {}, 0.0, 0.0
        weights = _model_weights(joint)
        conditional = {name: _conditional(joint, name) for name in MODEL_NAMES}
        by_model = {
            name: information_gain_for_model(conditional[name], level, name)
            for name in MODEL_NAMES
        }
        active_models = [name for name in MODEL_NAMES if weights[name] > 1e-9]
        if not active_models:
            active_models = list(MODEL_NAMES)
        worst = min(by_model[name] for name in active_models)
        # The model-averaged gain is the exact expected entropy reduction of
        # the marginal theta belief under the mixture: the outcome updates
        # both the latent level and the model weights, so the weighted mean of
        # conditional gains is not the same quantity.
        return by_model, worst, model_averaged_gain(joint, level)

    def _candidate_score(self, probe: Probe, index: int) -> dict:
        area = probe.area if probe.area in self.beliefs else "understanding"
        before = active_mod.entropy(self.marginal(area))
        by_model, worst, mean_gain = self.gains_for(area, probe.level)
        expected_after = max(0.0, before - worst)
        cost = probe_cost(probe)
        gain_per_cost = worst / cost if cost > 0 else 0.0
        novelty = NOVELTY_BONUS if probe.area not in self.observed_areas else 0.0
        # Rank by robust value per unit cost; use the robust gain itself and
        # then the fixed pool order as deterministic tie-breaks.
        score = (gain_per_cost + novelty / cost, worst, -index)
        return {
            "probe": probe,
            "area": area,
            "worst": worst,
            "mean": mean_gain,
            "by_model": by_model,
            "before": before,
            "after": expected_after,
            "cost": cost,
            "ratio": gain_per_cost,
            "score": score,
        }

    def _take(self, scored: dict, forced: bool) -> Probe:
        probe = scored["probe"]
        self.used.add(self._key(probe))
        self.selections.append(
            RobustSelection(
                key=probe.key,
                project=probe.project,
                area=probe.area,
                level=probe.level,
                information_gain=scored["worst"],
                mean_gain=scored["mean"],
                cost=scored["cost"],
                gain_per_cost=scored["ratio"],
                entropy_before=scored["before"],
                entropy_after=scored["after"],
                gain_by_model=scored["by_model"],
                coverage_forced=forced,
            )
        )
        return probe

    def choose(self) -> Probe | None:
        if self.stopped:
            return None
        candidates = [
            probe
            for probe in self.pool
            if self._key(probe) not in self.used and not probe.key.endswith("_follow")
        ]
        if not candidates:
            self.stopped = True
            self.stop_reason = "no_probes"
            return None
        # Warm-up: the first question is the project overview, as in the fixed
        # planner and the single-model selector.
        if not self.selections and not self.observations:
            warm = next((probe for probe in candidates if probe.key == "what"), candidates[0])
            scored = self._candidate_score(warm, 0)
            scored["worst"] = 0.0
            scored["ratio"] = 0.0
            scored["after"] = scored["before"]
            return self._take(scored, True)
        forced = False
        missing = [name for name in self.projects if name not in self.observed_projects]
        if missing:
            for name in missing:
                project_candidates = [probe for probe in candidates if probe.project == name]
                if project_candidates:
                    candidates = project_candidates
                    forced = True
                    break
        scored = [self._candidate_score(probe, index) for index, probe in enumerate(candidates)]
        best = max(scored, key=lambda item: item["score"])
        if not forced:
            # Cost-aware value-of-information stopping. A forced coverage
            # question bypasses this check, so early stopping never leaves a
            # repository-linked project unvisited.
            if best["worst"] < MIN_EIG or best["ratio"] < MIN_GAIN_PER_COST:
                self.stopped = True
                self.stop_reason = (
                    "best robust expected information gain %.4f or gain per cost %.4f is below the stopping threshold"
                    % (best["worst"], best["ratio"])
                )
                self.selections.append(
                    RobustSelection(
                        key=best["probe"].key,
                        project=best["probe"].project,
                        area=best["probe"].area,
                        level=best["probe"].level,
                        information_gain=best["worst"],
                        mean_gain=best["mean"],
                        cost=best["cost"],
                        gain_per_cost=best["ratio"],
                        entropy_before=best["before"],
                        entropy_after=best["after"],
                        gain_by_model=best["by_model"],
                        coverage_forced=False,
                        selected=False,
                    )
                )
                return None
        return self._take(best, forced)

    def observe(self, probe: Probe, outcome: str) -> None:
        if outcome not in OUTCOMES:
            return
        self.observed_projects.add(probe.project)
        self.observed_areas.add(probe.area)
        area = probe.area if probe.area in self.beliefs else "understanding"
        before = active_mod.entropy(self.marginal(area))
        self.beliefs[area] = update_joint(self.beliefs[area], probe.level, outcome)
        after = active_mod.entropy(self.marginal(area))
        self.observations.append(
            {
                "key": probe.key,
                "project": probe.project,
                "area": probe.area,
                "level": probe.level,
                "outcome": outcome,
                "entropy_before": round(before, 4),
                "entropy_after": round(after, 4),
                "model_weights": {
                    name: round(value, 4)
                    for name, value in _model_weights(self.beliefs[area]).items()
                },
            }
        )

    def snapshot(self) -> dict:
        selected = [entry for entry in self.selections if entry.selected]
        skipped = [entry for entry in self.selections if not entry.selected]
        return {
            "method": METHOD,
            "prior": {str(key): value for key, value in PRIOR.items()},
            "response_model": dict(active_mod.RESPONSE),
            "response_models": {name: dict(values) for name, values in RESPONSE_MODELS.items()},
            "model_prior": dict(MODEL_PRIOR),
            "cost_model": dict(COST_MODEL),
            "stopping": {
                "min_eig": MIN_EIG,
                "min_gain_per_cost": MIN_GAIN_PER_COST,
                "stopped": self.stopped,
                "reason": self.stop_reason,
                "selected": len(selected),
                "skipped": len(skipped),
            },
            "total_entropy": round(self.total_entropy(), 4),
            "posteriors": {
                area: {str(key): round(value, 4) for key, value in self.marginal(area).items()}
                for area in AREAS
            },
            "model_weights": {
                area: {name: round(value, 4) for name, value in self.model_weights(area).items()}
                for area in AREAS
            },
            "selections": [entry.to_dict() for entry in self.selections],
            "observations": list(self.observations),
        }


__all__ = [
    "AREAS",
    "COST_MODEL",
    "ENV_FLAG",
    "LEVELS",
    "METHOD",
    "MIN_EIG",
    "MIN_GAIN_PER_COST",
    "MODEL_NAMES",
    "MODEL_PRIOR",
    "OUTCOMES",
    "PRIOR",
    "RESPONSE_MODELS",
    "RobustActiveSelector",
    "RobustSelection",
    "information_gain_for_model",
    "model_averaged_gain",
    "probe_cost",
    "update_joint",
]
