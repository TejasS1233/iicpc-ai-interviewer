"""Proof-carrying claim verification: every verdict carries a checkable proof.

The certificate rules are small enough to re-derive: the premises decide the
status, the proof cites a minimal decisive subset, a contradiction carries a
refutation premise, and a digest binds the whole thing. These tests build
verdicts directly, check the certificates, tamper with them, and confirm that
the verifier wires certificates onto real claims without changing a verdict.
"""
from __future__ import annotations

import hashlib
import json

from app.engine import resume
from app.engine.build import BuildFacts
from app.engine.certificates import (
    SCHEMA,
    certify,
    summary,
    verify_certificate,
)
from app.engine.verify import (
    CONTRADICTED,
    UNVERIFIABLE,
    VERIFIED,
    Check,
    Claim,
    ClaimVerdict,
    verify_project,
)


def _claim(text="Built a Redis cache with 9 tests.", quote="Built a Redis cache with 9 tests.", kind="other"):
    return Claim(text=text, quote=quote, order=1, kind=kind)


def _verdict(status, checks):
    return ClaimVerdict(
        claim=_claim(),
        status=status,
        evidence=[{"type": "resume", "quote": "Built a Redis cache with 9 tests."}],
        checks=list(checks),
        explanation="test",
    )


def _check(kind, status, detail="detail", label=None, evidence=None):
    return Check(
        kind=kind,
        label=label or kind.title(),
        status=status,
        detail=detail,
        evidence=list(evidence or [{"type": "code", "repo": "r", "path": "a.py", "start_line": 1, "end_line": 1}]),
    )


