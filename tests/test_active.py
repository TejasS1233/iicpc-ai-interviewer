"""Information-gain adaptive interviewing: Bayes update and EIG selection.

The selector is deterministic. These tests check the belief update, the
monotone response model, the expected-information-gain identity, coverage
forcing (a repository-linked project with no turn yet must go next), the
warm-up question, tie-breaking and the optional hook inside Interviewer.
"""
from __future__ import annotations

import math

from app.copilot import Interviewer
from app.engine import active as active_mod
from app.engine.probes import Probe

PRIOR = dict(active_mod.PRIOR)


def probe(key, project, area, level):
    return Probe(
        key=key,
        area=area,
        level=level,
        project=project,
        question="Question about %s %s?" % (project, key),
        reason="test",
        evidence=(),
        rubric=(("why", "because"), ("how", "design")),
    )


def pool():
    return [
        probe("what", "Alpha", "understanding", 1),
        probe("how", "Alpha", "understanding", 2),
        probe("ownership_history", "Alpha", "ownership", 2),
        probe("why", "Alpha", "design_reasoning", 3),
        probe("tests", "Alpha", "ownership", 3),
        probe("what", "Beta", "understanding", 1),
        probe("how", "Beta", "understanding", 2),
        probe("why", "Beta", "design_reasoning", 3),
        probe("why_follow", "Beta", "design_reasoning", 3),
    ]


def test_entropy_is_zero_for_a_point_mass_and_maximal_when_uniform():
    assert active_mod.entropy({2: 1.0}) == 0.0
    assert math.isclose(active_mod.entropy(PRIOR), math.log(5), rel_tol=1e-9)
    assert active_mod.entropy({"a": 0.5, "b": 0.5}) > active_mod.entropy({"a": 0.9, "b": 0.1})


def test_response_distribution_is_a_monotone_probability_distribution():
    for level in (1, 2, 3, 4):
        for theta in active_mod.LEVELS:
            distribution = active_mod.response_distribution(theta, level)
            assert set(distribution) == set(active_mod.OUTCOMES)
            assert math.isclose(sum(distribution.values()), 1.0, abs_tol=1e-9)
            assert all(0.0 <= value <= 1.0 for value in distribution.values())
        # Higher latent skill makes a "met" outcome more likely.
        mets = [active_mod.response_distribution(theta, level)["met"] for theta in active_mod.LEVELS]
        assert mets == sorted(mets)


def test_update_by_bayes_rule_moves_mass_toward_a_met_outcome():
    belief = dict(PRIOR)
    posterior = active_mod.update(belief, 2, "met")
    assert math.isclose(sum(posterior.values()), 1.0, abs_tol=1e-12)
    assert posterior[0] == 0.0
    assert posterior[2] > posterior[1] > 0.0
    failed = active_mod.update(belief, 2, "fail")
    assert failed[0] > failed[1] > failed[2] > 0.0
    # The response model saturates at theta >= level, so 2, 3 and 4 stay tied.
    assert math.isclose(failed[2], failed[3], abs_tol=1e-12)
    assert math.isclose(failed[3], failed[4], abs_tol=1e-12)
    # The original belief is not mutated.
    assert belief == PRIOR


def test_an_impossible_outcome_keeps_the_belief_instead_of_dividing_by_zero():
    point = {4: 1.0}
    # A level-1 probe has no partial mass under any theta.
    assert active_mod.update(point, 1, "partial") == point


def test_expected_information_gain_is_zero_when_every_theta_responds_identically():
    # A point mass cannot become more certain than it already is.
    point = {2: 1.0}
    for level in (1, 2, 3, 4):
        assert active_mod.expected_information_gain(point, level) == 0.0
    # With mass on theta 3 and 4, levels 1 to 3 treat both the same way.
    pair = {3: 0.5, 4: 0.5}
    assert active_mod.expected_information_gain(pair, 1) == 0.0
    assert active_mod.expected_information_gain(pair, 2) == 0.0
    assert active_mod.expected_information_gain(pair, 3) == 0.0
    # Only a level-4 probe distinguishes theta 3 from theta 4.
    assert active_mod.expected_information_gain(pair, 4) > 0.0


def test_information_gain_equals_before_minus_expected_posterior_entropy():
    belief = dict(PRIOR)
    for level in (1, 2, 3, 4):
        gain = active_mod.expected_information_gain(belief, level)
        before = active_mod.entropy(belief)
        expected_after = 0.0
        for outcome in active_mod.OUTCOMES:
            probability = sum(
                belief[theta] * active_mod.response_distribution(theta, level)[outcome]
                for theta in active_mod.LEVELS
            )
            if probability > 1e-12:
                expected_after += probability * active_mod.entropy(active_mod.update(belief, level, outcome))
        assert math.isclose(gain, max(0.0, before - expected_after), abs_tol=1e-9)


def test_outcome_for_maps_turn_levels_to_the_response_vocabulary():
    assert active_mod.outcome_for(None, 2) == "fail"
    assert active_mod.outcome_for(1, 2) == "partial"
    assert active_mod.outcome_for(3, 2) == "met"


