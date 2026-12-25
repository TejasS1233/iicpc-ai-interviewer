"""Whole-report proof chain: claim certificates decide project, overall and rank.

The chain is verified offline from report JSON alone. These tests build small
synthetic reports for each decision rule, check that the rule and cited
premises are re-derived, and confirm that tampering with any layer is rejected
even when the outer digest is recomputed.
"""
from __future__ import annotations

import copy
import hashlib
import json

from app import cli
from app.engine import certificates, report_proof, scoring
from app.engine.resume import ResumeProject
from app.engine.verify import CONTRADICTED, VERIFIED, Check, Claim, ClaimVerdict


def _claim_verdict(status, name, kind="technology"):
    check = Check(
        kind=kind,
        label=kind.title(),
        status=status,
        detail="detail for %s" % name,
        evidence=[{"type": "code", "repo": "r", "path": "a.py", "start_line": 1, "end_line": 2}],
    )
    verdict = ClaimVerdict(
        claim=Claim(text="Claim about %s" % name, quote="Claim about %s" % name, order=0),
        status=status,
        evidence=list(check.evidence),
        checks=[check],
        explanation=check.detail,
    )
    verdict.certificate = certificates.certify(verdict)
    return verdict


def _turn(project, level=3, area="ownership", specifics=("Redis", "cache"), number=1):
    return scoring.TurnRecord(
        number=number,
        question="What did you write?",
        answer="I wrote the Redis cache and the store first because the old one was slow.",
        area=area,
        project=project,
        probe_key="ownership_history",
        level=level,
        coverage=1.0,
        hits=("wrote", "built"),
        specifics=tuple(specifics),
        assessment="",
        follow_up=None,
        evidence=[{"type": "answer", "turn": number, "quote": "I wrote the Redis cache"}],
    )


def _report(specs, answers_graded=None, turns=None):
    """Build a verified report from project specs ``(name, [(status, kind)])``."""
    turns = list(turns or [])
    projects = []
    certificates_by_project = {}
    for name, claims in specs:
        project = ResumeProject(name=name, url=None, descriptor="", dates="")
        verdicts = [_claim_verdict(status, "%s-%d" % (name, index), kind) for index, (status, kind) in enumerate(claims)]
        projects.append(scoring.project_verdict(project, None, verdicts, turns, []))
        certificates_by_project[name] = [verdict.certificate for verdict in verdicts]
    if answers_graded is None:
        answers_graded = sum(1 for turn in turns if turn.level is not None)
    verdict = scoring.overall_verdict(projects, turns)
    skills = {}
    for area in ("ownership", "understanding", "design_reasoning"):
        level, evidence = scoring.area_level(turns, area)
        skills[area] = {"level": level, "evidence": evidence}
    payload = {
        "verdict": verdict,
        "projects": projects,
        "skills": skills,
        "job_fit": [{"level": 2}],
        "answers_graded": answers_graded,
        "certificates": certificates_by_project,
    }
    payload["report_certificate"] = report_proof.certify_report(payload)
    payload["report_certificate_summary"] = report_proof.summary(payload)
    return payload


