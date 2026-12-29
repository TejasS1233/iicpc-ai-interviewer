"""The local UI server: static page, guarded API, full session flow and saved runs."""
from __future__ import annotations

import base64
import io
import json
import os
import re
import shutil
import subprocess
import threading
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

import pytest

from app import cli, ui, viewer

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "starter-kit" / "candidates" / "candidate_01"
SAMPLE2 = ROOT / "starter-kit" / "candidates" / "candidate_02"


@pytest.fixture()
def server(tmp_path):
    app = ui.UiApp(str(tmp_path / "runs"))
    httpd, app = ui.make_server(0, app=app)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    base = "http://127.0.0.1:%d" % httpd.server_address[1]
    try:
        yield base, app
    finally:
        httpd.shutdown()
        httpd.server_close()
        thread.join(timeout=5)


_TOKENS: dict[str, str] = {}


def _request(base, path, payload=None, headers=None):
    data = None
    request_headers = dict(headers or {})
    if path.startswith("/api/session/") and not path.startswith("/api/session/start"):
        token = _TOKENS.get(base)
        if token:
            request_headers.setdefault("X-Session-Token", token)
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        request_headers.setdefault("Content-Type", "application/json")
    request = urllib.request.Request(base + path, data=data, headers=request_headers, method="POST" if data is not None else "GET")
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            status, response_headers, body = response.status, response.headers, response.read()
    except urllib.error.HTTPError as error:
        status, response_headers, body = error.code, error.headers, error.read()
    if path == "/api/session/start" and status == 200:
        try:
            token = json.loads(body.decode("utf-8")).get("token")
        except (ValueError, UnicodeDecodeError):
            token = None
        if isinstance(token, str) and token:
            _TOKENS[base] = token
    return status, response_headers, body


def _json(base, path, payload=None):
    status, _headers, body = _request(base, path, payload)
    return status, json.loads(body.decode("utf-8"))


def test_the_ui_command_is_registered():
    args = cli.build_parser().parse_args(["ui", "--no-browser", "--port", "0"])
    assert args.func is cli.cmd_ui
    assert args.port == 0
    assert args.no_browser is True


def test_the_page_is_local_and_sends_a_strict_policy(server):
    base, _app = server
    status, headers, body = _request(base, "/")
    assert status == 200
    html = body.decode("utf-8")
    assert "Evident" in html
    assert '<div id="root">' in html
    assert "Content-Security-Policy" in headers
    assert "default-src 'self'" in headers["Content-Security-Policy"]
    assert "http://" not in html.replace("http://127.0.0.1", "")
    assert "https://" not in html
    assets = re.findall(r'(?:src|href)="(/assets/[^"]+)"', html)
    assert assets, html
    for asset in assets:
        code, _headers, content = _request(base, asset)
        assert code == 200, asset
        assert content
    code, _headers, content = _request(base, "/favicon.svg")
    assert code == 200 and content
    # The old single-page UI stays available under /static for the fallback path.
    for name in ("app.js", "styles.css", "favicon.svg"):
        code, _headers, content = _request(base, "/static/" + name)
        assert code == 200
        assert content
    status, _headers, body = _request(base, "/static/../../app/ui.py")
    assert status == 404
    status, _headers, body = _request(base, "/assets/../../app/ui.py")
    assert status == 404
    status, _headers, body = _request(base, "/api/health")
    assert status == 200 and json.loads(body)["ok"] is True


def test_static_assets_load_no_remote_content(server):
    base, _app = server
    status, _headers, body = _request(base, "/")
    assert status == 200
    html = body.decode("utf-8")
    paths = ["/static/app.js", "/static/styles.css"] + re.findall(r'(?:src|href)="(/assets/[^"]+)"', html)
    for path in paths:
        _code, _headers, content = _request(base, path)
        text = content.decode("utf-8", errors="ignore")
        assert "@import" not in text if not path.endswith(".css") else True
        assert "url(http" not in text
        assert "fetch('http" not in text and 'fetch("http' not in text
        assert "src=\"http" not in text and "src='http" not in text
        assert "cdn." not in text


def test_the_ui_script_parses():
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not installed")
    source = ROOT / "app" / "ui" / "app.js"
    done = subprocess.run([node, "--check", str(source)], capture_output=True, text=True)
    assert done.returncode == 0, done.stderr[-2000:]