def test_first_question_is_the_warm_up_what_probe():
    selector = active_mod.ActiveSelector(pool(), ["Alpha", "Beta"])
    chosen = selector.choose()
    assert chosen is not None
    assert chosen.key == "what" and chosen.project == "Alpha"
    assert selector.selections[-1].coverage_forced is True
    assert selector.selections[-1].information_gain == 0.0


def test_a_project_with_no_turn_yet_is_forced_next():
    selector = active_mod.ActiveSelector(pool(), ["Alpha", "Beta"])
    first = selector.choose()
    selector.observe(first, "met")
    second = selector.choose()
    assert second is not None
    assert second.project == "Beta"
    assert selector.selections[-1].coverage_forced is True


def test_after_coverage_the_selector_uses_information_gain_and_never_repeats():
    selector = active_mod.ActiveSelector(pool(), ["Alpha", "Beta"])
    selector.observe(selector.choose(), "met")
    selector.observe(selector.choose(), "partial")
    before = set(selector.used)
    chosen = selector.choose()
    assert chosen is not None
    assert chosen.project in {"Alpha", "Beta"}
    assert not chosen.key.endswith("_follow")
    assert (chosen.project, chosen.key) not in before
    assert (chosen.project, chosen.key) in selector.used
    assert selector.selections[-1].coverage_forced is False
    assert selector.selections[-1].information_gain >= 0.0


def test_selection_is_deterministic_and_covers_every_probe_at_most_once():
    def run():
        selector = active_mod.ActiveSelector(pool(), ["Alpha", "Beta"])
        picked = []
        outcomes = ["met", "partial", "fail"]
        for index in range(12):
            chosen = selector.choose()
            if chosen is None:
                break
            picked.append((chosen.project, chosen.key))
            selector.observe(chosen, outcomes[index % 3])
        return picked, selector

    first, selector_a = run()
    second, _selector_b = run()
    assert first == second
    assert len(first) == len(set(first))
    assert len(first) == 8  # every non-follow probe in the pool
    assert ("Beta", "why_follow") not in first
    assert selector_a.choose() is None


def test_snapshot_records_beliefs_selections_and_observations():
    selector = active_mod.ActiveSelector(pool(), ["Alpha", "Beta"])
    chosen = selector.choose()
    selector.observe(chosen, "met")
    snapshot = selector.snapshot()
    assert snapshot["method"] == "expected_information_gain"
    assert set(snapshot["posteriors"]) == set(active_mod.AREAS)
    assert snapshot["selections"][0]["key"] == "what"
    assert snapshot["observations"][0]["outcome"] == "met"
    assert snapshot["observations"][0]["entropy_after"] <= snapshot["observations"][0]["entropy_before"]
    assert snapshot["total_entropy"] >= 0.0


def test_the_interviewer_uses_the_selector_only_when_asked(corpus, monkeypatch):
    args = {
        "resume": {"text_path": str(corpus.resume("candidate_01"))},
        "repos": [
            {"name": name, "url": "", "path": str(corpus.repo_path("candidate_01", name))}
            for name in corpus.repo_names("candidate_01")
        ],
        "job_description": {"path": str(corpus.job("candidate_01"))},
        "build_results": corpus.build_results("candidate_01"),
    }
    plain = Interviewer()
    plain.start(args["resume"], args["repos"], args["job_description"], args["build_results"], "copilot")
    assert plain.active is None
    assert plain.report()["planner"] is None

    monkeypatch.setenv("INTERVIEW_ACTIVE", "1")
    active = Interviewer()
    brief = active.start(
        args["resume"], args["repos"], args["job_description"], args["build_results"], "copilot"
    )
    assert active.active is not None
    assert brief["methods"]["active_selection"]["enabled"] is True
    assert brief["methods"]["pcv"] is True
    assert brief["projects"]
    assert all(
        claim.get("certificate", {}).get("status") == claim["status"]
        for project in brief["projects"]
        for claim in project["claims"]
    )
    asked = []
    for _ in range(5):
        suggestion = active.suggest()
        if not suggestion.get("question"):
            break
        asked.append(suggestion["question"])
        active.asked(suggestion["question"])
        active.record("I wrote it and built the parts first because the storage was slow.")
    report = active.report()
    planner = report["planner"]
    assert planner is not None
    assert planner["method"] == "expected_information_gain"
    observed_keys = [entry["key"] for entry in planner["observations"]]
    selected_keys = [entry["key"] for entry in planner["selections"]]
    assert len(observed_keys) == len(asked)
    assert len(selected_keys) >= 1
    assert not any(key.endswith("_follow") for key in selected_keys)
    assert set(selected_keys).issubset(set(observed_keys))
    assert set(planner["posteriors"]) == set(active_mod.AREAS)
    summary = report["certificate_summary"]
    assert summary["total"] >= 1
    assert summary["valid"] == summary["total"]
    assert set(report["certificates"]) == {project["name"] for project in report["projects"]}
