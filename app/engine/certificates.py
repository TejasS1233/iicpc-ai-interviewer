"""Proof-carrying claim verification (PCV).

Every claim verdict is more than a status and a pile of evidence: it carries a
machine-checkable certificate. A certificate names the proof obligation, lists
every check as a premise, selects the minimal subset of premises that decides
the verdict, and, for a contradiction, includes the refutation premise itself.

The rules are deliberately small and checkable without the repository:

- ``contradicted``: at least one check is contradicted. The proof uses one
  refutation premise; a contradiction is the strongest possible decision.
- ``verified``: no check is contradicted and at least one is verified. The
  proof uses one witness premise.
- ``unverifiable``: no check is verified or contradicted. The proof cites the
  open premises and no witness exists.

``verify_certificate`` re-derives the decision and the digest, so a report that
was edited after verification no longer carries a valid certificate. The
module changes no verdict; it makes the existing deterministic decision
auditable in a stronger sense than a list of evidence chips.
"""
from __future__ import annotations

import hashlib
import json

from .verify import CONTRADICTED, UNVERIFIABLE, VERIFIED

SCHEMA = "pcv1"
_RULES = {
    VERIFIED: "witness",
    CONTRADICTED: "refutation",
    UNVERIFIABLE: "open",
}
_OBLIGATIONS = {
    VERIFIED: "At least one check is verified and no check is contradicted.",
    CONTRADICTED: "At least one check is contradicted by an explicit refutation.",
    UNVERIFIABLE: "No check is verified or contradicted; every check stays open.",
}
# Stronger kinds come first when a single witness or refutation is selected.
_WITNESS_ORDER = ("build", "number", "technology", "stack", "negation", "terms")
_MATERIAL_FIRST = ("build", "technology", "stack", "negation", "terms", "number")


def _canonical(value) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def _digest(body: dict) -> str:
    return hashlib.sha256(_canonical(body).encode("utf-8")).hexdigest()


def _decide(statuses) -> str:
    statuses = list(statuses)
    if CONTRADICTED in statuses:
        return CONTRADICTED
    if VERIFIED in statuses:
        return VERIFIED
    return UNVERIFIABLE


def _premise(index: int, check) -> dict:
    return {
        "id": "p%d" % (index + 1),
        "kind": check.kind,
        "label": check.label,
        "status": check.status,
        "detail": check.detail,
        "evidence": list(check.evidence),
    }


def _priority(status: str, check_kind: str, order: tuple[str, ...]) -> tuple[int, str]:
    try:
        rank = order.index(check_kind)
    except ValueError:
        rank = len(order)
    # A material contradiction outranks a numeric mismatch; otherwise the
    # declared order is used. The kind is the deterministic tie-break.
    return rank, check_kind


def certify(verdict) -> dict:
    """Build the proof certificate for one ClaimVerdict-like object."""
    checks = list(getattr(verdict, "checks", []) or [])
    premises = [_premise(index, check) for index, check in enumerate(checks)]
    status = _decide(premise["status"] for premise in premises)

    if status == CONTRADICTED:
        order = _MATERIAL_FIRST
        candidates = [premise for premise in premises if premise["status"] == CONTRADICTED]
    elif status == VERIFIED:
        order = _WITNESS_ORDER
        candidates = [premise for premise in premises if premise["status"] == VERIFIED]
    else:
        order = _MATERIAL_FIRST
        candidates = []
    candidates.sort(key=lambda item: (_priority(status, item["kind"], order), item["id"]))
    selected = candidates[0] if candidates else None
    if selected is not None and _decide([selected["status"]]) != status:
        # Defensive: a single premise always decides its own status, so this
        # path is unreachable with the rules above. Fall back to all decisive
        # premises rather than emit an invalid certificate.
        selected_ids = [premise["id"] for premise in candidates]
    elif selected is not None:
        selected_ids = [selected["id"]]
    else:
        selected_ids = []

    refutation = None
    if status == CONTRADICTED and selected is not None:
        refutation = {
            "premise": selected["id"],
            "kind": selected["kind"],
            "label": selected["label"],
            "detail": selected["detail"],
            "evidence": selected["evidence"],
        }

    body = {
        "schema": SCHEMA,
        "claim": {
            "text": getattr(getattr(verdict, "claim", None), "text", ""),
            "kind": getattr(getattr(verdict, "claim", None), "kind", "") or "",
            "quote": getattr(getattr(verdict, "claim", None), "quote", "") or "",
        },
        "status": status,
        "obligation": _OBLIGATIONS[status],
        "premises": premises,
        "proof": {
            "rule": _RULES[status],
            "from": selected_ids,
            "conclusion": status,
            "minimal": True,
        },
        "refutation": refutation,
    }
    body["digest"] = _digest(body)
    return body