def test_foreign_origins_are_refused(server):
    base, _app = server
    status, _headers, body = _request(base, "/api/meta", headers={"Origin": "http://evil.example"})
    assert status == 403
    status, _headers, body = _request(
        base,
        "/api/job/parse",
        {"text": "Requirements:\n- Python"},
        headers={"Origin": "http://evil.example"},
    )
    assert status == 403


def test_non_json_posts_are_refused(server):
    base, _app = server
    request = urllib.request.Request(
        base + "/api/resume/parse",
        data=b"text=hello",
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        method="POST",
    )
    with pytest.raises(urllib.error.HTTPError) as caught:
        urllib.request.urlopen(request, timeout=30)
    assert caught.value.code == 400


def test_meta_lists_workspace_and_model_state(server):
    base, app = server
    status, meta = _json(base, "/api/meta")
    assert status == 200
    assert meta["max_questions"] == 10
    assert meta["offline"] is True
    assert meta["runs_dir"] == app.runs_dir
    assert meta["bind"] == "127.0.0.1"
    assert "configured" in meta["model"]
    assert meta["constants"]["author_min_verified"] == 2
    assert meta["sample"]["resume"].endswith("resume.txt")
    assert meta["sample"]["job"].endswith("job_description.md")


def test_resume_and_job_parse_from_text_and_upload(server):
    base, app = server
    resume_text = "Aarav Sharma\naarav@example.com\n\nPROJECTS\nLedger Tool\n- Built a Python ledger tool with SQLite storage and 12 unit tests.\n\nSKILLS\nPython, SQLite, Docker\n"
    status, parsed = _json(base, "/api/resume/parse", {"text": resume_text})
    assert status == 200, parsed
    assert parsed["name"] == "Aarav Sharma"
    assert parsed["projects"], parsed
    assert "Python" in parsed["skills"]
    path = parsed["path"]
    assert path.startswith(str(Path(app.runs_dir) / "uploads"))

    blob = base64.b64encode(b"Requirements:\n- Python\n- SQLite\n").decode("ascii")
    status, uploaded = _json(base, "/api/upload", {"filename": "jd.md", "content_base64": blob})
    assert status == 200 and uploaded["bytes"] > 0
    status, job = _json(base, "/api/job/parse", {"path": uploaded["path"]})
    assert status == 200
    assert len(job["requirements"]) == 2
    assert job["role"]["id"]


def test_missing_files_and_empty_requests_return_clean_errors(server):
    base, _app = server
    status, body = _json(base, "/api/resume/parse", {"path": "does-not-exist.pdf"})
    assert status == 400 and "not found" in body["error"].lower()
    status, body = _json(base, "/api/resume/parse", {})
    assert status == 400
    status, body = _json(base, "/api/job/parse", {"text": "   "})
    assert status == 400
    status, body = _json(base, "/api/upload", {"filename": "x.txt", "content_base64": ""})
    assert status == 400


def test_multi_resume_pdf_asks_for_pages(server):
    holdout = ROOT / "scripts" / "holdout" / "harvard.pdf"
    if not holdout.exists():
        pytest.skip("holdout PDFs are local only")
    base, _app = server
    status, body = _json(base, "/api/resume/parse", {"path": str(holdout)})
    assert status == 409
    assert body.get("needs_pages") is True
    assert body.get("page_count", 0) > 1
    assert "plan" in body


