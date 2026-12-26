"""Collect real local-model confidences for labeled rubric questions and report them.

The synthetic calibration audit in ``scripts/eval_methods.py`` exercises the
conformal math. This script exercises the same calibration code against a real
local model through the engine's own ``judge_answer_options`` reader task.

Two steps:

``collect``
    Materialise the construction calibration set, build its real probes, build
    answers with known concept states, call ``llm.judge_answer_options`` with
    the configured model, and write ``calibration/real_levels.json``. Each
    answer states a known subset of the rubric concepts and no other group's
    vocabulary, verified with the deterministic scorer, so the true concept
    states come from construction rather than from the model.

``report``
    Read a collected file and write ``calibration/REAL_LEVELS.md`` plus the
    fitted calibration files for the deployed model. It fits both level
    calibrations and the conformal risk gate on repeated stratified
    calibration/test splits, evaluates held-out coverage, commitments, gate
    acceptance, selective risk and accuracy, and records what the raw reader
    does without conformal abstention.

Usage:

    $env:INTERVIEW_MODEL_CMD = '"C:\\path\\python.exe" "scripts\\model_bridge.py"'
    .venv\\Scripts\\python.exe scripts/run_real_levels.py collect --model ...
    .venv\\Scripts\\python.exe scripts/run_real_levels.py report
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
import re
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from app.engine import conformal, llm, scoring  # noqa: E402
from app.engine.probes import Probe  # noqa: E402

DEFAULT_INPUT = ROOT / "calibration" / "real_levels.json"
DEFAULT_REPORT = ROOT / "calibration" / "REAL_LEVELS.md"
COUNTS = (3, 4, 5, 6)
# Number of labeled answers per unique probe and concept count. The unique
# overlap-free probe pool is small at m=3, so it gets more answer subsets.
VARIANTS = {3: 6, 4: 2, 5: 3, 6: 2}
ANSWER_SEED = 2026
ALPHAS = (0.05, 0.10, 0.20)
FILLERS = (
    "In my project I worked through {terms} and checked the result.",
    "I directly handled {terms} during the implementation.",
    "The approach covers {terms} and nothing else was needed.",
    "Answer: {terms}. That is all I can say about it.",
)
WORD = re.compile(r"[a-z0-9_]+")


def _probe_tokens(text: str) -> set[str]:
    return set(WORD.findall(str(text).lower()))


def _training_probes(limit: int | None = None) -> list[dict]:
    """Build the real probe list without letting the model choose the probes."""
    from build_calibration import materialize

    from app.copilot import Interviewer

    manifest = json.loads((ROOT / "calibration" / "manifest.json").read_text(encoding="utf-8"))
    root = ROOT / "calibration" / "generated"
    root.mkdir(parents=True, exist_ok=True)
    saved_command = os.environ.pop("INTERVIEW_MODEL_CMD", None)
    probes: list[dict] = []
    seen: set[tuple] = set()
    try:
        for entry in manifest["candidates"][:limit]:
            folder = root / entry["id"]
            if not (folder / "job_description.md").exists():
                materialize(entry, root)
            resume = folder / ("resume.md" if entry["format"] == "markdown" else "resume.txt")
            repos = []
            if not entry["non_code"]:
                repos.append(
                    {
                        "name": entry["slug"],
                        "path": str(folder / "repo"),
                        "url": entry["repo_url"],
                        "ref": "master" if entry["shape"] == "master" else "main",
                        "scope": "services/api" if entry["shape"] == "monorepo" else None,
                    }
                )
            builds = []
            if repos:
                ok = entry["build_ok"]
                builds.append(
                    {
                        "repo": entry["slug"],
                        "status": "success" if ok else "failure",
                        "build_command": "compile all sources",
                        "build_exit_code": 0 if ok else 1,
                        "build_log_path": str(folder / "build.log"),
                        "run_command": "run the test suite",
                        "run_exit_code": 0 if ok else 1,
                        "run_output_path": str(folder / "run_output.txt"),
                    }
                )
            interviewer = Interviewer()
            interviewer.start(
                {"text_path": resume, "pdf_path": folder / "resume.pdf"},
                repos,
                {"path": folder / "job_description.md"},
                builds,
                "ai_only",
            )
            for probe in interviewer.queue:
                groups = [list(group) for group in (probe.rubric or ())]
                if len(groups) not in COUNTS:
                    continue
                labels = [str(group[0]) for group in groups if group and isinstance(group[0], str)]
                if len(labels) != len(groups) or len(set(labels)) != len(labels):
                    continue
                vocabulary = [set().union(*(_probe_tokens(word) for word in group)) for group in groups]
                overlap = False
                for left in range(len(vocabulary)):
                    for right in range(left + 1, len(vocabulary)):
                        if vocabulary[left] & vocabulary[right]:
                            overlap = True
                        low, high = labels[left].lower(), labels[right].lower()
                        if low in high or high in low:
                            overlap = True
                if overlap:
                    continue
                key = (probe.question, tuple(tuple(group) for group in groups))
                if key in seen:
                    continue
                seen.add(key)
                probes.append(
                    {
                        "candidate": entry["id"],
                        "split": entry["split"],
                        "project": probe.project,
                        "area": probe.area,
                        "level": probe.level,
                        "question": probe.question,
                        "rubric": groups,
                    }
                )
    finally:
        if saved_command is not None:
            os.environ["INTERVIEW_MODEL_CMD"] = saved_command
    probes.sort(key=lambda row: (len(row["rubric"]), row["candidate"], row["question"], row["rubric"]))
    return probes


def build_labeled_specs(limit: int | None = None) -> list[dict]:
    """Generate answers with known concept states for each real probe."""
    rng = random.Random(ANSWER_SEED)
    rows: list[dict] = []
    for item in _training_probes(limit=limit):
        groups = item["rubric"]
        labels = [group[0] for group in groups]
        count = len(groups)
        target = VARIANTS[count]
        probe = Probe(
            key="real_level",
            area=item["area"],
            level=item["level"],
            project=item["project"],
            question=item["question"],
            reason="Real conformal level calibration probe.",
            evidence=(),
            rubric=tuple(tuple(group) for group in groups),
            follow_up=None,
            tags=("real_levels",),
        )
        used_answers: set[str] = set()
        produced = 0
        attempts = 0
        while produced < target and attempts < 400:
            attempts += 1
            # Keep both non-trivial hits and non-trivial misses in the set.
            hits = rng.randint(1, count - 1)
            chosen = tuple(sorted(rng.sample(range(count), hits)))
            expected = [labels[index] for index in chosen]
            terms = " and ".join(expected)
            answer = None
            for filler in rng.sample(FILLERS, len(FILLERS)):
                candidate = filler.format(terms=terms)
                if candidate in used_answers:
                    continue
                _level, _coverage, scored_hits, _specifics, _judged, _missing = scoring._score(
                    probe, candidate, None, item["question"]
                )
                if len(scored_hits) == len(expected) and set(scored_hits) == set(expected):
                    answer = candidate
                    break
            if answer is None:
                continue
            used_answers.add(answer)
            produced += 1
            rows.append(
                {
                    "id": "rl_%04d" % len(rows),
                    **item,
                    "answer": answer,
                    "labels": labels,
                    "true_stated": expected,
                    "hits": len(expected),
                }
            )
    return rows


def _atomic_write(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(payload, indent=1) + "\n", encoding="utf-8")
    os.replace(temporary, path)


def collect(args: argparse.Namespace) -> int:
    config = llm.task_config()
    if not config.enabled:
        print("no model configured; set INTERVIEW_MODEL_CMD first")
        return 2
    specs = build_labeled_specs(limit=args.limit)
    print("labeled specs: %d (%s)" % (len(specs), dict(sorted(Counter(len(row["labels"]) for row in specs).items()))))
    output = Path(args.output)
    if not output.is_absolute():
        output = ROOT / output
    rows: list[dict] = []
    failed = 0
    started = time.monotonic()
    for index, spec in enumerate(specs, 1):
        rubric = tuple(tuple(group) for group in spec["rubric"])
        result = None
        for _attempt in range(2):
            result = llm.judge_answer_options(spec["question"], spec["answer"], rubric, config)
            if result.used:
                break
        if result is None or not result.used:
            failed += 1
            print("row %d failed: %s" % (index, getattr(result, "status", "no result")), flush=True)
            continue
        choices = {
            str(choice["label"]): round(float(choice["confidence"]), 6)
            for choice in result.payload.get("choices", [])
        }
        rows.append({**spec, "choices": choices, "used": True, "status": result.status})
        if index % 10 == 0 or index == len(specs):
            payload = {
                "version": 1,
                "generated_by": "scripts/run_real_levels.py collect",
                "model": args.model,
                "model_quant": args.quant,
                "runner": args.runner,
                "decoding": args.decoding,
                "prompt_task": "judge_answer_options",
                "answer_seed": ANSWER_SEED,
                "requested": len(specs),
                "failed": failed,
                "elapsed_seconds": round(time.monotonic() - started, 1),
                "rows": rows,
            }
            _atomic_write(output, payload)
            elapsed = time.monotonic() - started
            print(
                "collected %d/%d (%d failed, %.0fs)" % (len(rows), len(specs), failed, elapsed),
                flush=True,
            )
    print("wrote %d rows to %s" % (len(rows), output))
    return 0


def _normalise_rows(payload: dict) -> list[dict]:
    rows = payload.get("rows", [])
    normalised = []
    for raw in rows:
        if raw.get("used") is False:
            continue
        labels = list(raw.get("labels") or [group[0] for group in raw.get("rubric", [])])
        if not labels or set(labels) != set(group[0] for group in raw.get("rubric", [])):
            continue
        stated = set(raw.get("true_stated", []))
        if not stated <= set(labels):
            continue
        choices = {str(key): min(1.0, max(0.0, float(value))) for key, value in (raw.get("choices") or {}).items()}
        confidences = {label: choices.get(label, 0.0) for label in labels}
        returned = [label for label in labels if label in choices]
        scores = [(1.0 - confidences[label]) if label in stated else confidences[label] for label in labels]
        level = int(raw["level"])
        actual = conformal.level_for_hits(level, len(labels), len(stated))
        normalised.append(
            {
                "level": level,
                "labels": labels,
                "stated": stated,
                "confidences": confidences,
                "returned": returned,
                "scores": scores,
                "actual": actual,
            }
        )
    return normalised


def _raw_metrics(rows: list[dict]) -> dict:
    concept_correct = 0
    concept_total = 0
    stated_total = 0
    stated_hits = 0
    absent_total = 0
    absent_calls = 0
    exact = 0
    threshold_correct = 0
    confidence_values: Counter = Counter()
    row_max: list[float] = []
    for row in rows:
        row_exact = True
        predicted_hits = 0
        for label in row["labels"]:
            confidence = row["confidences"][label]
            confidence_values[round(confidence, 6)] += 1
            predicted = confidence >= 0.5
            actual = label in row["stated"]
            concept_total += 1
            concept_correct += int(predicted == actual)
            predicted_hits += int(predicted)
            if actual:
                stated_total += 1
                stated_hits += int(predicted)
            else:
                absent_total += 1
                absent_calls += int(predicted)
            row_exact = row_exact and predicted == actual
        exact += int(row_exact)
        threshold_level = conformal.level_for_hits(row["level"], len(row["labels"]), predicted_hits)
        threshold_correct += int(threshold_level == row["actual"])
        row_max.append(max(row["scores"]))
    total = max(1, len(rows))
    return {
        "questions": len(rows),
        "concept_accuracy": round(concept_correct / max(1, concept_total), 4),
        "stated_recall": round(stated_hits / max(1, stated_total), 4),
        "absent_false_positive_rate": round(absent_calls / max(1, absent_total), 4),
        "row_exact_accuracy": round(exact / total, 4),
        "threshold_level_accuracy": round(threshold_correct / total, 4),
        "mean_row_max_nonconformity": round(sum(row_max) / total, 4),
        "confidence_values": {str(value): count for value, count in sorted(confidence_values.items())},
        "concepts": concept_total,
    }


def _level_covered(row: dict, present: set[str], ambiguous: set[str]) -> bool:
    low = len(present)
    high = len(present) + len(ambiguous)
    possible = {
        conformal.level_for_hits(row["level"], len(row["labels"]), hits)
        for hits in range(low, high + 1)
    }
    return row["actual"] in possible


def _evaluate_rows(rows: list[dict], quantile_for) -> dict:
    covered = 0
    concepts_covered = 0
    committed = 0
    correct_commit = 0
    widths: list[int] = []
    for row in rows:
        quantile = quantile_for(len(row["labels"]))
        joint_ok = quantile is not None and all(score <= quantile + 1e-12 for score in row["scores"])
        concepts_covered += int(joint_ok)
        states = conformal.concept_states(row["confidences"], row["labels"], quantile)
        present = {label for label, state in states.items() if state == "present"}
        ambiguous = {label for label, state in states.items() if state == "ambiguous"}
        lower, upper = conformal.level_bounds(row["level"], row["labels"], present, ambiguous)
        covered += int(_level_covered(row, present, ambiguous))
        if lower == upper:
            committed += 1
            correct_commit += int(lower == row["actual"])
        if lower is None and upper is None:
            widths.append(0)
        else:
            low = 0 if lower is None else lower
            high = row["level"] if upper is None else upper
            widths.append(max(0, high - low))
    total = max(1, len(rows))
    return {
        "questions": len(rows),
        "concept_coverage": concepts_covered / total,
        "coverage": covered / total,
        "committed": committed / total,
        "correct_commit": (correct_commit / committed) if committed else None,
        "mean_width": sum(widths) / total,
    }


def _fit_policies(rows: list[dict], alpha: float) -> dict:
    pooled = [score for row in rows for score in row["scores"]]
    ceiling = max(len(row["labels"]) for row in rows)
    return {
        "bonferroni": conformal.fit_level_calibration(pooled, alpha=alpha, max_concepts=ceiling),
        "max-score": conformal.fit_joint_level_calibration(
            [row["scores"] for row in rows], alpha=alpha
        ),
    }


def _fit_gate(rows: list[dict], alpha: float) -> conformal.ConformalGate:
    confidences: list[float] = []
    losses: list[int] = []
    for row in rows:
        for label in row["returned"]:
            confidences.append(row["confidences"][label])
            losses.append(int(label not in row["stated"]))
    return conformal.fit_gate(confidences, losses, alpha=alpha)


def _gate_metrics(rows: list[dict], gate) -> dict:
    returned = 0
    accepted = 0
    errors = 0
    stated_total = 0
    stated_covered = 0
    fallback_rows = 0
    for row in rows:
        stated_total += len(row["stated"])
        row_accepted = 0
        for label in row["returned"]:
            returned += 1
            confidence = row["confidences"][label]
            if gate is not None and not gate.accept(confidence):
                continue
            accepted += 1
            row_accepted += 1
            correct = label in row["stated"]
            errors += int(not correct)
            stated_covered += int(correct)
        fallback_rows += int(row_accepted == 0)
    total = max(1, len(rows))
    return {
        "questions": len(rows),
        "returned_choices": returned,
        "accepted_choices": accepted,
        "accepted_rate": accepted / returned if returned else 0.0,
        "fallback_rows": fallback_rows / total,
        "selective_risk": (errors / accepted) if accepted else None,
        "stated_coverage": stated_covered / stated_total if stated_total else 0.0,
    }


def _split_rows(rows: list[dict], rng: random.Random, fraction: float = 0.6) -> tuple[list[dict], list[dict]]:
    by_count: dict[int, list[dict]] = defaultdict(list)
    for row in rows:
        by_count[len(row["labels"])].append(row)
    calibration: list[dict] = []
    test: list[dict] = []
    for count in sorted(by_count):
        items = list(by_count[count])
        rng.shuffle(items)
        take = min(len(items) - 1, max(1, int(round(len(items) * fraction))))
        calibration.extend(items[:take])
        test.extend(items[take:])
    return calibration, test


def _mean_range(values: list[float]) -> tuple[float, float, float]:
    if not values:
        return 0.0, 0.0, 0.0
    return sum(values) / len(values), min(values), max(values)


def _range_text(finite: list[float]) -> str:
    low, high = min(finite), max(finite)
    if abs(high - low) < 1e-9:
        return "%.4f" % low
    return "%.4f to %.4f" % (low, high)


def _quantile_text(values: list[float | None]) -> str:
    finite = [value for value in values if value is not None]
    if len(finite) != len(values) or not finite:
        return "none" if not finite else "partial"
    return _range_text(finite)


def _count_quantile_text(by_count: dict[int, list[float | None]]) -> str:
    parts = []
    for count in sorted(by_count):
        values = by_count[count]
        finite = [value for value in values if value is not None]
        if len(finite) != len(values) or not finite:
            parts.append("m=%d:%s" % (count, "none" if not finite else "partial"))
        else:
            parts.append("m=%d:%s" % (count, _range_text(finite)))
    return ", ".join(parts)


def evaluate_real(payload: dict, splits: int = 20, seed: int = 2026) -> dict:
    rows = _normalise_rows(payload)
    if not rows:
        raise ValueError("the collected file has no usable rows")
    raw = _raw_metrics(rows)
    counts = Counter(len(row["labels"]) for row in rows)
    hits = Counter((len(row["labels"]), len(row["stated"])) for row in rows)
    results: dict[str, dict] = {}
    quantiles: dict[str, list] = {}
    count_quantiles: dict[str, dict[int, list]] = {}
    for alpha in ALPHAS:
        for policy in ("bonferroni", "max-score"):
            key = "%s@%.2f" % (policy, alpha)
            results[key] = {
                "policy": policy,
                "alpha": alpha,
                "concept_coverage": [],
                "coverage": [],
                "committed": [],
                "correct_commit": [],
                "mean_width": [],
            }
            quantiles[key] = []
            count_quantiles[key] = {count: [] for count in COUNTS}
    gate_runs: dict[str, dict] = {
        "raw": {
            "policy": "raw reader",
            "alpha": None,
            "thresholds": [],
            **{metric: [] for metric in ("accepted_rate", "fallback_rows", "selective_risk", "stated_coverage")},
        }
    }
    for alpha in ALPHAS:
        gate_runs["gate@%.2f" % alpha] = {
            "policy": "conformal gate",
            "alpha": alpha,
            "thresholds": [],
            **{metric: [] for metric in ("accepted_rate", "fallback_rows", "selective_risk", "stated_coverage")},
        }
    rng = random.Random(seed)
    for _ in range(splits):
        calibration, test = _split_rows(rows, rng)
        raw_metrics = _gate_metrics(test, None)
        raw_entry = gate_runs["raw"]
        for metric in ("accepted_rate", "fallback_rows", "selective_risk", "stated_coverage"):
            if raw_metrics[metric] is not None:
                raw_entry[metric].append(raw_metrics[metric])
        for alpha in ALPHAS:
            gate = _fit_gate(calibration, alpha)
            gate_entry = gate_runs["gate@%.2f" % alpha]
            gate_entry["thresholds"].append(gate.threshold)
            gate_metrics = _gate_metrics(test, gate)
            for metric in ("accepted_rate", "fallback_rows", "selective_risk", "stated_coverage"):
                if gate_metrics[metric] is not None:
                    gate_entry[metric].append(gate_metrics[metric])
            policies = _fit_policies(calibration, alpha)
            for policy, fitted in policies.items():
                key = "%s@%.2f" % (policy, alpha)
                entry = results[key]
                if policy == "bonferroni":
                    quantiles[key].append(fitted.quantile)
                else:
                    for count in COUNTS:
                        count_quantiles[key][count].append(fitted.quantile_for(count))
                metrics = _evaluate_rows(test, fitted.quantile_for)
                for metric in ("concept_coverage", "coverage", "committed", "mean_width"):
                    entry[metric].append(metrics[metric])
                if metrics["correct_commit"] is not None:
                    entry["correct_commit"].append(metrics["correct_commit"])
    table = {}
    for key, entry in results.items():
        row = {
            "policy": entry["policy"],
            "alpha": entry["alpha"],
            "splits": splits,
            "quantile": (
                _quantile_text(quantiles[key])
                if entry["policy"] == "bonferroni"
                else _count_quantile_text(count_quantiles[key])
            ),
        }
        for metric in ("concept_coverage", "coverage", "committed", "mean_width"):
            mean, low, high = _mean_range(entry[metric])
            row[metric] = round(mean, 4)
            row[metric + "_range"] = [round(low, 4), round(high, 4)]
        correct = entry["correct_commit"]
        row["correct_commit"] = round(sum(correct) / len(correct), 4) if correct else None
        row["splits_with_commitment"] = len(correct)
        table[key] = row
    gate_table = {}
    for key, entry in gate_runs.items():
        row = {"policy": entry["policy"], "alpha": entry["alpha"]}
        if entry["thresholds"]:
            thresholds = entry["thresholds"]
            low, high = min(thresholds), max(thresholds)
            row["threshold"] = "%.4f" % low if abs(high - low) < 1e-9 else "%.4f to %.4f" % (low, high)
        else:
            row["threshold"] = "-"
        for metric in ("accepted_rate", "fallback_rows", "selective_risk", "stated_coverage"):
            mean, low, high = _mean_range(entry[metric])
            row[metric] = round(mean, 4) if entry[metric] else None
            row[metric + "_range"] = [round(low, 4), round(high, 4)]
        gate_table[key] = row
    deployed = {}
    for policy, fitted in _fit_policies(rows, 0.10).items():
        evaluated = _evaluate_rows(rows, fitted.quantile_for)
        deployed[policy] = {
            "method": fitted.method,
            "alpha": 0.10,
            "calibration": fitted.calibration,
            "quantile": fitted.quantile,
            "quantiles": {str(k): v for k, v in sorted((fitted.quantiles or {}).items())},
            "resubstitution": evaluated,
            "fitted": fitted,
        }
    gates = {}
    for alpha in ALPHAS:
        fitted_gate = _fit_gate(rows, alpha)
        gates["gate@%.2f" % alpha] = {
            "alpha": alpha,
            "threshold": fitted_gate.threshold,
            "accepted": fitted_gate.accepted,
            "total": fitted_gate.total,
            "errors": fitted_gate.errors,
            "empirical_risk": fitted_gate.empirical_risk,
            "acceptance": fitted_gate.acceptance,
            "selective_risk": fitted_gate.empirical_risk if fitted_gate.accepted else None,
            "resubstitution": _gate_metrics(rows, fitted_gate),
            "fitted": fitted_gate,
        }
    return {
        "rows": rows,
        "raw": raw,
        "counts": {str(k): counts[k] for k in sorted(counts)},
        "hits": {"%d/%d" % key: value for key, value in sorted(hits.items())},
        "table": table,
        "gate_table": gate_table,
        "deployed": deployed,
        "gates": gates,
    }


def _fmt(value, digits: int = 4) -> str:
    if value is None:
        return "n/a"
    return ("%." + str(digits) + "f") % value


def _fmt_split(value, bounds, digits: int = 4) -> str:
    if value is None:
        return "n/a"
    low, high = bounds
    if abs(high - low) < 0.5 * (10 ** -digits):
        return _fmt(value, digits)
    return "%s (%s to %s)" % (_fmt(value, digits), _fmt(low, digits), _fmt(high, digits))


def render_real_report(payload: dict, evaluated: dict, slug: str, calibrations: dict[str, str]) -> str:
    raw = evaluated["raw"]
    model = payload.get("model", "unknown")
    quant = payload.get("model_quant", "")
    runner = payload.get("runner", "unknown")
    lines = [
        "# Real reader conformal levels",
        "",
        "Generated by `scripts/run_real_levels.py` from `calibration/real_levels.json`.",
        "",
        "## Setup",
        "",
        "| field | value |",
        "| --- | --- |",
        "| model | %s%s |" % (model, (" " + quant) if quant else ""),
        "| runner | %s |" % runner,
        "| reader task | `judge_answer_options` from `app/engine/llm.py` |",
        "| prompt and decoding | engine prompt; %s |"
        % payload.get(
            "decoding",
            "local model decoding, temperature 0, seed 0, JSON schema",
        ),
        "| labeled questions | %d |" % raw["questions"],
        "| concepts per question | %s |" % ", ".join("%s: %d" % (key, value) for key, value in evaluated["counts"].items()),
    ]
    if payload.get("elapsed_seconds") is not None:
        lines.append("| collection wall time | %.1f s |" % float(payload["elapsed_seconds"]))
    lines += [
        "",
        "Each question is a real probe from the construction calibration set",
        "(resume, job description and repository evidence). Answers are scripted",
        "from rubric terms: a chosen subset of concept labels is stated and every",
        "other group's vocabulary is absent. The chosen subset is verified with",
        "the deterministic scorer, so the true concept state comes from",
        "construction. This is still scripted answer text, not human interview",
        "answers, and the calibrated file is specific to this model, prompt,",
        "quantization and input distribution.",
        "",
        "## Raw reader without conformal abstention",
        "",
        "The reader returns one entry per concept it believes the answer states;",
        "an unreturned concept has confidence 0.0. Observed confidence counts:",
        "`%s`."
        % ", ".join("%s x%d" % (key, value) for key, value in raw["confidence_values"].items()),
        "",
        "| metric | value |",
        "| --- | --- |",
        "| concept accuracy at confidence 0.5 | %s |" % _fmt(raw["concept_accuracy"]),
        "| stated concept recall | %s |" % _fmt(raw["stated_recall"]),
        "| false positive rate on absent concepts | %s |" % _fmt(raw["absent_false_positive_rate"]),
        "| questions with every concept correct | %s |" % _fmt(raw["row_exact_accuracy"]),
        "| level accuracy when committing at 0.5 | %s |" % _fmt(raw["threshold_level_accuracy"]),
        "| mean worst nonconformity per question | %s |" % _fmt(raw["mean_row_max_nonconformity"]),
        "",
        "The raw threshold reader commits to every answer. Its level accuracy is",
        "the baseline the conformal calibration must not be confused with: a",
        "calibrated reader is allowed to abstain instead of committing an unsafe",
        "level.",
        "",
        "## Held-out conformal calibration",
        "",
        "Each of %d repeated stratified splits fits both calibrations on 60 percent"
        % next(iter(evaluated["table"].values()))["splits"],
        "of the questions (stratified by concept count) and evaluates on the rest.",
        "`concept coverage` is the exact conformal event that every true-state",
        "nonconformity is at most the applied quantile. `committed` is the fraction",
        "of held-out questions whose lower and upper level bounds agree.",
        "",
        "| policy | alpha | quantile | concept coverage | level coverage | committed | correct when committed | mean width |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for key in sorted(evaluated["table"], key=lambda item: (evaluated["table"][item]["alpha"], item)):
        row = evaluated["table"][key]
        lines.append(
            "| %s | %.2f | %s | %s | %s | %s | %s | %s |"
            % (
                row["policy"],
                row["alpha"],
                row["quantile"],
                _fmt(row["concept_coverage"]),
                _fmt(row["coverage"]),
                _fmt(row["committed"]),
                _fmt(row["correct_commit"]),
                _fmt(row["mean_width"]),
            )
        )
    lines += [
        "",
        "## Conformal risk gate on the same reader",
        "",
        "The gate is fitted on returned choices only: a choice is correct when",
        "its concept is truly stated. `accepted choices` is the fraction of",
        "held-out returned choices whose confidence clears the threshold;",
        "`fallback rows` is the fraction of held-out questions with no accepted",
        "choice, where the engine falls back to deterministic keyword scoring;",
        "`selective risk` is the false-positive rate among accepted choices;",
        "`stated concepts passed` is the fraction of all truly stated concepts",
        "that were returned and accepted. Parentheses give the range across",
        "splits when it differs from the mean.",
        "",
        "| policy | alpha | threshold | accepted choices | fallback rows | selective risk on accepted | stated concepts passed |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    gates = evaluated["gate_table"]
    gate_order = ["raw"] + ["gate@%.2f" % alpha for alpha in ALPHAS]
    for key in gate_order:
        row = gates[key]
        lines.append(
            "| %s | %s | %s | %s | %s | %s | %s |"
            % (
                row["policy"],
                "-" if row["alpha"] is None else "%.2f" % row["alpha"],
                row["threshold"],
                _fmt_split(row["accepted_rate"], row["accepted_rate_range"]),
                _fmt_split(row["fallback_rows"], row["fallback_rows_range"]),
                _fmt_split(row["selective_risk"], row["selective_risk_range"]),
                _fmt_split(row["stated_coverage"], row["stated_coverage_range"]),
            )
        )
    raw_gate = gates["raw"]
    lines += [
        "",
        "Without a gate, the held-out reader accepted every returned choice at "
        "selective risk %s and passed %s of truly stated concepts."
        % (
            _fmt_split(raw_gate["selective_risk"], raw_gate["selective_risk_range"]),
            _fmt_split(raw_gate["stated_coverage"], raw_gate["stated_coverage_range"]),
        ),
    ]
    for alpha in ALPHAS:
        row = gates["gate@%.2f" % alpha]
        if row["accepted_rate"] is None:
            lines.append("At alpha %.2f no held-out choices were available to gate." % alpha)
        elif row["accepted_rate_range"][1] == 0.0:
            lines.append(
                "At alpha %.2f the gate accepted no held-out choices (threshold %s), "
                "so every held-out answer fell back to deterministic scoring."
                % (alpha, row["threshold"])
            )
        elif row["accepted_rate_range"][0] >= 0.999:
            lines.append(
                "At alpha %.2f the gate accepted every held-out returned choice "
                "(threshold %s) at selective risk %s; it cannot recover concepts "
                "the reader omitted."
                % (
                    alpha,
                    row["threshold"],
                    _fmt_split(row["selective_risk"], row["selective_risk_range"]),
                )
            )
        else:
            lines.append(
                "At alpha %.2f the gate accepted %s of held-out returned choices "
                "(threshold %s) at selective risk %s and passed %s of truly stated concepts."
                % (
                    alpha,
                    _fmt_split(row["accepted_rate"], row["accepted_rate_range"]),
                    row["threshold"],
                    _fmt_split(row["selective_risk"], row["selective_risk_range"]),
                    _fmt_split(row["stated_coverage"], row["stated_coverage_range"]),
                )
            )
            if row["accepted_rate_range"][0] < row["accepted_rate_range"][1]:
                lines.append(
                    "Across splits the accepted fraction ranges from %s to %s and "
                    "the fallback-row fraction from %s to %s; splits at threshold "
                    "1.0001 reject every returned choice."
                    % (
                        _fmt(row["accepted_rate_range"][0]),
                        _fmt(row["accepted_rate_range"][1]),
                        _fmt(row["fallback_rows_range"][0]),
                        _fmt(row["fallback_rows_range"][1]),
                    )
                )
    lines += [
        "",
        "The gate can only drop low-confidence returned choices, so it controls",
        "false positives among returned choices and never adds a concept the",
        "reader failed to return. Its finite-sample risk bound assumes",
        "exchangeable choices from the same reader and distribution and holds on",
        "average over calibration draws, so an individual held-out split can",
        "exceed the target; the parenthesized ranges show that variation.",
        "",
        "### Fitted reference files",
        "",
        "Fitted on every collected row for this model and prompt only. Each file",
        "carries a `provenance` block with the model, quantization, prompt hash,",
        "dataset hash, answer seed and declared coverage, so the UI can warn when",
        "the live reader differs. Level calibrations use `alpha = 0.10`:",
        "",
    ]
    for policy in ("bonferroni", "max-score"):
        item = evaluated["deployed"][policy]
        quantiles = item["quantiles"] or {"pooled": item["quantile"]}
        quantile_text = ", ".join(
            "%s=%s" % (key, "none" if value is None else "%.4f" % value)
            for key, value in sorted(quantiles.items())
        )
        lines.append(
            "- %s: quantile %s; resubstitution committed %s of questions; file `%s`"
            % (
                policy,
                quantile_text,
                _fmt(item["resubstitution"]["committed"]),
                calibrations.get(policy, "not written"),
            )
        )
    if evaluated.get("gates"):
        lines += ["", "Fitted risk gates on every collected row:", ""]
        for alpha in ALPHAS:
            key = "gate@%.2f" % alpha
            item = evaluated["gates"][key]
            resub = item.get("resubstitution") or {}
            lines.append(
                "- gate alpha %.2f: threshold %s, accepted %d of %d returned choices "
                "(resubstitution selective risk %s, fallback rows %s); file `%s`"
                % (
                    alpha,
                    _fmt(item["threshold"]),
                    item["accepted"],
                    item["total"],
                    _fmt(resub.get("selective_risk")),
                    _fmt(resub.get("fallback_rows")),
                    calibrations.get(key, "not written"),
                )
            )
    committed_values = [row["committed"] for row in evaluated["table"].values()]
    any_commit = any(value > 0 for value in committed_values)
    quantile_texts = [row["quantile"] for row in evaluated["table"].values()]
    all_infinite_quantiles = all("1.0000" in text and "to" not in text for text in quantile_texts)
    confidence_summary = ", ".join(
        "%s x%d" % (key, value) for key, value in raw["confidence_values"].items()
    )
    lines += ["", "## Interpretation", ""]
    if not any_commit:
        lines.append(
            "No policy committed to a level on any held-out split at any tested alpha. "
            "The reader's confidences were: %s. A question whose worst true-state "
            "nonconformity is 1.0 forces the split-conformal quantile to 1.0 whenever "
            "the calibration split has more such errors than the target alpha allows "
            "(%s). At quantile 1.0 every concept state is inside the prediction set, "
            "so each concept is ambiguous, the lower and upper level bounds never "
            "agree, and the reader falls back to deterministic keyword scoring. That "
            "is the calibration doing its job: this reader's confidences cannot "
            "certify a level at the tested alphas, so it commits to none."
            % (
                confidence_summary,
                "all observed quantiles are 1.0000"
                if all_infinite_quantiles
                else "see the quantile column",
            )
        )
    else:
        lines.append(
            "At least one policy committed to a level on held-out questions. The "
            "reader's confidences were: %s. The table shows the coverage and "
            "commitment trade at each alpha; any policy with zero commitment on a "
            "split abstained on every held-out question in that split."
            % confidence_summary
        )
    lines += [
        "",
        "The synthetic audit in `docs/METHODS.md` exercises the case where a",
        "reader emits graded confidences and the intervals collapse on a useful",
        "fraction of questions. A real model needs both a calibration split from",
        "its own outputs and confidence values that carry information beyond a",
        "binary choice. For a stronger reader on a free Colab GPU, use",
        "`scripts/colab_real_levels.ipynb` and write its collected JSON here;",
        "recalibrate whenever the model, prompt, quantization or candidate",
        "population changes.",
        "",
        "## Replication",
        "",
        "```powershell",
        "$env:INTERVIEW_MODEL_CMD = '\"<python>\" \"scripts/model_bridge.py\"'",
        ".venv\\Scripts\\python.exe scripts\\run_real_levels.py collect --model \"%s\" --quant \"%s\" --runner \"%s\""
        % (model, quant, runner),
        ".venv\\Scripts\\python.exe scripts\\run_real_levels.py report --slug %s" % slug,
        "```",
        "",
    ]
    return "\n".join(lines)


def _provenance(payload: dict, input_path: Path, alpha: float) -> dict:
    """Metadata that binds a fitted calibration to its reader and data."""
    try:
        dataset = str(input_path.resolve().relative_to(ROOT)).replace("\\", "/")
    except ValueError:
        dataset = input_path.name
    raw = input_path.read_bytes()
    return {
        "version": 1,
        "model": payload.get("model", "unknown"),
        "quant": payload.get("model_quant", ""),
        "runner": payload.get("runner", ""),
        "prompt_task": "judge_answer_options",
        "prompt_hash": llm.prompt_hash("judge_answer_options"),
        "decoding": payload.get("decoding", ""),
        "answer_seed": payload.get("answer_seed"),
        "dataset": dataset,
        "dataset_sha256": hashlib.sha256(raw).hexdigest(),
        "alpha": round(alpha, 6),
        "declared_coverage": round(1.0 - alpha, 6),
    }


def report(args: argparse.Namespace) -> int:
    input_path = Path(args.input)
    if not input_path.is_absolute():
        input_path = ROOT / input_path
    payload = json.loads(input_path.read_text(encoding="utf-8"))
    evaluated = evaluate_real(payload, splits=args.splits, seed=args.seed)
    calibrations: dict[str, str] = {}
    if not args.no_calibrations:
        calibration_dir = Path(args.calibration_dir)
        if not calibration_dir.is_absolute():
            calibration_dir = ROOT / calibration_dir
        for policy, item in evaluated["deployed"].items():
            suffix = "max_score" if policy == "max-score" else "bonferroni"
            filename = "levels_%s_%s.json" % (args.slug, suffix)
            destination = calibration_dir / filename
            fitted = item["fitted"]
            item["fitted"] = type(fitted)(
                **{key: getattr(fitted, key) for key in fitted.__dataclass_fields__ if key != "provenance"},
                provenance=_provenance(payload, input_path, item["alpha"]),
            )
            item["fitted"].save(str(destination))
            calibrations[policy] = "calibration/" + filename
        for key, item in (evaluated.get("gates") or {}).items():
            alpha_tag = "%.2f" % item["alpha"]
            filename = "gate_%s_a%s.json" % (args.slug, alpha_tag)
            destination = calibration_dir / filename
            fitted = item["fitted"]
            item["fitted"] = type(fitted)(
                **{name: getattr(fitted, name) for name in fitted.__dataclass_fields__ if name != "provenance"},
                provenance=_provenance(payload, input_path, item["alpha"]),
            )
            item["fitted"].save(str(destination))
            calibrations[key] = "calibration/" + filename
    output = Path(args.output)
    if not output.is_absolute():
        output = ROOT / output
    report_text = render_real_report(payload, evaluated, args.slug, calibrations)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(report_text, encoding="utf-8")
    print("wrote %s" % output)
    print("raw reader:", json.dumps(evaluated["raw"], sort_keys=True))
    for key in sorted(evaluated["table"], key=lambda item: (evaluated["table"][item]["alpha"], item)):
        row = evaluated["table"][key]
        print(
            "%-11s alpha %.2f q=%s concept=%.4f committed=%.4f correct=%s"
            % (
                row["policy"],
                row["alpha"],
                row["quantile"],
                row["concept_coverage"],
                row["committed"],
                _fmt(row["correct_commit"]),
            )
        )
    for key in ["raw"] + ["gate@%.2f" % alpha for alpha in ALPHAS]:
        row = evaluated["gate_table"][key]
        print(
            "gate %-14s alpha %-4s threshold %-16s accepted=%s fallback=%s risk=%s stated=%s"
            % (
                row["policy"],
                "-" if row["alpha"] is None else "%.2f" % row["alpha"],
                row["threshold"],
                _fmt_split(row["accepted_rate"], row["accepted_rate_range"]),
                _fmt_split(row["fallback_rows"], row["fallback_rows_range"]),
                _fmt_split(row["selective_risk"], row["selective_risk_range"]),
                _fmt_split(row["stated_coverage"], row["stated_coverage_range"]),
            )
        )
    for policy, item in evaluated["deployed"].items():
        print("all-row %s:" % policy, json.dumps({k: v for k, v in item.items() if k != "fitted"}, sort_keys=True))
    for key, item in (evaluated.get("gates") or {}).items():
        print("all-row %s:" % key, json.dumps({k: v for k, v in item.items() if k != "fitted"}, sort_keys=True))
    return 0


def _transfer(source_rows: list[dict], target_rows: list[dict], alpha: float = 0.10) -> dict:
    """Fit on one reader and apply to another reader's rows (drift test)."""
    gate = _fit_gate(source_rows, alpha)
    gate_metrics = _gate_metrics(target_rows, gate)
    bonferroni = conformal.fit_level_calibration(
        [score for row in source_rows for score in row["scores"]],
        alpha=alpha,
        max_concepts=max(len(row["labels"]) for row in source_rows),
    )
    max_score = conformal.fit_joint_level_calibration(
        [row["scores"] for row in source_rows], alpha=alpha
    )
    level_metrics = _evaluate_rows(target_rows, max_score.quantile_for)
    bonferroni_metrics = _evaluate_rows(target_rows, bonferroni.quantile_for)
    return {
        "gate_alpha": alpha,
        "gate_threshold": gate.threshold,
        "gate": gate_metrics,
        "max_score": level_metrics,
        "bonferroni": bonferroni_metrics,
    }


