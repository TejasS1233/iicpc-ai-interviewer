"""Command line for real use outside the hackathon harness.

Commands:
    resume   parse a resume (txt, md, pdf, docx), write a review file or apply one
    job      parse a job description, show requirements and the detected role
    interview  run one interview against a local resume, job and repositories
    ui       open the local web UI for the whole interview flow
    serve    speak the harness JSON-lines protocol on stdin/stdout
    rank     rank finished report files with the same deterministic key
    verify-report  verify a report's proof chain or a ranking certificate offline

The runtime still uses only the Python standard library.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from app import copilot
from app.engine import report_proof, security
from app.engine import resume as resume_mod
from app.ingest import roles
from app.ingest.resume import ReviewError


def _emit(value) -> None:
    sys.stdout.write(json.dumps(value, indent=2, ensure_ascii=True) + "\n")


def _resume_summary(doc) -> dict:
    return {
        "name": doc.name,
        "contact": doc.contact,
        "source": doc.source,
        "confidence": doc.confidence,
        "reviewed": doc.reviewed,
        "warnings": doc.warnings,
        "needs_confirmation": doc.needs_confirmation,
        "skills": list(doc.skills),
        "projects": [project.to_dict() for project in doc.projects],
        "experiences": [project.to_dict() for project in doc.experiences],
    }


def cmd_resume(args) -> int:
    review = resume_mod.parse(args.path, review_path=args.review, pages=args.pages)
    if args.write_review:
        payload = resume_mod.review_payload(review)
        out = Path(args.write_review)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        sys.stderr.write("wrote review template: %s\n" % out)
    _emit(_resume_summary(review))
    return 0


def cmd_job(args) -> int:
    text = resume_mod.read_text(args.path)
    requirements = resume_mod.requirement_lines(args.path)
    profile = roles.detect_profile(" ".join([text] + [item.text for item in requirements]))
    findings = security.scan_text(text, "job_description")
    _emit(
        {
            "role": roles.role_payload(profile),
            "requirements": [item.to_dict() for item in requirements],
            "injection": [
                {
                    "line": finding.start_line,
                    "kind": finding.kind,
                    "quote": finding.quote,
                }
                for finding in findings
            ],
        }
    )
    return 0


def _repo_specs(specs: list[str]) -> list[dict]:
    repos: list[dict] = []
    for spec in specs:
        if "=" in spec and not spec.startswith(("http://", "https://", "git@")):
            name, target = spec.split("=", 1)
            name = name.strip()
        else:
            target = spec
            cleaned = spec.rstrip("/").split("/")[-1]
            name = cleaned[:-4] if cleaned.endswith(".git") else cleaned
        target = target.strip()
        if not name:
            raise SystemExit("cannot derive a repository name from %r; use NAME=PATH" % spec)
        is_url = target.startswith(("http://", "https://", "ssh://", "git://", "git@"))
        repos.append(
            {
                "name": name,
                "url": target if is_url else "",
                "path": "" if is_url else target,
            }
        )
    return repos


def _read_answers(path: str) -> list[str]:
    raw = Path(path).read_text(encoding="utf-8")
    stripped = raw.strip()
    if stripped.startswith("["):
        try:
            value = json.loads(stripped)
        except json.JSONDecodeError:
            value = None
        if isinstance(value, list) and all(isinstance(item, str) for item in value):
            return value
        if isinstance(value, list):
            return [str(item.get("answer", "")) if isinstance(item, dict) else str(item) for item in value]
    return [line.strip() for line in raw.splitlines() if line.strip()]


def _write_run(out_dir: str, payload: dict) -> None:
    folder = Path(out_dir)
    folder.mkdir(parents=True, exist_ok=True)
    for name, value in payload.items():
        (folder / ("%s.json" % name)).write_text(
            json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )


def cmd_interview(args) -> int:
    if args.fetch:
        os.environ["INTERVIEW_ALLOW_NETWORK"] = "1"
    repos = _repo_specs(args.repo or [])
    resume_path = args.resume
    lower = resume_path.lower()
    resume_params = {
        "text_path": "" if lower.endswith((".pdf", ".docx")) else resume_path,
        "pdf_path": resume_path if lower.endswith(".pdf") else "",
        "docx_path": resume_path if lower.endswith(".docx") else "",
        "pages": args.pages,
        "review_path": args.review or "",
    }
    build_results = []
    if args.build_results:
        build_results = json.loads(Path(args.build_results).read_text(encoding="utf-8"))
    interviewer = copilot.Interviewer()
    brief = interviewer.start(
        resume_params,
        repos,
        {"path": args.job},
        build_results,
        args.mode,
    )
    print("Brief: %s" % brief.get("summary", ""))
    print("Role: %s (%s), seniority: %s" % (brief["role"]["title"], brief["role"]["id"], brief["role"].get("seniority", "unspecified")))
    for warning in brief.get("ingestion", {}).get("warnings", []):
        print("Warning: %s" % warning)

    answers = _read_answers(args.answers) if args.answers else []
    answer_index = 0
    transcript: list[dict] = []
    for turn in range(1, copilot.MAX_QUESTIONS + 1):
        suggestion = interviewer.suggest()
        question = suggestion.get("question")
        if not question:
            print("No further question: %s" % suggestion.get("reason", ""))
            break
        if args.mode == "ai_only":
            if answer_index >= len(answers):
                print("No more answers in --answers; stopping before question %d." % turn)
                break
            print("\nQ%d: %s" % (turn, question))
            chosen = question
        else:
            print("\nSuggested Q%d: %s" % (turn, question))
            print("Reason: %s" % suggestion.get("reason", ""))
            if args.answers and answer_index < len(answers):
                answer = answers[answer_index]
                answer_index += 1
                chosen = question
                print("Candidate: %s" % answer)
                interviewer.asked(chosen)
            else:
                try:
                    typed = input("Question [Enter = suggested, /end = stop]: ").strip()
                except (EOFError, KeyboardInterrupt):
                    typed = "/end"
                if typed.lower() == "/end":
                    break
                chosen = typed or question
                interviewer.asked(chosen)
                try:
                    answer = input("Candidate answer: ").strip()
                except (EOFError, KeyboardInterrupt):
                    answer = ""
                if not answer:
                    print("Empty answer recorded as no answer.")
        if args.mode == "ai_only":
            answer = answers[answer_index]
            answer_index += 1
            print("Candidate: %s" % answer)
            interviewer.asked(chosen)
        result = interviewer.record(answer)
        transcript.append(
            {
                "turn": turn,
                "question": chosen,
                "answer": answer,
                "assessment": result.get("assessment", ""),
                "follow_up": result.get("follow_up"),
            }
        )
        print("Feedback: %s" % result.get("assessment", ""))
        if result.get("follow_up"):
            print("Follow-up: %s" % result["follow_up"])

    notes = interviewer.notes()
    report = interviewer.report()
    payload = {"brief": brief, "notes": notes, "report": report, "transcript": transcript}
    if args.out:
        _write_run(args.out, payload)
    print("\nVerdict: %s" % report.get("verdict"))
    print("Summary: %s" % report.get("summary", ""))
    print("Report: %s" % json.dumps(report, ensure_ascii=True))
    print("Notes: %s" % json.dumps(notes, ensure_ascii=True))
    return 0


def cmd_rank(args) -> int:
    reports = []
    for path in args.reports:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        if isinstance(data, dict) and "report" in data:
            data = data["report"]
        entry = {"candidate": Path(path).stem, "report": data}
        reports.append(entry)
    result = copilot.Interviewer().rank({"path": args.job or ""}, reports)
    _emit(result)
    return 0


def cmd_verify_report(args) -> int:
    data = json.loads(Path(args.path).read_text(encoding="utf-8"))
    payload: dict = {}
    ok = True
    report = data.get("report") if isinstance(data, dict) and isinstance(data.get("report"), dict) else data
    if isinstance(report, dict) and "report_certificate" in report:
        valid, problems = report_proof.verify_report(report)
        payload["report"] = {
            "ok": valid,
            "problems": problems,
            "summary": report_proof.summary(report),
        }
        ok = ok and valid
    if isinstance(data, dict) and isinstance(data.get("certificate"), dict):
        cert = data["certificate"]
        if cert.get("kind") == "ranking":
            valid, problems = report_proof.verify_ranking_certificate(cert)
            payload["ranking"] = {
                "ok": valid,
                "problems": problems,
                "entries": len(cert.get("entries") or []),
                "digest": cert.get("digest", ""),
            }
            ok = ok and valid
    if not payload:
        raise ValueError(
            "no report_certificate or ranking certificate was found in %s" % args.path
        )
    _emit(payload)
    return 0 if ok else 1


def cmd_ui(args) -> int:
    from app import ui

    argv = ["--port", str(args.port)]
    if args.runs_dir:
        argv += ["--runs-dir", args.runs_dir]
    if args.no_browser:
        argv.append("--no-browser")
    return ui.main(argv)


def cmd_demo(args) -> int:
    from scripts import seed_demo_ui

    runs_dir = args.runs_dir or os.path.join(str(Path(__file__).resolve().parents[1]), "ui-runs")
    result = seed_demo_ui.seed(runs_dir)
    _emit(result)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m app.cli", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    resume_parser = sub.add_parser("resume", help="parse a resume and print its structure")
    resume_parser.add_argument("path")
    resume_parser.add_argument("--pages", help='PDF pages for one resume, for example "2-4" or "2,4"')
    resume_parser.add_argument("--review", help="apply a review JSON file")
    resume_parser.add_argument("--write-review", help="write a review template to this path")
    resume_parser.set_defaults(func=cmd_resume)

    job_parser = sub.add_parser("job", help="parse a job description and detect its role")
    job_parser.add_argument("path")
    job_parser.set_defaults(func=cmd_job)

    interview = sub.add_parser("interview", help="run one interview")
    interview.add_argument("--resume", required=True, help="resume.txt, .md, .pdf or .docx")
    interview.add_argument("--pages", help='PDF pages for one resume, for example "2-4" or "2,4"')
    interview.add_argument("--review", help="apply a review JSON file to the resume")
    interview.add_argument("--job", required=True, help="job description file")
    interview.add_argument("--repo", action="append", default=[], help="local path, URL, or NAME=PATH")
    interview.add_argument("--fetch", action="store_true", help="allow cloning repository URLs from the network")
    interview.add_argument("--answers", help="JSON list or text file of answers (for scripted or ai_only runs)")
    interview.add_argument("--build-results", help="JSON build_results list, same shape as the harness")
    interview.add_argument("--mode", choices=["copilot", "ai_only"], default="copilot")
    interview.add_argument("--out", help="folder for brief.json, notes.json, report.json, transcript.json")
    interview.set_defaults(func=cmd_interview)

    rank_parser = sub.add_parser("rank", help="rank finished report files")
    rank_parser.add_argument("--reports", nargs="+", required=True)
    rank_parser.add_argument("--job", help="job description path (not read by rank in this version)")
    rank_parser.set_defaults(func=cmd_rank)

    verify_parser = sub.add_parser(
        "verify-report",
        help="verify a whole-report proof chain or ranking certificate offline",
    )
    verify_parser.add_argument("path", help="report.json, run folder payload, or rank output JSON")
    verify_parser.set_defaults(func=cmd_verify_report)

    ui_parser = sub.add_parser("ui", help="open the local web UI for the whole interview flow")
    ui_parser.add_argument("--port", type=int, default=8770, help="port to listen on 127.0.0.1 (0 picks a free one)")
    ui_parser.add_argument("--runs-dir", default="", help="folder for saved UI runs (default: ui-runs/)")
    ui_parser.add_argument("--no-browser", action="store_true", help="do not open a browser")
    ui_parser.set_defaults(func=cmd_ui)

    demo_parser = sub.add_parser("demo", help="seed one complete demo run for the local web UI")
    demo_parser.add_argument("--runs-dir", default="", help="folder for saved UI runs (default: ui-runs/)")
    demo_parser.set_defaults(func=cmd_demo)

    serve = sub.add_parser("serve", help="speak the harness JSON-lines protocol")
    serve.set_defaults(func=lambda _args: copilot.main() or 0)
    return parser


def load_dotenv(path: str | None = None) -> list[str]:
    """Read KEY=VALUE lines from the local .env file without overriding the environment."""
    env_path = Path(path) if path else Path(__file__).resolve().parents[1] / ".env"
    loaded: list[str] = []
    if not env_path.is_file():
        return loaded
    try:
        lines = env_path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return loaded
    for line in lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        if stripped.startswith("export "):
            stripped = stripped[7:].strip()
        key, value = stripped.split("=", 1)
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        if not key or key in os.environ:
            continue
        os.environ[key] = value
        loaded.append(key)
    return loaded


def main(argv=None) -> int:
    load_dotenv()
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args) or 0)
    except (OSError, ValueError, ReviewError) as error:
        sys.stderr.write("error: %s\n" % error)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