def verify_certificate(cert: object) -> tuple[bool, str]:
    """Check a certificate without touching the repository.

    Returns ``(True, "ok")`` only when the shape, digest, proof subset and
    conclusion all agree. Anything else names the first failed check.
    """
    if not isinstance(cert, dict):
        return False, "the certificate is not an object"
    if cert.get("schema") != SCHEMA:
        return False, "unknown certificate schema"
    required = ("schema", "claim", "status", "obligation", "premises", "proof", "refutation", "digest")
    if any(key not in cert for key in required):
        return False, "the certificate is missing a required field"
    status = cert.get("status")
    if status not in (VERIFIED, CONTRADICTED, UNVERIFIABLE):
        return False, "unknown status"
    premises = cert.get("premises")
    if not isinstance(premises, list):
        return False, "premises is not a list"
    ids = []
    for index, premise in enumerate(premises):
        if not isinstance(premise, dict) or set(premise) != {"id", "kind", "label", "status", "detail", "evidence"}:
            return False, "premise %d has the wrong shape" % (index + 1)
        if premise["status"] not in (VERIFIED, CONTRADICTED, UNVERIFIABLE):
            return False, "premise %d has an unknown status" % (index + 1)
        if premise["id"] in ids:
            return False, "premise ids repeat"
        ids.append(premise["id"])
    decided = _decide(premise["status"] for premise in premises)
    if decided != status:
        return False, "the premises decide %s, not %s" % (decided, status)
    proof = cert.get("proof")
    if not isinstance(proof, dict) or proof.get("rule") != _RULES[status]:
        return False, "the proof rule does not match the status"
    if proof.get("conclusion") != status:
        return False, "the proof conclusion does not match the status"
    selected = proof.get("from")
    if not isinstance(selected, list) or any(item not in ids for item in selected):
        return False, "the proof cites a premise that is not in the certificate"
    subset = [premise for premise in premises if premise["id"] in set(selected)]
    if decided != UNVERIFIABLE and not subset:
        return False, "a decisive verdict needs at least one proof premise"
    if _decide(premise["status"] for premise in subset) != status:
        return False, "the selected premises do not decide the verdict"
    if status == CONTRADICTED:
        refutation = cert.get("refutation")
        if not isinstance(refutation, dict) or refutation.get("premise") not in selected:
            return False, "a contradiction needs a refutation premise"
        chosen = next(premise for premise in premises if premise["id"] == refutation["premise"])
        if chosen["status"] != CONTRADICTED or refutation.get("detail") != chosen["detail"]:
            return False, "the refutation does not match its premise"
    elif cert.get("refutation") is not None:
        return False, "only a contradiction carries a refutation"
    body = {key: value for key, value in cert.items() if key != "digest"}
    if cert.get("digest") != _digest(body):
        return False, "the certificate digest does not match its contents"
    return True, "ok"


def summary(certificates) -> dict:
    """Counts for reports: how many carry a valid proof or refutation."""
    valid = 0
    refutations = 0
    witnesses = 0
    for cert in certificates:
        ok, _reason = verify_certificate(cert)
        if not ok:
            continue
        valid += 1
        if cert["status"] == CONTRADICTED:
            refutations += 1
        elif cert["status"] == VERIFIED:
            witnesses += 1
    total = len(certificates)
    return {
        "schema": SCHEMA,
        "total": total,
        "valid": valid,
        "witnesses": witnesses,
        "refutations": refutations,
        "open": valid - witnesses - refutations,
    }


__all__ = ["SCHEMA", "certify", "summary", "verify_certificate"]