def test_a_full_interview_flow_saves_a_runnable_report(server):
    base, app = server
    if not (SAMPLE / "resume.txt").exists():
        pytest.skip("starter-kit candidate files are missing")
    status, started = _json(
        base,
        "/api/session/start",
        {
            "resume": {"path": str(SAMPLE / "resume.txt")},
            "job": {"path": str(SAMPLE / "job_description.md")},
            "repos": [],
            "mode": "copilot",
        },
    )
    assert status == 200, started
    sid = started["id"]
    assert started["brief"]["summary"]
    assert started["brief"]["role"]["id"]

    status, suggestion = _json(base, "/api/session/%s/suggest" % sid, {})
    assert status == 200 and suggestion["question"]
    assert suggestion["reason"]

    status, asked = _json(base, "/api/session/%s/asked" % sid, {"question": suggestion["question"]})
    assert status == 200 and asked["question"] == suggestion["question"]

    answer = (
        "I built the notes tool in Python with the standard library. I chose SQLite for storage "
        "because it keeps the tool single file and makes tests deterministic."
    )
    status, turn = _json(base, "/api/session/%s/record" % sid, {"answer": answer})
    assert status == 200
    assert turn["number"] == 1
    assert turn["question"] == suggestion["question"]
    assert turn["assessment"]
    assert turn["area"]

    status, detail = _json(base, "/api/session/%s" % sid)
    assert status == 200 and len(detail["turns"]) == 1

    status, finished = _json(base, "/api/session/%s/finish" % sid, {})
    assert status == 200
    run_id = finished["run_id"]
    assert finished["report"]["verdict"]
    assert finished["report"]["heuristics"]
    summary = finished["report"]["certificate_summary"]
    assert summary["schema"] == "pcv1"
    assert summary["total"] >= 1 and summary["valid"] == summary["total"]
    assert finished["report"]["methods"]["pcv"] is True
    assert finished["report"]["methods"]["active_selection"]["enabled"] is False
    assert finished["notes"]

    run_dir = Path(app.runs_dir) / run_id
    for name in ("brief.json", "report.json", "notes.json", "transcript.json", "meta.json"):
        assert (run_dir / name).exists(), name
    assert (run_dir / "data" / "resume.txt").exists()
    assert (run_dir / "data" / "job_description.md").exists()
    transcript = json.loads((run_dir / "transcript.json").read_text(encoding="utf-8"))
    assert transcript["candidate"] and transcript["interview_mode"] == "copilot"

    status, runs = _json(base, "/api/runs")
    assert status == 200
    ids = [item["id"] for item in runs["runs"]]
    assert run_id in ids
    entry = next(item for item in runs["runs"] if item["id"] == run_id)
    assert entry["origin"] == "ui"
    assert entry["turns"] == 1
    assert entry["verdict"] == finished["report"]["verdict"]

    status, payload = _json(base, "/api/runs/%s" % run_id)
    assert status == 200
    assert payload["turns"][0]["answer"] == answer
    assert payload["report"]["verdict"] == finished["report"]["verdict"]
    assert payload["resume"]
    assert payload["job_description"]

    status, _headers, raw = _request(base, "/api/runs/%s/file?name=report.json" % run_id)
    assert status == 200
    assert json.loads(raw)["verdict"] == finished["report"]["verdict"]
    status, _headers, _raw = _request(base, "/api/runs/%s/file?name=../../app/ui.py" % run_id)
    assert status == 404

    status, headers, raw = _request(base, "/api/runs/%s/bundle" % run_id)
    assert status == 200
    assert headers["Content-Type"] == "application/zip"
    assert "attachment" in headers["Content-Disposition"]
    archive = zipfile.ZipFile(io.BytesIO(raw))
    names = set(archive.namelist())
    assert {
        "report.json",
        "brief.json",
        "transcript.json",
        "meta.json",
        "evidence.md",
        "certificates.json",
        "run_metadata.json",
    } <= names
    appendix = archive.read("evidence.md").decode("utf-8")
    assert "Evidence appendix" in appendix
    assert "Reader calibration" in appendix
    metadata = json.loads(archive.read("run_metadata.json"))
    assert metadata["run_id"] == run_id
    assert "report.json" in metadata["files"]
    certificates = json.loads(archive.read("certificates.json"))
    assert certificates["schema"] == "bundle-certificates1"
    status, _headers, _raw = _request(base, "/api/runs/missing-run/bundle")
    assert status == 404


def test_prefetch_returns_without_changing_the_session(server, monkeypatch):
    base, _app = server
    monkeypatch.delenv("INTERVIEW_MODEL_CMD", raising=False)
    if not (SAMPLE / "resume.txt").exists():
        pytest.skip("starter-kit candidate files are missing")
    status, started = _json(
        base,
        "/api/session/start",
        {
            "resume": {"path": str(SAMPLE / "resume.txt")},
            "job": {"path": str(SAMPLE / "job_description.md")},
            "repos": [],
            "mode": "copilot",
        },
    )
    assert status == 200, started
    sid = started["id"]
    status, suggestion = _json(base, "/api/session/%s/suggest" % sid, {})
    assert status == 200 and suggestion["question"]
    status, asked = _json(base, "/api/session/%s/asked" % sid, {"question": suggestion["question"]})
    assert status == 200 and asked["question"] == suggestion["question"]
    status, body = _json(base, "/api/session/%s/prefetch" % sid, {"answer": "I built the notes tool."})
    assert status == 200 and body["prefetched"] is False
    status, detail = _json(base, "/api/session/%s" % sid)
    assert status == 200
    assert detail["turns"] == []
    assert detail["question"] == suggestion["question"]


