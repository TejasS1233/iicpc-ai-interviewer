"""Interview integrity: settings, tokens, events, timers, flags, media hooks."""
from __future__ import annotations

import base64
import json
import sys
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from app import ui
from app.engine import integrity, stt

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "starter-kit" / "candidates" / "candidate_01"


def _payload(**extra):
    return {
        "resume": {"path": str(SAMPLE / "resume.txt")},
        "job": {"path": str(SAMPLE / "job_description.md")},
        "repos": [],
        "mode": "copilot",
        **extra,
    }


@pytest.fixture()
def app(tmp_path):
    return ui.UiApp(str(tmp_path / "runs"))


@pytest.fixture()
def server(tmp_path):
    application = ui.UiApp(str(tmp_path / "runs"))
    httpd, application = ui.make_server(0, app=application)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    base = "http://127.0.0.1:%d" % httpd.server_address[1]
    try:
        yield base, application
    finally:
        httpd.shutdown()
        httpd.server_close()
        thread.join(timeout=5)


def _http(base, path, payload=None, headers=None):
    data = None
    request_headers = dict(headers or {})
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        request_headers.setdefault("Content-Type", "application/json")
    request = urllib.request.Request(base + path, data=data, headers=request_headers, method="POST" if data is not None else "GET")
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            return response.status, response.headers, response.read()
    except urllib.error.HTTPError as error:
        return error.code, error.headers, error.read()


def _json(base, path, payload=None, headers=None):
    status, _headers, body = _http(base, path, payload, headers)
    return status, json.loads(body.decode("utf-8"))


def _asked(app, sid):
    suggestion = app.suggest(sid)
    return app.asked(sid, {"question": suggestion["question"]})


# ------------------------------------------------------------------- settings
def test_settings_validation_and_question_limits():
    settings = integrity.parse_settings(
        {
            "question_limit_seconds": 5,
            "total_limit_seconds": 999999,
            "extra_time_percent": 500,
            "link_ttl_hours": 0,
            "allow_pause": "no",
            "practice": "true",
        }
    )
    assert settings["question_limit_seconds"] == 30
    assert settings["total_limit_seconds"] == 21600
    assert settings["extra_time_percent"] == 100
    assert settings["link_ttl_hours"] == 1
    assert settings["allow_pause"] is False
    assert settings["practice"] is True
    base = integrity.default_settings()
    assert integrity.question_limit(base, {"level": 1}) == 120
    assert integrity.question_limit(base, {"level": 4}) == 300
    assert integrity.question_limit(base, {"level": 3, "area": "design_reasoning"}) == 300
    longer = integrity.parse_settings({"extra_time_percent": 50})
    assert integrity.question_limit(longer, {"level": 1}) == 180
    assert integrity.question_limit(base, None) == 180


def test_defaults_are_returned_for_missing_input():
    assert integrity.parse_settings(None) == integrity.default_settings()
    assert integrity.parse_settings("bad") == integrity.default_settings()


# --------------------------------------------------------------------- tokens
def test_session_routes_require_a_valid_signed_token(server):
    base, _app = server
    status, started = _json(base, "/api/session/start", _payload())
    assert status == 200, started
    sid = started["id"]
    token = started["token"]
    assert token and started["token_expires_at"]
    status, body = _json(base, "/api/session/%s" % sid)
    assert status == 401 and "expired" in body["error"].lower()
    status, body = _json(base, "/api/session/%s" % sid, headers={"X-Session-Token": "bad.token"})
    assert status == 401
    status, body = _json(base, "/api/session/%s" % sid, headers={"X-Session-Token": token})
    assert status == 200 and body["id"] == sid
    status, body = _json(base, "/api/session/%s/suggest" % sid, {})
    assert status == 401
    status, body = _json(base, "/api/session/%s/suggest" % sid, {"token": token})
    assert status == 200 and body["question"]
    # A token for another session does not open this one.
    status, other = _json(base, "/api/session/start", _payload())
    status, body = _json(base, "/api/session/%s" % other["id"], headers={"X-Session-Token": token})
    assert status == 401
    status, body = _json(base, "/api/session/missing-id", headers={"X-Session-Token": token})
    assert status == 404


