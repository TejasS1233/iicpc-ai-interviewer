"""Whole-report proof chain: claim certificates -> project -> overall -> rank.

Proof-carrying claim verification (``certificates.py``) makes one claim
auditable. This module extends the chain to the conclusions a reader actually
uses:

- each project verdict re-derives from the serialised decision inputs with
  ``scoring.decide_project`` and cites the claim certificates that decide it;
- the overall verdict re-derives with ``scoring.decide_overall`` from the
  project verdicts and cites the project premises that decide it;
- the ranking certificate records every candidate's ``ranking_key`` and, for
  each adjacent pair, the first key component that orders them.

``certify_report`` builds the report certificate; ``verify_report`` re-runs the
whole chain from a report JSON alone, with no repository, model or clock. A
SHA-256 digest binds each layer, so an edit after verification is detected,
and even a recomputed digest still has to satisfy the decision rules.
"""
from __future__ import annotations

import copy
import hashlib
import json

from . import certificates, scoring
from .verify import CONTRADICTED, UNVERIFIABLE, VERIFIED

SCHEMA = "pcr1"
RANK_COMPONENTS = ("verdict_rank", "authored_share", "skill_sum", "job_sum", "contradicted", "candidate")
_REPORT_REQUIRED = ("schema", "kind", "projects", "overall", "derived", "digest")
_RANK_REQUIRED = ("schema", "kind", "rule", "components", "entries", "order_proof", "digest")
_INPUT_KEYS = (
    "project",
    "repo_attached",
    "code_expected",
    "answered",
    "ownership_present",
    "ownership_level",
    "ownership_level_three",
    "other_areas_level_two",
    "specifics",
    "verified",
    "contradicted",
    "serious_contradictions",
    "owned_claims_exist",
    "claims",
)
_VERDICTS = ("Author", "Inconclusive", "Not Author")
_RULES = {
    "no_answer": "No graded answer was recorded for the project and no claim is contradicted.",
    "no_answer_no_repo": "No repository is attached and no graded answer was recorded.",
    "interview_author": "A role that does not expect code: ownership at level 3 and a second area at level 2.",
    "interview_inconclusive": "A role that does not expect code: the interview did not establish both areas.",
    "not_author_contradictions": "At least NOT_AUTHOR_CONTRADICTIONS claims are contradicted.",
    "not_author_material": "A material claim is contradicted and ownership did not reach level 3.",
    "inconclusive_contradiction": "One claim is contradicted while ownership is established or the mismatch is numeric only.",
    "author": "At least AUTHOR_MIN_VERIFIED verified claims, ownership at level 3 and SPECIFIC_MIN identifiers.",
    "inconclusive": "Neither Author nor Not Author conditions were met; no claim is contradicted.",
}


def _canonical(value) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def _digest(body: dict) -> str:
    return hashlib.sha256(_canonical(body).encode("utf-8")).hexdigest()


def _redigest(body: dict) -> dict:
    payload = {key: value for key, value in body.items() if key != "digest"}
    payload["digest"] = _digest(payload)
    return payload


def _claim_certs(report: dict, name: str) -> list[dict]:
    grouped = report.get("certificates") if isinstance(report, dict) else None
    if not isinstance(grouped, dict):
        return []
    items = grouped.get(name)
    return items if isinstance(items, list) else []


def _serious_from_cert(cert: dict) -> bool:
    if cert.get("status") != CONTRADICTED:
        return False
    premises = cert.get("premises") if isinstance(cert.get("premises"), list) else []
    return any(
        isinstance(premise, dict)
        and premise.get("status") == CONTRADICTED
        and premise.get("kind") != "number"
        for premise in premises
    )


def _expected_project_from(rule: str, inputs: dict, name: str) -> list[str]:
    claims = inputs.get("claims") if isinstance(inputs.get("claims"), list) else []
    records = [item for item in claims if isinstance(item, dict)]
    if rule in ("not_author_contradictions", "inconclusive_contradiction"):
        return [
            "claim:%s" % item.get("digest")
            for item in records
            if item.get("status") == CONTRADICTED
        ]
    if rule == "not_author_material":
        return [
            "claim:%s" % item.get("digest")
            for item in records
            if item.get("status") == CONTRADICTED and item.get("serious")
        ]
    if rule == "author":
        return [
            "claim:%s" % item.get("digest")
            for item in records
            if item.get("status") == VERIFIED
        ]
    if rule == "no_answer_no_repo":
        return ["repo:absent"]
    if rule in ("no_answer", "interview_author", "interview_inconclusive"):
        return ["interview:%s" % name]
    return []


