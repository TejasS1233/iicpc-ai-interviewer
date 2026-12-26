"""URL matching, role flexibility, claim checks and the lenient verdict rule."""
from __future__ import annotations

from app.copilot import _match_repo
from app.engine.resume import Claim
from app.engine.scoring import project_verdict
from app.engine.verify import (
    CONTRADICTED,
    UNVERIFIABLE,
    Check,
    ClaimVerdict,
    _check_languages,
    _check_unverifiable_kinds,
    _languages_in_claim,
)
from app.ingest import lexicon, roles
from app.ingest.repository import normalize_repo_url, repo_slug


class _Facts:
    def __init__(self, name):
        self.name = name


def test_repository_url_forms_compare_the_same():
    forms = [
        "https://GitHub.com/Owner/Repo/",
        "https://github.com/owner/repo.git",
        "git@github.com:Owner/Repo.git",
        "github.com/owner/repo",
        "https://github.com/owner/repo?tab=readme#top",
    ]
    assert {normalize_repo_url(item) for item in forms} == {"https://github.com/owner/repo"}
    assert repo_slug("git@github.com:Owner/Repo.git") == "owner/repo"


def test_repo_matching_handles_normalised_url_and_slug():
    facts = {"repo": _Facts("repo")}
    repos = [{"name": "repo", "url": "https://github.com/tejas/My-App.git"}]
    matched, note = _match_repo("My App", "git@github.com:tejas/My-App", repos, facts)
    assert matched is facts["repo"]
    assert note == "normalised URL"
    matched, note = _match_repo("Different Name", "https://github.com/other/My-App/", repos, facts)
    assert matched is facts["repo"]
    assert note == "repository slug"


def test_repo_matching_uses_name_tokens_and_refuses_a_tie():
    a, b = _Facts("a"), _Facts("b")
    facts = {"ledger-lite": a, "ledger-lite-api": b}
    repos = [{"name": "ledger-lite", "url": ""}, {"name": "ledger-lite-api", "url": ""}]
    matched, note = _match_repo("Ledger Lite API", "https://example.com/x/ledger-lite-api", repos, facts)
    assert matched is b
    tie_repos = [{"name": "alpha-one", "url": ""}, {"name": "beta-one", "url": ""}]
    tie_facts = {"alpha-one": a, "beta-one": b}
    matched, _note = _match_repo("One", "", tie_repos, tie_facts, "")
    assert matched is None


def test_repo_matching_uses_monorepo_scope_and_contact_links():
    class _Scoped(_Facts):
        scope = "apps/aetheris"

    scoped = _Scoped("monorepo")
    repos = [{"name": "monorepo", "url": "https://github.com/tejas/monorepo"}]
    matched, note = _match_repo("Aetheris", "", repos, {"monorepo": scoped})
    assert matched is scoped
    assert note == "monorepo scope"

    service = _Facts("forge-service")
    facts = {"forge-service": service}
    contact_repos = [{"name": "forge-service", "url": "https://github.com/tejas/forge-service"}]
    # A link in the header/contact block raises a name-token match above a
    # plain name match on another repository, but it never matches an entry
    # whose name has nothing to do with the repository.
    matched, note = _match_repo(
        "Forge", "", contact_repos, facts, "", repo_urls=("https://github.com/tejas/forge-service",)
    )
    assert matched is service
    assert note == "contact link"
    matched, note = _match_repo("Forge", "", contact_repos, facts, "")
    assert matched is service and note == "name tokens"
    matched, _note = _match_repo(
        "Unrelated Notes", "", contact_repos, facts, "", repo_urls=("https://github.com/tejas/forge-service",)
    )
    assert matched is None

    # A tie is never guessed, but the note says why so the warning is useful.
    a, b = _Facts("alpha-one"), _Facts("beta-one")
    tie_repos = [{"name": "alpha-one", "url": ""}, {"name": "beta-one", "url": ""}]
    matched, note = _match_repo("One", "", tie_repos, {"alpha-one": a, "beta-one": b}, "")
    assert matched is None
    assert "ambiguous" in note and "alpha-one" in note and "beta-one" in note


def test_new_roles_load_and_detect():
    loaded = roles.load_roles()
    for identifier in ("qa", "embedded", "cloud", "database"):
        assert identifier in loaded
    assert roles.detect_role("QA Engineer needed for manual testing, test cases and regression testing").id == "qa"
    assert roles.detect_role("Embedded Systems Engineer with RTOS and microcontroller experience").id == "embedded"
    assert roles.detect_role("Cloud Engineer with AWS and serverless architecture").id == "cloud"
    assert roles.detect_role("Database Engineer working on query optimizer and replication").id == "database"