def test_tokens_expire_and_reject_tampering():
    secret = b"x" * 32
    issued = integrity.issue_token(secret, "s-0123456789abcdef", "2026-01-01T00:00:00+00:00", 2)
    token = issued["token"]
    assert integrity.verify_token(secret, token, "s-0123456789abcdef", now_ts=issued_epoch(issued) + 60)
    assert not integrity.verify_token(secret, token, "s-0123456789abcdef", now_ts=issued_epoch(issued) + 3 * 3600)
    assert not integrity.verify_token(secret, token, "s-fedcba9876543210", now_ts=issued_epoch(issued) + 60)
    body, sig = token.rsplit(".", 1)
    tampered = body + "." + ("0" if sig[0] != "0" else "1") + sig[1:]
    assert not integrity.verify_token(secret, tampered, "s-0123456789abcdef", now_ts=issued_epoch(issued) + 60)
    assert not integrity.verify_token(secret, "garbage", "s-0123456789abcdef")


def issued_epoch(issued):
    return integrity.parse_iso("2026-01-01T00:00:00+00:00")


# ------------------------------------------------------------ events & timers
def test_events_devices_consent_and_second_device_warning(app):
    started = app.start_session(_payload())
    sid = started["id"]
    assert started["token"] and started["consent"] is False
    device = {"ua": "TestBrowser/1", "platform": "Win32", "screen": "1920x1080"}
    reply = app.record_event(
        sid,
        {
            "role": "viewee",
            "device_id": "dev-a",
            "device": device,
            "events": [
                {"type": "consent"},
                {"type": "role_joined", "role": "viewee", "source": "default"},
                {"type": "yield_view", "role": "viewee"},
                {"type": "visibility_hidden"},
                {"type": "visibility_visible"},
                {"type": "unknown_type"},
            ],
        },
    )
    assert reply["ok"] and reply["accepted"] == 5
    assert reply["consent"] is True
    assert reply["warning"] is None
    second = app.record_event(
        sid,
        {"role": "viewee", "device_id": "dev-b", "device": device, "events": [{"type": "focus_lost"}]},
    )
    assert second["warning"] and "another device" in second["warning"]
    detail = app.session_detail(sid)
    events = app.session_events(sid)["events"]
    kinds = [event["type"] for event in events]
    assert "consent" in kinds and "second_device" in kinds and "unknown_type" not in kinds
    assert detail["consent"] is True
    assert detail["integrity"]["signals"]["second_device_events"] == 1
    # The same device with a new user agent is recorded as a device change.
    app.record_event(
        sid,
        {
            "role": "viewee",
            "device_id": "dev-a",
            "device": {**device, "ua": "OtherBrowser/2"},
            "events": [],
        },
    )
    kinds = [event["type"] for event in app.session_events(sid)["events"]]
    assert "device_change" in kinds


def test_timer_pause_resume_extend_and_one_break(app):
    started = app.start_session(_payload(settings={"allow_pause": True, "allow_extend": True, "allow_break": True}))
    sid = started["id"]
    asked = _asked(app, sid)
    with pytest.raises(ui.UiError):
        app.timer_control(sid, {"action": "pause", "role": "viewee"})
    paused = app.timer_control(sid, {"action": "pause", "role": "interviewer"})
    assert paused["timer_state"]["paused"] is True
    extended = app.timer_control(sid, {"action": "extend", "role": "interviewer", "seconds": 120})
    assert extended["timer_state"]["extended_seconds"] == 120
    assert extended["timer_state"]["question_limit_seconds"] == asked["limit_seconds"] + 120
    resumed = app.timer_control(sid, {"action": "resume", "role": "interviewer"})
    assert resumed["timer_state"]["paused"] is False
    broke = app.timer_control(sid, {"action": "break", "role": "viewee"})
    assert broke["breaks_used"] == 1
    assert broke["timer_state"]["paused"] is True
    with pytest.raises(ui.UiError):
        app.timer_control(sid, {"action": "break", "role": "viewee"})
    kinds = [event["type"] for event in app.session_events(sid)["events"]]
    for kind in ("timer_pause", "timer_extend", "timer_resume", "break"):
        assert kind in kinds