def _overall_from(rule: str, projects: list[dict]) -> list[str]:
    if rule == "not_author_project":
        return [item["id"] for item in projects if item.get("verdict") == "Not Author"][:1]
    if rule == "all_author":
        return [item["id"] for item in projects]
    if rule == "inconclusive_mixed":
        return [item["id"] for item in projects if item.get("verdict") != "Author"]
    return []


def certify_project(report: dict, name: str, index: int) -> dict:
    """Build one project premise from a project report entry."""
    found = [item for item in report.get("projects", []) if isinstance(item, dict) and item.get("name") == name]
    if not found:
        raise ValueError("the report has no project named %s" % name)
    project = found[0]
    decision = project.get("decision")
    if not isinstance(decision, dict) or not isinstance(decision.get("inputs"), dict):
        raise ValueError("project %s has no decision inputs" % name)
    # Deep copy so the certificate and the report entry do not share mutable
    # state in memory; editing the report later must not edit the certificate.
    inputs = copy.deepcopy(decision["inputs"])
    decided = scoring.decide_project(inputs)
    if decided["verdict"] != project.get("verdict"):
        raise ValueError("project %s verdict does not match its decision inputs" % name)
    certs = {cert.get("digest"): cert for cert in _claim_certs(report, name) if isinstance(cert, dict)}
    claims = inputs.get("claims") if isinstance(inputs.get("claims"), list) else []
    for claim in claims:
        if not isinstance(claim, dict):
            raise ValueError("project %s has a malformed claim record" % name)
        if claim.get("digest") not in certs:
            raise ValueError("project %s cites a claim without a certificate" % name)
        if certs[claim["digest"]].get("status") != claim.get("status"):
            raise ValueError("project %s claim status disagrees with its certificate" % name)
    rule = decided["rule"]
    return {
        "id": "pr%d" % (index + 1),
        "name": name,
        "verdict": decided["verdict"],
        "rule": rule,
        "obligation": _RULES[rule],
        "inputs": inputs,
        "proof": {
            "rule": rule,
            "from": _expected_project_from(rule, inputs, name),
            "conclusion": decided["verdict"],
        },
    }


def certify_report(report: dict) -> dict:
    """Build the whole-report certificate for a finished report dictionary."""
    projects = [item for item in report.get("projects", []) if isinstance(item, dict)]
    premises = [
        certify_project(report, item["name"], index)
        for index, item in enumerate(projects)
    ]
    answers_graded = int(report.get("answers_graded", 0) or 0)
    overall_verdict = report.get("verdict", "Inconclusive")
    decided = scoring.decide_overall([item["verdict"] for item in premises], answers_graded > 0)
    if decided["verdict"] != overall_verdict:
        raise ValueError(
            "the report verdict %r does not follow from the project verdicts (expected %r)"
            % (overall_verdict, decided["verdict"])
        )
    rule = decided["rule"]
    overall = {
        "id": "ov1",
        "verdict": decided["verdict"],
        "rule": rule,
        "obligation": {
            "not_author_project": "One project verdict is Not Author.",
            "no_answer": "No answer was graded and no project is Not Author.",
            "all_author": "Every project is Author and at least one answer was graded.",
            "inconclusive_mixed": "The project verdicts are not all Author and none is Not Author.",
        }[rule],
        "inputs": {
            "projects": [item["verdict"] for item in premises],
            "answers_graded": answers_graded,
        },
        "proof": {
            "rule": rule,
            "from": _overall_from(rule, premises),
            "conclusion": decided["verdict"],
        },
    }
    derived = {
        "skills": {
            area: (report.get("skills", {}).get(area) or {}).get("level")
            for area in ("ownership", "understanding", "design_reasoning")
        },
        "job_fit": [entry.get("level") for entry in report.get("job_fit", []) if isinstance(entry, dict)],
    }
    return _redigest(
        {
            "schema": SCHEMA,
            "kind": "report",
            "projects": premises,
            "overall": overall,
            "derived": derived,
        }
    )


