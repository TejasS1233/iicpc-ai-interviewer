"""Split-conformal calibration and risk-controlled abstention for readers.

Two related tools live here.

1. **Conformal prediction sets** (`conformal_quantile`, `prediction_set`).
   Given calibration nonconformity scores (``1 - p_true`` for a probabilistic
   classifier) and a miscoverage level ``alpha``, the split-conformal quantile
   gives prediction sets with finite-sample marginal coverage of at least
   ``1 - alpha`` under exchangeability.

2. **A selective risk gate** (`ConformalGate`, `fit_gate`). A reader that only
   chooses among deterministic candidates also reports a confidence. The gate
   accepts a choice only when ``confidence >= threshold``. The threshold is
   fitted on a calibration split with the finite-sample correction
   ``(errors + 1) / (accepted + 1) <= alpha`` (the same +1 correction that
   conformal risk control uses), choosing the largest accepted set that meets
   the target. If no threshold meets the target, nothing is accepted and the
   caller falls back to the deterministic path.

The gate is deliberately conservative: with a small calibration set it would
rather abstain than trust an unvalidated confidence. Calibration is a one-off
offline step; ``interview`` only loads the resulting small JSON file.
"""
from __future__ import annotations

import json
import math
import os
from dataclasses import dataclass, field

ENV_GATE = "INTERVIEW_CONFORMAL_GATE"
ENV_LEVELS = "INTERVIEW_CONFORMAL_LEVELS"
DEFAULT_ALPHA = 0.05
DEFAULT_GATE_NAME = "conformal_gate.json"
DEFAULT_LEVELS_NAME = "conformal_levels.json"
LEVEL_METHOD = "split-conformal-concepts"
JOINT_LEVEL_METHOD = "max-score-conformal-concepts"


def conformal_quantile(nonconformity: list[float], alpha: float) -> float | None:
    """The split-conformal quantile, or None when it is +infinity.

    With ``n`` calibration points the quantile level is
    ``ceil((n + 1) * (1 - alpha)) / n``. When that exceeds 1 no finite
    threshold gives the requested coverage, and the caller must not certify a
    prediction set.
    """
    values = sorted(float(value) for value in nonconformity)
    n = len(values)
    if n == 0:
        return None
    if not 0.0 < alpha < 1.0:
        raise ValueError("alpha must be between 0 and 1")
    rank = int(math.ceil((n + 1) * (1.0 - alpha)))
    if rank > n:
        return None
    return values[max(0, rank - 1)]


def prediction_set(probabilities: list[float], q: float | None) -> list[int]:
    """Labels whose nonconformity ``1 - p`` is within the conformal quantile."""
    if q is None:
        return list(range(len(probabilities)))
    return [index for index, value in enumerate(probabilities) if 1.0 - float(value) <= q + 1e-12]


@dataclass(frozen=True)
class ConformalGate:
    alpha: float
    threshold: float
    accepted: int
    total: int
    errors: int
    method: str = "conformal-risk"
    provenance: dict = field(default_factory=dict)

    @property
    def empirical_risk(self) -> float:
        return self.errors / self.accepted if self.accepted else 0.0

    @property
    def acceptance(self) -> float:
        return self.accepted / self.total if self.total else 0.0

    def accept(self, confidence: float) -> bool:
        return float(confidence) >= self.threshold

    def to_dict(self) -> dict:
        payload = {
            "method": self.method,
            "alpha": round(self.alpha, 6),
            "threshold": round(self.threshold, 6),
            "accepted": self.accepted,
            "total": self.total,
            "errors": self.errors,
            "empirical_risk": round(self.empirical_risk, 6),
            "acceptance": round(self.acceptance, 6),
        }
        if self.provenance:
            payload["provenance"] = self.provenance
        return payload

    @classmethod
    def from_dict(cls, payload: dict) -> "ConformalGate":
        if not isinstance(payload, dict):
            raise ValueError("the conformal gate is not an object")
        alpha = float(payload["alpha"])
        threshold = float(payload["threshold"])
        if not 0.0 < alpha < 1.0:
            raise ValueError("alpha must be between 0 and 1")
        if not 0.0 <= threshold <= 1.0001:
            raise ValueError("threshold must be a confidence value in 0..1")
        provenance = payload.get("provenance") or {}
        if not isinstance(provenance, dict):
            raise ValueError("provenance must be an object")
        return cls(
            alpha=alpha,
            threshold=threshold,
            accepted=int(payload.get("accepted", 0)),
            total=int(payload.get("total", 0)),
            errors=int(payload.get("errors", 0)),
            method=str(payload.get("method", "conformal-risk")),
            provenance=dict(provenance),
        )

    def save(self, path: str) -> None:
        folder = os.path.dirname(os.path.abspath(path))
        os.makedirs(folder, exist_ok=True)
        temporary = path + ".tmp"
        with open(temporary, "w", encoding="utf-8") as handle:
            json.dump(self.to_dict(), handle, indent=2, sort_keys=True)
            handle.write("\n")
        os.replace(temporary, path)

    @classmethod
    def load(cls, path: str) -> "ConformalGate":
        with open(path, "r", encoding="utf-8") as handle:
            return cls.from_dict(json.load(handle))