def test_ai_only_has_no_human_timer_controls(app):
    started = app.start_session(_payload(mode="ai_only"))
    sid = started["id"]
    with pytest.raises(ui.UiError):
        app.timer_control(sid, {"action": "pause", "role": "interviewer"})


# -------------------------------------------------------------- turn metrics
LONG_ANSWER = (
    "I built the notes command line tool in Python with only the standard library. "
    "I chose an append only file with one JSON object per line because a save that is cut "
    "off cannot damage older notes, and the tests run fast without any extra package. "
    "The search walks the stored lines and matches tags and words with a small parser. "
    "I split the storage code from the command code so each part is easy to test alone. "
    "I also added a Markdown export and sixty one unit tests that cover saving, loading, "
    "searching, pinning notes and exporting them. The pinned notes are read first because "
    "people pin the notes they check most often, and a pin is just one extra field in the "
    "JSON line. I kept the file format simple so an older reader can still open new files."
)


def test_turn_metrics_signals_and_flags(app):
    started = app.start_session(_payload())
    sid = started["id"]
    first = _asked(app, sid)
    assert first["asked_at"] and first["limit_seconds"] >= 120
    pasted = (
        "In contrast, the architecture leverages asynchronous event driven pipelines to "
        "maximise throughput and minimise operational overhead across distributed nodes, "
        "while the scheduler coordinates retries, backoff windows and isolated worker pools "
        "for every long running job in the deployment."
    )
    assert len(pasted) > integrity.THRESHOLDS["paste_chars"]
    draft = "draft text " * 12
    history = [
        {"ms": 0, "text": draft},
        {"ms": 5000, "text": ""},
        {"ms": 8000, "text": LONG_ANSWER},
    ]
    turn = app.record(
        sid,
        {
            "answer": LONG_ANSWER + " " + pasted,
            "timed_out": False,
            "typing_seconds": 30,
            "first_keystroke_seconds": 2.5,
            "idle_seconds": 150,
            "max_idle_seconds": 150,
            "paste_count": 1,
            "pasted_chars": len(pasted),
            "max_paste_chars": len(pasted),
            "copy_count": 2,
            "edit_count": 15,
            "delete_count": 4,
            "clear_count": 1,
            "pasted_samples": [pasted],
            "draft_history": history,
            "speech_text": "completely unrelated cooking pasta tomatoes kitchen recipes",
            "audio": {"avg_rms": 0.08, "peak": 0.4, "silence_ratio": 0.2, "seconds": 12},
        },
    )
    assert turn["asked_at"] and turn["submitted_at"]
    assert turn["duration_seconds"] >= 0
    assert turn["word_count"] == integrity.word_count(LONG_ANSWER + " " + pasted)
    assert turn["wpm"] and turn["wpm"] > 0
    assert turn["typing_seconds"] == 30
    assert turn["large_delete_rewrite"] is True
    assert turn["style_shift"]["shifted"] is True
    assert turn["speech_overlap"] is not None and turn["speech_overlap"] < 0.2
    assert turn["audio"]["avg_rms"] == 0.08
    assert len(turn["draft_history"]) == 3

    second = _asked(app, sid)
    previous = app.session_detail(sid)["turns"][0]
    assert previous["waiting_seconds"] is not None and previous["waiting_seconds"] >= 0
    assert second["number"] == 2

    # Three tab switches make the tab-switch flag; a device change is flagged too.
    app.record_event(
        sid,
        {
            "role": "viewee",
            "device_id": "dev-a",
            "device": {"ua": "Test/1", "platform": "Win32", "screen": "1280x720"},
            "events": [{"type": "visibility_hidden"}] * 3,
        },
    )
    app.record_event(
        sid,
        {"role": "viewee", "device_id": "dev-b", "device": {"ua": "Test/2", "platform": "Linux", "screen": "800x600"}, "events": []},
    )
    integrity_payload = app.session_detail(sid)["integrity"]
    kinds = {flag["kind"] for flag in integrity_payload["flags"]}
    assert {"paste_large", "fast_long_answer", "large_delete_rewrite", "style_shift", "long_idle", "speech_mismatch"} <= kinds
    scheduled = app.session_detail(sid)["integrity"]
    kinds = {flag["kind"] for flag in scheduled["flags"]}
    assert "tab_switches" in kinds and "device_change" in kinds
    flag = next(item for item in scheduled["flags"] if item["kind"] == "paste_large")
    assert flag["threshold"] and flag["observed"] == len(pasted) and flag["time"]
    assert scheduled["rank_policy"]
    assert scheduled["summary"]["paste_events"] == 1
    assert scheduled["summary"]["average_question_seconds"] is not None
    assert len(scheduled["questions"]) == 1
    assert any(row["type"] == "question_asked" for row in scheduled["timeline"])


