"""Evidence-necessity ablation: which cited item decides a claim verdict?

Each cited code span or build quote is removed in memory, the deterministic
claim checks are re-run, and the ablation reports load-bearing evidence,
single points of failure and fragile verdicts. Fragile verdicts become
targeted probes. The original verdict and repository facts are never changed.
"""
from __future__ import annotations

from app.copilot import Interviewer
from app.engine import ablation, report_proof
from app.engine.build import BuildFacts
from app.engine.repo import CodeFile, RepoFacts, _read_identifiers
from app.engine.resume import ResumeProject
from app.engine.util import tokens
from app.engine.verify import CONTRADICTED, VERIFIED, Claim, verify_claim

CACHE_SOURCE = (
    "import redis\n"
    "\n"
    "\n"
    "def cache_item(key, value):\n"
    "    client = store(key, value)\n"
    "    return client\n"
)
STORE_SOURCE = "def store(key, value):\n    return (key, value)\n"
OTHER_SOURCE = "import redis\n\n\ndef warm(key):\n    return key\n"


def _facts(files):
    repo = RepoFacts(name="demo", path=".", head="head", files=list(files))
    repo._by_path = {item.path: item for item in files}
    repo._source_terms = set()
    for item in files:
        if item.kind in ("source", "test"):
            repo._source_terms |= set(tokens(item.text))
    repo._identifiers = _read_identifiers(files)
    return repo


def _repo(with_second_redis=False):
    files = [
        CodeFile("app/cache.py", CACHE_SOURCE, CACHE_SOURCE.splitlines(), "source", "python"),
        CodeFile("app/store.py", STORE_SOURCE, STORE_SOURCE.splitlines(), "source", "python"),
    ]
    if with_second_redis:
        files.append(CodeFile("app/other.py", OTHER_SOURCE, OTHER_SOURCE.splitlines(), "source", "python"))
    return _facts(files)


def _claim(text):
    return Claim(text=text, quote=text, order=0, kind="other")


def _verified_cache_verdict(repo):
    verdict = verify_claim(repo, _claim("Built a Redis cache that stores items."), "Ada")
    assert verdict.status == VERIFIED
    return verdict


def test_blanking_cited_lines_preserves_line_numbers_and_the_original_repo():
    repo = _repo()
    ablated = ablation._blank_repo(repo, "app/cache.py", [(1, 1)])
    assert ablated is not None
    assert len(ablated.file("app/cache.py").lines) == len(repo.file("app/cache.py").lines)
    assert ablated.file("app/cache.py").lines[0] == ""
    assert "redis" not in ablated.file("app/cache.py").text
    assert "redis" in repo.file("app/cache.py").text
    assert ablated._by_path["app/cache.py"].text == ablated.file("app/cache.py").text
    assert "redis" not in ablated._source_terms
    assert "cache_item" in ablated._identifiers
    assert ablation._blank_repo(repo, "missing.py", [(1, 1)]) is None


def test_removing_the_only_cited_line_overturns_a_verified_claim():
    repo = _repo()
    verdict = _verified_cache_verdict(repo)
    result = ablation.analyze_verdict(repo, verdict, "Ada")
    assert result["schema"] == ablation.SCHEMA
    assert result["method"] == ablation.METHOD
    assert result["verdict"] == VERIFIED
    assert result["tested"] == 1
    assert result["status_changing"] == 1
    assert result["fragile"] is True
    assert result["single_point"]["evidence"]["path"] == "app/cache.py"
    assert result["single_point"]["evidence"]["start_line"] == 1
    assert result["single_point"]["effect"].startswith("verified -> ")
    assert result["load_bearing"][0]["evidence"]["type"] == "code"
    assert result["redundant"] == 0
    # The verdict object itself is untouched.
    assert verdict.status == VERIFIED
    assert result["skipped"] == []


def test_duplicate_witnesses_make_the_evidence_redundant_not_fragile():
    repo = _repo(with_second_redis=True)
    verdict = _verified_cache_verdict(repo)
    result = ablation.analyze_verdict(repo, verdict, "Ada")
    assert result["tested"] == 2
    assert result["status_changing"] == 0
    assert result["load_bearing"] == []
    assert result["redundant"] == 2
    assert result["fragile"] is False
    assert result["single_point"] is None


def test_removing_a_cited_build_quote_can_overturn_a_test_count_claim():
    repo = _facts([])
    build = BuildFacts(
        repo="demo",
        status="success",
        run_command="python -m pytest",
        run_exit_code=0,
        run_output="9 passed in 0.2s",
        test_count=9,
        summary_line="9 passed in 0.2s",
    )
    claim = _claim("Wrote 9 tests for the cache.")
    verdict = verify_claim(repo, claim, "Ada", build)
    assert verdict.status == VERIFIED
    assert any(item["type"] == "build" for check in verdict.checks for item in check.evidence)
    result = ablation.analyze_verdict(repo, verdict, "Ada", build)
    assert result["tested"] == 1
    assert result["fragile"] is True
    assert result["single_point"]["evidence"]["type"] == "build"
    assert result["single_point"]["detail"]
    assert result["single_point"]["effect"].startswith("verified -> ")


def test_a_claim_without_a_repository_is_skipped_not_fragile():
    verdict = verify_claim(None, _claim("Built a Redis cache."), "Ada")
    result = ablation.analyze_verdict(None, verdict, "Ada")
    assert result["tested"] == 0
    assert result["skipped"] == ["no repository attached"]
    assert result["fragile"] is False
    assert result["load_bearing"] == []
    assert result["redundant"] == 0
    assert result["status_changing"] == 0


