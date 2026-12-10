"""A local provenance viewer for a finished harness run.

    .venv\\Scripts\\python.exe app\\viewer.py --run starter-kit\\runs\\v2-01

It reads only the files the harness wrote (brief, notes, report, transcript,
validation, latency) plus the checked-out repositories in the run's `data`
folder. Every number in the report can be traced to the file lines, commit,
build log or answer it cites, in one click. Nothing here runs during an
interview, so it cannot affect a score.

Standard library only: no server framework, no network access, and the server
listens on 127.0.0.1.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEMPLATE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "viewer.html")
MAX_LOG_CHARS = 20000
MAX_COMMIT_CHARS = 12000


def _read_json(path: str, default):
    try:
        with open(path, "r", encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, json.JSONDecodeError):
        return default


def _read_text(path: str, limit: int = 60000) -> str:
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as handle:
            return handle.read(limit)
    except OSError:
        return ""


def _turns(transcript: dict) -> list[dict]:
    turns: list[dict] = []
    question = ""
    for call in transcript.get("calls", []):
        method = call.get("method")
        if method == "suggest" and call.get("result"):
            question = call["result"].get("question") or question
        elif method == "asked":
            question = (call.get("params") or {}).get("question") or question
        elif method == "record":
            result = call.get("result") or {}
            assessment = result.get("assessment") or ""
            match = re.search(r"\blevel (\d)\b", assessment, re.IGNORECASE)
            turns.append(
                {
                    "number": len(turns) + 1,
                    "question": question,
                    "answer": (call.get("params") or {}).get("candidate_answer") or "",
                    "assessment": assessment,
                    "follow_up": result.get("follow_up"),
                    "evidence": result.get("evidence") or [],
                    "level": int(match.group(1)) if match else None,
                    "seconds": call.get("seconds"),
                }
            )
    return turns


def load_run(run_dir: str) -> dict:
    run_dir = os.path.abspath(run_dir)
    transcript = _read_json(os.path.join(run_dir, "transcript.json"), {})
    brief = _read_json(os.path.join(run_dir, "brief.json"), {})
    notes = _read_json(os.path.join(run_dir, "notes.json"), {})
    report = _read_json(os.path.join(run_dir, "report.json"), {})
    validation = _read_json(os.path.join(run_dir, "validation.json"), {})
    latency = _read_json(os.path.join(run_dir, "latency.json"), {})
    data = os.path.join(run_dir, "data")
    return {
        "run": {
            "folder": os.path.basename(run_dir.rstrip("\\/")),
            "path": run_dir,
            "candidate": transcript.get("candidate"),
            "interview_mode": transcript.get("interview_mode"),
            "mode": transcript.get("mode"),
            "failure": transcript.get("failure"),
            "has_data": os.path.isdir(data),
        },
        "validation": validation,
        "latency": latency,
        "brief": brief,
        "notes": notes,
        "report": report,
        "turns": _turns(transcript),
        "resume": _read_text(os.path.join(data, "resume.txt")),
        "job_description": _read_text(os.path.join(data, "job_description.md")),
        "model_note": _model_note(brief),
    }


def _model_note(brief: dict) -> str:
    summary = brief.get("summary") or ""
    match = re.search(r"Job requirements: [^.]*\.", summary)
    return match.group(0) if match else ""


def _inside(root: str, *parts: str) -> str | None:
    """Resolve a path and refuse to leave `root`, for the repository viewer."""
    parts = [part for part in parts if part]
    for part in parts:
        if os.path.isabs(part) or ".." in part.replace("\\", "/").split("/"):
            return None
    target = os.path.realpath(os.path.join(root, *parts))
    guard = os.path.realpath(root) + os.sep
    if not target.startswith(guard):
        return None
    return target


def read_code(run_dir: str, repo: str, path: str, start: int, end: int) -> dict:
    repos = os.path.join(os.path.abspath(run_dir), "data", "repos")
    target = _inside(repos, repo, path)
    if target is None:
        return {"error": "That path is outside the run's repositories."}
    if not os.path.isfile(target):
        return {"error": "No such file in the checked-out repository: %s/%s" % (repo, path)}
    text = _read_text(target, 4 * 1024 * 1024)
    lines = text.splitlines()
    start = max(1, start)
    end = min(max(start, end), len(lines))
    return {
        "kind": "code",
        "title": "%s/%s lines %d-%d" % (repo, path, start, end),
        "lines": [{"number": number, "text": lines[number - 1]} for number in range(start, end + 1)],
        "highlight": [start, end],
    }


def read_build(run_dir: str, repo: str) -> dict:
    root = os.path.join(os.path.abspath(run_dir), "data", "build_results")
    target = _inside(root, repo)
    if target is None or not os.path.isdir(target):
        return {"error": "No build result for the repo %r." % repo}
    pieces = []
    for name in ("build.log", "run_output.txt"):
        text = _read_text(os.path.join(target, name), MAX_LOG_CHARS)
        if text:
            pieces.append("=== %s ===\n%s" % (name, text))
    if not pieces:
        return {"error": "The build folder for %r is empty." % repo}
    return {"kind": "build", "title": "build output: %s" % repo, "text": "\n\n".join(pieces)}


def read_commit(run_dir: str, repo: str, commit: str) -> dict:
    root = os.path.join(os.path.abspath(run_dir), "data", "repos")
    target = _inside(root, repo)
    if target is None or not os.path.isdir(target):
        return {"error": "No repository %r in this run." % repo}
    if not re.fullmatch(r"[0-9a-f]{7,40}", commit or ""):
        return {"error": "That is not a commit id."}
    try:
        done = subprocess.run(
            ["git", "-C", target, "show", "--stat", "--format=%H%n%an <%ae>%n%ad%n%s", commit],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=20,
        )
    except (OSError, subprocess.SubprocessError) as error:
        return {"error": "git could not run: %s" % error}
    if done.returncode != 0:
        return {"error": "That commit does not resolve in %r: %s" % (repo, done.stderr.strip())}
    return {
        "kind": "commit",
        "title": "commit %s in %s" % (commit[:10], repo),
        "text": done.stdout[:MAX_COMMIT_CHARS],
    }


def render(payload: dict) -> str:
    with open(TEMPLATE, "r", encoding="utf-8") as handle:
        template = handle.read()
    encoded = json.dumps(payload, ensure_ascii=False).replace("</", "<\\/")
    return template.replace("__RUN_JSON__", encoded)


class Handler(BaseHTTPRequestHandler):
    run_dir = ""

    def log_message(self, fmt, *args):  # keep the terminal quiet
        pass

    def _send(self, body: bytes, kind: str, code: int = 200):
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path == "/":
            body = render(load_run(self.run_dir)).encode("utf-8")
            self._send(body, "text/html; charset=utf-8")
            return
        if parsed.path == "/api/evidence":
            query = parse_qs(parsed.query)
            kind = (query.get("kind") or [""])[0]
            repo = (query.get("repo") or [""])[0]
            if kind == "code":
                try:
                    start = int((query.get("start") or ["1"])[0])
                    end = int((query.get("end") or ["1"])[0])
                except ValueError:
                    start, end = 1, 1
                result = read_code(self.run_dir, repo, (query.get("path") or [""])[0], start, end)
            elif kind == "build":
                result = read_build(self.run_dir, repo)
            elif kind == "commit":
                result = read_commit(self.run_dir, repo, (query.get("commit") or [""])[0])
            else:
                result = {"error": "Unknown evidence kind."}
            self._send(json.dumps(result, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")
            return
        self._send(b'{"error":"not found"}', "application/json", 404)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Show every claim of a finished run next to the evidence it cites.")
    parser.add_argument("--run", required=True, help="a run folder written by the harness")
    parser.add_argument("--port", type=int, default=8765, help="port to listen on (0 picks a free one)")
    parser.add_argument("--no-browser", action="store_true", help="do not open a browser")
    args = parser.parse_args(argv)

    run_dir = os.path.abspath(args.run)
    if not os.path.isfile(os.path.join(run_dir, "transcript.json")):
        print("harness: %s has no transcript.json; point --run at a finished run." % run_dir, file=sys.stderr)
        return 3

    Handler.run_dir = run_dir
    server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    url = "http://127.0.0.1:%d/" % server.server_address[1]
    print("Provenance viewer for %s" % run_dir)
    print("Open %s (Ctrl-C to stop)" % url)
    if not args.no_browser:
        try:
            webbrowser.open(url)
        except Exception:
            pass
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