def _problem(problems: list[str], message: str) -> None:
    if message not in problems:
        problems.append(message)


def verify_report_certificate(cert: object, report: dict | None = None) -> tuple[bool, list[str]]:
    """Verify an embedded report certificate, and its link to ``report`` if given."""
    problems: list[str] = []
    if not isinstance(cert, dict):
        return False, ["the report certificate is not an object"]
    if cert.get("schema") != SCHEMA or cert.get("kind") != "report":
        return False, ["unknown report certificate schema or kind"]
    if any(key not in cert for key in _REPORT_REQUIRED):
        return False, ["the report certificate is missing a required field"]
    try:
        redigested = _redigest(cert)
    except (TypeError, ValueError):
        return False, ["the report certificate is not JSON serialisable"]
    if redigested["digest"] != cert.get("digest"):
        return False, ["the report certificate digest does not match its contents"]

    projects = cert.get("projects")
    if not isinstance(projects, list):
        return False, ["report certificate projects is not a list"]
    ids: list[str] = []
    by_id: dict[str, dict] = {}
    names: list[str] = []
    for index, premise in enumerate(projects):
        if not isinstance(premise, dict) or premise.get("id") != "pr%d" % (index + 1):
            _problem(problems, "project premise %d has the wrong id or shape" % (index + 1))
            continue
        ids.append(premise["id"])
        by_id[premise["id"]] = premise
        name = premise.get("name")
        names.append(name)
        inputs = premise.get("inputs")
        if not isinstance(name, str) or not isinstance(inputs, dict):
            _problem(problems, "project premise %s has no name or inputs" % premise["id"])
            continue
        missing = [key for key in _INPUT_KEYS if key not in inputs]
        if missing:
            _problem(problems, "project premise %s inputs miss %s" % (premise["id"], ", ".join(missing)))
            continue
        if inputs.get("project") != name:
            _problem(problems, "project premise %s inputs name another project" % premise["id"])
        claims = inputs.get("claims")
        if not isinstance(claims, list):
            _problem(problems, "project premise %s inputs claims is not a list" % premise["id"])
            continue
        for claim in claims:
            if not isinstance(claim, dict) or set(claim) != {"status", "serious", "digest"}:
                _problem(problems, "project premise %s has a malformed claim record" % premise["id"])
                break
            if claim.get("status") not in (VERIFIED, CONTRADICTED, UNVERIFIABLE):
                _problem(problems, "project premise %s has a claim with an unknown status" % premise["id"])
                break
        try:
            decided = scoring.decide_project(inputs)
        except (TypeError, ValueError):
            _problem(problems, "project premise %s inputs cannot be re-decided" % premise["id"])
            continue
        if premise.get("rule") != decided["rule"]:
            _problem(problems, "project premise %s states rule %r, inputs decide %r" % (premise["id"], premise.get("rule"), decided["rule"]))
        if premise.get("verdict") != decided["verdict"]:
            _problem(problems, "project premise %s states verdict %r, inputs decide %r" % (premise["id"], premise.get("verdict"), decided["verdict"]))
        proof = premise.get("proof")
        if not isinstance(proof, dict):
            _problem(problems, "project premise %s has no proof" % premise["id"])
        else:
            expected = _expected_project_from(decided["rule"], inputs, name)
            if proof.get("from") != expected:
                _problem(problems, "project premise %s proof premises do not match its rule" % premise["id"])
            if proof.get("conclusion") != decided["verdict"]:
                _problem(problems, "project premise %s proof conclusion does not match the verdict" % premise["id"])
            for token in expected:
                if token.startswith("claim:"):
                    digest = token.split(":", 1)[1]
                    matching = [item for item in claims if item.get("digest") == digest]
                    if not matching:
                        _problem(problems, "project premise %s cites a claim not in its inputs" % premise["id"])

    overall = cert.get("overall")
    if not isinstance(overall, dict):
        _problem(problems, "the report certificate has no overall premise")
    else:
        inputs = overall.get("inputs")
        if not isinstance(inputs, dict):
            _problem(problems, "the overall premise has no inputs")
        else:
            verdicts = inputs.get("projects")
            answers_graded = inputs.get("answers_graded")
            if not isinstance(verdicts, list) or any(item not in _VERDICTS for item in verdicts):
                _problem(problems, "the overall premise inputs list malformed project verdicts")
            elif verdicts != [item.get("verdict") for item in projects]:
                _problem(problems, "the overall premise inputs do not match the project premises")
            elif not isinstance(answers_graded, int) or isinstance(answers_graded, bool) or answers_graded < 0:
                _problem(problems, "the overall premise has a malformed answers_graded count")
            else:
                decided = scoring.decide_overall(verdicts, answers_graded > 0)
                if overall.get("rule") != decided["rule"]:
                    _problem(problems, "the overall premise states rule %r, inputs decide %r" % (overall.get("rule"), decided["rule"]))
                if overall.get("verdict") != decided["verdict"]:
                    _problem(problems, "the overall premise states verdict %r, inputs decide %r" % (overall.get("verdict"), decided["verdict"]))
                proof = overall.get("proof")
                expected = _overall_from(decided["rule"], projects)
                if not isinstance(proof, dict):
                    _problem(problems, "the overall premise has no proof")
                else:
                    if proof.get("from") != expected:
                        _problem(problems, "the overall proof premises do not match its rule")
                    if proof.get("conclusion") != decided["verdict"]:
                        _problem(problems, "the overall proof conclusion does not match the verdict")
                    subset = [by_id[item]["verdict"] for item in expected if item in by_id]
                    if len(subset) != len(expected):
                        _problem(problems, "the overall proof cites a project premise that does not exist")
                    elif scoring.decide_overall(subset, answers_graded > 0)["verdict"] != decided["verdict"]:
                        _problem(problems, "the cited project premises do not decide the overall verdict")

    if report is not None:
        if not isinstance(report, dict):
            _problem(problems, "the report is not an object")
        else:
            report_projects = report.get("projects") if isinstance(report.get("projects"), list) else []
            report_names = [item.get("name") for item in report_projects if isinstance(item, dict)]
            if report_names != names:
                _problem(problems, "the report certificate covers different projects than the report")
            for index, premise in enumerate(projects):
                if index >= len(report_projects):
                    break
                project = report_projects[index]
                decision = project.get("decision")
                if not isinstance(decision, dict) or decision.get("rule") != premise.get("rule") or decision.get("inputs") != premise.get("inputs"):
                    _problem(problems, "project %s decision in the report differs from its certificate" % premise.get("name"))
                if project.get("verdict") != premise.get("verdict"):
                    _problem(problems, "project %s verdict in the report differs from its certificate" % premise.get("name"))
            if isinstance(overall, dict) and report.get("verdict") != overall.get("verdict"):
                _problem(problems, "the report verdict differs from its certificate")
            if not isinstance(report.get("verdict"), str):
                _problem(problems, "the report has no verdict")
            if not isinstance(report.get("answers_graded"), int) or isinstance(report.get("answers_graded"), bool):
                _problem(problems, "the report has no answers_graded count")
            elif isinstance(overall, dict) and isinstance((overall.get("inputs") or {}).get("answers_graded"), int):
                if report.get("answers_graded") != overall["inputs"]["answers_graded"]:
                    _problem(problems, "the report answers_graded count differs from its certificate")
            derived = cert.get("derived")
            if not isinstance(derived, dict):
                _problem(problems, "the report certificate has no derived summary")
            else:
                report_derived = {
                    "skills": {
                        area: ((report.get("skills") or {}).get(area) or {}).get("level")
                        for area in ("ownership", "understanding", "design_reasoning")
                    },
                    "job_fit": [
                        entry.get("level")
                        for entry in (report.get("job_fit") or [])
                        if isinstance(entry, dict)
                    ],
                }
                if derived != report_derived:
                    _problem(problems, "the report skills or job fit differ from its certificate")
            for premise in projects:
                if not isinstance(premise, dict):
                    continue
                name = premise.get("name")
                certs = _claim_certs(report, name)
                cert_by_digest = {}
                for claim_cert in certs:
                    ok, reason = certificates.verify_certificate(claim_cert)
                    if not ok:
                        _problem(problems, "claim certificate for %s is invalid: %s" % (name, reason))
                        continue
                    cert_by_digest[claim_cert["digest"]] = claim_cert
                claims = ((premise.get("inputs") or {}).get("claims") or []) if isinstance(premise.get("inputs"), dict) else []
                if len(certs) != len(claims):
                    _problem(problems, "project %s report carries %d claim certificate(s) for %d claim records" % (name, len(certs), len(claims)))
                for claim in claims:
                    digest = claim.get("digest") if isinstance(claim, dict) else None
                    linked = cert_by_digest.get(digest)
                    if linked is None:
                        _problem(problems, "project %s cites claim %r without a valid claim certificate in the report" % (name, digest))
                        continue
                    if linked.get("status") != claim.get("status"):
                        _problem(problems, "project %s claim status disagrees with its certificate" % name)
                    if _serious_from_cert(linked) != bool(claim.get("serious")):
                        _problem(problems, "project %s claim seriousness disagrees with its certificate" % name)
                        break
    return (not problems), problems