def _redigest(cert: dict) -> dict:
    body = {key: value for key, value in cert.items() if key != "digest"}
    encoded = json.dumps(body, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    forged = dict(cert)
    forged["digest"] = hashlib.sha256(encoded).hexdigest()
    return forged


def test_each_status_carries_a_valid_certificate():
    cases = [
        (VERIFIED, [_check("technology", VERIFIED, "Redis is in the code.")]),
        (CONTRADICTED, [_check("number", CONTRADICTED, "No tests are present.")]),
        (UNVERIFIABLE, [_check("terms", UNVERIFIABLE, "The terms were not found.")]),
        (UNVERIFIABLE, []),
    ]
    for status, checks in cases:
        cert = certify(_verdict(status, checks))
        assert cert["schema"] == SCHEMA
        assert cert["status"] == status
        assert len(cert["digest"]) == 64
        assert verify_certificate(cert) == (True, "ok"), status


def test_a_contradiction_outranks_a_witness_and_carries_a_refutation():
    checks = [
        _check("technology", VERIFIED, "Redis is imported."),
        _check("number", CONTRADICTED, "The resume claims 9 tests; main contains 2."),
    ]
    cert = certify(_verdict(VERIFIED, checks))
    assert cert["status"] == CONTRADICTED
    assert cert["proof"]["rule"] == "refutation"
    assert cert["proof"]["from"] == ["p2"]
    assert cert["refutation"]["kind"] == "number"
    assert cert["refutation"]["premise"] == "p2"
    # The verified technology premise remains an open audit trail, not a proof.
    assert [premise["status"] for premise in cert["premises"]] == [VERIFIED, CONTRADICTED]
    assert verify_certificate(cert) == (True, "ok")


def test_a_verified_verdict_cites_one_witness_premise():
    checks = [
        _check("terms", VERIFIED, "Terms matched."),
        _check("build", VERIFIED, "The build passed."),
    ]
    cert = certify(_verdict(VERIFIED, checks))
    assert cert["proof"]["rule"] == "witness"
    assert cert["proof"]["from"] == ["p2"]
    assert cert["refutation"] is None
    assert verify_certificate(cert) == (True, "ok")


def test_an_unverifiable_verdict_has_no_witness_or_refutation():
    checks = [_check("terms", UNVERIFIABLE), _check("number", UNVERIFIABLE)]
    cert = certify(_verdict(UNVERIFIABLE, checks))
    assert cert["proof"]["rule"] == "open"
    assert cert["proof"]["from"] == []
    assert cert["refutation"] is None
    assert verify_certificate(cert) == (True, "ok")


def test_tampering_breaks_the_certificate():
    base = certify(
        _verdict(
            CONTRADICTED,
            [
                _check("technology", VERIFIED, "Redis is imported."),
                _check("number", CONTRADICTED, "Only two tests exist."),
            ],
        )
    )
    assert verify_certificate(base) == (True, "ok")

    edited_detail = json.loads(json.dumps(base))
    edited_detail["premises"][0]["detail"] = "Looks fine to me."
    ok, reason = verify_certificate(edited_detail)
    assert not ok and "digest" in reason

    edited_status = json.loads(json.dumps(base))
    edited_status["status"] = VERIFIED
    ok, reason = verify_certificate(edited_status)
    assert not ok and "premises decide" in reason

    edited_obligation = json.loads(json.dumps(base))
    edited_obligation["obligation"] = "Nothing to prove."
    ok, reason = verify_certificate(edited_obligation)
    assert not ok and "digest" in reason

    # Even with a recomputed digest, the proof itself must still check out.
    wrong_proof = json.loads(json.dumps(base))
    wrong_proof["proof"]["from"] = ["p1"]
    ok, reason = verify_certificate(_redigest(wrong_proof))
    assert not ok and "decide" in reason

    wrong_refutation = json.loads(json.dumps(base))
    wrong_refutation["refutation"]["premise"] = "p1"
    wrong_refutation["refutation"]["detail"] = base["premises"][0]["detail"]
    ok, reason = verify_certificate(_redigest(wrong_refutation))
    assert not ok and "refutation" in reason

    missing_refutation = json.loads(json.dumps(base))
    missing_refutation["refutation"] = None
    ok, reason = verify_certificate(_redigest(missing_refutation))
    assert not ok and "refutation" in reason

    verified = certify(_verdict(VERIFIED, [_check("technology", VERIFIED, "Redis is imported.")]))
    stray_refutation = json.loads(json.dumps(verified))
    stray_refutation["refutation"] = dict(base["refutation"])
    ok, reason = verify_certificate(_redigest(stray_refutation))
    assert not ok and "only a contradiction" in reason


def test_a_malformed_certificate_is_rejected():
    assert verify_certificate("not a certificate")[0] is False
    assert verify_certificate({})[0] is False
    cert = certify(_verdict(VERIFIED, [_check("technology", VERIFIED)]))
    broken = dict(cert)
    broken["schema"] = "pcv0"
    assert verify_certificate(broken)[0] is False
    broken = dict(cert)
    broken["premises"] = [{"id": "p1"}]
    assert verify_certificate(broken)[0] is False


def test_summary_counts_valid_witnesses_and_refutations():
    certs = [
        certify(_verdict(VERIFIED, [_check("technology", VERIFIED)])),
        certify(_verdict(CONTRADICTED, [_check("number", CONTRADICTED)])),
        certify(_verdict(UNVERIFIABLE, [])),
        {"schema": "broken"},
    ]
    counts = summary(certs)
    assert counts == {
        "schema": SCHEMA,
        "total": 4,
        "valid": 3,
        "witnesses": 1,
        "refutations": 1,
        "open": 1,
    }


def test_verify_project_attaches_certificates_to_real_claims(corpus, facts_for):
    candidate = "candidate_01"
    doc = resume.parse(str(corpus.resume(candidate)))
    builds = {item["repo"]: BuildFacts.from_result(item) for item in corpus.build_results(candidate)}
    seen = 0
    for project in doc.projects:
        if not project.url:
            continue
        tail = project.url.rstrip("/").split("/")[-1]
        if tail not in corpus.repo_names(candidate):
            continue
        facts = facts_for(candidate, tail)
        for verdict in verify_project(facts, project, doc.name, builds.get(tail)):
            seen += 1
            assert verdict.certificate is not None
            assert verdict.certificate["status"] == verdict.status
            assert verdict.certificate["claim"]["text"] == verdict.claim.text
            assert verify_certificate(verdict.certificate) == (True, "ok")
            brief = verdict.to_brief()
            assert brief["certificate"] == verdict.certificate
    assert seen > 0


def test_verify_project_certifies_an_unlinked_claim_without_a_witness(corpus):
    doc = resume.parse(str(corpus.resume("candidate_01")))
    project = doc.projects[0]
    verdicts = verify_project(None, project, doc.name)
    assert verdicts
    for verdict in verdicts:
        assert verdict.status == UNVERIFIABLE
        assert verdict.certificate is not None
        assert verdict.certificate["proof"]["from"] == []
        assert verify_certificate(verdict.certificate) == (True, "ok")


def test_an_edited_certificate_in_a_brief_is_detected(corpus):
    doc = resume.parse(str(corpus.resume("candidate_01")))
    project = doc.projects[0]
    verdict = verify_project(None, project, doc.name)[0]
    brief = verdict.to_brief()
    brief["certificate"]["status"] = VERIFIED
    assert verify_certificate(brief["certificate"])[0] is False