def test_sessions_survive_reload_and_validation_errors_are_clean(server):
    base, _app = server
    if not (SAMPLE / "resume.txt").exists():
        pytest.skip("starter-kit candidate files are missing")
    status, body = _json(base, "/api/session/start", {"resume": {"path": str(SAMPLE / "resume.txt")}, "job": {"path": str(SAMPLE / "job_description.md")}, "repos": [{"name": "", "url": "", "path": ""}]})
    assert status == 200
    sid = body["id"]
    status, detail = _json(base, "/api/session/%s" % sid)
    assert status == 200 and detail["id"] == sid and detail["status"] == "active"
    status, sessions = _json(base, "/api/sessions")
    assert status == 200 and any(item["id"] == sid for item in sessions["sessions"])
    status, body = _json(base, "/api/session/missing-id")
    assert status == 404
    status, body = _json(base, "/api/session/%s/record" % sid, {"answer": "hello"})
    assert status == 400 and "question" in body["error"].lower()
    status, body = _json(base, "/api/session/start", {"resume": {"path": str(SAMPLE / "resume.txt")}, "job": {"path": str(SAMPLE / "job_description.md")}, "mode": "weird"})
    assert status == 400


def test_session_roles_follow_the_interview_mode(server):
    base, _app = server
    if not (SAMPLE / "resume.txt").exists():
        pytest.skip("starter-kit candidate files are missing")
    payload = {
        "resume": {"path": str(SAMPLE / "resume.txt")},
        "job": {"path": str(SAMPLE / "job_description.md")},
        "repos": [],
    }
    status, body = _json(base, "/api/session/start", {**payload, "mode": "copilot"})
    assert status == 200
    assert body["role"] == "interviewer"
    assert body["roles"] == ["interviewer", "viewee"]
    status, body = _json(base, "/api/session/start", {**payload, "mode": "copilot", "role": "viewee"})
    assert status == 200 and body["role"] == "viewee"
    status, body = _json(base, "/api/session/start", {**payload, "mode": "ai_only"})
    assert status == 200
    assert body["role"] == "viewee"
    assert body["roles"] == ["viewee"]
    status, body = _json(base, "/api/session/start", {**payload, "mode": "ai_only", "role": "interviewer"})
    assert status == 400 and "interviewer" in body["error"].lower()


def test_an_open_interview_survives_a_server_restart(tmp_path):
    if not (SAMPLE / "resume.txt").exists():
        pytest.skip("starter-kit candidate files are missing")
    runs = str(tmp_path / "runs")
    payload = {
        "resume": {"path": str(SAMPLE / "resume.txt")},
        "job": {"path": str(SAMPLE / "job_description.md")},
        "repos": [],
        "mode": "copilot",
    }
    first = ui.UiApp(runs)
    started = first.start_session(payload)
    sid = started["id"]
    suggestion = first.suggest(sid)
    first.asked(sid, {"question": suggestion["question"]})
    turn = first.record(
        sid,
        {"answer": "I built the notes tool in Python with one JSON object per line so a cut-off save keeps older notes."},
    )
    assert turn["assessment"]
    # A weak answer makes the next suggestion a follow-up; ask it before the restart.
    pending = first.suggest(sid)
    first.asked(sid, {"question": pending["question"]})
    follow_answer = "Because the first screen the player sees must show the river and the raft clearly, so I changed the drawing order and the canvas size."

    # A new server on the same runs folder restores the open session.
    second = ui.UiApp(runs)
    detail = second.session_detail(sid)
    assert detail["status"] == "active"
    assert len(detail["turns"]) == 1
    assert detail["turns"][0]["answer"].startswith("I built the notes tool")
    assert detail["question"] == pending["question"]
    assert detail["suggestion"]["question"] == pending["question"]
    restored = second.record(sid, {"answer": follow_answer})
    control = first.record(sid, {"answer": follow_answer})
    assert restored["number"] == 2 == control["number"]
    assert second.suggest(sid)["question"] == first.suggest(sid)["question"]

    # A finished session is listed again without replaying the interview.
    finished = second.finish(sid)
    third = ui.UiApp(runs)
    listed = {item["id"]: item for item in third.sessions_list()["sessions"]}
    assert listed[sid]["status"] == "finished" and listed[sid]["run_id"] == finished["run_id"]
    assert third.session_detail(sid)["report"]["verdict"] == finished["report"]["verdict"]

    # Discarding a session removes it from the list and from disk.
    other = third.start_session(payload)
    third.discard(other["id"])
    assert not (Path(runs) / "sessions" / (other["id"] + ".json")).exists()
    fourth = ui.UiApp(runs)
    assert all(item["id"] != other["id"] for item in fourth.sessions_list()["sessions"])