def verify_report(report: object) -> tuple[bool, list[str]]:
    """Verify a finished report's whole certificate chain offline."""
    if not isinstance(report, dict):
        return False, ["the report is not an object"]
    cert = report.get("report_certificate")
    if cert is None:
        return False, ["the report carries no report_certificate"]
    return verify_report_certificate(cert, report)


# ------------------------------------------------------------------- ranking
def certify_ranking(ordered: list[dict]) -> dict:
    """Build a ranking certificate from report entries in ranked order."""
    entries: list[dict] = []
    for entry in ordered:
        report = entry.get("report") if isinstance(entry, dict) else None
        candidate = entry.get("candidate") if isinstance(entry, dict) else None
        if not isinstance(report, dict) or not isinstance(candidate, str):
            raise ValueError("a ranking entry needs a candidate id and a report")
        key = list(scoring.ranking_key(report, candidate))
        report_cert = report.get("report_certificate")
        entries.append(
            {
                "candidate": candidate,
                "key": key,
                "report_digest": report_cert.get("digest") if isinstance(report_cert, dict) else None,
            }
        )
    order_proof = []
    for before, after in zip(entries, entries[1:]):
        decided = None
        for index, (left, right) in enumerate(zip(before["key"], after["key"])):
            if left != right:
                decided = (RANK_COMPONENTS[index], [left, right])
                break
        if decided is None:
            decided = ("equal", [None, None])
        order_proof.append(
            {
                "before": before["candidate"],
                "after": after["candidate"],
                "decided_by": decided[0],
                "values": decided[1],
            }
        )
    return _redigest(
        {
            "schema": SCHEMA,
            "kind": "ranking",
            "rule": "scoring.ranking_key ascending, candidate id last",
            "components": list(RANK_COMPONENTS),
            "entries": entries,
            "order_proof": order_proof,
        }
    )