def evaluate_models(payloads: dict[str, dict], splits: int = 20, seed: int = 2026) -> dict:
    """Evaluate each collected reader file and the cross-model transfer."""
    per_model: dict[str, dict] = {}
    rows_by_model: dict[str, list[dict]] = {}
    for slug, payload in payloads.items():
        evaluated = evaluate_real(payload, splits=splits, seed=seed)
        rows_by_model[slug] = evaluated["rows"]
        per_model[slug] = {
            "model": payload.get("model", "unknown"),
            "quant": payload.get("model_quant", ""),
            "runner": payload.get("runner", "unknown"),
            "raw": evaluated["raw"],
            "table": evaluated["table"],
            "gate_table": evaluated["gate_table"],
            "deployed": {
                policy: {
                    key: value
                    for key, value in item.items()
                    if key != "fitted"
                }
                for policy, item in evaluated["deployed"].items()
            },
        }
    transfer: dict[str, dict] = {}
    for source in rows_by_model:
        for target in rows_by_model:
            if source == target:
                continue
            transfer["%s->%s" % (source, target)] = _transfer(
                rows_by_model[source], rows_by_model[target]
            )
    return {"models": per_model, "transfer": transfer}


def render_model_comparison(evaluated: dict) -> str:
    lines = [
        "# Reader comparison across models",
        "",
        "Generated by `scripts/run_real_levels.py compare`. Each row comes from the",
        "same 350 labeled construction questions, the same reader prompt and the",
        "engine's `judge_answer_options` task. Confidences are raw model choices.",
        "",
        "## Raw reader without conformal abstention",
        "",
        "| model | quant | runner | questions | concept accuracy | stated recall | absent false positive | exact row | level accuracy at 0.5 |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for slug, item in evaluated["models"].items():
        raw = item["raw"]
        lines.append(
            "| %s | %s | %s | %d | %s | %s | %s | %s | %s |"
            % (
                slug,
                item["quant"] or "-",
                item["runner"],
                raw["questions"],
                _fmt(raw["concept_accuracy"]),
                _fmt(raw["stated_recall"]),
                _fmt(raw["absent_false_positive_rate"]),
                _fmt(raw["row_exact_accuracy"]),
                _fmt(raw["threshold_level_accuracy"]),
            )
        )
    lines += [
        "",
        "## Held-out conformal behavior",
        "",
        "| model | alpha | gate threshold | accepted choices | fallback rows | selective risk | max-score committed | max-score coverage |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for slug, item in evaluated["models"].items():
        for alpha in ALPHAS:
            gate_row = item["gate_table"]["gate@%.2f" % alpha]
            level_row = item["table"]["max-score@%.2f" % alpha]
            lines.append(
                "| %s | %.2f | %s | %s | %s | %s | %s | %s |"
                % (
                    slug,
                    alpha,
                    gate_row["threshold"],
                    _fmt_split(gate_row["accepted_rate"], gate_row["accepted_rate_range"]),
                    _fmt_split(gate_row["fallback_rows"], gate_row["fallback_rows_range"]),
                    _fmt_split(gate_row["selective_risk"], gate_row["selective_risk_range"]),
                    _fmt(level_row["committed"]),
                    _fmt(level_row["coverage"]),
                )
            )
    if evaluated["transfer"]:
        lines += [
            "",
            "## Transfer across readers (drift, alpha 0.10)",
            "",
            "Fit the gate and level calibration on the source reader's rows and apply",
            "them to every row of the target reader. `accepted` is the target's",
            "returned choices that clear the source threshold, `fallback rows` is",
            "the fraction of target rows with no accepted choice, and `committed`",
            "is the fraction of target questions whose level interval collapses.",
            "",
            "| source -> target | threshold | accepted | fallback rows | selective risk | level committed | level coverage |",
            "| --- | --- | --- | --- | --- | --- | --- |",
        ]
        for key, item in sorted(evaluated["transfer"].items()):
            gate = item["gate"]
            level = item["max_score"]
            lines.append(
                "| %s | %s | %s | %s | %s | %s | %s |"
                % (
                    key,
                    _fmt(item["gate_threshold"]),
                    _fmt(gate["accepted_rate"]),
                    _fmt(gate["fallback_rows"]),
                    _fmt(gate["selective_risk"]),
                    _fmt(level["committed"]),
                    _fmt(level["coverage"]),
                )
            )
        lines += [
            "",
            "A calibration that transfers badly is expected when the source and target",
            "readers emit different confidence patterns. The transfer table is the",
            "measurement of that drift, not a claim that one model's calibration is",
            "valid for another.",
            "",
        ]
    lines += [
        "",
        "## Reading these numbers",
        "",
        "Compare the raw confidence behavior first. If a larger model returns",
        "graded confidences instead of only 0.0 and 1.0, its held-out level",
        "calibration can commit on some questions while the smaller model commits",
        "on none. A model that still commits on none is not broken; it shows that",
        "binary overconfident confidences are a property of that reader at that",
        "scale, and that the gate safely abstains.",
        "",
    ]
    return "\n".join(lines)


def compare_command(args: argparse.Namespace) -> int:
    specs = args.model or []
    if not specs:
        raise ValueError("give at least one --model SLUG=PATH")
    payloads: dict[str, dict] = {}
    for spec in specs:
        slug, sep, raw_path = spec.partition("=")
        if not sep or not slug or not raw_path:
            raise ValueError("--model needs SLUG=PATH, got %r" % spec)
        path = Path(raw_path)
        if not path.is_absolute():
            path = ROOT / path
        payloads[slug] = json.loads(path.read_text(encoding="utf-8"))
    evaluated = evaluate_models(payloads, splits=args.splits, seed=args.seed)
    text = render_model_comparison(evaluated)
    output = Path(args.output)
    if not output.is_absolute():
        output = ROOT / output
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(text, encoding="utf-8")
    print("wrote %s" % output)
    for slug, item in evaluated["models"].items():
        raw = item["raw"]
        print(
            "%s: concept_acc=%.4f absent_fp=%.4f level_acc=%.4f"
            % (
                slug,
                raw["concept_accuracy"],
                raw["absent_false_positive_rate"],
                raw["threshold_level_accuracy"],
            )
        )
    for key, item in sorted(evaluated["transfer"].items()):
        print(
            "transfer %s: accepted=%.4f risk=%s committed=%.4f"
            % (
                key,
                item["gate"]["accepted_rate"],
                _fmt(item["gate"]["selective_risk"]),
                item["max_score"]["committed"],
            )
        )
    return 0


def spec_command(args: argparse.Namespace) -> int:
    specs = build_labeled_specs(limit=args.limit)
    counts = Counter(len(row["labels"]) for row in specs)
    seeds = Counter((len(row["labels"]), row["hits"]) for row in specs)
    print("specs: %d" % len(specs))
    print("by concept count:", dict(sorted(counts.items())))
    print("by concept count and hits:", dict(sorted(seeds.items())))
    for row in specs[:5]:
        print(row["id"], len(row["labels"]), row["true_stated"], row["answer"])
    if args.output:
        path = Path(args.output)
        if not path.is_absolute():
            path = ROOT / path
        _atomic_write(path, {"version": 1, "rows": specs})
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    collect_parser = sub.add_parser("collect", help="call the local model and write calibration/real_levels.json")
    collect_parser.add_argument("--output", default=str(DEFAULT_INPUT))
    collect_parser.add_argument("--model", default=os.environ.get("INTERVIEW_MODEL_NAME", "local"))
    collect_parser.add_argument("--quant", default=os.environ.get("INTERVIEW_MODEL_QUANT", ""))
    collect_parser.add_argument("--runner", default=os.environ.get("INTERVIEW_MODEL_RUNNER", "local reader"))
    collect_parser.add_argument(
        "--decoding",
        default="temperature 0, top_p 0.1, seed 0, JSON schema",
        help="human-readable decoding description recorded in the report",
    )
    collect_parser.add_argument("--limit", type=int, default=None, help="use only the first N candidates")
    collect_parser.set_defaults(handler=collect)

    report_parser = sub.add_parser("report", help="fit calibrations and write REAL_LEVELS.md")
    report_parser.add_argument("--input", default=str(DEFAULT_INPUT))
    report_parser.add_argument("--output", default=str(DEFAULT_REPORT))
    report_parser.add_argument("--slug", default="qwen2.5-1.5b-instruct-q4_k_m")
    report_parser.add_argument("--splits", type=int, default=20)
    report_parser.add_argument("--seed", type=int, default=2026)
    report_parser.add_argument("--no-calibrations", action="store_true")
    report_parser.add_argument(
        "--calibration-dir",
        default=str(ROOT / "calibration"),
        help="folder for fitted level and gate JSON files",
    )
    report_parser.set_defaults(handler=report)

    compare_parser = sub.add_parser("compare", help="compare reader files across models and measure calibration transfer")
    compare_parser.add_argument("--model", action="append", default=[], metavar="SLUG=PATH", help="a collected reader file to compare")
    compare_parser.add_argument("--output", default=str(ROOT / "calibration" / "MODEL_COMPARISON.md"))
    compare_parser.add_argument("--splits", type=int, default=20)
    compare_parser.add_argument("--seed", type=int, default=2026)
    compare_parser.set_defaults(handler=compare_command)

    spec_parser = sub.add_parser("spec", help="print the labeled question counts without calling a model")
    spec_parser.add_argument("--limit", type=int, default=None)
    spec_parser.add_argument("--output", default="")
    spec_parser.set_defaults(handler=spec_command)

    args = parser.parse_args(argv)
    return int(args.handler(args))


if __name__ == "__main__":
    raise SystemExit(main())