def test_timed_out_empty_answer_is_recorded(app):
    started = app.start_session(_payload(mode="ai_only"))
    sid = started["id"]
    _asked(app, sid)
    turn = app.record(sid, {"answer": "", "timed_out": True})
    assert turn["timed_out"] is True and turn["empty_answer"] is True
    integrity_payload = app.session_detail(sid)["integrity"]
    kinds = [flag["kind"] for flag in integrity_payload["flags"]]
    assert "timed_out" in kinds and "empty_answer" not in kinds
    assert integrity_payload["summary"]["timed_out_turns"] == [1]


def test_large_delete_detector_needs_fast_rewrite():
    draft = "a" * 80
    slow = [{"ms": 0, "text": draft}, {"ms": 1000, "text": ""}, {"ms": 60000, "text": draft}]
    assert integrity.detect_large_delete_rewrite(slow) is False
    fast = [{"ms": 0, "text": draft}, {"ms": 1000, "text": "short"}, {"ms": 5000, "text": draft + " more"}]
    assert integrity.detect_large_delete_rewrite(fast) is True
    assert integrity.detect_large_delete_rewrite(None) is False


def test_speech_overlap_and_style_shift_helpers():
    assert integrity.speech_overlap("", "anything") is None
    assert integrity.speech_overlap("one two three four", "one two three four five") == 1.0
    assert integrity.speech_overlap("alpha beta gamma delta", "unrelated words only here") == 0.0
    assert integrity.style_shift([], "some typed answer with words") is None


