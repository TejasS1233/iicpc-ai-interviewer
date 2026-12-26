"""Evaluate reader methods on hand-written natural answers.

The scripted real-reader check builds answers from rubric terms. That can
flatter a keyword matcher and a rubric reader. This benchmark uses 48
hand-written answers on 8 real starter-kit probes, covering strong but
unpolished answers, partial answers, keyword-stuffed bluffs, confident but
wrong answers, evasive answers and contradictory answers. ``true_stated`` on
every row was assigned by reading the answer, not by running the scorer.

``collect`` calls the engine's own ``judge_answer_options`` task for each row
through the configured model and writes choices in the same schema as the
scripted collection.

``report`` evaluates:

- the deterministic keyword matcher;
- the raw option reader at confidence 0.5;
- a conformal gate fitted on the scripted calibration set;
- conformal level intervals fitted on the scripted set (the transfer test:
  calibration from scripted answers applied to natural answers);
- the gate combined with the level intervals.

For a conformal method the engine falls back to deterministic scoring when
the interval does not collapse or the gate drops every choice. Every method
reports concept false accepts, concept false rejects, exact-row accuracy,
level accuracy, and fallback rate, overall and by answer style.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import run_real_levels  # noqa: E402

from app.engine import conformal, llm, scoring  # noqa: E402
from app.engine.probes import Probe  # noqa: E402

DEFAULT_INPUT = ROOT / "calibration" / "natural_answers.json"
DEFAULT_OUTPUT = ROOT / "calibration" / "NATURAL_ANSWERS.md"
SCRIPTED = ROOT / "calibration" / "real_levels.json"
ALPHAS = (0.05, 0.10, 0.20)
LEXICAL = "lexical"
RAW = "raw_reader@0.5"


def _probe(row: dict) -> Probe:
    return Probe(
        key=row["probe_id"],
        area=row["area"],
        level=int(row["level"]),
        project=row["project"],
        question=row["question"],
        reason="Natural answer benchmark row.",
        evidence=(),
        rubric=tuple(tuple(group) for group in row["rubric"]),
        follow_up=None,
        tags=("natural_benchmark",),
    )


def _actual_level(row: dict) -> int | None:
    return conformal.level_for_hits(int(row["level"]), len(row["labels"]), len(row["true_stated"]))


def load_benchmark(path: str | Path = DEFAULT_INPUT) -> list[dict]:
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    rows = payload.get("rows")
    if not isinstance(rows, list) or not rows:
        raise ValueError("the benchmark has no rows")
    cleaned = []
    seen = set()
    for raw in rows:
        labels = [str(label) for label in raw.get("labels") or []]
        if not labels or len(set(labels)) != len(labels):
            raise ValueError("row %s has missing or duplicate labels" % raw.get("id"))
        stated = set(str(label) for label in raw.get("true_stated") or [])
        if not stated <= set(labels):
            raise ValueError("row %s has a true label outside the rubric" % raw.get("id"))
        if raw.get("id") in seen:
            raise ValueError("duplicate row id %s" % raw.get("id"))
        seen.add(raw.get("id"))
        for key in ("style", "question", "answer", "area", "level", "project", "probe_id"):
            if key not in raw:
                raise ValueError("row %s is missing %s" % (raw.get("id"), key))
        cleaned.append(raw)
    return cleaned


def _lexical(row: dict) -> dict:
    probe = _probe(row)
    level, _coverage, hits, _specifics, _judged, _missing = scoring._score(
        probe, row["answer"], None, row["question"]
    )
    return {"stated": set(hits), "level": level, "fallback": False}


def _from_stated(row: dict, stated: set[str], fallback: bool) -> dict:
    level = conformal.level_for_hits(int(row["level"]), len(row["labels"]), len(stated))
    return {"stated": set(stated), "level": level, "fallback": fallback}


def _raw(row: dict, choices: dict) -> dict:
    stated = {label for label in row["labels"] if float(choices.get(label, 0.0)) >= 0.5}
    return _from_stated(row, stated, False)


def _gate_row(row: dict, choices: dict, gate) -> dict:
    returned = [label for label in row["labels"] if label in choices]
    accepted = {label for label in returned if float(choices[label]) >= gate.threshold}
    if returned and not accepted:
        fallback = _lexical(row)
        fallback["fallback"] = True
        return fallback
    return _from_stated(row, accepted, False)


def _level_row(row: dict, choices: dict, calibration, gate=None) -> dict:
    confidences = {label: float(choices.get(label, 0.0)) for label in row["labels"]}
    quantile = calibration.quantile_for(len(row["labels"]))
    states = conformal.concept_states(confidences, row["labels"], quantile)
    present: set[str] = set()
    ambiguous: set[str] = set()
    for label in row["labels"]:
        state = states[label]
        if state == "present" and gate is not None and not gate.accept(confidences[label]):
            state = "ambiguous"
        if state == "present":
            present.add(label)
        elif state == "ambiguous":
            ambiguous.add(label)
    lower, upper = conformal.level_bounds(
        int(row["level"]), list(row["labels"]), present, ambiguous
    )
    if lower != upper:
        fallback = _lexical(row)
        fallback["fallback"] = True
        return fallback
    return {"stated": present, "level": lower, "fallback": False}


def _load_choices(path: str | Path) -> tuple[dict, dict]:
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    rows = payload.get("rows")
    if not isinstance(rows, list):
        raise ValueError("%s has no rows list" % path)
    choices = {}
    for raw in rows:
        if raw.get("used") is False:
            continue
        rid = raw.get("id")
        if rid in choices:
            raise ValueError("%s repeats row id %s" % (path, rid))
        values = {}
        for label, value in (raw.get("choices") or {}).items():
            values[str(label)] = min(1.0, max(0.0, float(value)))
        choices[rid] = values
    return payload, choices


def calibrations_from_scripted(scripted_path: str | Path = SCRIPTED) -> dict:
    """Fit gates and level intervals on the scripted calibration set."""
    payload = json.loads(Path(scripted_path).read_text(encoding="utf-8"))
    rows = run_real_levels._normalise_rows(payload)
    if not rows:
        raise ValueError("the scripted calibration file has no usable rows")
    gates = {alpha: run_real_levels._fit_gate(rows, alpha) for alpha in ALPHAS}
    levels = {alpha: run_real_levels._fit_policies(rows, alpha) for alpha in ALPHAS}
    return {"gates": gates, "levels": levels}


def predict_all(rows: list[dict], choices: dict | None, calibration: dict) -> dict[str, dict]:
    """Predictions keyed by method name, then row id."""
    methods: dict[str, dict] = {}
    methods[LEXICAL] = {row["id"]: _lexical(row) for row in rows}
    if choices is None:
        return methods
    methods[RAW] = {row["id"]: _raw(row, choices.get(row["id"], {})) for row in rows}
    for alpha in ALPHAS:
        gate = calibration["gates"][alpha]
        methods["gate@%.2f" % alpha] = {
            row["id"]: _gate_row(row, choices.get(row["id"], {}), gate) for row in rows
        }
        max_score = calibration["levels"][alpha]["max-score"]
        methods["max-score@%.2f" % alpha] = {
            row["id"]: _level_row(row, choices.get(row["id"], {}), max_score) for row in rows
        }
    for alpha in (0.05, 0.10):
        gate = calibration["gates"][alpha]
        max_score = calibration["levels"][alpha]["max-score"]
        methods["max-score@%.2f+gate" % alpha] = {
            row["id"]: _level_row(row, choices.get(row["id"], {}), max_score, gate=gate)
            for row in rows
        }
    return methods


def _metrics(rows: list[dict], predictions: dict) -> dict:
    accepted = 0
    stated_total = 0
    absent_total = 0
    false_accepts = 0
    false_rejects = 0
    true_positives = 0
    exact_concepts = 0
    level_ok = 0
    committed = 0
    level_ok_committed = 0
    fallback = 0
    for row in rows:
        pred = predictions[row["id"]]
        predicted = set(pred["stated"])
        actual = set(row["true_stated"])
        false_accepts += len(predicted - actual)
        false_rejects += len(actual - predicted)
        true_positives += len(predicted & actual)
        stated_total += len(actual)
        absent_total += len(row["labels"]) - len(actual)
        accepted += len(predicted)
        exact_concepts += int(predicted == actual)
        actual_level = _actual_level(row)
        same_level = pred["level"] == actual_level
        level_ok += int(same_level)
        if pred["fallback"]:
            fallback += 1
        else:
            committed += 1
            level_ok_committed += int(same_level)
    total = max(1, len(rows))
    precision = true_positives / accepted if accepted else 0.0
    recall = true_positives / stated_total if stated_total else 0.0
    return {
        "rows": len(rows),
        "false_accepts": false_accepts,
        "false_rejects": false_rejects,
        "absent_concepts": absent_total,
        "stated_concepts": stated_total,
        "false_accept_rate": round(false_accepts / absent_total, 4) if absent_total else 0.0,
        "false_reject_rate": round(false_rejects / stated_total, 4) if stated_total else 0.0,
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "exact_row_rate": round(exact_concepts / total, 4),
        "level_accuracy": round(level_ok / total, 4),
        "fallback_rate": round(fallback / total, 4),
        "committed_rows": committed,
        "level_accuracy_committed": round(level_ok_committed / committed, 4) if committed else None,
    }


def evaluate_benchmark(rows: list[dict], choices_by_model: dict[str, dict], calibration: dict) -> dict:
    models: dict[str, dict] = {}
    for slug, choices in choices_by_model.items():
        methods = predict_all(rows, choices, calibration)
        models[slug] = {
            name: {
                "overall": _metrics(rows, predictions),
                "by_style": {
                    style: _metrics([row for row in rows if row["style"] == style], predictions)
                    for style in sorted({row["style"] for row in rows})
                },
            }
            for name, predictions in methods.items()
        }
    lexical = predict_all(rows, None, calibration)[LEXICAL]
    lexical_result = {
        "overall": _metrics(rows, lexical),
        "by_style": {
            style: _metrics([row for row in rows if row["style"] == style], lexical)
            for style in sorted({row["style"] for row in rows})
        },
    }
    return {"models": models, "lexical": lexical_result}


def _fmt(value, digits: int = 3) -> str:
    if value is None:
        return "n/a"
    return ("%." + str(digits) + "f") % float(value)


def render_report(rows: list[dict], evaluated: dict, calibration: dict, inputs: list[dict]) -> str:
    styles = sorted({row["style"] for row in rows})
    lines = [
        "# Natural answer benchmark",
        "",
        "Generated by `scripts/eval_natural.py` from `calibration/natural_answers.json`.",
        "",
        "## Setup",
        "",
        "- %d hand-written answers on %d real probes from the starter-kit candidate."
        % (len(rows), len({row["probe_id"] for row in rows})),
        "- Styles: %s." % ", ".join("`%s`" % style for style in styles),
        "- `true_stated` labels were assigned by reading each answer, not by running any scorer.",
        "- The deterministic keyword matcher is the baseline.",
        "- Conformal gates and level intervals are fitted on the scripted 350-row",
        "  `calibration/real_levels.json` set and transferred to these natural answers.",
        "  That is a distribution-shift test as well as a model check.",
        "",
    ]
    for item in inputs:
        lines.append(
            "- Choices file `%s`: model %s%s, runner %s."
            % (
                item["path"],
                item.get("model", "unknown"),
                (" " + item["model_quant"]) if item.get("model_quant") else "",
                item.get("runner", "unknown"),
            )
        )
    lines += [
        "",
        "## Overall metrics",
        "",
        "`false accept` is a concept predicted present when the answer does not state it.",
        "`false reject` is a concept predicted absent when the answer states it.",
        "`fallback` is the fraction of rows where a conformal method abstained and",
        "deterministic scoring was used instead. `level acc` is the fraction of rows",
        "whose predicted level equals the level implied by the true concept states",
        "(a null level is a valid prediction and is compared as null).",
        "",
        "| method | false accept | false reject | precision | recall | exact row | level acc | fallback |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]

    def row_line(name: str, overall: dict) -> str:
        return "| %s | %d | %d | %s | %s | %s | %s | %s |" % (
            name,
            overall["false_accepts"],
            overall["false_rejects"],
            _fmt(overall["precision"]),
            _fmt(overall["recall"]),
            _fmt(overall["exact_row_rate"]),
            _fmt(overall["level_accuracy"]),
            _fmt(overall["fallback_rate"]),
        )

    lines.append(row_line("deterministic keyword matcher", evaluated["lexical"]["overall"]))
    for slug, methods in evaluated["models"].items():
        lines += ["", "### Model: %s" % slug, "", "| method | false accept | false reject | precision | recall | exact row | level acc | fallback |", "| --- | --- | --- | --- | --- | --- | --- | --- |"]
        for name in sorted(methods):
            lines.append(row_line(name, methods[name]["overall"]))
    lines += ["", "## False accepts and rejects by answer style", ""]
    header = "| model / method | style | false accepts | false rejects | exact row | level acc | fallback |"
    lines += [header, "| --- | --- | --- | --- | --- | --- | --- |"]
    lines.append(
        "| deterministic | all | %d | %d | %s | %s | %s |"
        % (
            evaluated["lexical"]["overall"]["false_accepts"],
            evaluated["lexical"]["overall"]["false_rejects"],
            _fmt(evaluated["lexical"]["overall"]["exact_row_rate"]),
            _fmt(evaluated["lexical"]["overall"]["level_accuracy"]),
            _fmt(evaluated["lexical"]["overall"]["fallback_rate"]),
        )
    )
    for style in styles:
        metrics = evaluated["lexical"]["by_style"][style]
        lines.append(
            "| deterministic | %s | %d | %d | %s | %s | %s |"
            % (
                style,
                metrics["false_accepts"],
                metrics["false_rejects"],
                _fmt(metrics["exact_row_rate"]),
                _fmt(metrics["level_accuracy"]),
                _fmt(metrics["fallback_rate"]),
            )
        )
    for slug, methods in evaluated["models"].items():
        for name in sorted(methods):
            for style in styles:
                metrics = methods[name]["by_style"][style]
                lines.append(
                    "| %s · %s | %s | %d | %d | %s | %s | %s |"
                    % (
                        slug,
                        name,
                        style,
                        metrics["false_accepts"],
                        metrics["false_rejects"],
                        _fmt(metrics["exact_row_rate"]),
                        _fmt(metrics["level_accuracy"]),
                        _fmt(metrics["fallback_rate"]),
                    )
                )
    lines += ["", "## Transferred calibration parameters", ""]
    for alpha in ALPHAS:
        gate = calibration["gates"][alpha]
        max_score = calibration["levels"][alpha]["max-score"]
        lines.append(
            "- alpha %.2f: gate threshold %.4f (fit accepted %d of %d, corrected risk %.4f); "
            "max-score quantile %s."
            % (
                alpha,
                gate.threshold,
                gate.accepted,
                gate.total,
                (gate.errors + 1.0) / (gate.accepted + 1.0),
                ", ".join(
                    "m=%d:%s" % (count, "none" if value is None else "%.4f" % value)
                    for count, value in sorted((max_score.quantiles or {}).items())
                )
                or ("none" if max_score.quantile is None else "%.4f" % max_score.quantile),
            )
        )
    lines += [
        "",
        "## Reading these numbers",
        "",
        "The scripted set uses answers built from rubric terms, so it mostly measures",
        "reader recall. This set is the honest check: it shows how each method handles",
        "answers that do not repeat the rubric words. A conformal method that abstains",
        "on most rows is not a failure; it is the calibration refusing to certify a",
        "reader whose confidences are too coarse. The fallback column shows how often",
        "the deterministic matcher answers instead.",
        "",
        "These numbers come from a small hand-written set of 48 answers. The style labels",
        "and true concept states are the author's reading of each answer, not a second",
        "independent annotator. Treat the gaps as diagnostic, not as a population",
        "estimate.",
        "",
    ]
    return "\n".join(lines)


def collect(args: argparse.Namespace) -> int:
    config = llm.task_config()
    if not config.enabled:
        print("no model configured; set INTERVIEW_MODEL_CMD first")
        return 2
    rows = load_benchmark(args.input)
    output = Path(args.output)
    if not output.is_absolute():
        output = ROOT / output
    collected: list[dict] = []
    failed = 0
    started = time.monotonic()
    for index, row in enumerate(rows, 1):
        rubric = tuple(tuple(group) for group in row["rubric"])
        result = None
        for _attempt in range(2):
            result = llm.judge_answer_options(row["question"], row["answer"], rubric, config)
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
        collected.append(
            {
                **row,
                "choices": choices,
                "used": True,
                "status": result.status,
            }
        )
        if index % 8 == 0 or index == len(rows):
            payload = {
                "version": 1,
                "generated_by": "scripts/eval_natural.py collect",
                "model": args.model,
                "model_quant": args.quant,
                "runner": args.runner,
                "decoding": args.decoding,
                "prompt_task": "judge_answer_options",
                "input": str(args.input),
                "requested": len(rows),
                "failed": failed,
                "elapsed_seconds": round(time.monotonic() - started, 1),
                "rows": collected,
            }
            output.parent.mkdir(parents=True, exist_ok=True)
            temporary = output.with_suffix(output.suffix + ".tmp")
            temporary.write_text(json.dumps(payload, indent=1) + "\n", encoding="utf-8")
            os.replace(temporary, output)
            print(
                "collected %d/%d (%d failed, %.0fs)"
                % (len(collected), len(rows), failed, time.monotonic() - started),
                flush=True,
            )
    print("wrote %d rows to %s" % (len(collected), output))
    return 0


def report(args: argparse.Namespace) -> int:
    rows = load_benchmark(args.input)
    calibration = calibrations_from_scripted(args.scripted)
    choices_by_model: dict[str, dict] = {}
    inputs: list[dict] = []
    for raw_path in args.choices or []:
        path = Path(raw_path)
        if not path.is_absolute():
            path = ROOT / path
        payload, choices = _load_choices(path)
        slug = path.stem
        choices_by_model[slug] = choices
        try:
            shown = str(path.resolve().relative_to(ROOT)).replace("\\", "/")
        except ValueError:
            shown = str(raw_path).replace("\\", "/")
        inputs.append(
            {
                "path": shown,
                "model": payload.get("model", "unknown"),
                "model_quant": payload.get("model_quant", ""),
                "runner": payload.get("runner", "unknown"),
            }
        )
    evaluated = evaluate_benchmark(rows, choices_by_model, calibration)
    text = render_report(rows, evaluated, calibration, inputs)
    output = Path(args.output)
    if not output.is_absolute():
        output = ROOT / output
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(text, encoding="utf-8")
    print("wrote %s" % output)
    lexical = evaluated["lexical"]["overall"]
    print(
        "lexical: false_accepts=%d false_rejects=%d exact=%.4f level_acc=%.4f"
        % (
            lexical["false_accepts"],
            lexical["false_rejects"],
            lexical["exact_row_rate"],
            lexical["level_accuracy"],
        )
    )
    for slug, methods in evaluated["models"].items():
        for name in sorted(methods):
            overall = methods[name]["overall"]
            print(
                "%s / %-18s false_accepts=%d false_rejects=%d exact=%.4f level_acc=%.4f fallback=%.4f"
                % (
                    slug,
                    name,
                    overall["false_accepts"],
                    overall["false_rejects"],
                    overall["exact_row_rate"],
                    overall["level_accuracy"],
                    overall["fallback_rate"],
                )
            )
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    collect_parser = sub.add_parser("collect", help="call the model and write natural-answer choices")
    collect_parser.add_argument("--input", default=str(DEFAULT_INPUT))
    collect_parser.add_argument("--output", default=str(ROOT / "calibration" / "natural_answers_model.json"))
    collect_parser.add_argument("--model", default=os.environ.get("INTERVIEW_MODEL_NAME", "local"))
    collect_parser.add_argument("--quant", default=os.environ.get("INTERVIEW_MODEL_QUANT", ""))
    collect_parser.add_argument("--runner", default=os.environ.get("INTERVIEW_MODEL_RUNNER", "local reader"))
    collect_parser.add_argument(
        "--decoding",
        default="temperature 0, top_p 0.1, seed 0, JSON schema",
    )
    collect_parser.set_defaults(handler=collect)

    report_parser = sub.add_parser("report", help="evaluate methods on the natural-answer set")
    report_parser.add_argument("--input", default=str(DEFAULT_INPUT))
    report_parser.add_argument("--scripted", default=str(SCRIPTED))
    report_parser.add_argument("--choices", nargs="*", default=[])
    report_parser.add_argument("--output", default=str(DEFAULT_OUTPUT))
    report_parser.set_defaults(handler=report)
    args = parser.parse_args(argv)
    return int(args.handler(args))


if __name__ == "__main__":
    raise SystemExit(main())