def fit_gate(confidences: list[float], losses: list[int | bool], alpha: float = DEFAULT_ALPHA) -> ConformalGate:
    """Fit the largest accepted set whose corrected empirical risk is <= alpha.

    ``losses[i]`` is 1 when the reader's choice at ``confidences[i]`` was wrong
    on the calibration split. The corrected risk is
    ``(errors + 1) / (accepted + 1)``. Ties in accepted count keep the higher
    threshold. When even the most confident point cannot meet the target, the
    gate accepts nothing (threshold above 1.0).
    """
    if len(confidences) != len(losses):
        raise ValueError("confidences and losses must have the same length")
    if not 0.0 < alpha < 1.0:
        raise ValueError("alpha must be between 0 and 1")
    scores = [min(1.0, max(0.0, float(value))) for value in confidences]
    flags = [1 if value else 0 for value in losses]
    total = len(scores)
    if total == 0:
        return ConformalGate(alpha=alpha, threshold=1.0001, accepted=0, total=0, errors=0)
    # Candidate thresholds are the observed confidences. Lowering the
    # threshold accepts more points and can only add errors.
    best_threshold = 1.0001
    best_accepted = 0
    best_errors = 0
    for threshold in sorted(set(scores), reverse=True):
        chosen = [index for index, value in enumerate(scores) if value >= threshold]
        accepted = len(chosen)
        errors = sum(flags[index] for index in chosen)
        corrected = (errors + 1.0) / (accepted + 1.0)
        if corrected <= alpha and (accepted > best_accepted or (accepted == best_accepted and threshold > best_threshold)):
            best_threshold = threshold
            best_accepted = accepted
            best_errors = errors
    return ConformalGate(
        alpha=alpha,
        threshold=best_threshold,
        accepted=best_accepted,
        total=total,
        errors=best_errors,
    )


def load_gate(path: str | None = None) -> ConformalGate | None:
    """Load a fitted gate from an explicit path or ``INTERVIEW_CONFORMAL_GATE``."""
    candidate = (path or os.environ.get(ENV_GATE, "")).strip()
    if not candidate:
        return None
    try:
        return ConformalGate.load(candidate)
    except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError):
        return None