def test_saved_run_keeps_its_repo_evidence_after_the_checkout_moves(tmp_path, corpus):
    if not (SAMPLE / "resume.txt").exists():
        pytest.skip("starter-kit candidate files are missing")
    checkout = tmp_path / "checkout" / "selfchat"
    shutil.copytree(corpus.repo_path("candidate_01", "selfchat"), checkout)
    head = subprocess.run(
        ["git", "-c", "safe.directory=*", "-C", str(checkout), "rev-parse", "HEAD"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    app = ui.UiApp(str(tmp_path / "runs"))
    started = app.start_session(
        {
            "resume": {"path": str(corpus.resume("candidate_01"))},
            "job": {"path": str(corpus.job("candidate_01"))},
            "repos": [{"name": "selfchat", "path": str(checkout)}],
            "mode": "copilot"},
    )
    finished = app.finish(started["id"])
    run_id = finished["run_id"]
    run_dir = Path(app.runs_dir) / run_id
    assert (run_dir / "data" / "repos" / "selfchat" / "selfchat" / "cli.py").exists()
    summary = finished["report"]["certificate_summary"]
    assert summary["total"] >= 1 and summary["valid"] == summary["total"]
    assert finished["report"]["certificates"]["selfchat"]
    assert finished["report"]["methods"]["pcv"] is True
    meta = json.loads((run_dir / "meta.json").read_text(encoding="utf-8"))
    assert meta["snapshots"]["selfchat"] is True

    # The original checkout is gone, but the saved run still shows code and commits.
    def _force(func, name, _error):
        os.chmod(name, 0o777)
        func(name)

    shutil.rmtree(tmp_path / "checkout", onexc=_force)
    reloaded = ui.UiApp(str(tmp_path / "runs"))
    code = reloaded.evidence(
        run_id,
        {"kind": ["code"], "repo": ["selfchat"], "path": ["selfchat/cli.py"], "start": ["1"], "end": ["3"]},
    )
    assert "error" not in code, code
    assert code["lines"][0]["number"] == 1
    commit = reloaded.evidence(run_id, {"kind": ["commit"], "repo": ["selfchat"], "commit": [head]})
    assert "error" not in commit, commit
    assert head[:7] in commit["text"]


def test_code_evidence_reads_files_from_bare_git_repo(tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    subprocess.run(["git", "init", "-b", "main", str(work)], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(work), "config", "user.email", "t@example.com"], check=True)
    subprocess.run(["git", "-C", str(work), "config", "user.name", "Test"], check=True)
    src = work / "src"
    src.mkdir()
    (src / "sample.py").write_text("line one\nline two\nline three\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(work), "add", "."], check=True)
    subprocess.run(["git", "-C", str(work), "commit", "-m", "init"], check=True, capture_output=True)
    commit = subprocess.check_output(["git", "-C", str(work), "rev-parse", "HEAD"], text=True).strip()

    bare = tmp_path / "bare.git"
    subprocess.run(["git", "clone", "--bare", str(work), str(bare)], check=True, capture_output=True)

    app = ui.UiApp(str(tmp_path / "runs"))
    payload = app._evidence_payload(
        None,
        {"sources": {"demo": {"path": str(bare), "commit": commit}}},
        {"kind": ["code"], "repo": ["demo"], "path": ["src/sample.py"], "start": ["2"], "end": ["3"]},
    )
    assert "error" not in payload, payload
    assert payload["kind"] == "code"
    assert payload["lines"] == [
        {"number": 2, "text": "line two"},
        {"number": 3, "text": "line three"},
    ]
    assert payload["highlight"] == [2, 3]

    blocked = app._evidence_payload(
        None,
        {"sources": {"demo": {"path": str(bare), "commit": commit}}},
        {"kind": ["code"], "repo": ["demo"], "path": ["../work/src/sample.py"], "start": ["1"], "end": ["1"]},
    )
    assert "error" in blocked


def test_build_evidence_reads_paths_and_survives_log_removal(tmp_path, corpus):
    if not (SAMPLE / "resume.txt").exists():
        pytest.skip("starter-kit candidate files are missing")
    logs = tmp_path / "logs"
    logs.mkdir()
    build_log = logs / "build.log"
    run_output = logs / "run_output.txt"
    build_log.write_text("collected 0 items\n", encoding="utf-8")
    run_output.write_text("9 passed in 0.2s\n", encoding="utf-8")
    app = ui.UiApp(str(tmp_path / "runs"))
    started = app.start_session(
        {
            "resume": {"path": str(corpus.resume("candidate_01"))},
            "job": {"path": str(corpus.job("candidate_01"))},
            "repos": [{"name": "selfchat", "path": str(corpus.repo_path("candidate_01", "selfchat"))}],
            "build_results": [
                {
                    "repo": "selfchat",
                    "status": "passed",
                    "build_command": "python -m build",
                    "build_log_path": str(build_log),
                    "run_command": "python -m pytest",
                    "run_output_path": str(run_output),
                }
            ],
            "mode": "copilot",
        }
    )
    live = app.session_evidence(started["id"], {"kind": ["build"], "repo": ["selfchat"]})
    assert "error" not in live, live
    assert "9 passed in 0.2s" in live["text"]
    finished = app.finish(started["id"])
    run_id = finished["run_id"]
    run_dir = Path(app.runs_dir) / run_id
    assert (run_dir / "data" / "build_results" / "selfchat" / "run_output.txt").exists()
    build_log.unlink()
    run_output.unlink()
    reloaded = ui.UiApp(str(tmp_path / "runs"))
    saved = reloaded.evidence(run_id, {"kind": ["build"], "repo": ["selfchat"]})
    assert "error" not in saved, saved
    assert "9 passed in 0.2s" in saved["text"]
    assert "collected 0 items" in viewer.read_build(str(run_dir), "selfchat")["text"]


def test_rank_orders_saved_runs(server):
    base, _app = server
    if not ((SAMPLE / "resume.txt").exists() and (SAMPLE2 / "resume.txt").exists()):
        pytest.skip("starter-kit candidate files are missing")
    run_ids = []
    for sample in (SAMPLE, SAMPLE2):
        status, started = _json(
            base,
            "/api/session/start",
            {"resume": {"path": str(sample / "resume.txt")}, "job": {"path": str(sample / "job_description.md")}, "repos": [], "mode": "copilot"},
        )
        assert status == 200, started
        status, finished = _json(base, "/api/session/%s/finish" % started["id"], {})
        assert status == 200
        run_ids.append(finished["run_id"])
    status, result = _json(base, "/api/rank", {"runs": run_ids})
    assert status == 200, result
    assert len(result["ranking"]) == 2
    for entry in result["ranking"]:
        assert entry["run_id"] in run_ids
        assert entry["reason"]
        assert "skills" in entry
        assert "detail" in entry
        assert "skills" in entry["detail"] and "job_fit" in entry["detail"] and "projects" in entry["detail"]
    status, body = _json(base, "/api/rank", {"runs": []})
    assert status == 400


def test_run_lookup_and_evidence_guards(server):
    base, _app = server
    status, body = _json(base, "/api/runs/..%2f..%2fsecret")
    assert status == 404
    status, body = _json(base, "/api/runs/missing-run")
    assert status == 404
    status, body = _json(base, "/api/runs/sessions")
    assert status == 404
    run = ROOT / "starter-kit" / "runs" / "v2-01"
    if not (run / "transcript.json").exists():
        pytest.skip("harness runs are generated by scripts/run_all.py")
    status, data = _json(base, "/api/runs/v2-01")
    assert status == 200
    assert data["report"]["verdict"] == "Author"
    assert data["turns"]
    evidence = None
    for project in data["brief"].get("projects", []):
        for statement in project.get("statements", []):
            for item in statement.get("evidence", []):
                if item.get("type") == "code":
                    evidence = item
                    break
            if evidence:
                break
        if evidence:
            break
    assert evidence is not None
    query = "/api/runs/v2-01/evidence?kind=code&repo=%s&path=%s&start=%d&end=%d" % (
        evidence["repo"],
        evidence["path"],
        evidence["start_line"],
        evidence["end_line"],
    )
    status, result = _json(base, query)
    assert status == 200, result
    assert "error" not in result, result
    assert result["lines"]
    status, result = _json(base, "/api/runs/v2-01/evidence?kind=code&repo=selfchat&path=../../resume.txt&start=1&end=2")
    assert "error" in result
    status, result = _json(base, "/api/runs/v2-01/evidence?kind=commit&repo=selfchat&commit=not-a-sha")
    assert "error" in result


def test_restored_sessions_rebuild_only_when_used(tmp_path, monkeypatch):
    if not (SAMPLE / "resume.txt").exists():
        pytest.skip("starter-kit candidate files are missing")
    runs = str(tmp_path / "runs")
    payload = {
        "resume": {"path": str(SAMPLE / "resume.txt")},
        "job": {"path": str(SAMPLE / "job_description.md")},
        "repos": [],
        "mode": "copilot",
    }
    first = ui.UiApp(runs)
    started = first.start_session(payload)
    sid = started["id"]
    suggestion = first.suggest(sid)
    first.asked(sid, {"question": suggestion["question"]})
    first.record(sid, {"answer": "I built the notes tool in Python with one JSON object per line."})
    calls = []
    original = ui.UiApp._replay_interviewer

    def spy(self, record):
        calls.append(record.get("id"))
        return original(self, record)

    monkeypatch.setattr(ui.UiApp, "_replay_interviewer", spy)
    second = ui.UiApp(runs)
    assert calls == []
    second.sessions_list()
    second.session_detail(sid)
    assert calls == []
    second.suggest(sid)
    assert calls == [sid]
    second.suggest(sid)
    assert calls == [sid]


def test_cancelprefetch_and_cache_routes(server, monkeypatch):
    base, _app = server
    monkeypatch.delenv("INTERVIEW_MODEL_CMD", raising=False)
    if not (SAMPLE / "resume.txt").exists():
        pytest.skip("starter-kit candidate files are missing")
    status, started = _json(
        base,
        "/api/session/start",
        {
            "resume": {"path": str(SAMPLE / "resume.txt")},
            "job": {"path": str(SAMPLE / "job_description.md")},
            "repos": [],
            "mode": "copilot",
        },
    )
    assert status == 200, started
    sid = started["id"]
    status, body = _json(base, "/api/session/%s/cancelprefetch" % sid, {})
    assert status == 200 and body["cancelled"] is False
    status, stats = _json(base, "/api/cache")
    assert status == 200
    assert {"entries", "max_entries", "hits", "misses", "writes", "evictions", "invalid"} <= set(stats)


def test_a_new_prefetch_cancels_the_previous_one(tmp_path, monkeypatch, corpus):
    import sys
    import time

    counter = tmp_path / "calls.txt"
    log = tmp_path / "calls.jsonl"
    fake = ROOT / "tests" / "fakes" / "model.py"
    monkeypatch.setenv("INTERVIEW_MODEL_CMD", '"%s" "%s"' % (sys.executable, fake))
    monkeypatch.setenv("INTERVIEW_CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.setenv("FAKE_COUNTER", str(counter))
    monkeypatch.setenv("FAKE_LOG_FILE", str(log))
    monkeypatch.setenv("FAKE_MODE", "words")
    app = ui.UiApp(str(tmp_path / "runs"))
    repos = [
        {"name": name, "path": str(corpus.repo_path("candidate_01", name))}
        for name in corpus.repo_names("candidate_01")
    ]
    payload = {
        "resume": {"path": str(corpus.resume("candidate_01"))},
        "job": {"path": str(corpus.job("candidate_01"))},
        "repos": repos,
        "mode": "copilot",
    }
    started = app.start_session(payload)
    sid = started["id"]
    suggestion = app.suggest(sid)
    app.asked(sid, {"question": suggestion["question"]})

    def count():
        return len(counter.read_text(encoding="utf-8").splitlines()) if counter.exists() else 0

    before = count()
    monkeypatch.setenv("FAKE_MODE", "slow")
    result = {}
    worker = threading.Thread(
        target=lambda: result.setdefault("first", app.prefetch(sid, {"answer": "I do not know anything about it."}))
    )
    worker.start()
    deadline = time.monotonic() + 5
    while count() == before and time.monotonic() < deadline:
        time.sleep(0.02)
    assert count() > before
    assert app.cancel_prefetch(sid) == {"cancelled": True}
    worker.join(timeout=5)
    assert not worker.is_alive()
    assert result["first"] == {"prefetched": False, "reason": "cancelled"}
