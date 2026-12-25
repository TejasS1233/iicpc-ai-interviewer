"""Robust, cost-aware adaptive interviewing: model ambiguity and stopping.

The selector carries a joint belief over four plausible response models and the
latent skill level, scores a probe by the worst-case expected information gain
over models that still carry mass, ranks by robust gain per unit cost and
stops when no remaining probe is worth asking. Warm-up and unvisited project
coverage still override stopping.
"""
from __future__ import annotations

import math

from app.copilot import Interviewer
from app.engine import active as active_mod
from app.engine import report_proof
from app.engine import robust_active as robust_mod
from app.engine.probes import Probe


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


def point_joint(theta=4):
    return {
        name: {level: (robust_mod.MODEL_PRIOR[name] if level == theta else 0.0) for level in robust_mod.LEVELS}
        for name in robust_mod.MODEL_NAMES
    }


def test_every_response_model_is_monotone_and_normalised():
    assert set(robust_mod.MODEL_NAMES) == {"declared", "lenient", "strict", "flat"}
    for name, params in robust_mod.RESPONSE_MODELS.items():
        for level in (1, 2, 3, 4):
            mets = []
            for theta in robust_mod.LEVELS:
                distribution = active_mod.response_distribution(theta, level, params)
                assert set(distribution) == set(robust_mod.OUTCOMES), name
                assert math.isclose(sum(distribution.values()), 1.0, abs_tol=1e-9), name
                assert all(0.0 <= value <= 1.0 for value in distribution.values()), name
                mets.append(distribution["met"])
            assert mets == sorted(mets), name


def test_the_joint_update_moves_level_and_model_weights():
    joint = robust_mod._initial_joint()
    weights_before = {name: sum(joint[name].values()) for name in robust_mod.MODEL_NAMES}
    for _ in range(4):
        joint = robust_mod.update_joint(joint, 2, "met")
    assert math.isclose(sum(value for row in joint.values() for value in row.values()), 1.0, abs_tol=1e-12)
    weights_after = {name: sum(joint[name].values()) for name in robust_mod.MODEL_NAMES}
    # A "met" outcome on a level-2 probe is more likely under the lenient
    # model than under the strict model.
    assert weights_after["lenient"] > weights_before["lenient"]
    assert weights_after["strict"] < weights_before["strict"]
    marginal = robust_mod._marginal_theta(joint)
    assert marginal[0] == 0.0
    assert marginal[3] + marginal[4] > 0.5


def test_worst_case_gain_is_the_minimum_over_active_models():
    selector = robust_mod.RobustActiveSelector(pool(), ["Alpha", "Beta"])
    selector.beliefs["understanding"] = robust_mod.update_joint(selector.beliefs["understanding"], 1, "partial")
    by_model, worst, mean = selector.gains_for("understanding", 2)
    assert set(by_model) == set(robust_mod.MODEL_NAMES)
    assert math.isclose(worst, min(by_model.values()), abs_tol=1e-12)
    joint = selector.beliefs["understanding"]
    assert math.isclose(mean, robust_mod.model_averaged_gain(joint, 2), abs_tol=1e-12)
    assert mean >= worst - 1e-9


def test_an_uninformative_pool_has_zero_gain_under_every_model():
    point = point_joint(4)
    conditional = {level: 1.0 if level == 4 else 0.0 for level in robust_mod.LEVELS}
    for name in robust_mod.MODEL_NAMES:
        assert robust_mod.information_gain_for_model(conditional, 1, name) == 0.0
        assert robust_mod.information_gain_for_model(conditional, 4, name) == 0.0
    assert robust_mod.model_averaged_gain(point, 2) == 0.0
    assert robust_mod.model_averaged_gain(point, 4) == 0.0


def test_probe_cost_grows_with_level():
    assert robust_mod.probe_cost(probe("what", "Alpha", "understanding", 1)) == 1.0
    assert robust_mod.probe_cost(probe("why", "Alpha", "design_reasoning", 3)) == 1.5
    assert robust_mod.probe_cost(probe("extreme", "Alpha", "design_reasoning", 5)) == 2.0


def test_first_question_is_warm_up_and_missing_project_coverage_is_forced():
    selector = robust_mod.RobustActiveSelector(pool(), ["Alpha", "Beta"])
    first = selector.choose()
    assert first is not None and first.key == "what" and first.project == "Alpha"
    assert selector.selections[-1].coverage_forced is True
    selector.observe(first, "met")
    second = selector.choose()
    assert second is not None and second.project == "Beta"
    assert selector.selections[-1].coverage_forced is True