# ------------------------------------------------- conformal rubric levels
@dataclass(frozen=True)
class ConformalLevelCalibration:
    """A split-conformal quantile for per-concept binary state reading.

    The reader gives every rubric concept a confidence that the answer states
    it. For a concept with reader confidence ``p`` the two binary states have
    nonconformity ``1 - p`` (stated) and ``p`` (not stated). The calibration
    quantile is the split-conformal quantile of ``1 - p_true_state`` over a
    calibration split. A concept is safe to call stated when ``1 - p <= q``,
    safe to call absent when ``p <= q``; otherwise its state is ambiguous.

    Two calibration modes are supported:

    - ``split-conformal-concepts`` (Bonferroni): one per-concept quantile at
      ``alpha / max_concepts``. Valid for any question with at most
      ``max_concepts`` concepts, at the price of a conservative union bound.
    - ``max-score-conformal-concepts``: one quantile per concept count ``m``
      fitted on the maximum nonconformity of each calibration question's true
      states. Gives simultaneous coverage of all ``m`` concept states with the
      finite-sample guarantee at ``alpha``, conditional on ``m``, and is
      typically tighter than the Bonferroni split.
    """

    alpha: float
    quantile: float | None
    calibration: int
    method: str = LEVEL_METHOD
    max_concepts: int = 0
    # Quantile per concept count for max-score calibration. Empty for the
    # original Bonferroni calibration, whose single ``quantile`` applies to
    # every question up to ``max_concepts``.
    quantiles: dict[int, float | None] = field(default_factory=dict)
    provenance: dict = field(default_factory=dict)

    def quantile_for(self, concept_count: int) -> float | None:
        """The quantile to use for a live question with ``concept_count`` concepts."""
        count = int(concept_count)
        if self.quantiles:
            return self.quantiles.get(count)
        if self.max_concepts and count > self.max_concepts:
            return None
        return self.quantile

    def to_dict(self) -> dict:
        payload = {
            "method": self.method,
            "alpha": round(self.alpha, 6),
            "quantile": None if self.quantile is None else round(self.quantile, 6),
            "calibration": self.calibration,
            "max_concepts": self.max_concepts,
        }
        if self.quantiles:
            payload["quantiles"] = {
                str(count): None if value is None else round(value, 6)
                for count, value in sorted(self.quantiles.items())
            }
        if self.provenance:
            payload["provenance"] = self.provenance
        return payload

    @classmethod
    def from_dict(cls, payload: dict) -> "ConformalLevelCalibration":
        if not isinstance(payload, dict):
            raise ValueError("the conformal level calibration is not an object")
        alpha = float(payload["alpha"])
        if not 0.0 < alpha < 1.0:
            raise ValueError("alpha must be between 0 and 1")
        raw = payload.get("quantile")
        quantile = None if raw is None else float(raw)
        if quantile is not None and not (-1e-9 <= quantile <= 1.0 + 1e-9):
            raise ValueError("quantile must be a nonconformity score in 0..1")
        calibration = int(payload.get("calibration", 0))
        if calibration < 0:
            raise ValueError("calibration must be non-negative")
        max_concepts = int(payload.get("max_concepts", 0))
        if max_concepts < 0:
            raise ValueError("max_concepts must be non-negative")
        raw_quantiles = payload.get("quantiles") or {}
        if not isinstance(raw_quantiles, dict):
            raise ValueError("quantiles must be an object keyed by concept count")
        quantiles: dict[int, float | None] = {}
        for key, value in raw_quantiles.items():
            try:
                count = int(key)
            except (TypeError, ValueError) as exc:
                raise ValueError("quantile concept counts must be integers") from exc
            if count < 1:
                raise ValueError("quantile concept counts must be positive")
            if value is None:
                quantiles[count] = None
                continue
            number = float(value)
            if not (-1e-9 <= number <= 1.0 + 1e-9):
                raise ValueError("quantile must be a nonconformity score in 0..1")
            quantiles[count] = min(1.0, max(0.0, number))
        if quantiles:
            max_concepts = max(max_concepts, max(quantiles))
        provenance = payload.get("provenance") or {}
        if not isinstance(provenance, dict):
            raise ValueError("provenance must be an object")
        return cls(
            alpha=alpha,
            quantile=None if quantile is None else min(1.0, max(0.0, quantile)),
            calibration=calibration,
            method=str(payload.get("method", LEVEL_METHOD)),
            max_concepts=max_concepts,
            quantiles=quantiles,
            provenance=dict(provenance),
        )

    def save(self, path: str) -> None:
        folder = os.path.dirname(os.path.abspath(path))
        os.makedirs(folder, exist_ok=True)
        temporary = path + ".tmp"
        with open(temporary, "w", encoding="utf-8") as handle:
            json.dump(self.to_dict(), handle, indent=2, sort_keys=True)
            handle.write("\n")
        os.replace(temporary, path)

    @classmethod
    def load(cls, path: str) -> "ConformalLevelCalibration":
        with open(path, "r", encoding="utf-8") as handle:
            return cls.from_dict(json.load(handle))


