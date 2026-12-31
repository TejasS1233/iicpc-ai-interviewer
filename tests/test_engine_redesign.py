"""Regression tests for canonical identity, AST-backed probes, unified planner, and follow-up validation."""
from __future__ import annotations

import sys
from pathlib import Path

from app.engine import identity, llm, metrics, planner, probes, scoring, util
from app.engine.repo import CodeFile, Commit, RepoFacts
from app.engine.resume import Claim, ResumeProject

ROOT = Path(__file__).resolve().parents[1]
FAKE = ROOT / "tests" / "fakes" / "model.py"


def _code_file(path: str, text: str, language: str = "python", kind: str = "source") -> CodeFile:
    return CodeFile(path=path, text=text, lines=text.splitlines(), kind=kind, language=language)


# ------------------------------------------------------------ Identity layer
def test_identity_collapses_shared_email_and_preserves_committer_provenance():
    commits = [
        Commit(
            sha="a" * 40,
            author="rakheOmar",
            email="rakheomar@outlook.com",
            date="2026-02-26",
            subject="training pipeline",
            files=("src/pipeline/training_pipeline.py",),
            committer="rakheOmar",
            committer_email="rakheomar@outlook.com",
        ),
        Commit(
            sha="b" * 40,
            author="Omar Rakhe",
            email="rakheOmar@outlook.com",
            date="2026-02-28",
            subject="Add MIT License",
            files=("LICENSE",),
            committer="GitHub",
            committer_email="noreply@github.com",
        ),
        Commit(
            sha="c" * 40,
            author="dependabot[bot]",
            email="49699333+dependabot[bot]@users.noreply.github.com",
            date="2026-02-28",
            subject="chore(deps): bump",
            files=("requirements.txt",),
            committer="GitHub",
            committer_email="noreply@github.com",
        ),
    ]
    repo = RepoFacts(
        name="ml-network-security-project",
        path=".",
        head="b" * 40,
        commits=commits,
        origin_url="https://github.com/rakheOmar/ml-network-security-project",
    )
    counts = repo.author_counts()
    assert counts == [("Omar Rakhe", 2)]
    assert repo.author_share("Omar Rakhe") == 1.0
    prov = repo.committer_summary()
    assert prov["github_web_or_merge"] == 2
    bus = metrics.repo_metrics(repo)["bus_factor"]
    assert bus["authors"] == 1
    assert bus["top_author_share"] == 1.0
    assert bus["bus_factor"] == 1


def test_identity_parses_co_authors_and_github_noreply():
    body = "Implement retry logic\n\nCo-authored-by: Alice Dev <123+alicedev@users.noreply.github.com>\n"
    co = identity.parse_co_authors(body)
    assert co == (("Alice Dev", "123+alicedev@users.noreply.github.com"),)
    commits = [
        Commit(
            sha="1" * 40,
            author="Bob",
            email="bob@example.com",
            date="2026-01-01",
            subject="pair",
            files=("a.py",),
            co_authors=co,
        ),
        Commit(
            sha="2" * 40,
            author="alicedev",
            email="alice@example.com",
            date="2026-01-02",
            subject="followup",
            files=("b.py",),
        ),
    ]
    imap = identity.resolve_identities(commits)
    # Alice's noreply login ("alicedev") links cleanly to her display name commit.
    assert dict(imap.author_counts()) == {"Alice Dev": 2, "Bob": 1}


def _repo(name: str, files: list[CodeFile], **kwargs) -> RepoFacts:
    return RepoFacts(name=name, path=".", files=files, _by_path={item.path: item for item in files}, **kwargs)


# ------------------------------------------------------------ AST & probes
def test_ast_constants_ignore_main_guard_division_by_zero_and_exceptions():
    exception_code = (
        "class NetworkSecurityException(Exception):\n"
        "    pass\n\n"
        "if __name__ == '__main__':\n"
        "    try:\n"
        "        a = 1 / 0\n"
        "    except Exception as e:\n"
        "        raise NetworkSecurityException(e)\n"
    )
    config_code = (
        "# Tuned so transient network spikes retry without stalling workers.\n"
        "MAX_RETRIES = 5\n"
        "def run_job():\n"
        "    temp = 42\n"
        "    return temp\n"
    )
    exc_file = _code_file("src/exception/exception.py", exception_code)
    cfg_file = _code_file("src/config.py", config_code)
    repo = _repo("demo", [exc_file, cfg_file])
    consts = repo.code_index().constants
    assert [(c.name, c.value, c.path) for c in consts] == [("MAX_RETRIES", "5", "src/config.py")]
    lit = probes._literal(repo)
    assert lit == ("src/config.py", 2, "5", "MAX_RETRIES")

    # Without a real constant, _literal returns None instead of fabricating one.
    only_exc = _repo("demo2", [exc_file])
    assert probes._literal(only_exc) is None


