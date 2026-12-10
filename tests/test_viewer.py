"""The provenance viewer reads a finished run and refuses to leave the repo root."""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import threading
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

from app import viewer

ROOT = Path(__file__).resolve().parents[1]
RUN = ROOT / "starter-kit" / "runs" / "v2-01"


def payload():
    return viewer.load_run(str(RUN))


def first_code_evidence(data):
    for project in data["brief"].get("projects", []):
        for statement in project.get("statements", []):
            for evidence in statement.get("evidence", []):
                if evidence.get("type") == "code":
                    return evidence
    for project in data["report"].get("projects", []):
        for evidence in project.get("evidence", []):
            if evidence.get("type") == "code":
                return evidence
    return None


def test_a_run_loads_into_one_payload():
    if not (RUN / "transcript.json").exists():
        pytest.skip("run folders are produced by .scratch/run_all.py")
    data = payload()
    assert data["run"]["candidate"] == "candidate_01"
    assert data["run"]["interview_mode"] == "copilot"
    assert len(data["turns"]) == 10
    assert data["report"]["verdict"] == "Author"
    assert data["report"]["job_fit"]
    assert data["validation"]["valid"] is True
    assert "Job requirements:" in data["model_note"]


def test_every_turn_has_its_question_and_answer():
    if not (RUN / "transcript.json").exists():
        pytest.skip("run folders are produced by .scratch/run_all.py")
    for turn in payload()["turns"]:
        assert turn["question"]
        assert turn["answer"]
        assert turn["number"] >= 1


def test_code_evidence_opens_the_cited_lines():
    if not (RUN / "transcript.json").exists():
        pytest.skip("run folders are produced by .scratch/run_all.py")
    data = payload()
    evidence = first_code_evidence(data)
    assert evidence is not None
    result = viewer.read_code(
        str(RUN), evidence["repo"], evidence["path"], evidence["start_line"], evidence["end_line"]
    )
    assert "error" not in result, result
    assert result["lines"]
    assert result["lines"][0]["number"] == evidence["start_line"]


def test_the_viewer_refuses_to_leave_the_repositories():
    if not (RUN / "transcript.json").exists():
        pytest.skip("run folders are produced by .scratch/run_all.py")
    result = viewer.read_code(str(RUN), "selfchat", "../../resume.txt", 1, 2)
    assert "error" in result
    result = viewer.read_code(str(RUN), "selfchat", "C:/Windows/win.ini", 1, 2)
    assert "error" in result


def test_the_page_embeds_the_run_and_no_placeholder():
    if not (RUN / "transcript.json").exists():
        pytest.skip("run folders are produced by .scratch/run_all.py")
    page = viewer.render(payload())
    assert "__RUN_JSON__" not in page
    assert "provenance viewer" in page.lower()
    assert "candidate_01" in page


def test_the_page_script_parses(tmp_path):
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not installed; the browser is the only JavaScript parser here")
    html = (ROOT / "app" / "viewer.html").read_text(encoding="utf-8")
    match = re.search(r"<script>(.*)</script>", html, re.S)
    assert match is not None
    script = tmp_path / "viewer.js"
    script.write_text(match.group(1), encoding="utf-8")
    done = subprocess.run([node, "--check", str(script)], capture_output=True, text=True)
    assert done.returncode == 0, done.stderr[-2000:]


def test_the_http_server_serves_the_page_and_evidence():
    if not (RUN / "transcript.json").exists():
        pytest.skip("run folders are produced by .scratch/run_all.py")
    data = payload()
    evidence = first_code_evidence(data)
    viewer.Handler.run_dir = str(RUN)
    server = ThreadingHTTPServer(("127.0.0.1", 0), viewer.Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        base = "http://127.0.0.1:%d" % server.server_address[1]
        with urllib.request.urlopen(base + "/") as response:
            assert response.status == 200
            assert b"provenance" in response.read().lower()
        query = "/api/evidence?kind=code&repo=%s&path=%s&start=%d&end=%d" % (
            evidence["repo"], evidence["path"], evidence["start_line"], evidence["end_line"]
        )
        with urllib.request.urlopen(base + query) as response:
            body = json.loads(response.read())
        assert "error" not in body
        assert body["lines"]
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