def fit_level_calibration(
    nonconformity: list[float],
    alpha: float = DEFAULT_ALPHA,
    max_concepts: int = 1,
) -> ConformalLevelCalibration:
    """Fit the per-concept quantile from calibration nonconformity scores.

    ``max_concepts`` is the largest number of concepts a single question is
    allowed to read. The quantile is fitted at ``alpha / max_concepts``, the
    Bonferroni split, so the joint probability that every concept state is
    covered is at least ``1 - alpha`` under exchangeability. A live question
    with more concepts than this abstains in ``llm.judge_answer_options``.
    When the calibration split is too small for the requested alpha the
    quantile is ``None``, which marks every concept ambiguous and therefore
    abstains on every answer instead of certifying an unvalidated level.
    """
    if int(max_concepts) < 1:
        raise ValueError("max_concepts must be at least 1")
    if not 0.0 < alpha < 1.0:
        raise ValueError("alpha must be between 0 and 1")
    values = [min(1.0, max(0.0, float(value))) for value in nonconformity]
    return ConformalLevelCalibration(
        alpha=alpha,
        quantile=conformal_quantile(values, alpha / int(max_concepts)),
        calibration=len(values),
        method=LEVEL_METHOD,
        max_concepts=int(max_concepts),
    )


def fit_joint_level_calibration(
    nonconformity_by_question: list[list[float]],
    alpha: float = DEFAULT_ALPHA,
    max_concepts: int | None = None,
) -> ConformalLevelCalibration:
    """Fit max-score (simultaneous) conformal quantiles per concept count.

    Each element of ``nonconformity_by_question`` is the list of true-state
    nonconformity scores for one calibration question: ``1 - p`` when the
    concept is truly stated and ``p`` when it is not. For a question with
    ``m`` concepts the joint calibration score is the maximum of those ``m``
    values. For each ``m``, the split-conformal quantile of those maxima at
    ``alpha`` gives

        P(all m concept states are covered) >= 1 - alpha

    for an exchangeable question with the same concept count, without a
    Bonferroni correction. A live question whose concept count has no finite
    calibration quantile abstains through ``quantile_for`` returning ``None``.
    """
    if not 0.0 < alpha < 1.0:
        raise ValueError("alpha must be between 0 and 1")
    rows: list[list[float]] = []
    for raw_row in nonconformity_by_question:
        if not isinstance(raw_row, (list, tuple)) or not raw_row:
            raise ValueError("every calibration question needs at least one concept score")
        rows.append([min(1.0, max(0.0, float(value))) for value in raw_row])
    if max_concepts is not None and int(max_concepts) < 1:
        raise ValueError("max_concepts must be at least 1")
    counts = sorted({len(row) for row in rows})
    if max_concepts is not None and counts and counts[-1] > int(max_concepts):
        raise ValueError("a calibration question has more concepts than max_concepts")
    by_count: dict[int, list[float]] = {count: [] for count in counts}
    for row in rows:
        by_count[len(row)].append(max(row))
    quantiles = {
        count: conformal_quantile(scores, alpha)
        for count, scores in sorted(by_count.items())
    }
    ceiling = int(max_concepts) if max_concepts is not None else (counts[-1] if counts else 0)
    return ConformalLevelCalibration(
        alpha=alpha,
        quantile=None,
        calibration=len(rows),
        method=JOINT_LEVEL_METHOD,
        max_concepts=ceiling,
        quantiles=quantiles,
    )


def load_level_calibration(path: str | None = None) -> ConformalLevelCalibration | None:
    """Load level calibration from an explicit path or ``INTERVIEW_CONFORMAL_LEVELS``."""
    candidate = (path or os.environ.get(ENV_LEVELS, "")).strip()
    if not candidate:
        return None
    try:
        return ConformalLevelCalibration.load(candidate)
    except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError):
        return None


def concept_states(confidences: dict[str, float], labels, q: float | None) -> dict[str, str]:
    """Per-concept conformal state: ``present``, ``absent`` or ``ambiguous``.

    A missing label has confidence 0.0. With no finite quantile every concept
    is ambiguous, which is the conservative abstention.
    """
    states: dict[str, str] = {}
    for label in labels:
        if q is None:
            states[label] = "ambiguous"
            continue
        value = min(1.0, max(0.0, float(confidences.get(label, 0.0))))
        present_ok = (1.0 - value) <= q + 1e-12
        absent_ok = value <= q + 1e-12
        if present_ok and absent_ok:
            states[label] = "ambiguous"
        elif present_ok:
            states[label] = "present"
        elif absent_ok:
            states[label] = "absent"
        else:
            # Both binary states fall outside the prediction set: the reader
            # is too unsure for this quantile, so abstain on the concept.
            states[label] = "ambiguous"
    return states