def _redigest(cert):
    body = {key: value for key, value in cert.items() if key != "digest"}
    forged = dict(body)
    forged["digest"] = hashlib.sha256(
        json.dumps(body, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    return forged


def _author_report():
    return _report(
        [("Alpha", [(VERIFIED, "technology"), (VERIFIED, "terms")])],
        turns=[_turn("Alpha")],
    )


def _not_author_report():
    return _report(
        [("Alpha", [(CONTRADICTED, "technology"), (CONTRADICTED, "build")])],
        turns=[_turn("Alpha")],
    )


def test_an_author_report_carries_a_valid_chain_from_claims_to_overall():
    report = _author_report()
    assert report["verdict"] == "Author"
    cert = report["report_certificate"]
    assert cert["schema"] == report_proof.SCHEMA
    assert cert["kind"] == "report"
    assert report["report_certificate_summary"]["valid"] is True
    assert report["report_certificate_summary"]["overall_rule"] == "all_author"
    premise = cert["projects"][0]
    assert premise["id"] == "pr1"
    assert premise["verdict"] == "Author"
    assert premise["rule"] == "author"
    claim_digests = [item["digest"] for item in report["certificates"]["Alpha"]]
    assert premise["proof"]["from"] == ["claim:%s" % digest for digest in claim_digests]
    overall = cert["overall"]
    assert overall["verdict"] == "Author"
    assert overall["proof"] == {"rule": "all_author", "from": ["pr1"], "conclusion": "Author"}
    decision = report["projects"][0]["decision"]
    assert decision["rule"] == "author"
    assert decision["inputs"]["verified"] == 2
    assert decision["inputs"]["ownership_level"] == 3
    valid, problems = report_proof.verify_report(report)
    assert valid, problems
    # The report alone, with no repository or clock, is enough.
    round_tripped = json.loads(json.dumps(report))
    assert report_proof.verify_report(round_tripped) == (True, [])


def test_contradicted_projects_make_the_overall_verdict_not_author():
    report = _not_author_report()
    assert report["verdict"] == "Not Author"
    premise = report["report_certificate"]["projects"][0]
    assert premise["rule"] == "not_author_contradictions"
    assert len(premise["proof"]["from"]) == 2
    overall = report["report_certificate"]["overall"]
    assert overall["verdict"] == "Not Author"
    assert overall["rule"] == "not_author_project"
    assert overall["proof"]["from"] == ["pr1"]
    valid, problems = report_proof.verify_report(report)
    assert valid, problems


def test_one_contradiction_with_ownership_is_inconclusive_and_cites_the_refutation():
    report = _report(
        [("Alpha", [(VERIFIED, "technology"), (CONTRADICTED, "build")])],
        turns=[_turn("Alpha")],
    )
    assert report["verdict"] == "Inconclusive"
    premise = report["report_certificate"]["projects"][0]
    assert premise["rule"] == "inconclusive_contradiction"
    contradicted = [
        claim
        for claim in report["projects"][0]["decision"]["inputs"]["claims"]
        if claim["status"] == CONTRADICTED
    ]
    assert premise["proof"]["from"] == ["claim:%s" % contradicted[0]["digest"]]
    assert report["report_certificate"]["overall"]["rule"] == "inconclusive_mixed"
    valid, problems = report_proof.verify_report(report)
    assert valid, problems


def test_no_answers_gives_the_no_answer_rules():
    report = _report(
        [("Alpha", [(VERIFIED, "technology"), (VERIFIED, "terms")])],
        turns=[],
    )
    assert report["verdict"] == "Inconclusive"
    premise = report["report_certificate"]["projects"][0]
    assert premise["rule"] == "no_answer_no_repo"
    assert premise["proof"]["from"] == ["repo:absent"]
    overall = report["report_certificate"]["overall"]
    assert overall["rule"] == "no_answer"
    assert overall["proof"]["from"] == []
    valid, problems = report_proof.verify_report(report)
    assert valid, problems


def test_certify_report_refuses_a_verdict_that_does_not_follow():
    report = _author_report()
    report["verdict"] = "Not Author"
    report.pop("report_certificate")
    try:
        report_proof.certify_report(report)
    except ValueError as error:
        assert "does not follow" in str(error)
    else:  # pragma: no cover - the assertion message explains the failure
        raise AssertionError("certify_report accepted an inconsistent overall verdict")


def test_tampering_with_the_report_or_a_recomputed_digest_is_detected():
    base = _author_report()
    report = copy.deepcopy(base)
    report["verdict"] = "Inconclusive"
    assert not report_proof.verify_report(report)[0]

    # Change a project verdict but recompute the outer digest: the decision
    # inputs still decide Author, so the premise rule rejects the claim.
    forged = copy.deepcopy(base)
    certificate = forged["report_certificate"]
    certificate["projects"][0]["verdict"] = "Not Author"
    forged["report_certificate"] = _redigest(certificate)
    ok, problems = report_proof.verify_report(forged)
    assert not ok
    assert any("states verdict" in problem for problem in problems), problems

    # Change the overall verdict and recompute the digest: the overall inputs
    # decide Author, not Inconclusive.
    forged = copy.deepcopy(base)
    certificate = forged["report_certificate"]
    certificate["overall"]["verdict"] = "Inconclusive"
    forged["report_certificate"] = _redigest(certificate)
    ok, problems = report_proof.verify_report(forged)
    assert not ok
    assert any("overall premise states verdict" in problem for problem in problems), problems

    # Drop the cited project premise from the overall proof and re-digest.
    forged = copy.deepcopy(base)
    certificate = forged["report_certificate"]
    certificate["overall"]["proof"]["from"] = []
    forged["report_certificate"] = _redigest(certificate)
    ok, problems = report_proof.verify_report(forged)
    assert not ok
    assert any("overall proof premises" in problem for problem in problems), problems


def test_tampering_with_the_decision_inputs_claims_or_derived_fields_is_detected():
    report = _author_report()
    report["projects"][0]["decision"]["inputs"]["ownership_level"] = 2
    ok, problems = report_proof.verify_report(report)
    assert not ok
    assert any("decision in the report differs" in problem for problem in problems), problems

    report = _author_report()
    report["projects"][0]["decision"]["inputs"]["verified"] = 1
    report["report_certificate"]["projects"][0]["inputs"]["verified"] = 1
    report["report_certificate"] = _redigest(report["report_certificate"])
    ok, problems = report_proof.verify_report(report)
    assert not ok
    assert any("inputs decide" in problem for problem in problems), problems

    report = _author_report()
    report["certificates"]["Alpha"][0]["premises"][0]["detail"] = "looks fine"
    ok, problems = report_proof.verify_report(report)
    assert not ok
    assert any("claim certificate" in problem for problem in problems), problems

    report = _author_report()
    report["skills"]["ownership"]["level"] = 4
    ok, problems = report_proof.verify_report(report)
    assert not ok
    assert any("derived" in problem or "skills or job fit" in problem for problem in problems), problems

    report = _author_report()
    report.pop("report_certificate")
    assert not report_proof.verify_report(report)[0]


def test_ranking_certificate_orders_entries_and_explains_each_adjacent_pair():
    author = _author_report()
    rejected = _not_author_report()
    entries = [
        {"candidate": "cand_b", "report": rejected},
        {"candidate": "cand_a", "report": author},
    ]
    ordered = sorted(entries, key=lambda entry: scoring.ranking_key(entry["report"], entry["candidate"]))
    assert [entry["candidate"] for entry in ordered] == ["cand_a", "cand_b"]
    certificate = report_proof.certify_ranking(ordered)
    assert certificate["schema"] == report_proof.SCHEMA
    assert certificate["kind"] == "ranking"
    assert certificate["entries"][0]["report_digest"] == author["report_certificate"]["digest"]
    assert certificate["order_proof"] == [
        {
            "before": "cand_a",
            "after": "cand_b",
            "decided_by": "verdict_rank",
            "values": [-2, 0],
        }
    ]
    assert report_proof.verify_ranking_certificate(certificate) == (True, [])
    assert report_proof.verify_ranking_certificate(certificate, ordered) == (True, [])


def test_ranking_certificate_detects_tampering_and_changed_source_reports():
    author = _author_report()
    rejected = _not_author_report()
    entries = [
        {"candidate": "cand_a", "report": author},
        {"candidate": "cand_b", "report": rejected},
    ]
    certificate = report_proof.certify_ranking(entries)
    assert report_proof.verify_ranking_certificate(certificate)[0]

    swapped = copy.deepcopy(certificate)
    swapped["entries"].reverse()
    swapped["order_proof"] = [
        {
            "before": swapped["entries"][0]["candidate"],
            "after": swapped["entries"][1]["candidate"],
            "decided_by": "verdict_rank",
            "values": [0, -2],
        }
    ]
    swapped = _redigest(swapped)
    ok, problems = report_proof.verify_ranking_certificate(swapped)
    assert not ok
    assert any("ascending" in problem for problem in problems), problems

    forged = copy.deepcopy(certificate)
    forged["entries"][0]["key"][-1] = "cand_b"
    forged = _redigest(forged)
    ok, problems = report_proof.verify_ranking_certificate(forged)
    assert not ok
    assert any("candidate id" in problem for problem in problems), problems

    changed = copy.deepcopy(entries)
    changed[0]["report"]["skills"]["ownership"]["level"] = 1
    ok, problems = report_proof.verify_ranking_certificate(certificate, changed)
    assert not ok
    assert any("key does not match its source report" in problem for problem in problems), problems

    changed = copy.deepcopy(entries)
    changed[0]["report"]["report_certificate"]["digest"] = "0" * 64
    ok, problems = report_proof.verify_ranking_certificate(certificate, changed)
    assert not ok
    assert any("report digest does not match" in problem for problem in problems), problems


def test_verify_report_cli_checks_reports_rankings_and_tampering(tmp_path, capsys):
    author = _author_report()
    rejected = _not_author_report()
    first = tmp_path / "cand_a.json"
    second = tmp_path / "cand_b.json"
    first.write_text(json.dumps(author), encoding="utf-8")
    second.write_text(json.dumps(rejected), encoding="utf-8")

    assert cli.main(["verify-report", str(first)]) == 0
    output = json.loads(capsys.readouterr().out)
    assert output["report"]["ok"] is True
    assert output["report"]["summary"]["overall_rule"] == "all_author"

    tampered = copy.deepcopy(author)
    tampered["verdict"] = "Not Author"
    bad_path = tmp_path / "bad.json"
    bad_path.write_text(json.dumps(tampered), encoding="utf-8")
    assert cli.main(["verify-report", str(bad_path)]) == 1
    output = json.loads(capsys.readouterr().out)
    assert output["report"]["ok"] is False
    assert output["report"]["problems"]

    assert cli.main(["rank", "--reports", str(first), str(second)]) == 0
    rank_payload = json.loads(capsys.readouterr().out)
    assert [entry["candidate"] for entry in rank_payload["ranking"]] == ["cand_a", "cand_b"]
    assert rank_payload["certificate"]["kind"] == "ranking"

    rank_path = tmp_path / "rank.json"
    rank_path.write_text(json.dumps(rank_payload), encoding="utf-8")
    assert cli.main(["verify-report", str(rank_path)]) == 0
    output = json.loads(capsys.readouterr().out)
    assert output["ranking"]["ok"] is True
    assert output["ranking"]["entries"] == 2

    rank_payload["certificate"]["entries"].reverse()
    rank_path.write_text(json.dumps(rank_payload), encoding="utf-8")
    assert cli.main(["verify-report", str(rank_path)]) == 1
    output = json.loads(capsys.readouterr().out)
    assert output["ranking"]["ok"] is False