def test_why_literal_rubric_uses_cited_file_and_constant_name():
    core = _code_file(
        "app/engine.py",
        "def execute_pipeline(payload):\n"
        "    processed_items = [payload]\n"
        "    return processed_items\n" * 6,
    )
    cfg = _code_file(
        "app/settings.py",
        "# Why: prevents overloading the upstream queue.\n"
        "BATCH_LIMIT = 64\n"
        "def queue_batch(entries):\n"
        "    return entries[:BATCH_LIMIT]\n",
    )
    repo = _repo("svc", [core, cfg])
    proj = ResumeProject(name="Svc", url=None, descriptor="", dates="", claims=[Claim("Built Svc", "", 0)], order=0)
    built = {p.key: p for p in probes.build_probes(repo, proj, [], "Test User")}
    why = built["why_literal"]
    flattened = {word for group in why.rubric for word in group}
    assert "BATCH_LIMIT" in flattened
    assert "queue_batch" in flattened
    assert "processed_items" not in flattened


def test_symbol_block_anchors_to_definition_span():
    text = (
        "import os\n"
        "import sys\n"
        "\n"
        "def process_records(records):\n"
        "    out = []\n"
        "    for row in records:\n"
        "        out.append(row)\n"
        "    return out\n"
    )
    repo = _repo("svc", [_code_file("pipeline.py", text)])
    block = probes._symbol_block(repo, "pipeline.py")
    assert block["start_line"] == 4
    assert block["end_line"] == 8


# --------------------------------------------------- Outcomes & planner
def _p(key: str, area: str, project: str, level: int = 2) -> probes.Probe:
    return probes.Probe(
        key=key,
        area=area,
        level=level,
        project=project,
        question="Question %s %s?" % (project, key),
        reason="reason",
        evidence=(),
        rubric=(("alpha",), ("beta",)),
        follow_up="Follow up?",
    )


def test_unanswered_turn_sets_explicit_outcome_and_emits_no_follow_up():
    probe = _p("how", "understanding", "P", level=2)
    short = scoring.assess(probe, "nope", None, probe.question, 1)
    assert short.outcome == "unanswered"
    assert short.follow_up is None

    filler = scoring.assess(probe, "I did it", None, probe.question, 2)
    assert filler.outcome == "unanswered"
    assert filler.follow_up is None


def test_what_rubric_is_disjoint_and_stops_reading_the_readme_at_the_first_section():
    readme = (
        "# Orbit\n\n"
        "Orbit is a distributed benchmark platform that streams task results to a leaderboard.\n\n"
        "## Installation\n\n"
        "pip install orbit-tools\n"
    )
    source = "def main():\n    return 1\n" * 8
    repo = _repo(
        "orbit",
        [
            _code_file("README.md", readme, language="markdown", kind="doc"),
            _code_file("orbit/main.py", source, language="python"),
        ],
    )
    project = ResumeProject(
        name="Orbit",
        url=None,
        descriptor="Distributed benchmark platform",
        dates="",
        claims=[Claim(text="Built a leaderboard for experiments", quote="leaderboard", order=0)],
        order=0,
    )
    built = probes.build_probes(repo, project, [], "Test")
    what = next(item for item in built if item.key == "what")
    assert 3 <= len(what.rubric) <= 6
    flattened = [word for group in what.rubric for word in group]
    assert len(flattened) == len(set(flattened))
    assert what.rubric[0] == ("orbit",)
    assert any("python" in group for group in what.rubric)
    words = set(flattened)
    assert "leaderboard" in words and "benchmark" in words
    assert "pip" not in words and "install" not in words


def test_order_questions_covers_all_three_projects():
    ctxs = []
    for name in ("A", "B", "C"):
        proj = ResumeProject(name=name, url=None, descriptor="", dates="", claims=[], order=0)
        ctxs.append(
            planner.ProjectContext(
                project=proj,
                repo=None,
                probes=[
                    _p("what", "understanding", name, 1),
                    _p("how", "understanding", name, 2),
                    _p("ownership_history", "ownership", name, 3),
                    _p("job_0", "job_fit", name, 3),
                ],
            )
        )
    script = planner.order_questions(ctxs)
    assert [(p.project, p.key) for p in script[:3]] == [("A", "what"), ("B", "what"), ("C", "what")]
    assert {p.project for p in script} == {"A", "B", "C"}
    assert any(p.area == "job_fit" for p in script)