def verify_ranking_certificate(cert: object, reports: list[dict] | None = None) -> tuple[bool, list[str]]:
    """Verify a ranking certificate; optionally check it against source reports."""
    if not isinstance(cert, dict):
        return False, ["the ranking certificate is not an object"]
    if cert.get("schema") != SCHEMA or cert.get("kind") != "ranking":
        return False, ["unknown ranking certificate schema or kind"]
    if any(key not in cert for key in _RANK_REQUIRED):
        return False, ["the ranking certificate is missing a required field"]
    try:
        redigested = _redigest(cert)
    except (TypeError, ValueError):
        return False, ["the ranking certificate is not JSON serialisable"]
    if redigested["digest"] != cert.get("digest"):
        return False, ["the ranking certificate digest does not match its contents"]
    if cert.get("components") != list(RANK_COMPONENTS):
        return False, ["the ranking certificate declares unknown key components"]
    entries = cert.get("entries")
    if not isinstance(entries, list):
        return False, ["the ranking certificate entries is not a list"]
    problems: list[str] = []
    seen: set[str] = set()
    previous: tuple | None = None
    for index, entry in enumerate(entries):
        if not isinstance(entry, dict) or not isinstance(entry.get("candidate"), str):
            _problem(problems, "ranking entry %d is malformed" % (index + 1))
            continue
        if entry["candidate"] in seen:
            _problem(problems, "ranking candidate %s appears twice" % entry["candidate"])
        seen.add(entry["candidate"])
        key = entry.get("key")
        if not isinstance(key, list) or len(key) != len(RANK_COMPONENTS):
            _problem(problems, "ranking entry %s has a malformed key" % entry["candidate"])
            continue
        if key[-1] != entry["candidate"]:
            _problem(problems, "ranking entry %s key does not end with its candidate id" % entry["candidate"])
        report_digest = entry.get("report_digest")
        if report_digest is not None and (
            not isinstance(report_digest, str)
            or len(report_digest) != 64
            or any(char not in "0123456789abcdef" for char in report_digest)
        ):
            _problem(problems, "ranking entry %s has a malformed report digest" % entry["candidate"])
        try:
            current = tuple(key)
            if previous is not None and not (previous < current):
                _problem(problems, "ranking entries are not in strictly ascending key order at %s" % entry["candidate"])
            previous = current
        except TypeError:
            _problem(problems, "ranking entry %s key values are not comparable" % entry["candidate"])
    proof = cert.get("order_proof")
    if not isinstance(proof, list) or len(proof) != max(0, len(entries) - 1):
        _problem(problems, "the ranking order proof does not cover every adjacent pair")
    else:
        for index, item in enumerate(proof):
            before, after = entries[index], entries[index + 1]
            if not isinstance(item, dict) or item.get("before") != before.get("candidate") or item.get("after") != after.get("candidate"):
                _problem(problems, "ranking order proof %d names the wrong pair" % (index + 1))
                continue
            left, right = before.get("key"), after.get("key")
            if not isinstance(left, list) or not isinstance(right, list):
                continue
            component = None
            values = [None, None]
            for position, (first, second) in enumerate(zip(left, right)):
                if first != second:
                    component = RANK_COMPONENTS[position]
                    values = [first, second]
                    break
            if component is None:
                component, values = "equal", [None, None]
            if item.get("decided_by") != component or item.get("values") != values:
                _problem(problems, "ranking order proof %d does not name the first differing component" % (index + 1))
    if reports is not None:
        if not isinstance(reports, list):
            _problem(problems, "the source reports are not a list")
        else:
            by_candidate = {
                item.get("candidate"): item
                for item in reports
                if isinstance(item, dict) and isinstance(item.get("candidate"), str) and isinstance(item.get("report"), dict)
            }
            for entry in entries:
                if not isinstance(entry, dict):
                    continue
                source = by_candidate.get(entry.get("candidate"))
                if source is None:
                    _problem(problems, "ranking entry %s has no matching source report" % entry.get("candidate"))
                    continue
                expected = list(scoring.ranking_key(source["report"], entry["candidate"]))
                if entry.get("key") != expected:
                    _problem(problems, "ranking entry %s key does not match its source report" % entry["candidate"])
                cert_digest = (source["report"].get("report_certificate") or {}).get("digest")
                if entry.get("report_digest") not in (None, cert_digest):
                    _problem(problems, "ranking entry %s report digest does not match its source report" % entry["candidate"])
    return (not problems), problems


def summary(report: dict) -> dict:
    """Counts for the report UI and methods card."""
    cert = report.get("report_certificate") if isinstance(report, dict) else None
    if not isinstance(cert, dict):
        return {"schema": SCHEMA, "present": False, "valid": False}
    ok, problems = verify_report(report)
    projects = cert.get("projects") if isinstance(cert.get("projects"), list) else []
    overall = cert.get("overall") if isinstance(cert.get("overall"), dict) else {}
    return {
        "schema": SCHEMA,
        "present": True,
        "valid": ok,
        "digest": cert.get("digest", ""),
        "projects": len(projects),
        "overall_rule": overall.get("rule", ""),
        "problems": problems,
    }


__all__ = [
    "RANK_COMPONENTS",
    "SCHEMA",
    "certify_project",
    "certify_ranking",
    "certify_report",
    "summary",
    "verify_ranking_certificate",
    "verify_report",
    "verify_report_certificate",
]