def test_zero_value_probes_stop_early_but_coverage_still_forces_both_projects():
    selector = robust_mod.RobustActiveSelector(pool(), ["Alpha", "Beta"])
    selector.beliefs = {area: point_joint(4) for area in robust_mod.AREAS}
    first = selector.choose()
    assert first is not None and first.project == "Alpha"
    selector.observe(first, "met")
    # The next probe has zero expected information gain, but Beta has not
    # been asked about yet, so coverage forcing overrides the stopping rule.
    second = selector.choose()
    assert second is not None and second.project == "Beta"
    assert selector.selections[-1].coverage_forced is True
    selector.observe(second, "met")
    assert selector.choose() is None
    assert selector.stopped is True
    assert "below the stopping threshold" in selector.stop_reason
    skipped = [entry for entry in selector.selections if not entry.selected]
    assert len(skipped) == 1
    assert skipped[0].information_gain == 0.0
    assert skipped[0].gain_per_cost == 0.0


def test_ranking_is_by_robust_gain_per_cost_then_gain_then_order():
    selector = robust_mod.RobustActiveSelector(pool(), ["Alpha", "Beta"])
    selector.beliefs = {area: point_joint(4) for area in robust_mod.AREAS}
    selector.observed_projects = {"Alpha", "Beta"}
    selector.beliefs["ownership"] = robust_mod._initial_joint()
    selector.observed_areas = {"ownership"}
    scored = [
        selector._candidate_score(candidate, index)
        for index, candidate in enumerate(selector.pool)
        if candidate.project == "Alpha"
    ]
    best = max(scored, key=lambda item: item["score"])
    assert best["probe"].key in {"ownership_history", "tests"}
    assert best["cost"] in (1.25, 1.5)
    assert math.isclose(best["ratio"], best["worst"] / best["cost"], abs_tol=1e-12)


def test_selection_is_deterministic_and_never_repeats():
    def run():
        selector = robust_mod.RobustActiveSelector(pool(), ["Alpha", "Beta"])
        picked = []
        outcomes = ["met", "partial", "fail"]
        for index in range(12):
            chosen = selector.choose()
            if chosen is None:
                break
            picked.append((chosen.project, chosen.key))
            selector.observe(chosen, outcomes[index % 3])
        return picked, selector

    first, selector = run()
    second, _other = run()
    assert first == second
    assert len(first) == len(set(first))
    assert all(not key.endswith("_follow") for _project, key in first)
    snapshot = selector.snapshot()
    assert snapshot["method"] == robust_mod.METHOD
    assert set(snapshot["response_models"]) == set(robust_mod.MODEL_NAMES)
    assert snapshot["cost_model"] == robust_mod.COST_MODEL
    assert set(snapshot["model_weights"]) == set(robust_mod.AREAS)
    assert snapshot["stopping"]["stopped"] is True
    assert snapshot["observations"][0]["model_weights"]


def test_the_interviewer_uses_the_robust_selector_when_flagged(corpus, monkeypatch):
    args = {
        "resume": {"text_path": str(corpus.resume("candidate_01"))},
        "repos": [
            {"name": name, "url": "", "path": str(corpus.repo_path("candidate_01", name))}
            for name in corpus.repo_names("candidate_01")
        ],
        "job_description": {"path": str(corpus.job("candidate_01"))},
        "build_results": corpus.build_results("candidate_01"),
    }
    monkeypatch.setenv("INTERVIEW_ROBUST_ACTIVE", "1")
    monkeypatch.setenv("INTERVIEW_ACTIVE", "1")
    interviewer = Interviewer()
    brief = interviewer.start(
        args["resume"], args["repos"], args["job_description"], args["build_results"], "copilot"
    )
    # Robust mode takes precedence over the single-model selector.
    assert interviewer.robust is not None
    assert interviewer.active is None
    methods = brief["methods"]
    assert methods["active_selection"] == {
        "enabled": True,
        "method": robust_mod.METHOD,
        "cost_aware": True,
    }
    asked = 0
    for _ in range(10):
        suggestion = interviewer.suggest()
        if not suggestion.get("question"):
            assert "cost-aware planner" in suggestion["reason"] or "plan is covered" in suggestion["reason"]
            break
        interviewer.asked(suggestion["question"])
        interviewer.record("I wrote it and built the parts first because the storage was slow.")
        asked += 1
    report = interviewer.report()
    planner = report["planner"]
    assert planner is not None
    assert planner["method"] == robust_mod.METHOD
    assert planner["stopping"]["stopped"] in (True, False)
    assert planner["stopping"]["selected"] >= 1
    # Every asked question, including a follow-up chosen outside the selector,
    # is recorded as an observation.
    assert len(planner["observations"]) == asked
    assert set(planner["model_weights"]) == set(robust_mod.AREAS)
    assert report["methods"]["active_selection"]["method"] == robust_mod.METHOD
    valid, problems = report_proof.verify_report(report)
    assert valid, problems