# ------------------------------------------------- report, runs, review, rank
def test_integrity_is_saved_exported_reviewed_and_deleted(server):
    base, application = server
    status, started = _json(base, "/api/session/start", _payload())
    assert status == 200, started
    sid = started["id"]
    token = started["token"]
    headers = {"X-Session-Token": token}
    status, _suggestion = _json(base, "/api/session/%s/suggest" % sid, {}, headers=headers)
    status, asked = _json(base, "/api/session/%s/asked" % sid, {"question": _suggestion["question"]}, headers=headers)
    assert status == 200 and asked["limit_seconds"] >= 120
    answer = "I built the notes tool in Python with the standard library and an append only JSON file."
    status, _turn = _json(
        base,
        "/api/session/%s/record" % sid,
        {"answer": answer, "typing_seconds": 12, "paste_count": 1, "max_paste_chars": 250, "pasted_chars": 250},
        headers=headers,
    )
    assert status == 200
    status, finished = _json(base, "/api/session/%s/finish" % sid, {}, headers=headers)
    assert status == 200
    run_id = finished["run_id"]
    assert run_id and finished["integrity"]["schema"] == "integrity1"
    assert finished["report"]["verdict"]
    run_dir = Path(application.runs_dir) / run_id
    for name in ("integrity.json", "events.json", "events.csv", "integrity_review.json"):
        if name == "integrity_review.json":
            continue
        assert (run_dir / name).exists(), name
    report = json.loads((run_dir / "report.json").read_text(encoding="utf-8"))
    assert report["integrity"]["summary"]["flagged"] >= 1
    events = json.loads((run_dir / "events.json").read_text(encoding="utf-8"))["events"]
    assert any(event["type"] == "answer_submitted" for event in events)
    csv_text = (run_dir / "events.csv").read_text(encoding="utf-8")
    assert "received_at,type,label" in csv_text

    status, detail = _json(base, "/api/runs/%s" % run_id)
    assert status == 200
    assert detail["integrity"]["schema"] == "integrity1"
    assert detail["report"]["integrity"]["schema"] == "integrity1"
    assert detail["turns"][0]["duration_seconds"] is not None
    assert detail["turns"][0]["word_count"] == integrity.word_count(answer)
    flags = detail["integrity"]["flags"]
    paste = next(flag for flag in flags if flag["kind"] == "paste_large")

    status, saved = _json(
        base,
        "/api/runs/%s/flag" % run_id,
        {"flag_id": paste["id"], "status": "dismissed", "note": "Checked with the interviewer."},
    )
    assert status == 200 and saved["saved"] is True
    status, body = _json(base, "/api/runs/%s/flag" % run_id, {"flag_id": "nope", "status": "dismissed"})
    assert status == 404
    status, body = _json(base, "/api/runs/%s/flag" % run_id, {"flag_id": paste["id"], "status": "weird"})
    assert status == 400
    status, detail = _json(base, "/api/runs/%s" % run_id)
    flag = next(item for item in detail["integrity"]["flags"] if item["id"] == paste["id"])
    assert flag["review"]["status"] == "dismissed" and flag["review"]["note"]
    # Integrity never touches the verdict.
    assert detail["report"]["verdict"] == finished["report"]["verdict"]

    status, _headers, raw = _http(base, "/api/runs/%s/file?name=events.csv" % run_id)
    assert status == 200 and b"answer_submitted" in raw
    status, _headers, raw = _http(base, "/api/runs/%s/bundle" % run_id)
    assert status == 200
    import io
    import zipfile

    names = set(zipfile.ZipFile(io.BytesIO(raw)).namelist())
    assert {"integrity.json", "events.json", "events.csv"} <= names

    status, deleted = _json(base, "/api/runs/%s/delete" % run_id, {})
    assert status == 200 and deleted["deleted"] is True
    assert not run_dir.exists()
    status, body = _json(base, "/api/runs/%s" % run_id)
    assert status == 404
    status, body = _json(base, "/api/runs/sessions/delete", {})
    assert status == 404


def test_practice_runs_have_no_score_and_stay_out_of_rank(app):
    started = app.start_session(_payload(practice=True))
    sid = started["id"]
    assert started["practice"] is True
    _asked(app, sid)
    app.record(sid, {"answer": "I built the notes tool in Python with a standard library JSON file."})
    finished = app.finish(sid)
    assert finished["practice"] is True and finished["run_id"] is None
    assert finished["integrity"]["practice"] is True
    assert finished["report"]["verdict"]
    assert [run for run in app.list_runs()["runs"] if run["origin"] == "ui"] == []
    with pytest.raises(ui.UiError):
        app.rank({"runs": [finished.get("run_id") or "none"]})


def test_limits_are_written_into_the_brief_and_meta(app):
    started = app.start_session(
        _payload(settings={"question_limit_seconds": 90, "total_limit_seconds": 600, "extra_time_percent": 50})
    )
    settings = started["brief"]["interview_settings"]
    assert settings["question_limit_seconds"] == 90
    assert settings["total_limit_seconds"] == 600
    assert settings["extra_time_percent"] == 50
    sid = started["id"]
    asked = _asked(app, sid)
    # A level limit gets the 50 percent extra time.
    limits = integrity.DEFAULT_SETTINGS["level_limits"]
    with_bonus = {int(round(int(base) * 1.5)) for base in limits.values()}
    asserts = with_bonus | {int(round((int(base) + 60) * 1.5)) for base in limits.values()}
    assert asked["limit_seconds"] in asserts
    finished = app.finish(sid)
    meta = json.loads((Path(app.runs_dir) / finished["run_id"] / "meta.json").read_text(encoding="utf-8"))
    assert meta["settings"]["total_limit_seconds"] == 600
    assert "average_question_seconds" in meta["integrity_summary"]