def test_should_follow_up_protects_budget_for_unvisited_projects_and_job_fit():
    weak = scoring.TurnRecord(
        number=1,
        question="Walk me through pipeline?",
        answer="It runs some code and outputs a file eventually.",
        area="understanding",
        project="A",
        probe_key="how",
        level=None,
        coverage=0.0,
        hits=(),
        specifics=(),
        assessment="",
        follow_up="Follow up?",
        outcome="below",
    )
    remaining = [_p("what", "understanding", "B", 1), _p("what", "understanding", "C", 1), _p("job_0", "job_fit", "A", 3)]
    # Contradicted project A cannot steal a turn when B, C, and job_fit remain unvisited.
    assert not planner.should_follow_up(
        weak,
        turns_taken=1,
        remaining_probes=remaining,
        project_names=["A", "B", "C"],
        visited_projects={"A"},
        visited_areas={"understanding"},
        contradicted_projects={"A"},
    )
    # Depth >= 1 (second follow-up) is blocked when 3+ projects share the budget.
    first_follow = scoring.TurnRecord(
        number=4,
        question="Follow up?",
        answer="Still unsure about the internals here.",
        area="understanding",
        project="A",
        probe_key="how_follow",
        level=None,
        coverage=0.0,
        hits=(),
        specifics=(),
        assessment="",
        follow_up="Second?",
        outcome="below",
    )
    assert not planner.should_follow_up(
        first_follow,
        turns_taken=4,
        remaining_probes=[_p("job_0", "job_fit", "A", 3)],
        project_names=["A", "B", "C"],
        visited_projects={"A", "B", "C"},
        visited_areas={"understanding"},
    )


# -------------------------------------------- Follow-up novelty & stemming
def test_identifier_groups_include_stemmed_form_for_plural_identifiers():
    f = _code_file(
        "search.py",
        "def find_items(points):\n"
        "    return points\n",
    )
    repo = _repo("svc", [f])
    groups = probes._identifier_groups(f, limit=4, repo=repo)
    by_label = {g[0]: g for g in groups}
    assert "points" in by_label
    assert "point" in by_label["points"]
    hay = set(util.match_tokens("It keeps points sorted."))
    assert any(util.term_hit(w.lower(), hay) for w in by_label["points"])


def test_follow_up_validator_rejects_near_duplicate_rephrase(tmp_path, monkeypatch):
    monkeypatch.setenv("INTERVIEW_MODEL_CMD", '"%s" "%s"' % (sys.executable, FAKE))
    monkeypatch.setenv("INTERVIEW_CACHE_DIR", str(tmp_path / "cache"))
    prev = "Walk me through what happens inside training_pipeline.py, from the input it receives to the output it produces?"
    # Simulate a 1.7B model appending just one clause to the same question.
    fake_script = tmp_path / "paraphrase.py"
    fake_script.write_text(
        "import json, sys\n"
        "_ = json.load(sys.stdin)\n"
        "print(json.dumps({'question': 'Walk me through what happens inside training_pipeline.py, from the input it receives to the output it produces, including stages?', 'reason': 'Needs stages.'}))\n",
        encoding="utf-8",
    )
    cfg = llm.Config(command='"%s" "%s"' % (sys.executable, fake_script), timeout=10.0, cache_dir=str(tmp_path / "cache2"))
    res = llm.follow_up(
        question=prev,
        answer="It trains a model.",
        missing=("stages",),
        rubric=(("stages",), ("training_pipeline",)),
        identifiers=("Phishing MLOps", "training_pipeline"),
        asked=[prev],
        config=cfg,
    )
    assert not res.used
    assert "too similar" in res.status


# -------------------------------------------- Job-fit parsing & planning
def test_preferred_heading_with_parenthetical_is_not_parsed_as_requirement(tmp_path):
    from app.engine import resume

    jd = tmp_path / "jd.md"
    jd.write_text(
        "Required Qualifications\n"
        "• Education: B.E. / B.Tech in Computer Science.\n"
        "• Backend & APIs: REST APIs and FastAPI.\n"
        "\n"
        "Preferred (Nice-to-Have) Qualifications\n"
        "• Exposure to Docker and AWS.\n",
        encoding="utf-8",
    )
    reqs = resume.requirement_lines(str(jd))
    texts = [r.text for r in reqs]
    assert "(Nice-to-Have) Qualifications" not in texts
    assert len(reqs) == 3
    assert reqs[2].category == "preferred"


def test_non_code_education_requirement_never_matches_source_code():
    from app.engine import resume

    code = _code_file("app.py", "def init_service(data, item, email):\n    return {'it': data, 'ai': item}\n")
    repo = _repo("svc", [code])
    edu = resume.Requirement(
        text="Education: B.E. / B.Tech / B.Sc / BCA / MCA in Computer Science, AI/ML, Data Science, IT.",
        quote="Education",
        id="r0",
        category="required",
    )
    assert probes._requirement_match(repo, edu) is None


def test_order_questions_pulls_job_fit_from_secondary_when_primary_has_none():
    p_proj = ResumeProject(name="P", url=None, descriptor="", dates="", claims=[], order=0)
    s_proj = ResumeProject(name="S", url=None, descriptor="", dates="", claims=[], order=1)
    ctxs = [
        planner.ProjectContext(
            project=p_proj,
            repo=None,
            probes=[_p("what", "understanding", "P", 1), _p("how", "understanding", "P", 2), _p("ownership_history", "ownership", "P", 3)],
        ),
        planner.ProjectContext(
            project=s_proj,
            repo=None,
            probes=[_p("what", "understanding", "S", 1), _p("ownership_history", "ownership", "S", 3), _p("job_1", "job_fit", "S", 3)],
        ),
    ]
    script = planner.order_questions(ctxs)
    assert any(p.area == "job_fit" and p.project == "S" for p in script[:5])