def test_a_contradicted_verdict_records_the_span_that_proves_it():
    repo = _repo()
    # The code uses Redis, but the resume says it was not used.
    claim = Claim(text="Built a cache that never uses Redis.", quote="q", order=0, kind="other")
    verdict = verify_claim(repo, claim, "Ada")
    assert verdict.status == CONTRADICTED
    result = ablation.analyze_verdict(repo, verdict, "Ada")
    assert result["tested"] >= 1
    assert isinstance(result["fragile"], bool)
    if result["fragile"]:
        assert result["single_point"]["evidence"]["type"] == "code"


def test_fragile_verdicts_become_targeted_probes_about_the_single_artifact():
    repo = _repo()
    verdict = _verified_cache_verdict(repo)
    verdict.ablation = ablation.analyze_verdict(repo, verdict, "Ada")
    project = ResumeProject(name="Demo", url=None, descriptor="", dates="")
    probes = ablation.build_ablation_probes(project, [verdict], repo, limit=2)
    assert len(probes) == 1
    probe = probes[0]
    assert probe.key == "claim_ablation_0"
    assert probe.project == "Demo"
    assert probe.area == "ownership"
    assert probe.level == 3
    assert probe.tags == ("ablation", "fragile", VERIFIED)
    assert probe.evidence and probe.evidence[0]["path"] == "app/cache.py"
    assert "app/cache.py line 1" in probe.question
    assert "single cited artifact" in probe.question
    assert "Redis" in probe.question
    assert any("redis" in group[0].lower() for group in probe.rubric)
    assert probe.follow_up
    assert "Evidence-necessity ablation" in probe.reason
    # A non-fragile verdict produces no probe, and the limit is respected.
    assert ablation.build_ablation_probes(project, [verdict], repo, limit=0) == []


def test_summarize_counts_analyzed_fragile_and_load_bearing_verdicts():
    repo = _repo()
    verdict = _verified_cache_verdict(repo)
    verdict.ablation = ablation.analyze_verdict(repo, verdict, "Ada")
    other = _verified_cache_verdict(_repo(with_second_redis=True))
    other.ablation = ablation.analyze_verdict(_repo(with_second_redis=True), other, "Ada")
    summary = ablation.summarize({"Demo": [verdict, other]})
    assert summary["schema"] == ablation.SCHEMA
    assert summary["claims_analyzed"] == 2
    assert summary["fragile_verdicts"] == 1
    assert summary["load_bearing_items"] == 1
    assert len(summary["fragile_claims"]) == 1
    assert summary["fragile_claims"][0].startswith("Demo: ")


def test_the_interviewer_ablates_evidence_without_changing_any_verdict(corpus, monkeypatch):
    def build_args():
        return {
            "resume": {"text_path": str(corpus.resume("candidate_01"))},
            "repos": [
                {"name": name, "url": "", "path": str(corpus.repo_path("candidate_01", name))}
                for name in corpus.repo_names("candidate_01")
            ],
            "job_description": {"path": str(corpus.job("candidate_01"))},
            "build_results": corpus.build_results("candidate_01"),
        }

    monkeypatch.delenv("INTERVIEW_ABLATION", raising=False)
    plain = Interviewer()
    args = build_args()
    plain.start(args["resume"], args["repos"], args["job_description"], args["build_results"], "copilot")
    plain_report = plain.report()
    assert plain_report["methods"]["ablation"]["enabled"] is False
    assert plain_report["ablation_summary"]["claims_analyzed"] == 0

    monkeypatch.setenv("INTERVIEW_ABLATION", "1")
    ablation_interviewer = Interviewer()
    args = build_args()
    brief = ablation_interviewer.start(
        args["resume"], args["repos"], args["job_description"], args["build_results"], "copilot"
    )
    assert brief["methods"]["ablation"]["enabled"] is True
    assert ablation_interviewer.ablation_fragile >= 1
    assert ablation_interviewer.ablation_probes >= 1
    targeted = [
        probe
        for context in ablation_interviewer.contexts
        for probe in context.probes
        if "ablation" in probe.tags
    ]
    assert len(targeted) == ablation_interviewer.ablation_probes
    assert any("single" in probe.question.lower() for probe in targeted)
    report = ablation_interviewer.report()
    summary = report["ablation_summary"]
    assert summary["schema"] == ablation.SCHEMA
    assert summary["fragile_verdicts"] == ablation_interviewer.ablation_fragile
    assert summary["load_bearing_items"] >= summary["fragile_verdicts"]
    assert summary["claims_analyzed"] == sum(len(items) for items in ablation_interviewer.verdicts.values())
    assert report["methods"]["ablation"]["fragile_verdicts"] == summary["fragile_verdicts"]
    assert report["methods"]["ablation"]["probes"] == ablation_interviewer.ablation_probes
    valid, problems = report_proof.verify_report(report)
    assert valid, problems
    assert report["verdict"] == plain_report["verdict"]

    def verdict_map(interviewer):
        return {
            name: [(verdict.claim.text, verdict.status) for verdict in items]
            for name, items in interviewer.verdicts.items()
        }

    assert verdict_map(ablation_interviewer) == verdict_map(plain)