def test_seniority_comes_from_the_title_first():
    assert roles.detect_seniority("Senior Backend Engineer\nWe hire interns too.") == "senior"
    assert roles.detect_seniority("Data Engineer Intern\nWork with senior mentors.") == "intern"
    assert roles.detect_seniority("Software Engineer\nBuild services.") == "unspecified"


def test_mixed_job_description_gets_a_secondary_role():
    text = (
        "Backend Engineer\n"
        "Build backend services and REST APIs over a database in Python. "
        "Design endpoints, SQL schemas and server-side validation. "
        "The frontend uses React, Vue, CSS, browser accessibility and JavaScript UI work. "
        "Work on frontend components and frontend tests."
    )
    profile = roles.detect_profile(text)
    assert profile.id == "backend"
    assert any(item.id == "frontend" for item in profile.secondary)
    assert "api_design" in profile.concept_for("REST endpoint")
    assert "ui" in profile.concept_for("React component state")


def test_concept_vocabulary_is_larger():
    backend = roles.get_role("backend")
    assert "api_design" in backend.concept_for("OpenAPI request validation and idempotency")
    assert "observability" in backend.concept_for("Prometheus and Grafana dashboards")
    assert "aws" in lexicon.TECHNOLOGIES
    assert "terraform" in lexicon.TECHNOLOGIES
    assert "html" in lexicon.LANGUAGES


def test_new_claim_kinds_are_explicitly_unverifiable():
    for kind, text in (
        ("usage", "Used by 500 real users in production"),
        ("award", "Won first prize at a hackathon"),
        ("collaboration", "Worked with a team of four engineers"),
        ("deployment", "Deployed to production on AWS"),
        ("metric", "Reduced latency by 40 percent"),
    ):
        claim = Claim(text=text, quote=text, order=0, kind=kind)
        checks = _check_unverifiable_kinds(None, claim)
        assert len(checks) == 1
        assert checks[0].status == UNVERIFIABLE
        assert checks[0].kind == kind


def test_short_language_names_need_language_context():
    assert _languages_in_claim("Built a service in Python") == ["python"]
    assert _languages_in_claim("When a bill does not divide, the extra paise go to a roommate") == []
    assert _languages_in_claim("Written in Go with a small service") == ["go"]
    assert _languages_in_claim("Built a single-node key-value store") == []
    assert _languages_in_claim("Built a C++17 key-value store") == ["cpp"]


def test_language_check_confirms_and_contradicts(corpus, facts_for):
    facts = facts_for("candidate_01", "selfchat")
    good = Claim(text="Wrote a Python command-line tool", quote="q", order=0)
    assert any(check.status == "verified" for check in _check_languages(facts, good))
    bad = Claim(text="Built the service in Java", quote="q", order=0)
    checks = _check_languages(facts, bad)
    assert checks and all(check.status == CONTRADICTED for check in checks)


def test_markup_claim_checks_html_and_css_files(corpus, facts_for):
    facts = facts_for("candidate_01", "selfchat")
    facts.files.append(
        type(facts.files[0])(
            path="index.html",
            kind="doc",
            language="text",
            text="<!doctype html><html><body>Hello</body></html>\n",
            lines=["<!doctype html><html><body>Hello</body></html>"],
        )
    )
    claim = Claim(text="Added Markdown and HTML export", quote="q", order=0)
    checks = _check_languages(facts, claim)
    assert any(check.label == "Uses html" and check.status == "verified" for check in checks)


def test_one_numeric_mismatch_alone_is_inconclusive_not_accusation():
    from app.engine.resume import ResumeProject

    number_check = Check("number", "Test count: 99 claimed", CONTRADICTED, "The resume claims 99 tests.")
    contradicted = ClaimVerdict(
        claim=Claim(text="Wrote 99 unit tests", quote="q", order=0),
        status=CONTRADICTED,
        evidence=[{"type": "resume", "quote": "q"}],
        checks=[number_check],
        explanation="The resume claims 99 tests.",
    )
    project = ResumeProject(name="P", url=None, descriptor="", dates="", claims=[], order=0)
    from app.engine.scoring import TurnRecord

    weak = TurnRecord(
        number=1, question="What did you write?", answer="I wrote some of it.", area="ownership",
        project="P", probe_key="ownership_history", level=None, coverage=0.0, hits=(),
        specifics=(), assessment="", follow_up=None,
    )
    report = project_verdict(project, None, [contradicted], [weak], [])
    assert report["verdict"] == "Inconclusive"
    material = ClaimVerdict(
        claim=Claim(text="Used Redis", quote="q", order=0),
        status=CONTRADICTED,
        evidence=[{"type": "resume", "quote": "q"}],
        checks=[Check("technology", "Uses redis", CONTRADICTED, "Redis is not in the code.")],
        explanation="Redis is not in the code.",
    )
    report = project_verdict(project, None, [material], [weak], [])
    assert report["verdict"] == "Not Author"
