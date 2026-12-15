"""Evaluate the engine against the construction-labelled calibration set.

Two things are measured separately, because they fail differently:

1. Claim verification: did the engine give each resume claim the status the
   construction says it should have? Reported as a confusion matrix, plus
   precision and recall per claim type. Contradiction precision is the safety
   metric: a false accusation is worse than a missed boast.
2. Authorship verdicts: did the interview reach the constructed verdict? The
   answer quality is scripted (strong, partial, weak) so the only variation is
   the evidence, not the prose. This tests the scoring and decision pipeline,
   not the distribution of human answers; see docs/CALIBRATION.md.

A triad is one specification answered three ways, which also tests ranking:
strong must outrank partial must outrank weak.

Usage:

    .venv\\Scripts\\python.exe scripts/run_calibration.py
    .venv\\Scripts\\python.exe scripts/run_calibration.py --limit 12
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from build_calibration import materialize, remove_tree  # noqa: E402

from app.copilot import Interviewer  # noqa: E402
from app.engine import scoring, verify  # noqa: E402
from app.engine.repo import RepoFacts  # noqa: E402
from app.engine.util import normalize_ws  # noqa: E402

MANIFEST = ROOT / "calibration" / "manifest.json"
RESULTS = ROOT / "calibration" / "results.json"
REPORT = ROOT / "calibration" / "REPORT.md"
STATUSES = ("verified", "contradicted", "unverifiable")


def answer_for(probe, quality: str, repo: RepoFacts | None) -> str:
    groups = probe.rubric or ()
    terms: list[str] = []
    for group in groups:
        words = [word for word in group if isinstance(word, str)]
        if words:
            terms.append(words[0])
    if quality == "weak":
        return "It was quite good overall."
    if quality == "partial":
        if probe.area == "ownership":
            # A partial candidate does not defend authorship. At most one
            # rubric point is stated, and an ownership probe needs two, so the
            # one contradicted claim cannot be excused by this answer.
            chosen = terms[:1]
            if not chosen or len(groups) < 2:
                return "I was involved in that part with the team, and someone else led it."
            return "I was involved with the %s part, but the team shared the work." % chosen[0]
        keep = max(1, len(terms) * 2 // 5)
        chosen = terms[:keep]
        return "First I handled the part about %s, and then I checked the result." % " and ".join(chosen)
    answer = (
        "I wrote it so that first %s, then %s, because the result had to be checked."
        % (" and ".join(terms[:4]), " and ".join(terms[4:8]))
    )
    if repo is not None:
        identifiers = sorted(repo.distinctive_identifiers())[:3]
        if identifiers:
            answer += " The code names are %s." % ", ".join(identifiers)
    return answer


def run_one(entry: dict, root: Path) -> dict:
    folder = root / entry["id"]
    text_path = folder / ("resume.md" if entry["format"] == "markdown" else "resume.txt")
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
    build_results = []
    if repos:
        ok = entry["build_ok"]
        build_results.append(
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
        {"text_path": text_path, "pdf_path": folder / "resume.pdf"},
        repos,
        {"path": folder / "job_description.md"},
        build_results,
        "ai_only",
    )
    for _ in range(10):
        suggestion = interviewer.suggest()
        if not suggestion.get("question"):
            break
        probe = interviewer.last_suggested
        repo = interviewer.facts_by_project.get(probe.project) if probe is not None else None
        answer = answer_for(probe, entry["answer"], repo)
        interviewer.asked(suggestion["question"])
        interviewer.record(answer)
    report = interviewer.report()
    project = interviewer.contexts[0].project.name if interviewer.contexts else ""
    verdicts = interviewer.verdicts.get(project, [])
    parsed = {
        normalize_ws(claim.text): claim
        for item in interviewer.resume.projects
        for claim in item.claims
    }
    claims = []
    for label in entry["claims"]:
        key = normalize_ws(label["text"])
        claim = parsed.get(key)
        actual = "missing"
        confidence = 0.0
        if claim is not None:
            confidence = claim.confidence
            match = next((item for item in verdicts if normalize_ws(item.claim.text) == key), None)
            actual = match.status if match is not None else "missing"
        claims.append(
            {
                "text": label["text"],
                "kind": label["kind"],
                "expected": label["expected"],
                "actual": actual,
                "confidence": confidence,
                "engine_kind": getattr(claim, "kind", None) if claim is not None else None,
            }
        )
    predicted = report["projects"][0]["verdict"] if report["projects"] else "Inconclusive"
    return {
        "id": entry["id"],
        "triad": entry["triad"],
        "split": entry["split"],
        "role": entry["role"],
        "format": entry["format"],
        "language": entry["language"],
        "shape": entry["shape"],
        "profile": entry["profile"],
        "answer": entry["answer"],
        "claims": claims,
        "expected_verdict": entry["expected_project_verdict"],
        "predicted_verdict": predicted,
        "expected_overall": entry["expected_overall"],
        "predicted_overall": report["verdict"],
        "role_detected": report["role"]["id"],
        "ranking_key": list(scoring.ranking_key(report, entry["id"])),
        "ranking_key_tail": scoring.ranking_key(report, entry["id"])[-1],
    }


def _confusion(rows: list[dict]) -> dict:
    matrix = {expected: Counter() for expected in STATUSES + ("missing",)}
    for row in rows:
        matrix[row["expected"]][row["actual"]] += 1
    labelled = 0
    correct = 0
    for expected in STATUSES:
        for actual in STATUSES + ("missing",):
            count = matrix[expected].get(actual, 0)
            labelled += count
            if actual == expected:
                correct += count
    return {
        "matrix": {expected: dict(matrix[expected]) for expected in matrix},
        "n": labelled,
        "accuracy": round(correct / labelled, 4) if labelled else 0.0,
    }


def _per_status(rows: list[dict]) -> dict:
    out = {}
    for status in STATUSES:
        true_positive = sum(1 for row in rows if row["expected"] == status and row["actual"] == status)
        predicted = sum(1 for row in rows if row["actual"] == status)
        truth = sum(1 for row in rows if row["expected"] == status)
        precision = true_positive / predicted if predicted else 0.0
        recall = true_positive / truth if truth else 0.0
        f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
        out[status] = {
            "precision": round(precision, 4),
            "recall": round(recall, 4),
            "f1": round(f1, 4),
            "support": truth,
            "predicted": predicted,
            "true_positive": true_positive,
        }
    return out


def _by_kind(rows: list[dict]) -> dict:
    grouped: dict[str, list[dict]] = defaultdict(list)
    for row in rows:
        grouped[row["kind"]].append(row)
    return {kind: _per_status(items) | {"n": len(items)} for kind, items in sorted(grouped.items())}


def _by_field(rows: list[dict], field: str) -> dict:
    grouped: dict[str, list[dict]] = defaultdict(list)
    for row in rows:
        grouped[row[field]].append(row)
    out = {}
    for name, items in sorted(grouped.items()):
        correct = sum(1 for item in items if item["expected"] == item["actual"])
        out[name] = {"n": len(items), "accuracy": round(correct / len(items), 4)}
    return out


def _verdict_metrics(rows: list[dict], split: str) -> dict:
    selected = [row for row in rows if split == "all" or row["split"] == split]
    matrix = {status: Counter() for status in ("Author", "Inconclusive", "Not Author")}
    for row in selected:
        matrix[row["expected_verdict"]][row["predicted_verdict"]] += 1
    accuracy = sum(1 for row in selected if row["expected_verdict"] == row["predicted_verdict"])
    truth = {status: sum(1 for row in selected if row["expected_verdict"] == status) for status in matrix}
    per = {}
    for status in matrix:
        tp = matrix[status][status]
        predicted = sum(matrix[other][status] for other in matrix)
        precision = tp / predicted if predicted else 0.0
        recall = tp / truth[status] if truth[status] else 0.0
        f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
        per[status] = {"precision": round(precision, 4), "recall": round(recall, 4), "f1": round(f1, 4), "support": truth[status]}
    macro = sum(item["f1"] for item in per.values()) / len(per)
    return {
        "n": len(selected),
        "accuracy": round(accuracy / len(selected), 4) if selected else 0.0,
        "macro_f1": round(macro, 4),
        "matrix": {status: dict(matrix[status]) for status in matrix},
        "per_verdict": per,
    }


def _ranking_metrics(rows: list[dict]) -> dict:
    triads: dict[int, list[dict]] = defaultdict(list)
    for row in rows:
        triads[row["triad"]].append(row)
    quality = {"strong": 2, "partial": 1, "weak": 0}
    pairs = 0
    correct = 0
    for items in triads.values():
        if len(items) != 3:
            continue
        for left in range(len(items)):
            for right in range(left + 1, len(items)):
                a, b = items[left], items[right]
                if quality[a["answer"]] == quality[b["answer"]]:
                    continue
                expected = quality[a["answer"]] > quality[b["answer"]]
                a_first = tuple(a["ranking_key"]) < tuple(b["ranking_key"])
                pairs += 1
                correct += 1 if a_first == expected else 0
    return {"pairs": pairs, "accuracy": round(correct / pairs, 4) if pairs else 0.0}


def _ece(rows: list[dict], bins: int = 5) -> dict:
    selected = [row for row in rows if row["actual"] != "missing"]
    if not selected:
        return {"n": 0, "ece": 0.0, "bins": []}
    grouped: dict[int, list[dict]] = defaultdict(list)
    for row in selected:
        index = min(bins - 1, int(max(0.0, min(1.0, row["confidence"])) * bins))
        grouped[index].append(row)
    total = len(selected)
    error = 0.0
    out = []
    for index in range(bins):
        items = grouped.get(index, [])
        if not items:
            continue
        confidence = sum(item["confidence"] for item in items) / len(items)
        accuracy = sum(1 for item in items if item["expected"] == item["actual"]) / len(items)
        error += (len(items) / total) * abs(confidence - accuracy)
        out.append(
            {
                "bin": index,
                "n": len(items),
                "confidence": round(confidence, 4),
                "accuracy": round(accuracy, 4),
            }
        )
    return {"n": total, "ece": round(error, 4), "bins": out}


def evaluate(entries: list[dict], root: Path) -> dict:
    rows = []
    for entry in entries:
        materialize(entry, root)
        rows.append(run_one(entry, root))
    claim_rows = [
        {"split": row["split"], "role": row["role"], "format": row["format"], **claim}
        for row in rows
        for claim in row["claims"]
    ]
    results = {
        "version": 1,
        "generated_by": "scripts/run_calibration.py",
        "candidates": len(rows),
        "claims": len(claim_rows),
        "thresholds": {
            "RUBRIC_PASS": scoring.RUBRIC_PASS,
            "RUBRIC_PARTIAL": scoring.RUBRIC_PARTIAL,
            "RUBRIC_MIN_HITS": scoring.RUBRIC_MIN_HITS,
            "SPECIFIC_MIN": scoring.SPECIFIC_MIN,
            "TEST_TOLERANCE": verify.TEST_TOLERANCE,
            "TEST_SLACK": verify.TEST_SLACK,
            "COVERAGE_VERIFIED": verify.COVERAGE_VERIFIED,
        },
        "splits": {},
        "role_detection": {},
    }
    for split in ("all", "dev", "test"):
        subset = [row for row in rows if split == "all" or row["split"] == split]
        subset_claims = [
            {"split": row["split"], "role": row["role"], "format": row["format"], **claim}
            for row in subset
            for claim in row["claims"]
        ]
        results["splits"][split] = {
            "candidates": len(subset),
            "claims": len(subset_claims),
            "claim_confusion": _confusion(subset_claims),
            "claim_status": _per_status(subset_claims),
            "claim_by_kind": _by_kind(subset_claims),
            "claim_by_format": _by_field(subset_claims, "format"),
            "claim_by_role": _by_field(subset_claims, "role"),
            "extraction_confidence": _ece(subset_claims),
            "verdict": _verdict_metrics(subset, split),
            "ranking": _ranking_metrics(subset),
        }
    detected = Counter(row["role_detected"] for row in rows)
    results["role_detection"] = dict(sorted(detected.items()))
    results["roles"] = dict(sorted(Counter(row["role"] for row in rows).items()))
    results["formats"] = dict(sorted(Counter(row["format"] for row in rows).items()))
    results["per_candidate"] = rows
    return results


def _table(header: list[str], rows: list[list[str]]) -> str:
    out = ["| " + " | ".join(header) + " |", "|" + "|".join("---" for _ in header) + "|"]
    for row in rows:
        out.append("| " + " | ".join(str(item) for item in row) + " |")
    return "\n".join(out)


def render_report(results: dict) -> str:
    test = results["splits"]["test"]
    dev = results["splits"]["dev"]
    rows = results["per_candidate"]
    role_correct = sum(1 for row in rows if row["role"] == row["role_detected"])
    format_rows = []
    for name in sorted(results["formats"]):
        subset = [row for row in rows if row["format"] == name]
        matched = sum(
            1
            for row in subset
            for claim in row["claims"]
            if claim["actual"] == claim["expected"]
        )
        total = sum(len(row["claims"]) for row in subset)
        format_rows.append([name, len(subset), round(matched / total, 4) if total else "-"])

    def contradicted_metric(value: dict, key: str):
        stats = value["contradicted"]
        if stats["support"] == 0 and stats["predicted"] == 0:
            return "n/a"
        return stats[key]

    lines = [
        "# Calibration report",
        "",
        "Generated by `scripts/run_calibration.py` from `calibration/manifest.json`.",
        "The dev split is for looking; the test split is the one to quote.",
        "",
        "## Headline",
        "",
        _table(
            ["metric", "dev", "test"],
            [
                ["candidates", dev["candidates"], test["candidates"]],
                ["claims", dev["claims"], test["claims"]],
                ["claim accuracy", dev["claim_confusion"]["accuracy"], test["claim_confusion"]["accuracy"]],
                ["contradiction precision", dev["claim_status"]["contradicted"]["precision"], test["claim_status"]["contradicted"]["precision"]],
                ["contradiction recall", dev["claim_status"]["contradicted"]["recall"], test["claim_status"]["contradicted"]["recall"]],
                ["verdict accuracy", dev["verdict"]["accuracy"], test["verdict"]["accuracy"]],
                ["verdict macro F1", dev["verdict"]["macro_f1"], test["verdict"]["macro_f1"]],
                ["ranking pairwise accuracy", dev["ranking"]["accuracy"], test["ranking"]["accuracy"]],
                ["extraction ECE", dev["extraction_confidence"]["ece"], test["extraction_confidence"]["ece"]],
            ],
        ),
        "",
        "## Role detection (all candidates)",
        "",
        _table(
            ["correct", "candidates", "accuracy"],
            [[role_correct, len(rows), round(role_correct / len(rows), 4) if rows else "-"]],
        ),
        "",
        "## Verdict confusion (test)",
        "",
        _table(
            ["expected \\ predicted", "Author", "Inconclusive", "Not Author"],
            [
                [expected] + [test["verdict"]["matrix"][expected].get(predicted, 0) for predicted in ("Author", "Inconclusive", "Not Author")]
                for expected in ("Author", "Inconclusive", "Not Author")
            ],
        ),
        "",
        "## Claim status by type (test)",
        "",
        _table(
            ["type", "n", "precision", "recall", "F1", "support"],
            [
                [
                    kind,
                    value["n"],
                    contradicted_metric(value, "precision"),
                    contradicted_metric(value, "recall"),
                    contradicted_metric(value, "f1"),
                    value["contradicted"]["support"],
                ]
                for kind, value in test["claim_by_kind"].items()
            ],
        ),
        "",
        "Precision and recall in the table above are for the **contradicted** class:",
        "the class where a mistake is an accusation. `n/a` means the split",
        "contained no contradictable claim of that type, not that the engine failed.",
        "",
        "## By format (all candidates)",
        "",
        _table(["format", "n", "claim accuracy"], format_rows),
        "",
        "## Roles covered",
        "",
        _table(
            ["role", "candidates", "claim accuracy (test)"],
            [[role, results["roles"].get(role, 0), test["claim_by_role"].get(role, {}).get("accuracy", "-")] for role in sorted(results["roles"])],
        ),
        "",
        "## Thresholds in force",
        "",
        _table(
            ["constant", "value"],
            [[name, value] for name, value in results["thresholds"].items()],
        ),
        "",
        "## Method and limits",
        "",
        "- Labels come from construction: the generator decides which technologies are",
        "  present, how many test functions exist, whether the build failed and who",
        "  authored the commits, then writes the resume from those facts.",
        "- Answers are scripted as strong, partial and weak. This measures scoring and",
        "  decision consistency; it does not estimate the distribution of human answers.",
        "- There is one project per candidate, so project-count effects on ranking are",
        "  not exercised here. They are covered by the adjudicated sample set.",
        "- Every triad differs only by answer quality, so ranking is checked pairwise",
        "  inside the triad.",
        "",
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, default=0, help="only the first N candidates, for a smoke run")
    parser.add_argument("--root", default=os.path.join(os.path.dirname(os.path.dirname(__file__)), "calibration", "generated"))
    parser.add_argument("--no-write", action="store_true")
    args = parser.parse_args(argv)
    entries = json.loads(MANIFEST.read_text(encoding="utf-8"))["candidates"]
    if args.limit:
        entries = entries[: args.limit]
    root = Path(args.root)
    remove_tree(root)
    root.mkdir(parents=True)
    results = evaluate(entries, root)
    if not args.no_write:
        RESULTS.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
        REPORT.write_text(render_report(results) + "\n", encoding="utf-8")
    test = results["splits"]["test"]
    print(
        "candidates=%d claims=%d test_claim_acc=%s test_verdict_acc=%s contradiction_p=%s contradiction_r=%s ranking=%s"
        % (
            results["candidates"],
            results["claims"],
            test["claim_confusion"]["accuracy"],
            test["verdict"]["accuracy"],
            test["claim_status"]["contradicted"]["precision"],
            test["claim_status"]["contradicted"]["recall"],
            test["ranking"]["accuracy"],
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
