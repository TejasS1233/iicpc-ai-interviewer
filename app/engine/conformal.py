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
from dataclasses import dataclass

ENV_GATE = "INTERVIEW_CONFORMAL_GATE"
DEFAULT_ALPHA = 0.05
DEFAULT_GATE_NAME = "conformal_gate.json"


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

    @property
    def empirical_risk(self) -> float:
        return self.errors / self.accepted if self.accepted else 0.0

    @property
    def acceptance(self) -> float:
        return self.accepted / self.total if self.total else 0.0

    def accept(self, confidence: float) -> bool:
        return float(confidence) >= self.threshold

    def to_dict(self) -> dict:
        return {
            "method": self.method,
            "alpha": round(self.alpha, 6),
            "threshold": round(self.threshold, 6),
            "accepted": self.accepted,
            "total": self.total,
            "errors": self.errors,
            "empirical_risk": round(self.empirical_risk, 6),
            "acceptance": round(self.acceptance, 6),
        }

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
        return cls(
            alpha=alpha,
            threshold=threshold,
            accepted=int(payload.get("accepted", 0)),
            total=int(payload.get("total", 0)),
            errors=int(payload.get("errors", 0)),
            method=str(payload.get("method", "conformal-risk")),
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


__all__ = [
    "DEFAULT_ALPHA",
    "DEFAULT_GATE_NAME",
    "ENV_GATE",
    "ConformalGate",
    "conformal_quantile",
    "fit_gate",
    "load_gate",
    "prediction_set",
]