# ----------------------------------------------------------------- media hooks
def test_local_stt_and_face_hooks(tmp_path, monkeypatch, app):
    monkeypatch.delenv("INTERVIEW_STT", raising=False)
    monkeypatch.delenv("INTERVIEW_STT_CMD", raising=False)
    monkeypatch.delenv("INTERVIEW_FACE_CMD", raising=False)
    started = app.start_session(_payload(settings={"camera": True, "stt": True}))
    sid = started["id"]
    audio = base64.b64encode(b"fake audio bytes").decode("ascii")
    reply = app.transcribe(sid, {"audio_base64": audio, "mime": "audio/webm"})
    assert reply["available"] is False and "INTERVIEW_STT" in reply["error"]

    script = tmp_path / "fake_stt.py"
    script.write_text("import sys\nprint('[00:00:00.000 --> 00:00:02.000] I built the notes tool in Python')\n", encoding="utf-8")
    monkeypatch.setenv("INTERVIEW_STT", "1")
    monkeypatch.setenv("INTERVIEW_STT_CMD", '"%s" "%s" "{audio}"' % (sys.executable, script))
    reply = app.transcribe(sid, {"audio_base64": audio, "mime": "audio/webm"})
    assert reply["available"] is True
    assert reply["text"] == "I built the notes tool in Python"
    assert stt.status()["configured"] is True

    faces = tmp_path / "fake_faces.py"
    faces.write_text('print(\'{"faces": 1}\')\n', encoding="utf-8")
    monkeypatch.setenv("INTERVIEW_FACE_CMD", '"%s" "%s" "{image}"' % (sys.executable, faces))
    _asked(app, sid)
    jpeg = base64.b64encode(b"\xff\xd8\xff\xe0" + b"0" * 40).decode("ascii")
    turn = app.record(
        sid,
        {
            "answer": "I built the notes tool in Python with one JSON object per line.",
            "speech_text": "I built the notes tool in Python with one JSON object per line.",
            "snapshot_base64": jpeg,
        },
    )
    assert turn["snapshot"] == "turn-1.jpg"
    assert turn["snapshot_faces"] == 1
    assert turn["speech_overlap"] == 1.0
    snapshot_path = Path(app.sessions_dir) / "snapshots" / sid / "turn-1.jpg"
    assert snapshot_path.exists()
    finished = app.finish(sid)
    copied = Path(app.runs_dir) / finished["run_id"] / "data" / "snapshots" / "turn-1.jpg"
    assert copied.exists()
    body, kind = app.run_snapshot(finished["run_id"], "turn-1.jpg")
    assert kind == "image/jpeg" and body.startswith(b"\xff\xd8")
    with pytest.raises(ui.UiError):
        app.run_snapshot(finished["run_id"], "../secret.jpg")


def test_restart_keeps_integrity_state_and_old_records_get_defaults(tmp_path):
    runs = str(tmp_path / "runs")
    first = ui.UiApp(runs)
    started = first.start_session(_payload(settings={"total_limit_seconds": 900}))
    sid = started["id"]
    _asked(first, sid)
    first.record_event(sid, {"role": "viewee", "device_id": "dev-a", "events": [{"type": "consent"}]})
    second = ui.UiApp(runs)
    detail = second.session_detail(sid)
    assert detail["settings"]["total_limit_seconds"] == 900
    assert detail["consent"] is True
    assert detail["integrity"]["signals"]["consent"] is True
    assert detail["token"] == started["token"]

    # An old saved record without the new keys still restores.
    record_path = Path(runs) / "sessions" / (sid + ".json")
    record = json.loads(record_path.read_text(encoding="utf-8"))
    for key in ("settings", "events", "devices", "timer", "token", "snapshots", "practice", "question_meta"):
        record.pop(key, None)
    record_path.write_text(json.dumps(record), encoding="utf-8")
    third = ui.UiApp(runs)
    restored = third.session_detail(sid)
    assert restored["settings"]["question_limit_seconds"] == 180
    assert restored["token"]