def level_for_hits(
    probe_level: int,
    group_count: int,
    hits: int,
    pass_threshold: float | None = None,
    partial_threshold: float | None = None,
    min_hits: int | None = None,
):
    """The scoring rule of ``scoring._score`` as a function of hit count."""
    if pass_threshold is None or partial_threshold is None or min_hits is None:
        from . import scoring

        pass_threshold = scoring.RUBRIC_PASS if pass_threshold is None else pass_threshold
        partial_threshold = scoring.RUBRIC_PARTIAL if partial_threshold is None else partial_threshold
        min_hits = scoring.RUBRIC_MIN_HITS if min_hits is None else min_hits
    if group_count <= 0:
        return None
    coverage = hits / group_count
    if coverage >= pass_threshold and hits >= min(min_hits, group_count):
        return int(probe_level)
    if coverage >= partial_threshold:
        return max(1, int(probe_level) - 1)
    return None


def level_bounds(
    probe_level: int,
    group_labels: list[str] | tuple[str, ...],
    present: set[str] | list[str],
    ambiguous: set[str] | list[str],
    pass_threshold: float | None = None,
    partial_threshold: float | None = None,
    min_hits: int | None = None,
) -> tuple[int | None, int | None]:
    """Lower and upper level over every concept state inside the prediction sets.

    ``present`` concepts are safe to count as stated; ``ambiguous`` concepts
    may or may not be stated; every other concept is safe to count as absent.
    ``lower`` uses only present concepts, ``upper`` uses present plus
    ambiguous. When they agree the reading commits to that level; otherwise
    the caller must abstain to the deterministic keyword path.
    """
    groups = list(group_labels)
    present_set = {label for label in present}
    possible_set = present_set | {label for label in ambiguous}
    low_hits = sum(1 for label in groups if label in present_set)
    high_hits = sum(1 for label in groups if label in possible_set)
    lower = level_for_hits(probe_level, len(groups), low_hits, pass_threshold, partial_threshold, min_hits)
    upper = level_for_hits(probe_level, len(groups), high_hits, pass_threshold, partial_threshold, min_hits)
    return lower, upper


def provenance_mismatches(
    calibration,
    live_model: str = "",
    live_quant: str = "",
    live_prompt_hash: str = "",
) -> list[str]:
    """Warnings when a fitted calibration does not match the live reader.

    Calibration is specific to one model, quantization, prompt and input
    distribution. An empty provenance block cannot be checked at all, so it
    gets the strongest warning. A missing live setting is reported because the
    operator has not declared which model or prompt is actually running.
    """
    provenance = getattr(calibration, "provenance", None) or {}
    if not isinstance(provenance, dict) or not provenance:
        return [
            "this calibration file has no provenance metadata; it cannot be checked against the live model or prompt"
        ]
    warnings: list[str] = []
    fitted_model = str(provenance.get("model", "") or "").strip()
    fitted_quant = str(provenance.get("quant", "") or "").strip()
    fitted_hash = str(provenance.get("prompt_hash", "") or "").strip()
    if fitted_model:
        if not live_model:
            warnings.append(
                "the live model name is not set (INTERVIEW_MODEL_NAME); the calibration was fitted for %s"
                % fitted_model
            )
        elif live_model != fitted_model:
            warnings.append(
                "the live model %r differs from the calibrated model %r" % (live_model, fitted_model)
            )
    if fitted_quant and live_quant and live_quant != fitted_quant:
        warnings.append(
            "the live quantization %r differs from the calibrated quantization %r"
            % (live_quant, fitted_quant)
        )
    if fitted_hash:
        if not live_prompt_hash:
            warnings.append("the live prompt hash is unavailable, so the calibration prompt cannot be checked")
        elif live_prompt_hash != fitted_hash:
            warnings.append(
                "the live reader prompt hash %s differs from the calibrated prompt hash %s"
                % (live_prompt_hash[:12], fitted_hash[:12])
            )
    return warnings


__all__ = [
    "DEFAULT_ALPHA",
    "DEFAULT_GATE_NAME",
    "DEFAULT_LEVELS_NAME",
    "ENV_GATE",
    "ENV_LEVELS",
    "JOINT_LEVEL_METHOD",
    "LEVEL_METHOD",
    "ConformalGate",
    "ConformalLevelCalibration",
    "concept_states",
    "conformal_quantile",
    "fit_gate",
    "fit_joint_level_calibration",
    "fit_level_calibration",
    "level_bounds",
    "level_for_hits",
    "load_gate",
    "load_level_calibration",
    "prediction_set",
    "provenance_mismatches",
]
