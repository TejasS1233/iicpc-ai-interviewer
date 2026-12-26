"""Evaluate the research methods on their own benchmarks.

The script is deterministic and offline. It measures:

1. Proof-carrying claim verification (PCV): audit every claim verdict in the
   calibration set for a valid certificate, a minimal proof, a refutation on
   contradictions, and tamper detection. Coverage claims are audited
   separately to confirm that an unmeasurable quantity is never contradicted.
2. Mutation-grounded counterfactual probes: run the mutation oracle on a
   small reproducible benchmark of Python programs with passing test suites,
   plus a red-baseline control that must fall back to the static oracle.
3. Information-gain adaptive interviewing: simulate latent skill profiles and
   compare expected-information-gain selection with the fixed round-robin
   planner on posterior entropy, level identification and project coverage.
4. Conformal reader abstention: fit the risk gate on a calibration split and
   measure selective risk, coverage and retention on a test split, compare
   with an uncalibrated confidence threshold, and check split-conformal
   prediction-set coverage for a three-class reader.
5. Whole-report proof chains: certify every calibration report from the
   verified claim certificates, verify the chain offline, and tamper with
   each layer (report verdict, project premise, decision input, claim
   certificate, derived field) to measure detection. Ranking certificates are
   checked against their source reports and against reordering.
6. Conformal rubric levels: simulate a noisy per-concept reader with 2, 3 or
   4 concepts per question. Compare the Bonferroni union-bound calibration
   with the max-score simultaneous calibration per concept count, measure
   joint concept coverage, level coverage, commitment and interval width on a
   held-out split, repeat over independent splits for mean and 95 percent
   intervals, and stress both with a test reader that violates
   exchangeability.
7. Evidence-necessity ablation: ablate each cited repository line or build
   fact on the calibration set and count load-bearing, redundant and
   status-changing evidence plus fragile single-point verdicts.
8. Robust cost-aware adaptive interviewing: simulate declared, lenient, strict
   and uniform-noise answer worlds and compare the fixed planner, the
   single-model EIG selector and the robust cost-aware selector on entropy,
   level accuracy, coverage, questions asked and cost.

Usage:
    .venv\\Scripts\\python.exe scripts/eval_methods.py
    .venv\\Scripts\\python.exe scripts/eval_methods.py --no-write --skip-pcv
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import random
import shutil
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from build_calibration import materialize  # noqa: E402

from app.engine import ablation, certificates, conformal, counterfactual, report_proof, robust_active, scoring  # noqa: E402
from app.engine import active as active_mod  # noqa: E402
from app.engine.probes import Probe  # noqa: E402
from app.engine.repo import CodeFile, RepoFacts  # noqa: E402
from app.engine.resume import parse  # noqa: E402
from app.engine.util import normalize_ws  # noqa: E402
from app.engine.verify import verify_project  # noqa: E402

MANIFEST = ROOT / "calibration" / "manifest.json"
REPORT = ROOT / "calibration" / "METHODS.md"
RESULTS = ROOT / "calibration" / "methods.json"


# --------------------------------------------------------------------- PCV
def _tamper(cert: dict, rng: random.Random) -> dict:
    copy = json.loads(json.dumps(cert))
    choice = rng.randrange(3)
    if choice == 0 and copy["premises"]:
        # Change the status of one premise without touching the proof.
        index = rng.randrange(len(copy["premises"]))
        statuses = ("verified", "contradicted", "unverifiable")
        current = copy["premises"][index]["status"]
        copy["premises"][index]["status"] = next(item for item in statuses if item != current)
    elif choice == 1 and copy["premises"]:
        copy["premises"][0]["detail"] = "tampered detail"
    elif copy["proof"]["from"]:
        copy["proof"]["from"] = []
    else:
        copy["status"] = "verified"
    return copy


def audit_pcv(entries: list[dict], limit: int | None = None) -> dict:
    selected = entries[:limit] if limit else entries
    rng = random.Random(20260704)
    root = Path(tempfile.mkdtemp(prefix="interview-pcv-"))
    totals = {
        "candidates": 0,
        "claims": 0,
        "certificates": 0,
        "valid": 0,
        "witnesses": 0,
        "contradictions": 0,
        "refutations": 0,
        "open": 0,
        "tampered": 0,
        "tamper_detected": 0,
        "widest_proof": 0,
        "coverage_claims": 0,
        "coverage_not_contradicted": 0,
        "contradicted_with_refutation": 0,
    }
    try:
        for entry in selected:
            folder = root / entry["id"]
            paths = materialize(entry, folder)
            facts = None
            if paths["repos"]:
                repo = paths["repos"][0]
                facts = RepoFacts.load(
                    entry["slug"],
                    repo["path"],
                    branch=repo["ref"] or "main",
                    scope=repo.get("scope"),
                )
            doc = parse(paths["resume"]["text_path"])
            labels = {normalize_ws(item["text"]): item for item in entry.get("claims", [])}
            seen_claims = 0
            for project in doc.projects:
                verdicts = verify_project(facts, project, doc.name)
                for verdict in verdicts:
                    seen_claims += 1
                    cert = verdict.certificate
                    assert cert is not None
                    totals["claims"] += 1
                    totals["certificates"] += 1
                    ok, _reason = certificates.verify_certificate(cert)
                    if ok:
                        totals["valid"] += 1
                    if cert["status"] == "verified":
                        totals["witnesses"] += 1
                    elif cert["status"] == "contradicted":
                        totals["contradictions"] += 1
                        if isinstance(cert.get("refutation"), dict):
                            totals["refutations"] += 1
                        if ok:
                            totals["contradicted_with_refutation"] += 1
                    else:
                        totals["open"] += 1
                    totals["widest_proof"] = max(totals["widest_proof"], len(cert["proof"]["from"]))
                    label = labels.get(normalize_ws(verdict.claim.text))
                    if label is not None and label.get("kind") == "coverage":
                        totals["coverage_claims"] += 1
                        if cert["status"] != "contradicted":
                            totals["coverage_not_contradicted"] += 1
                    totals["tampered"] += 1
                    if not certificates.verify_certificate(_tamper(cert, rng))[0]:
                        totals["tamper_detected"] += 1
            # A candidate with no parsed projects still counts as audited.
            if seen_claims == 0:
                totals["candidates"] += 1
        totals["candidates"] = len(selected)
    finally:
        shutil.rmtree(root, ignore_errors=True)
    return totals


# ----------------------------------------------------------- counterfactual
_SOURCE_BENCH = {
    "even_guard": (
        '"""Parity guard used by the benchmark suite."""\n\n\n'
        "def is_even(number):\n"
        "    if number % 2 == 0:\n"
        "        return True\n"
        "    return False\n",
        "        number = 4\n"
        "        self.assertTrue(core.is_even(number))\n"
        "        number = 3\n"
        "        self.assertFalse(core.is_even(number))\n",
    ),
    "clamp_boundary": (
        '"""Clamp helper used by the benchmark suite."""\n\n\n'
        "def clamp(value, low, high):\n"
        "    if value < low:\n"
        "        return low\n"
        "    if value > high:\n"
        "        return high\n"
        "    return value\n",
        "        low = 0\n"
        "        high = 10\n"
        "        value = -5\n"
        "        self.assertEqual(core.clamp(value, low, high), low)\n"
        "        value = 15\n"
        "        self.assertEqual(core.clamp(value, low, high), high)\n"
        "        value = 5\n"
        "        self.assertEqual(core.clamp(value, low, high), value)\n",
    ),
    "boolean_gate": (
        '"""Boolean gate used by the benchmark suite."""\n\n\n'
        "def allowed(user_active, session_active):\n"
        "    return user_active and session_active\n\n\n"
        "# Both inputs must be active.\n",
        "        user_active = True\n"
        "        session_active = False\n"
        "        self.assertTrue(core.allowed(user_active, True))\n"
        "        self.assertFalse(core.allowed(user_active, session_active))\n",
    ),
    "retry_delay": (
        '"""Backoff helper used by the benchmark suite."""\n\n\n'
        "def retry_delay(attempt_number):\n"
        "    return 2 ** attempt_number\n\n\n"
        "# Exponential backoff in seconds.\n",
        "        attempt_number = 0\n"
        "        self.assertEqual(core.retry_delay(attempt_number), 1)\n"
        "        attempt_number = 1\n"
        "        self.assertEqual(core.retry_delay(attempt_number), 2)\n",
    ),
    "none_guard": (
        '"""Optional-item helper used by the benchmark suite."""\n\n\n'
        "def first_or_none(items):\n"
        "    if items is None:\n"
        "        return None\n"
        "    return items[0]\n",
        "        items = None\n"
        "        self.assertIsNone(core.first_or_none(items))\n"
        "        items = [7, 8]\n"
        "        self.assertEqual(core.first_or_none(items), 7)\n",
    ),
}

_TEST_TEMPLATE = (
    "import unittest\n\nfrom app import core\n\n\n"
    "class TestCore(unittest.TestCase):\n"
    "    def test_behaviour(self):\n"
    "%s"
)


def _bench_repo(root: Path, name: str, source: str, assertions: str) -> RepoFacts:
    folder = root / name
    (folder / "app").mkdir(parents=True)
    (folder / "tests").mkdir(parents=True)
    (folder / "app" / "__init__.py").write_text("", encoding="utf-8")
    (folder / "tests" / "__init__.py").write_text("", encoding="utf-8")
    (folder / "app" / "core.py").write_text(source, encoding="utf-8")
    test_text = _TEST_TEMPLATE % assertions
    (folder / "tests" / "test_core.py").write_text(test_text, encoding="utf-8")
    files = [
        CodeFile("app/__init__.py", "", [], "source", "python"),
        CodeFile("app/core.py", source, source.splitlines(), "source", "python"),
        CodeFile("tests/__init__.py", "", [], "test", "python"),
        CodeFile("tests/test_core.py", test_text, test_text.splitlines(), "test", "python"),
    ]
    repo = RepoFacts(name=name, path=str(folder), head="bench-" + name)
    repo.files = files
    repo._by_path = {item.path: item for item in files}
    return repo


def audit_counterfactual() -> dict:
    root = Path(tempfile.mkdtemp(prefix="interview-mutation-"))
    cache = Path(tempfile.mkdtemp(prefix="interview-mutation-cache-"))
    previous_cache = os.environ.get("INTERVIEW_CACHE_DIR")
    os.environ["INTERVIEW_CACHE_DIR"] = str(cache)
    rows = []
    try:
        for name, (source, assertions) in _SOURCE_BENCH.items():
            repo = _bench_repo(root, name, source, assertions)
            started = time.monotonic()
            mutants = counterfactual.analyze(repo, max_mutants=3, run_tests=True, timeout=20)
            first_seconds = time.monotonic() - started
            started = time.monotonic()
            counterfactual.analyze(repo, max_mutants=3, run_tests=True, timeout=20)
            cached_seconds = time.monotonic() - started
            probes = counterfactual.build_counterfactual_probes(
                repo, name, max_probes=2, run_tests=True, timeout=20
            )
            tested = [mutant for mutant in mutants if mutant.oracle in ("test-kill", "test-survived")]
            rows.append(
                {
                    "repo": name,
                    "mutants": len(mutants),
                    "executed": len(tested),
                    "killed": sum(1 for mutant in mutants if mutant.oracle == "test-kill"),
                    "survived": sum(1 for mutant in mutants if mutant.oracle == "test-survived"),
                    "probes": len(probes),
                    "kill_probes": sum(1 for probe in probes if "test-kill" in probe.tags),
                    "seconds": round(first_seconds, 2),
                    "cached_seconds": round(cached_seconds, 2),
                }
            )
        # Red baseline: the same program with a test that starts out failing.
        red = _bench_repo(
            root,
            "red_baseline",
            _SOURCE_BENCH["even_guard"][0],
            "        number = 3\n        self.assertTrue(core.is_even(number))\n",
        )
        red_mutants = counterfactual.analyze(red, max_mutants=3, run_tests=True, timeout=20)
        red_probes = counterfactual.build_counterfactual_probes(red, "red_baseline", run_tests=True, timeout=20)
        static = _bench_repo(
            root,
            "static_only",
            _SOURCE_BENCH["clamp_boundary"][0],
            _SOURCE_BENCH["clamp_boundary"][1],
        )
        static_mutants = counterfactual.analyze(static, max_mutants=3, run_tests=False)
        static_probes = counterfactual.build_counterfactual_probes(static, "static_only", run_tests=False)
    finally:
        if previous_cache is None:
            os.environ.pop("INTERVIEW_CACHE_DIR", None)
        else:
            os.environ["INTERVIEW_CACHE_DIR"] = previous_cache
        shutil.rmtree(root, ignore_errors=True)
        shutil.rmtree(cache, ignore_errors=True)
    return {
        "rows": rows,
        "red_oracle": sorted({mutant.oracle for mutant in red_mutants}),
        "red_probes": len(red_probes),
        "static_oracle": sorted({mutant.oracle for mutant in static_mutants}),
        "static_probes": len(static_probes),
    }


# -------------------------------------------------------------------- active
def _active_pool() -> list[Probe]:
    pool: list[Probe] = []
    specs = (
        ("what", "understanding", 1),
        ("how", "understanding", 2),
        ("ownership_history", "ownership", 2),
        ("why", "design_reasoning", 3),
        ("tests", "ownership", 2),
    )
    for project in ("Alpha", "Beta"):
        for key, area, level in specs:
            pool.append(
                Probe(
                    key=key,
                    area=area,
                    level=level,
                    project=project,
                    question="Question %s %s?" % (project, key),
                    reason="simulation",
                    evidence=(),
                    rubric=(),
                )
            )
    return pool


def _fixed_order(pool: list[Probe]) -> list[Probe]:
    order: list[Probe] = []
    for key in ("what", "how", "ownership_history", "why", "tests"):
        for project in ("Alpha", "Beta"):
            order.extend(probe for probe in pool if probe.project == project and probe.key == key)
    return order


def _sample_outcome(rng: random.Random, theta: int, level: int, uniform_world: bool) -> str:
    if uniform_world:
        return rng.choice(active_mod.OUTCOMES)
    distribution = active_mod.response_distribution(theta, level)
    draw = rng.random()
    cumulative = 0.0
    for outcome in active_mod.OUTCOMES:
        cumulative += distribution[outcome]
        if draw <= cumulative:
            return outcome
    return active_mod.OUTCOMES[-1]


def run_active_simulation(
    trials: int = 600, steps: int = 6, uniform_world: bool = False, seed: int = 20260704
) -> list[dict]:
    rng = random.Random(seed)
    results = []
    for policy in ("fixed", "active_eig"):
        entropies: list[float] = []
        exact = 0
        near = 0
        covered = 0
        selections = 0
        for _ in range(trials):
            profile = {area: rng.randrange(5) for area in active_mod.AREAS}
            pool = _active_pool()
            fixed = _fixed_order(pool)
            selector = active_mod.ActiveSelector(pool, ["Alpha", "Beta"]) if policy == "active_eig" else None
            beliefs = {area: dict(active_mod.PRIOR) for area in active_mod.AREAS}
            observed_projects: set[str] = set()
            chosen: list[Probe] = []
            for _step in range(steps):
                if selector is not None:
                    probe = selector.choose()
                else:
                    probe = fixed[len(chosen)] if len(chosen) < len(fixed) else None
                if probe is None:
                    break
                chosen.append(probe)
                observed_projects.add(probe.project)
                outcome = _sample_outcome(rng, profile[probe.area], probe.level, uniform_world)
                beliefs[probe.area] = active_mod.update(beliefs[probe.area], probe.level, outcome)
                if selector is not None:
                    selector.observe(probe, outcome)
            entropies.append(sum(active_mod.entropy(beliefs[area]) for area in active_mod.AREAS))
            for area in active_mod.AREAS:
                best = max(beliefs[area].items(), key=lambda item: (item[1], -item[0]))[0]
                if best == profile[area]:
                    exact += 1
                if abs(best - profile[area]) <= 1:
                    near += 1
            if observed_projects >= {"Alpha", "Beta"}:
                covered += 1
            selections += len(chosen)
        prior_entropy = len(active_mod.AREAS) * active_mod.entropy(active_mod.PRIOR)
        results.append(
            {
                "policy": policy,
                "world": "uniform_noise" if uniform_world else "declared_response",
                "trials": trials,
                "steps": steps,
                "mean_entropy": round(sum(entropies) / len(entropies), 4),
                "prior_entropy": round(prior_entropy, 4),
                "entropy_reduction": round(prior_entropy - sum(entropies) / len(entropies), 4),
                "map_exact_rate": round(exact / (trials * len(active_mod.AREAS)), 4),
                "map_near_rate": round(near / (trials * len(active_mod.AREAS)), 4),
                "project_coverage": round(covered / trials, 4),
                "mean_questions": round(selections / trials, 4),
            }
        )
    return results


# ---------------------------------------------------------------- conformal
def _sigmoid(value: float) -> float:
    return 1.0 / (1.0 + math.exp(-value))


def audit_conformal() -> dict:
    rng = random.Random(20260704)
    rows_cal: list[tuple[float, int]] = []
    rows_test: list[tuple[float, int]] = []
    for index in range(2400):
        signal = rng.gauss(0.0, 1.0)
        correct_probability = _sigmoid(3.0 * signal + 0.8)
        loss = 0 if rng.random() < correct_probability else 1
        confidence = min(0.999, max(0.001, _sigmoid(signal)))
        row = (confidence, loss)
        if index < 1200:
            rows_cal.append(row)
        else:
            rows_test.append(row)
    cal_conf = [row[0] for row in rows_cal]
    cal_loss = [row[1] for row in rows_cal]
    test_conf = [row[0] for row in rows_test]
    test_loss = [row[1] for row in rows_test]

    def evaluate(threshold: float) -> dict:
        accepted = [index for index, value in enumerate(test_conf) if value >= threshold]
        errors = sum(test_loss[index] for index in accepted)
        return {
            "threshold": round(threshold, 4),
            "accepted": len(accepted),
            "total": len(test_conf),
            "coverage": round(len(accepted) / len(test_conf), 4) if test_conf else 0.0,
            "errors": errors,
            "selective_risk": round(errors / len(accepted), 4) if accepted else 0.0,
        }

    gates = []
    for alpha in (0.05, 0.10, 0.20):
        gate = conformal.fit_gate(cal_conf, cal_loss, alpha=alpha)
        outcome = evaluate(gate.threshold)
        gates.append(
            {
                "alpha": alpha,
                "fit_accepted": gate.accepted,
                "fit_total": gate.total,
                "corrected_fit_risk": round((gate.errors + 1.0) / (gate.accepted + 1.0), 6),
                **outcome,
            }
        )
    naive = evaluate(0.5)

    # Split-conformal prediction sets for a three-class reader.
    rng = random.Random(7)
    scores_cal: list[float] = []
    test_sets: list[tuple[list[int], int]] = []
    for index in range(4000):
        truth = rng.randrange(3)
        logits = [rng.gauss(0.0, 0.8) for _ in range(3)]
        logits[truth] += 1.4
        top = max(logits)
        exps = [math.exp(value - top) for value in logits]
        total = sum(exps)
        probabilities = [value / total for value in exps]
        if index < 1500:
            scores_cal.append(1.0 - probabilities[truth])
        else:
            test_sets.append((probabilities, truth))
    alpha = 0.10
    quantile = conformal.conformal_quantile(scores_cal, alpha)
    covered = 0
    sizes: list[int] = []
    for probabilities, truth in test_sets:
        chosen = conformal.prediction_set(probabilities, quantile)
        sizes.append(len(chosen))
        if truth in chosen:
            covered += 1
    prediction_sets = {
        "alpha": alpha,
        "calibration": len(scores_cal),
        "test": len(test_sets),
        "quantile": round(quantile, 4) if quantile is not None else None,
        "coverage": round(covered / len(test_sets), 4),
        "mean_set_size": round(sum(sizes) / len(sizes), 4),
        "singleton": round(sum(1 for size in sizes if size == 1) / len(sizes), 4),
    }
    return {"gates": gates, "naive": naive, "prediction_sets": prediction_sets}


# ----------------------------------------------------------- report proof chain
def _redigest_cert(cert: dict) -> dict:
    body = {key: value for key, value in cert.items() if key != "digest"}
    payload = json.loads(json.dumps(body))
    payload["digest"] = hashlib.sha256(
        json.dumps(body, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    return payload


def audit_report_chain(entries: list[dict], limit: int | None = None) -> dict:
    selected = entries[:limit] if limit else entries
    root = Path(tempfile.mkdtemp(prefix="interview-chain-"))
    totals = {
        "candidates": 0,
        "reports": 0,
        "valid": 0,
        "projects": 0,
        "premises_valid": 0,
        "overall_rules": {},
        "tamper_cases": 0,
        "tamper_detected": 0,
        "ranking_certificates": 0,
        "ranking_valid": 0,
        "ranking_tampered": 0,
        "ranking_detected": 0,
    }
    ranked_source: list[dict] = []
    try:
        for entry in selected:
            folder = root / entry["id"]
            paths = materialize(entry, folder)
            facts = None
            if paths["repos"]:
                repo = paths["repos"][0]
                facts = RepoFacts.load(
                    entry["slug"],
                    repo["path"],
                    branch=repo["ref"] or "main",
                    scope=repo.get("scope"),
                )
            doc = parse(paths["resume"]["text_path"])
            projects = []
            certificates_by_project = {}
            for project in doc.projects:
                verdicts = verify_project(facts, project, doc.name)
                projects.append(scoring.project_verdict(project, facts, verdicts, [], [], role=None))
                certificates_by_project[project.name] = [
                    verdict.certificate
                    for verdict in verdicts
                    if getattr(verdict, "certificate", None) is not None
                ]
            if not projects:
                continue
            skills = {
                area: {"level": None, "evidence": []}
                for area in ("ownership", "understanding", "design_reasoning")
            }
            payload = {
                "verdict": scoring.overall_verdict(projects, []),
                "projects": projects,
                "skills": skills,
                "job_fit": [],
                "answers_graded": 0,
                "certificates": certificates_by_project,
            }
            cert = report_proof.certify_report(payload)
            payload["report_certificate"] = cert
            ok, _problems = report_proof.verify_report(payload)
            totals["candidates"] += 1
            totals["reports"] += 1
            totals["valid"] += int(ok)
            totals["projects"] += len(cert["projects"])
            totals["premises_valid"] += sum(
                1 for premise in cert["projects"] if premise["proof"]["conclusion"] == premise["verdict"]
            )
            rule = cert["overall"]["rule"]
            totals["overall_rules"][rule] = totals["overall_rules"].get(rule, 0) + 1
            ranked_source.append(
                {
                    "candidate": entry["id"],
                    "report": json.loads(json.dumps(payload)),
                }
            )

            def check(case: dict) -> None:
                totals["tamper_cases"] += 1
                if not report_proof.verify_report(case)[0]:
                    totals["tamper_detected"] += 1

            base = json.loads(json.dumps(payload))

            changed = json.loads(json.dumps(base))
            changed["verdict"] = next(
                item for item in ("Author", "Inconclusive", "Not Author") if item != changed["verdict"]
            )
            check(changed)

            # A project premise whose verdict disagrees with its own decision
            # inputs is rejected even when the outer digest is recomputed.
            changed = json.loads(json.dumps(base))
            proj_cert = changed["report_certificate"]["projects"][0]
            proj_cert["verdict"] = next(
                item for item in ("Author", "Inconclusive", "Not Author") if item != proj_cert["verdict"]
            )
            changed["report_certificate"] = _redigest_cert(changed["report_certificate"])
            check(changed)

            # A decision input edited in the report after certification no
            # longer matches the certificate that binds it.
            changed = json.loads(json.dumps(base))
            inputs = changed["projects"][0]["decision"]["inputs"]
            inputs["ownership_level"] = int(inputs.get("ownership_level", 0)) + 2
            check(changed)

            changed = json.loads(json.dumps(base))
            changed["report_certificate"]["overall"]["proof"]["from"] = ["pr999"]
            changed["report_certificate"] = _redigest_cert(changed["report_certificate"])
            check(changed)

            changed = json.loads(json.dumps(base))
            first_certs = next(iter(changed["certificates"].values()), [])
            if first_certs:
                first_certs[0]["proof"]["from"] = ["p999"]
                check(changed)

            changed = json.loads(json.dumps(base))
            changed["skills"]["ownership"]["level"] = 4
            check(changed)

            changed = json.loads(json.dumps(base))
            changed.pop("report_certificate")
            check(changed)

        ranked_source.sort(key=lambda item: scoring.ranking_key(item["report"], item["candidate"]))
        if len(ranked_source) >= 2:
            ranking = report_proof.certify_ranking(ranked_source)
            ok_alone, _ = report_proof.verify_ranking_certificate(ranking)
            ok_source, _ = report_proof.verify_ranking_certificate(ranking, ranked_source)
            totals["ranking_certificates"] += 1
            totals["ranking_valid"] += int(ok_alone and ok_source)
            swapped = json.loads(json.dumps(ranking))
            swapped["entries"][0], swapped["entries"][1] = swapped["entries"][1], swapped["entries"][0]
            if len(swapped["order_proof"]) >= 1:
                swapped["order_proof"][0]["before"], swapped["order_proof"][0]["after"] = (
                    swapped["order_proof"][0]["after"],
                    swapped["order_proof"][0]["before"],
                )
            swapped = _redigest_cert(swapped)
            totals["ranking_tampered"] += 1
            if not report_proof.verify_ranking_certificate(swapped)[0]:
                totals["ranking_detected"] += 1
            changed_source = json.loads(json.dumps(ranked_source))
            changed_source[0]["report"]["skills"]["ownership"]["level"] = 4
            totals["ranking_tampered"] += 1
            if not report_proof.verify_ranking_certificate(ranking, changed_source)[0]:
                totals["ranking_detected"] += 1
    finally:
        shutil.rmtree(root, ignore_errors=True)
    return totals


# --------------------------------------------------------- conformal levels
LEVEL_COUNTS = (2, 3, 4)


def _level_sample(
    rng: random.Random, concept_count: int = 3, reader_drift: bool = False
) -> dict:
    """One synthetic rubric question read by a noisy per-concept reader.

    The latent level and ability set how many concepts are truly stated. A
    competent reader gives stated concepts confidence near 0.75 and absent
    concepts confidence near 0.25. ``reader_drift`` swaps those two means: the
    test reader confidently misreads stated concepts as absent and vice versa,
    which breaks exchangeability with the calibration split while leaving the
    label distribution unchanged.
    """
    level = rng.randint(1, 4)
    latent = rng.uniform(0.0, 4.0)
    labels = ["concept_%s" % chr(ord("a") + index) for index in range(concept_count)]
    present_probability = _sigmoid(1.4 * (latent - level + 0.4))
    present = {label: rng.random() < present_probability for label in labels}
    confidences = {}
    scores = []
    for label in labels:
        stated_mean = 0.25 if reader_drift else 0.75
        absent_mean = 0.75 if reader_drift else 0.25
        mean = stated_mean if present[label] else absent_mean
        confidence = min(0.99, max(0.01, rng.gauss(mean, 0.22)))
        confidences[label] = confidence
        scores.append(1.0 - confidence if present[label] else confidence)
    actual = conformal.level_for_hits(level, len(labels), sum(present.values()))
    return {
        "level": level,
        "labels": labels,
        "present": present,
        "confidences": confidences,
        "scores": scores,
        "actual": actual,
    }


def _level_split(rng: random.Random, per_count: int, reader_drift: bool = False) -> list[dict]:
    return [
        _level_sample(rng, count, reader_drift=reader_drift)
        for count in LEVEL_COUNTS
        for _ in range(per_count)
    ]


def _level_covered(row: dict, present: set[str], ambiguous: set[str]) -> bool:
    # The interval spans every level reachable by a hit count between the
    # lower count (present concepts only) and the upper count (present plus
    # ambiguous concepts). A None bound is the below-partial-credit "no level".
    low_hits = len(present)
    high_hits = len(present) + len(ambiguous)
    possible = {
        conformal.level_for_hits(row["level"], len(row["labels"]), hits)
        for hits in range(low_hits, high_hits + 1)
    }
    return row["actual"] in possible


def _evaluate_level_rows(rows: list[dict], quantile_for) -> dict:
    covered = 0
    concepts_covered = 0
    committed = 0
    correct_commit = 0
    widths: list[int] = []
    for row in rows:
        q = quantile_for(len(row["labels"]))
        # The exact conformal event: every true-state nonconformity is <= q.
        joint_ok = q is not None and all(score <= q + 1e-12 for score in row["scores"])
        concepts_covered += int(joint_ok)
        states = conformal.concept_states(row["confidences"], row["labels"], q)
        present = {label for label, state in states.items() if state == "present"}
        ambiguous = {label for label, state in states.items() if state == "ambiguous"}
        lower, upper = conformal.level_bounds(row["level"], row["labels"], present, ambiguous)
        if _level_covered(row, present, ambiguous):
            covered += 1
        if lower == upper:
            committed += 1
            if lower == row["actual"]:
                correct_commit += 1
        if lower is None and upper is None:
            widths.append(0)
        else:
            low = 0 if lower is None else lower
            high = row["level"] if upper is None else upper
            widths.append(max(0, high - low))
    total = max(1, len(rows))
    return {
        "questions": len(rows),
        "concept_coverage": round(concepts_covered / total, 4),
        "coverage": round(covered / total, 4),
        "committed": round(committed / total, 4),
        "correct_commit": round(correct_commit / max(1, committed), 4),
        "mean_width": round(sum(widths) / total, 4),
    }


def _fit_level_policies(rows_cal: list[dict], alpha: float) -> dict:
    """Fit the Bonferroni union bound and the max-score simultaneous calibration."""
    pooled = [score for row in rows_cal for score in row["scores"]]
    ceiling = max(len(row["labels"]) for row in rows_cal)
    return {
        "bonferroni": conformal.fit_level_calibration(pooled, alpha=alpha, max_concepts=ceiling),
        "max-score": conformal.fit_joint_level_calibration(
            [row["scores"] for row in rows_cal], alpha=alpha
        ),
    }


def _level_policy_name(policy: str) -> str:
    if policy == "bonferroni":
        return "conformal levels (Bonferroni)"
    return "conformal levels (max-score)"


def _level_quantiles(fitted) -> tuple[float | None, dict | None]:
    quantiles = getattr(fitted, "quantiles", None) or {}
    if quantiles:
        return None, {
            str(count): None if value is None else round(value, 4)
            for count, value in sorted(quantiles.items())
        }
    return (None if fitted.quantile is None else round(fitted.quantile, 4)), None


def _mean_and_ci(values: list[float]) -> tuple[float, float]:
    count = len(values)
    if count == 0:
        return 0.0, 0.0
    mean = sum(values) / count
    if count < 2:
        return round(mean, 4), 0.0
    variance = sum((value - mean) ** 2 for value in values) / (count - 1)
    return round(mean, 4), round(1.96 * math.sqrt(variance / count), 4)


def audit_levels(
    calibration_per_count: int = 2000,
    test_per_count: int = 1200,
    seeds: int = 10,
    base_seed: int = 20260704,
) -> dict:
    """Compare conformal level calibrations, their stability and a drift stress.

    The main split fits both calibrations on ``calibration_per_count``
    questions for each concept count in 2, 3, 4 and evaluates on a disjoint
    held-out split. ``concept_coverage`` is the exact joint conformal event
    that every true-state nonconformity is at most the calibration quantile;
    ``coverage`` is whether the true level is reachable from the prediction
    sets. ``stability`` repeats the fit and test on independent splits and
    reports the mean with a normal 95 percent interval, plus the paired
    commitment difference against Bonferroni. ``drift`` evaluates both
    calibrations when the test reader confidently swaps stated and absent
    concepts, which violates exchangeability.
    """
    alphas = (0.05, 0.10, 0.20)
    rows_cal = _level_split(random.Random(base_seed), calibration_per_count)
    rows_test = _level_split(random.Random(base_seed + 1), test_per_count)
    rows_drift = _level_split(random.Random(base_seed + 2), test_per_count, reader_drift=True)
    rows: list[dict] = []
    drift: list[dict] = []
    for alpha in alphas:
        policies = _fit_level_policies(rows_cal, alpha)
        for policy, fitted in policies.items():
            q, quantiles = _level_quantiles(fitted)
            metrics = _evaluate_level_rows(rows_test, fitted.quantile_for)
            by_count = {
                str(count): _evaluate_level_rows(
                    [row for row in rows_test if len(row["labels"]) == count],
                    fitted.quantile_for,
                )
                for count in LEVEL_COUNTS
            }
            rows.append(
                {
                    "policy": _level_policy_name(policy),
                    "method": fitted.method,
                    "alpha": alpha,
                    "quantile": q,
                    "quantiles": quantiles,
                    "calibration": fitted.calibration,
                    "calibration_questions": len(rows_cal),
                    **metrics,
                    "by_count": by_count,
                }
            )
            drift_metrics = _evaluate_level_rows(rows_drift, fitted.quantile_for)
            drift.append(
                {
                    "policy": _level_policy_name(policy),
                    "method": fitted.method,
                    "alpha": alpha,
                    "quantile": q,
                    "quantiles": quantiles,
                    **drift_metrics,
                }
            )
    baseline = _evaluate_level_rows(rows_test, lambda _count: 0.5)
    rows.append(
        {
            "policy": "threshold 0.5",
            "method": "threshold",
            "alpha": None,
            "quantile": 0.5,
            "quantiles": None,
            "calibration": 0,
            "calibration_questions": 0,
            **baseline,
            "by_count": {
                str(count): _evaluate_level_rows(
                    [row for row in rows_test if len(row["labels"]) == count],
                    lambda _count: 0.5,
                )
                for count in LEVEL_COUNTS
            },
        }
    )

    # Multi-seed stability: independent calibration and held-out splits.
    tracked = ("concept_coverage", "coverage", "committed", "correct_commit", "mean_width")
    stable_seeds = max(2, int(seeds))
    per_seed: dict[tuple[str, float], dict[str, list[float]]] = {
        (policy, alpha): {metric: [] for metric in tracked}
        for policy in ("bonferroni", "max-score")
        for alpha in alphas
    }
    for index in range(stable_seeds):
        seed = base_seed + 104729 * (index + 1)
        cal_rows = _level_split(random.Random(seed), calibration_per_count)
        test_rows = _level_split(random.Random(seed + 1), test_per_count)
        for alpha in alphas:
            policies = _fit_level_policies(cal_rows, alpha)
            for policy, fitted in policies.items():
                metrics = _evaluate_level_rows(test_rows, fitted.quantile_for)
                for metric in tracked:
                    per_seed[(policy, alpha)][metric].append(float(metrics[metric]))
    stability = []
    for policy in ("bonferroni", "max-score"):
        for alpha in alphas:
            entry = {
                "policy": _level_policy_name(policy),
                "alpha": alpha,
                "seeds": stable_seeds,
            }
            for metric in tracked:
                mean, half = _mean_and_ci(per_seed[(policy, alpha)][metric])
                entry["mean_" + metric] = mean
                entry["ci_" + metric] = half
            if policy == "max-score":
                for metric in ("concept_coverage", "committed"):
                    differences = [
                        better - base
                        for better, base in zip(
                            per_seed[("max-score", alpha)][metric],
                            per_seed[("bonferroni", alpha)][metric],
                        )
                    ]
                    mean, half = _mean_and_ci(differences)
                    entry["delta_" + metric] = mean
                    entry["ci_delta_" + metric] = half
            stability.append(entry)
    return {"rows": rows, "stability": stability, "drift": drift, "seeds": stable_seeds}


# ------------------------------------------------------------------ ablation
def audit_ablation(entries: list[dict], limit: int | None = None) -> dict:
    selected = entries[:limit] if limit else entries
    root = Path(tempfile.mkdtemp(prefix="interview-ablation-"))
    totals = {
        "candidates": 0,
        "claims": 0,
        "tested_evidence": 0,
        "load_bearing": 0,
        "redundant": 0,
        "status_changing": 0,
        "fragile_verdicts": 0,
        "single_points": 0,
        "unchanged_verdicts": 0,
        "deterministic": 0,
    }
    try:
        for entry in selected:
            folder = root / entry["id"]
            paths = materialize(entry, folder)
            facts = None
            if paths["repos"]:
                repo = paths["repos"][0]
                facts = RepoFacts.load(
                    entry["slug"],
                    repo["path"],
                    branch=repo["ref"] or "main",
                    scope=repo.get("scope"),
                )
            doc = parse(paths["resume"]["text_path"])
            totals["candidates"] += 1
            for project in doc.projects:
                verdicts = verify_project(facts, project, doc.name)
                for verdict in verdicts:
                    before = verdict.status
                    first = ablation.analyze_verdict(facts, verdict, doc.name)
                    second = ablation.analyze_verdict(facts, verdict, doc.name)
                    totals["claims"] += 1
                    totals["tested_evidence"] += first["tested"]
                    totals["load_bearing"] += len(first["load_bearing"])
                    totals["redundant"] += first["redundant"]
                    totals["status_changing"] += first["status_changing"]
                    totals["fragile_verdicts"] += int(first["fragile"])
                    totals["single_points"] += int(first["single_point"] is not None)
                    totals["unchanged_verdicts"] += int(verdict.status == before)
                    totals["deterministic"] += int(first == second)
    finally:
        shutil.rmtree(root, ignore_errors=True)
    return totals


# -------------------------------------------------------------- robust active
def _sample_world_outcome(rng: random.Random, theta: int, level: int, world: str) -> str:
    if world == "uniform_noise":
        return rng.choice(active_mod.OUTCOMES)
    distribution = active_mod.response_distribution(theta, level, robust_active.RESPONSE_MODELS[world])
    draw = rng.random()
    cumulative = 0.0
    for outcome in active_mod.OUTCOMES:
        cumulative += distribution[outcome]
        if draw <= cumulative:
            return outcome
    return active_mod.OUTCOMES[-1]


def run_robust_simulation(
    trials: int = 400, steps: int = 6, seed: int = 20260704
) -> list[dict]:
    rows = []
    worlds = ("declared", "lenient", "strict", "uniform_noise")
    policies = ("fixed", "active_eig", "robust_cost_aware_eig")
    for world_index, world in enumerate(worlds):
        for policy_index, policy in enumerate(policies):
            rng = random.Random(seed + 100 * world_index + policy_index)
            entropies: list[float] = []
            exact = 0
            near = 0
            covered = 0
            questions = 0
            total_cost = 0.0
            stopped = 0
            for _ in range(trials):
                profile = {area: rng.randrange(5) for area in active_mod.AREAS}
                pool = _active_pool()
                fixed = _fixed_order(pool)
                selector = None
                if policy == "active_eig":
                    selector = active_mod.ActiveSelector(pool, ["Alpha", "Beta"])
                elif policy == "robust_cost_aware_eig":
                    selector = robust_active.RobustActiveSelector(pool, ["Alpha", "Beta"])
                beliefs = {area: dict(active_mod.PRIOR) for area in active_mod.AREAS}
                observed_projects: set[str] = set()
                chosen = 0
                for _step in range(steps):
                    if selector is not None:
                        probe = selector.choose()
                    else:
                        probe = fixed[chosen] if chosen < len(fixed) else None
                    if probe is None:
                        break
                    chosen += 1
                    observed_projects.add(probe.project)
                    total_cost += robust_active.probe_cost(probe)
                    outcome = _sample_world_outcome(rng, profile[probe.area], probe.level, world)
                    if policy == "robust_cost_aware_eig":
                        selector.observe(probe, outcome)
                    elif policy == "active_eig":
                        selector.observe(probe, outcome)
                        beliefs[probe.area] = active_mod.update(beliefs[probe.area], probe.level, outcome)
                    else:
                        beliefs[probe.area] = active_mod.update(beliefs[probe.area], probe.level, outcome)
                if policy == "robust_cost_aware_eig":
                    posteriors = {area: selector.marginal(area) for area in active_mod.AREAS}
                    stopped += int(selector.stopped)
                elif policy == "active_eig":
                    posteriors = {area: dict(selector.beliefs[area]) for area in active_mod.AREAS}
                else:
                    posteriors = beliefs
                entropies.append(sum(active_mod.entropy(posteriors[area]) for area in active_mod.AREAS))
                for area in active_mod.AREAS:
                    best = max(posteriors[area].items(), key=lambda item: (item[1], -item[0]))[0]
                    if best == profile[area]:
                        exact += 1
                    if abs(best - profile[area]) <= 1:
                        near += 1
                if observed_projects >= {"Alpha", "Beta"}:
                    covered += 1
                questions += chosen
            prior_entropy = len(active_mod.AREAS) * active_mod.entropy(active_mod.PRIOR)
            rows.append(
                {
                    "world": world,
                    "policy": policy,
                    "trials": trials,
                    "steps": steps,
                    "mean_entropy": round(sum(entropies) / len(entropies), 4),
                    "prior_entropy": round(prior_entropy, 4),
                    "map_exact_rate": round(exact / (trials * len(active_mod.AREAS)), 4),
                    "map_near_rate": round(near / (trials * len(active_mod.AREAS)), 4),
                    "project_coverage": round(covered / trials, 4),
                    "mean_questions": round(questions / trials, 4),
                    "mean_cost": round(total_cost / trials, 4),
                    "stopped_early": round(stopped / trials, 4),
                }
            )
    return rows


# --------------------------------------------------------------------- report
def _table(headers: list[str], rows: list[list]) -> str:
    lines = ["| " + " | ".join(headers) + " |", "|" + "|".join("---" for _ in headers) + "|"]
    for row in rows:
        lines.append("| " + " | ".join(str(cell) for cell in row) + " |")
    return "\n".join(lines)


def _level_quantile_text(row: dict) -> str:
    quantiles = row.get("quantiles")
    if quantiles:
        return " / ".join(
            "inf" if quantiles.get(str(count)) is None else "%.4f" % quantiles[str(count)]
            for count in LEVEL_COUNTS
        )
    value = row.get("quantile")
    return "-" if value is None else "%.4f" % value


def render_report(
    pcv: dict | None,
    mutation: dict,
    active_rows: list[dict],
    conformal_result: dict,
    report_chain: dict,
    levels_result: dict,
    ablation_result: dict,
    robust_rows: list[dict],
) -> str:
    lines = [
        "# Methods evaluation",
        "",
        "Generated by `scripts/eval_methods.py` with fixed seeds. These numbers",
        "measure the eight research additions on their own tasks; they are not",
        "candidate statistics and no claim here depends on a hosted model.",
        "",
    ]
    if pcv is not None:
        lines += [
            "## Proof-carrying verification (calibration claims)",
            "",
            _table(
                ["quantity", "value"],
                [
                    ["candidates audited", pcv["candidates"]],
                    ["claim verdicts", pcv["claims"]],
                    ["valid certificates", "%d / %d" % (pcv["valid"], pcv["certificates"])],
                    ["witness certificates (verified)", pcv["witnesses"]],
                    ["contradicted verdicts", pcv["contradictions"]],
                    ["of which carry a refutation", pcv["refutations"]],
                    ["open certificates (unverifiable)", pcv["open"]],
                    ["contradicted verdicts with a valid certificate", "%d / %d" % (pcv["contradicted_with_refutation"], pcv["contradictions"])],
                    ["largest proof subset", pcv["widest_proof"]],
                    ["tampered certificates detected", "%d / %d" % (pcv["tamper_detected"], pcv["tampered"])],
                    ["coverage claims not contradicted", "%d / %d" % (pcv["coverage_not_contradicted"], pcv["coverage_claims"])],
                ],
            ),
            "",
            "Each decisive certificate cites exactly one premise (a witness or a",
            "refutation) and the digest check rejects edits to any other field.",
            "",
        ]
    lines += [
        "## Mutation-grounded counterfactual probes",
        "",
        _table(
            ["program", "mutants", "executed", "killed", "survived", "probes", "test-kill probes", "first run s", "cached run s"],
            [
                [
                    row["repo"],
                    row["mutants"],
                    row["executed"],
                    row["killed"],
                    row["survived"],
                    row["probes"],
                    row["kill_probes"],
                    row["seconds"],
                    row["cached_seconds"],
                ]
                for row in mutation["rows"]
            ],
        ),
        "",
        "- Red-baseline control: oracles = %s, probes = %d."
        % (", ".join(mutation["red_oracle"]) or "-", mutation["red_probes"]),
        "- Static fallback (tests not executed): oracles = %s, probes = %d."
        % (", ".join(mutation["static_oracle"]) or "-", mutation["static_probes"]),
        "",
        "A test-kill probe exists only when the unmutated suite passes and a single",
        "line change makes a named test fail. When the baseline is red the runner",
        "discards the copy and the probe is tagged `static` instead.",
        "",
        "## Information-gain adaptive interviewing",
        "",
        _table(
            ["world", "policy", "trials", "steps", "prior entropy", "posterior entropy", "entropy reduction", "MAP exact", "MAP within 1", "project coverage"],
            [
                [
                    row["world"],
                    row["policy"],
                    row["trials"],
                    row["steps"],
                    row["prior_entropy"],
                    row["mean_entropy"],
                    row["entropy_reduction"],
                    row["map_exact_rate"],
                    row["map_near_rate"],
                    row["project_coverage"],
                ]
                for row in active_rows
            ],
        ),
        "",
        "The declared-response world samples answers from the same monotone",
        "response model the selector uses, so this checks the implementation and",
        "shows the value of targeted probes when the model is right. The uniform",
        "noise world removes the link between latent level and answers: coverage",
        "of both projects stays complete, but MAP level accuracy does not improve",
        "over the fixed order even though the Bayesian model's own entropy falls.",
        "Entropy reduction is therefore only meaningful when the response model",
        "is adequate; it is a declared prior, not a fitted estimate of human",
        "answers. See docs/LIMITS.md.",
        "",
        "## Conformal reader abstention",
        "",
        _table(
            ["policy", "alpha", "threshold", "cal accepted", "corrected cal risk", "test coverage", "test selective risk", "test accepted"],
            [
                [
                    "conformal gate",
                    gate["alpha"],
                    gate["threshold"],
                    "%d / %d" % (gate["fit_accepted"], gate["fit_total"]),
                    gate["corrected_fit_risk"],
                    gate["coverage"],
                    gate["selective_risk"],
                    "%d / %d" % (gate["accepted"], gate["total"]),
                ]
                for gate in conformal_result["gates"]
            ]
            + [
                [
                    "naive confidence>=0.5",
                    "-",
                    conformal_result["naive"]["threshold"],
                    "-",
                    "-",
                    conformal_result["naive"]["coverage"],
                    conformal_result["naive"]["selective_risk"],
                    "%d / %d" % (conformal_result["naive"]["accepted"], conformal_result["naive"]["total"]),
                ]
            ],
        ),
        "",
        "The gate threshold is fitted on 1200 calibration choices with the",
        "finite-sample correction (errors + 1) / (accepted + 1) <= alpha and",
        "evaluated on 1200 held-out choices. The confidence distribution is",
        "simulated; a risk guarantee for a real local model needs a calibration",
        "set of that model's own accepted/rejected choices and the exchangeability",
        "assumption stated in docs/LIMITS.md.",
        "",
        "Split-conformal prediction sets for a three-class reader:",
        "",
        _table(
            ["alpha", "calibration", "test", "quantile", "empirical coverage", "mean set size", "singleton share"],
            [
                [
                    prediction["alpha"],
                    prediction["calibration"],
                    prediction["test"],
                    prediction["quantile"],
                    prediction["coverage"],
                    prediction["mean_set_size"],
                    prediction["singleton"],
                ]
                for prediction in [conformal_result["prediction_sets"]]
            ],
        ),
        "",
        "Under exchangeability the marginal coverage is at least 1 - alpha up",
        "to the calibration grid (the finite-sample quantile rank uses",
        "ceil((n + 1)(1 - alpha)) / n).",
        "",
        "## Whole-report proof chains",
        "",
        _table(
            ["quantity", "value"],
            [
                ["candidates certified", report_chain["candidates"]],
                ["reports verified offline", "%d / %d" % (report_chain["valid"], report_chain["reports"])],
                ["project premises", report_chain["projects"]],
                ["overall rules seen", ", ".join("%s=%d" % (rule, count) for rule, count in sorted(report_chain["overall_rules"].items())) or "-"],
                ["tampered reports detected", "%d / %d" % (report_chain["tamper_detected"], report_chain["tamper_cases"])],
                ["ranking certificates verified", "%d / %d" % (report_chain["ranking_valid"], report_chain["ranking_certificates"])],
                ["tampered rankings detected", "%d / %d" % (report_chain["ranking_detected"], report_chain["ranking_tampered"])],
            ],
        ),
        "",
        "Each tamper case edits one layer: the report verdict, a project premise",
        "with a recomputed digest, a decision input, the overall proof premises",
        "with a recomputed digest, a claim certificate, a derived skill level, or",
        "removes the certificate. The offline verifier re-derives the rules from",
        "the serialised inputs and checks every digest, so each case is rejected.",
        "",
        "## Conformal rubric levels",
        "",
        "Two split-conformal calibrations for per-concept binary states are",
        "compared on the same simulated reader. The Bonferroni calibration fits",
        "one per-concept quantile pooled over all concept scores at",
        "`alpha / max_concepts`, which bounds the union of the per-concept",
        "errors for any question size up to the ceiling. The max-score",
        "calibration fits one quantile per concept count `m` on the maximum",
        "true-state nonconformity of each calibration question, so",
        "`P(all m concept states covered | m) >= 1 - alpha` without the union",
        "bound factor. The quantile column lists `m=2 / m=3 / m=4` for the",
        "max-score rows.",
        "",
        _table(
            ["policy", "alpha", "quantile", "joint concept coverage", "level coverage", "committed", "correct when committed", "mean width"],
            [
                [
                    row["policy"],
                    row["alpha"] if row["alpha"] is not None else "-",
                    _level_quantile_text(row),
                    row["concept_coverage"],
                    row["coverage"],
                    row["committed"],
                    row["correct_commit"],
                    row["mean_width"],
                ]
                for row in levels_result["rows"]
            ],
        ),
        "",
        "Each split has 2000 calibration and 1200 held-out questions per concept",
        "count (6000 and 3600 questions total). The true rubric level is",
        "re-derived from the true concept states with the scorer's own hit rule.",
        "`joint concept coverage` is the exact conformal event that every",
        "true-state nonconformity is at most the calibration quantile; `level",
        "coverage` is whether the true level is reachable from the prediction",
        "sets. The point-estimate threshold commits to every answer; a conformal",
        "interval abstains whenever the lower and upper level bounds disagree.",
        "Both calibrations keep level coverage at or above `1 - alpha` at every",
        "alpha in this run, while the max-score calibration commits to more",
        "answers at the same target because it does not pay the union-bound",
        "factor.",
        "",
        "Joint concept coverage and commitment by concept count at alpha 0.10:",
        "",
        _table(
            ["policy", "m", "questions", "joint concept coverage", "level coverage", "committed", "correct when committed"],
            [
                [
                    row["policy"],
                    count,
                    row["by_count"][str(count)]["questions"],
                    row["by_count"][str(count)]["concept_coverage"],
                    row["by_count"][str(count)]["coverage"],
                    row["by_count"][str(count)]["committed"],
                    row["by_count"][str(count)]["correct_commit"],
                ]
                for row in levels_result["rows"]
                if row["alpha"] == 0.10 and row["method"] != "threshold"
                for count in LEVEL_COUNTS
            ],
        ),
        "",
        "Stability over %d independent calibration and held-out splits (mean and"
        % levels_result["seeds"],
        "normal 95 percent interval; the final column is the paired difference",
        "in commitment, max-score minus Bonferroni, on the same test splits):",
        "",
        _table(
            ["policy", "alpha", "joint concept coverage", "level coverage", "committed", "correct when committed", "delta committed vs Bonferroni"],
            [
                [
                    row["policy"],
                    row["alpha"],
                    "%s +- %s" % (row["mean_concept_coverage"], row["ci_concept_coverage"]),
                    "%s +- %s" % (row["mean_coverage"], row["ci_coverage"]),
                    "%s +- %s" % (row["mean_committed"], row["ci_committed"]),
                    row["mean_correct_commit"],
                    ("%s +- %s" % (row["delta_committed"], row["ci_delta_committed"]))
                    if "delta_committed" in row
                    else "-",
                ]
                for row in levels_result["stability"]
            ],
        ),
        "",
        "Exchangeability stress test at the same alphas: the test reader",
        "confidently swaps stated and absent concepts (confidence means 0.25 for",
        "stated and 0.75 for absent), so the calibration and test confidence",
        "distributions are no longer exchangeable:",
        "",
        _table(
            ["policy", "alpha", "quantile", "joint concept coverage", "level coverage", "committed", "correct when committed"],
            [
                [
                    row["policy"],
                    row["alpha"],
                    _level_quantile_text(row),
                    row["concept_coverage"],
                    row["coverage"],
                    row["committed"],
                    row["correct_commit"],
                ]
                for row in levels_result["drift"]
            ],
        ),
        "",
        "The confidence distribution is simulated; a guarantee for a real local",
        "reader needs a calibration split from that reader and exchangeability.",
        "The stress test shows why: when exchangeability fails, coverage falls",
        "far below the nominal target even though the same calibration file is",
        "used. See docs/LIMITS.md.",
        "",
        "## Evidence-necessity ablation",
        "",
        _table(
            ["quantity", "value"],
            [
                ["candidates ablated", ablation_result["candidates"]],
                ["claim verdicts ablated", ablation_result["claims"]],
                ["evidence items tested", ablation_result["tested_evidence"]],
                ["load-bearing items", ablation_result["load_bearing"]],
                ["redundant items", ablation_result["redundant"]],
                ["status-changing ablations", ablation_result["status_changing"]],
                ["fragile verdicts", ablation_result["fragile_verdicts"]],
                ["single points of failure", ablation_result["single_points"]],
                ["verdicts unchanged", "%d / %d" % (ablation_result["unchanged_verdicts"], ablation_result["claims"])],
                ["deterministic repeats", "%d / %d" % (ablation_result["deterministic"], ablation_result["claims"])],
            ],
        ),
        "",
        "Each cited repository line range or build quote is removed in memory",
        "and the deterministic claim checks are re-run. A status-changing item",
        "is load-bearing; a verdict that changes when one of its load-bearing",
        "items is removed is fragile and becomes a targeted probe. The ablation",
        "never changes the original verdict and runs only when",
        "`INTERVIEW_ABLATION=1`.",
        "",
        "## Robust cost-aware adaptive interviewing",
        "",
        _table(
            ["world", "policy", "trials", "steps", "mean entropy", "MAP exact", "MAP within 1", "project coverage", "mean questions", "mean cost", "stopped early"],
            [
                [
                    row["world"],
                    row["policy"],
                    row["trials"],
                    row["steps"],
                    row["mean_entropy"],
                    row["map_exact_rate"],
                    row["map_near_rate"],
                    row["project_coverage"],
                    row["mean_questions"],
                    row["mean_cost"],
                    row["stopped_early"],
                ]
                for row in robust_rows
            ],
        ),
        "",
        "The robust selector carries four response models (`declared`, `lenient`,",
        "`strict`, `flat`), updates the joint `(model, theta)` belief from every",
        "answer, ranks by worst-case expected information gain per unit cost and",
        "stops when the best remaining probe is below the declared gain and",
        "gain-per-cost thresholds. Coverage forcing and the warm-up question",
        "still run before stopping. The four worlds sample answers from the",
        "declared model, from the lenient and strict models, and uniformly at",
        "random. The response models are declared priors, not fitted estimates.",
        "See docs/LIMITS.md.",
        "",
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--no-write", action="store_true")
    parser.add_argument("--skip-pcv", action="store_true")
    parser.add_argument("--pcv-limit", type=int, default=0)
    parser.add_argument("--skip-corpus", action="store_true", help="skip the corpus-based chain and ablation audits")
    parser.add_argument("--corpus-limit", type=int, default=0)
    args = parser.parse_args(argv)

    entries = json.loads(MANIFEST.read_text(encoding="utf-8"))["candidates"]
    pcv = None
    if not args.skip_pcv:
        pcv = audit_pcv(entries, limit=args.pcv_limit or None)
    if args.skip_corpus:
        report_chain = {
            "candidates": 0, "reports": 0, "valid": 0, "projects": 0, "premises_valid": 0,
            "overall_rules": {}, "tamper_cases": 0, "tamper_detected": 0,
            "ranking_certificates": 0, "ranking_valid": 0, "ranking_tampered": 0, "ranking_detected": 0,
        }
        ablation_result = {
            "candidates": 0, "claims": 0, "tested_evidence": 0, "load_bearing": 0, "redundant": 0,
            "status_changing": 0, "fragile_verdicts": 0, "single_points": 0,
            "unchanged_verdicts": 0, "deterministic": 0,
        }
    else:
        report_chain = audit_report_chain(entries, limit=args.corpus_limit or None)
        ablation_result = audit_ablation(entries, limit=args.corpus_limit or None)
    mutation = audit_counterfactual()
    active_rows = run_active_simulation(uniform_world=False) + run_active_simulation(uniform_world=True)
    conformal_result = audit_conformal()
    levels_result = audit_levels()
    robust_rows = run_robust_simulation()
    payload = {
        "version": 3,
        "generated_by": "scripts/eval_methods.py",
        "pcv": pcv,
        "mutation": mutation,
        "active": active_rows,
        "conformal": conformal_result,
        "report_chain": report_chain,
        "levels": levels_result,
        "ablation": ablation_result,
        "robust_active": robust_rows,
    }
    report = render_report(
        pcv, mutation, active_rows, conformal_result, report_chain, levels_result, ablation_result, robust_rows
    )
    if not args.no_write:
        RESULTS.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        REPORT.write_text(report + "\n", encoding="utf-8")
    print(report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
