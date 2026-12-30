"""UI reliability: server-side timeout settlement, integrity cache, clarify."""
from __future__ import annotations

import datetime as dt
import json
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from app import ui
from app.engine import integrity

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
    request = urllib.request.Request(
        base + path,
        data=data,
        headers=request_headers,
        method="POST" if data is not None else "GET",
    )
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


def _iso_at(ts):
    return dt.datetime.fromtimestamp(ts).astimezone().isoformat(timespec="milliseconds")


def _expire_question(app, sid, *, limit=30, overrun=10.0):
    """Backdate the open question so its limit plus grace has passed."""
    session = app.sessions[sid]
    session["question_limit_seconds"] = limit
    session["question_asked_at"] = _iso_at(time.time() - limit - overrun)
    return session


def _saved_session(app, sid):
    path = Path(app.sessions_dir) / (sid + ".json")
    return json.loads(path.read_text(encoding="utf-8"))


class _StubInterviewer:
    """Just enough of Interviewer for clarify tests; no engine dependency."""

    def __init__(self, replies=None):
        self.pending = None
        self.last_suggested = None
        self.calls = []
        self.replies = replies or {}
        self.error = None

    def clarify(self, kind):
        self.calls.append(kind)
        if self.error is not None:
            raise self.error
        return self.replies.get(kind, {"kind": kind, "text": "ok", "question": ""})


class _NoRecordInterviewer:
    pending = None
    last_suggested = None

    def record(self, answer):
        raise AssertionError("engine record must not be called for a duplicate timeout")


def _fake_clock(monkeypatch):
    base = time.time()
    clock = [base]

    def fake_time():
        return clock[0]

    def fake_time_now(now_ts=None):
        return now_ts if isinstance(now_ts, (int, float)) else clock[0]

    monkeypatch.setattr(ui.time, "time", fake_time)
    monkeypatch.setattr(ui.integrity_mod, "time_now", fake_time_now)
    return clock


# ------------------------------------------------------- C1 server timeouts
def test_server_settles_timeout_on_session_detail(server):
    base, app = server
    if not (SAMPLE / "resume.txt").exists():
        pytest.skip("starter-kit candidate files are missing")
    status, started = _json(base, "/api/session/start", _payload())
    assert status == 200, started
    sid, token = started["id"], started["token"]
    headers = {"X-Session-Token": token}
    status, suggestion = _json(base, "/api/session/%s/suggest" % sid, {}, headers=headers)
    assert status == 200 and suggestion["question"]
    status, asked = _json(base, "/api/session/%s/asked" % sid, {"question": suggestion["question"]}, headers=headers)
    assert status == 200
    session = _expire_question(app, sid, limit=30, overrun=10)
    expected_meta = dict(session["question_meta"])

    status, detail = _json(base, "/api/session/%s" % sid, headers=headers)
    assert status == 200, detail
    assert len(detail["turns"]) == 1
    turn = detail["turns"][0]
    assert turn["number"] == 1
    assert turn["question"] == suggestion["question"]
    assert turn["answer"] == ""
    assert turn["timed_out"] is True
    assert turn["empty_answer"] is True
    assert turn["word_count"] == 0 and turn["char_count"] == 0
    assert turn["question_limit_seconds"] == 30
    assert turn["duration_seconds"] >= 30
    assert turn["asked_at"] and turn["submitted_at"]
    assert turn["area"] == expected_meta["area"]
    assert turn["level"] == expected_meta["level"]
    assert isinstance(turn["assessment"], str)
    assert isinstance(turn["evidence"], list)
    assert turn["typing_seconds"] is None and turn["wpm"] is None
    assert turn["paste_count"] == 0 and turn["copy_count"] == 0 and turn["edit_count"] == 0
    assert detail["question"] == ""
    assert detail["suggestion"] is None
    assert session["current_question"] == ""
    assert session["question_asked_at"] is None
    assert session["question_limit_seconds"] is None
    assert session["question_meta"] is None

    kinds = [event["type"] for event in session["events"]]
    assert kinds.count("answer_submitted") == 1
    assert kinds.count("timed_out") == 1
    timed_out_event = next(event for event in session["events"] if event["type"] == "timed_out")
    assert timed_out_event["turn"] == 1
    assert timed_out_event.get("source") == "server"

    # Persisted immediately, not waiting for a browser request.
    saved = _saved_session(app, sid)
    assert len(saved["turns"]) == 1 and saved["turns"][0]["timed_out"] is True
    assert any(event["type"] == "timed_out" and event.get("source") == "server" for event in saved["events"])
    assert saved["current_question"] == ""

    # Integrity and report inputs agree with an explicit timed-out turn.
    integrity_payload = detail["integrity"]
    assert integrity_payload["summary"]["timed_out_turns"] == [1]
    assert integrity_payload["summary"]["total_questions"] == 1
    assert integrity_payload["questions"][0]["timed_out"] is True
    flag_kinds = [flag["kind"] for flag in integrity_payload["flags"]]
    assert "timed_out" in flag_kinds and "empty_answer" not in flag_kinds

    # Polling again is idempotent: no second turn or duplicate event.
    events_before = len(session["events"])
    status, again = _json(base, "/api/session/%s" % sid, headers=headers)
    assert status == 200
    assert len(again["turns"]) == 1
    assert len(session["events"]) == events_before


def test_timeout_settlement_runs_on_suggest_asked_events_preview_and_timer(app):
    if not (SAMPLE / "resume.txt").exists():
        pytest.skip("starter-kit candidate files are missing")

    # suggest() settles the expired question before proposing the next one.
    sid_a = app.start_session(_payload())["id"]
    _asked(app, sid_a)
    session_a = _expire_question(app, sid_a)
    suggestion = app.suggest(sid_a)
    assert suggestion["question"]
    assert len(session_a["turns"]) == 1 and session_a["turns"][0]["timed_out"] is True
    assert session_a["current_question"] == ""
    # preview_notes() settles the next expired question too.
    app.asked(sid_a, {"question": suggestion["question"]})
    _expire_question(app, sid_a)
    notes = app.preview_notes(sid_a)
    assert isinstance(notes, dict)
    assert len(session_a["turns"]) == 2
    assert [turn["timed_out"] for turn in session_a["turns"]] == [True, True]
    assert session_a["current_question"] == ""

    # asked() settles before assigning the new question number.
    sid_b = app.start_session(_payload())["id"]
    asked_b = _asked(app, sid_b)
    session_b = _expire_question(app, sid_b)
    app.asked(sid_b, {"question": asked_b["question"]})
    assert len(session_b["turns"]) == 1 and session_b["turns"][0]["timed_out"] is True
    assert session_b["current_question"] == asked_b["question"]
    assert session_b["question_meta"]["number"] == 2

    # session_events() settles and reports the server timeout event.
    sid_c = app.start_session(_payload())["id"]
    _asked(app, sid_c)
    session_c = _expire_question(app, sid_c)
    payload = app.session_events(sid_c)
    assert len(session_c["turns"]) == 1 and session_c["turns"][0]["timed_out"] is True
    assert payload["integrity"]["summary"]["timed_out_turns"] == [1]
    assert any(event["type"] == "timed_out" and event.get("source") == "server" for event in payload["events"])

    # timer_control() settles before applying the action (extend closes the question).
    sid_d = app.start_session(_payload())["id"]
    _asked(app, sid_d)
    session_d = _expire_question(app, sid_d)
    reply = app.timer_control(sid_d, {"action": "extend", "role": "interviewer", "seconds": 60})
    assert len(session_d["turns"]) == 1 and session_d["turns"][0]["timed_out"] is True
    assert session_d["current_question"] == ""
    assert reply["timer_state"]["extended_seconds"] == 60
    assert reply["timer_state"]["question_remaining_seconds"] is None
    assert session_d["timer"]["question_extension_seconds"] == 0


def test_timeout_settlement_flows_into_finish_and_saved_run(app):
    if not (SAMPLE / "resume.txt").exists():
        pytest.skip("starter-kit candidate files are missing")
    sid = app.start_session(_payload())["id"]
    _asked(app, sid)
    session = _expire_question(app, sid)
    finished = app.finish(sid)
    assert len(session["turns"]) == 1 and session["turns"][0]["timed_out"] is True
    assert finished["status"] == "finished"
    assert finished["integrity"]["summary"]["timed_out_turns"] == [1]
    assert any(flag["kind"] == "timed_out" for flag in finished["integrity"]["flags"])
    assert finished["run_id"]
    run_dir = Path(app.runs_dir) / finished["run_id"]
    stored = json.loads((run_dir / "integrity.json").read_text(encoding="utf-8"))
    assert stored["summary"]["timed_out_turns"] == [1]
    transcript = json.loads((run_dir / "transcript.json").read_text(encoding="utf-8"))
    record_calls = [call for call in transcript["calls"] if call.get("method") == "record"]
    assert record_calls and record_calls[-1]["params"]["candidate_answer"] == ""


def test_paused_timer_and_break_prevent_server_timeout(app):
    if not (SAMPLE / "resume.txt").exists():
        pytest.skip("starter-kit candidate files are missing")
    sid = app.start_session(_payload())["id"]
    asked = _asked(app, sid)
    paused = app.timer_control(sid, {"action": "pause", "role": "interviewer"})
    assert paused["timer_state"]["paused"] is True
    session = _expire_question(app, sid)

    detail = app.session_detail(sid)
    assert detail["turns"] == []
    assert session["current_question"] == asked["question"]
    kinds = [event["type"] for event in session["events"]]
    assert "timed_out" not in kinds
    app.session_events(sid)
    assert session["turns"] == []
    # An interviewer action while paused must not auto-settle either.
    app.timer_control(sid, {"action": "extend", "role": "interviewer", "seconds": 60})
    assert session["turns"] == []
    assert session["current_question"] == asked["question"]
    assert session["timer"]["question_extension_seconds"] == 60

    # A viewee break is also a paused interval and never settles.
    sid_break = app.start_session(_payload())["id"]
    asked_break = _asked(app, sid_break)
    broke = app.timer_control(sid_break, {"action": "break", "role": "viewee"})
    assert broke["timer_state"]["paused"] is True
    session_break = _expire_question(app, sid_break)
    detail_break = app.session_detail(sid_break)
    assert detail_break["turns"] == []
    assert session_break["current_question"] == asked_break["question"]
    assert "timed_out" not in [event["type"] for event in session_break["events"]]


def test_explicit_submit_wins_inside_grace_and_late_answer_is_graded(app):
    if not (SAMPLE / "resume.txt").exists():
        pytest.skip("starter-kit candidate files are missing")
    # Inside the 2 s grace window the server does not settle and record wins.
    sid = app.start_session(_payload())["id"]
    asked = _asked(app, sid)
    session = app.sessions[sid]
    session["question_limit_seconds"] = 30
    session["question_asked_at"] = _iso_at(time.time() - 30.5)
    detail = app.session_detail(sid)
    assert detail["turns"] == []
    assert session["current_question"] == asked["question"]
    answer = "I built the notes tool in Python with one JSON object per line."
    turn = app.record(sid, {"answer": answer})
    assert turn["number"] == 1
    assert turn["answer"] == answer
    assert turn["timed_out"] is False
    assert turn["assessment"]
    assert len(session["turns"]) == 1
    assert "timed_out" not in [event["type"] for event in session["events"]]

    # A late answer sent without any prior poll is still graded, not pre-empted.
    sid_late = app.start_session(_payload())["id"]
    _asked(app, sid_late)
    _expire_question(app, sid_late, limit=30, overrun=30)
    session_late = app.sessions[sid_late]
    late_turn = app.record(sid_late, {"answer": answer})
    assert late_turn["answer"] == answer
    assert late_turn["timed_out"] is False
    assert late_turn["assessment"]
    assert late_turn["duration_seconds"] >= 60
    assert len(session_late["turns"]) == 1
    assert "timed_out" not in [event["type"] for event in session_late["events"]]


def test_duplicate_timed_out_post_returns_last_turn_without_engine_call(server):
    base, app = server
    if not (SAMPLE / "resume.txt").exists():
        pytest.skip("starter-kit candidate files are missing")
    status, started = _json(base, "/api/session/start", _payload())
    assert status == 200, started
    sid, token = started["id"], started["token"]
    headers = {"X-Session-Token": token}
    status, suggestion = _json(base, "/api/session/%s/suggest" % sid, {}, headers=headers)
    assert status == 200
    status, _asked_reply = _json(
        base, "/api/session/%s/asked" % sid, {"question": suggestion["question"]}, headers=headers
    )
    assert status == 200
    session = _expire_question(app, sid)
    status, detail = _json(base, "/api/session/%s" % sid, headers=headers)
    assert status == 200 and len(detail["turns"]) == 1
    original = detail["turns"][0]
    calls_before = len(session["calls"])
    events_before = len(session["events"])
    # If the engine were called the request would fail with a 500.
    session["interviewer"] = _NoRecordInterviewer()

    status, body = _json(
        base,
        "/api/session/%s/record" % sid,
        {"answer": "", "timed_out": True},
        headers=headers,
    )
    assert status == 200, body
    assert body["number"] == original["number"]
    assert body["timed_out"] is True
    assert body["answer"] == ""
    assert body["submitted_at"] == original["submitted_at"]
    assert len(session["turns"]) == 1
    assert len(session["calls"]) == calls_before
    assert len(session["events"]) == events_before


def test_duplicate_timeout_only_ignored_after_a_timed_out_turn(app):
    if not (SAMPLE / "resume.txt").exists():
        pytest.skip("starter-kit candidate files are missing")
    sid = app.start_session(_payload())["id"]
    _asked(app, sid)
    app.record(sid, {"answer": "I built the notes tool in Python with one JSON object per line."})
    session = app.sessions[sid]
    with pytest.raises(ui.UiError) as caught:
        app.record(sid, {"answer": "", "timed_out": True})
    assert caught.value.status == 400 and "question" in caught.value.message.lower()
    with pytest.raises(ui.UiError) as caught:
        app.record(sid, {"answer": "hello"})
    assert caught.value.status == 400 and "question" in caught.value.message.lower()
    assert len(session["turns"]) == 1
    assert session["turns"][0]["timed_out"] is False


def test_restored_session_settles_timeout_on_detail(tmp_path):
    if not (SAMPLE / "resume.txt").exists():
        pytest.skip("starter-kit candidate files are missing")
    runs = str(tmp_path / "runs")
    first = ui.UiApp(runs)
    sid = first.start_session(_payload())["id"]
    asked = _asked(first, sid)
    second = ui.UiApp(runs)
    session = _expire_question(second, sid)
    detail = second.session_detail(sid)
    assert len(detail["turns"]) == 1
    turn = detail["turns"][0]
    assert turn["timed_out"] is True and turn["answer"] == ""
    assert turn["question"] == asked["question"]
    assert detail["question"] == ""
    assert session["current_question"] == ""
    assert session["interviewer"] is not None
    events = second.session_events(sid)["events"]
    assert any(event["type"] == "timed_out" and event.get("source") == "server" for event in events)


# --------------------------------------------------- C2 integrity cache
def test_integrity_cache_reuses_evaluate_and_invalidates(monkeypatch, app):
    if not (SAMPLE / "resume.txt").exists():
        pytest.skip("starter-kit candidate files are missing")
    started = app.start_session(_payload())
    sid = started["id"]
    _asked(app, sid)
    clock = _fake_clock(monkeypatch)
    calls = []
    original = ui.integrity_mod.evaluate

    def spy(*args, **kwargs):
        calls.append(1)
        return original(*args, **kwargs)

    monkeypatch.setattr(ui.integrity_mod, "evaluate", spy)
    calls.clear()

    first = app.session_detail(sid)
    assert len(calls) == 1
    clock[0] += 5.0
    second = app.session_detail(sid)
    assert len(calls) == 1
    # Live clock-derived fields advance even though evaluate was not rerun.
    assert second["integrity"]["summary"]["total_seconds"] - first["integrity"]["summary"]["total_seconds"] == pytest.approx(5.0, abs=0.2)
    assert second["integrity"]["generated_at"] != first["integrity"]["generated_at"]
    third = app.session_detail(sid)
    assert len(calls) == 1 and third["integrity"]["summary"]["total_seconds"] == second["integrity"]["summary"]["total_seconds"]

    # A new event invalidates the cache and shows up in integrity.
    app.record_event(sid, {"role": "viewee", "device_id": "dev-a", "events": [{"type": "consent"}]})
    after_event = app.session_detail(sid)
    assert len(calls) == 2
    assert after_event["integrity"]["signals"]["consent"] is True
    app.session_detail(sid)
    assert len(calls) == 2

    # A new turn invalidates the cache.
    app.record(sid, {"answer": "I built the notes tool in Python with one JSON object per line."})
    after_turn = app.session_detail(sid)
    assert len(calls) == 3
    assert after_turn["integrity"]["summary"]["total_questions"] == 1
    app.session_detail(sid)
    assert len(calls) == 3

    # Pausing changes the fingerprint and paused_seconds keeps advancing while cached.
    app.timer_control(sid, {"action": "pause", "role": "interviewer"})
    paused_first = app.session_detail(sid)
    assert len(calls) == 4
    clock[0] += 3.0
    paused_second = app.session_detail(sid)
    assert len(calls) == 4
    paused_delta = (
        paused_second["integrity"]["signals"]["paused_seconds"]
        - paused_first["integrity"]["signals"]["paused_seconds"]
    )
    assert 2.5 <= paused_delta <= 3.5
    # While paused, elapsed total time does not grow.
    assert paused_second["integrity"]["summary"]["total_seconds"] == pytest.approx(
        paused_first["integrity"]["summary"]["total_seconds"], abs=0.2
    )

    # Extending changes the fingerprint again.
    app.timer_control(sid, {"action": "extend", "role": "interviewer", "seconds": 60})
    extended = app.session_detail(sid)
    assert len(calls) == 5
    assert extended["integrity"]["signals"]["extended_seconds"] == 60
    app.session_detail(sid)
    assert len(calls) == 5


def test_integrity_cache_bypasses_while_tab_hidden(monkeypatch, app):
    if not (SAMPLE / "resume.txt").exists():
        pytest.skip("starter-kit candidate files are missing")
    started = app.start_session(_payload())
    sid = started["id"]
    app.record_event(sid, {"role": "viewee", "device_id": "dev-a", "events": [{"type": "visibility_hidden"}]})
    clock = _fake_clock(monkeypatch)
    calls = []
    original = ui.integrity_mod.evaluate

    def spy(*args, **kwargs):
        calls.append(1)
        return original(*args, **kwargs)

    monkeypatch.setattr(ui.integrity_mod, "evaluate", spy)
    first = app.session_detail(sid)
    clock[0] += 10.0
    second = app.session_detail(sid)
    assert len(calls) == 2
    assert second["integrity"]["signals"]["longest_away_seconds"] >= first["integrity"]["signals"]["longest_away_seconds"] + 9.5
    assert "_integrity_cache" not in app.sessions[sid]


def test_integrity_cache_is_not_persisted_and_removed_on_discard(tmp_path):
    if not (SAMPLE / "resume.txt").exists():
        pytest.skip("starter-kit candidate files are missing")
    app = ui.UiApp(str(tmp_path / "runs"))
    sid = app.start_session(_payload())["id"]
    app.session_detail(sid)
    assert "_integrity_cache" in app.sessions[sid]
    saved = _saved_session(app, sid)
    assert "_integrity_cache" not in saved
    app.discard(sid)
    assert sid not in app.sessions


# ----------------------------------------------------- C1b/A4 clarify
def test_clarify_rephrase_and_dont_know_keep_the_same_turn(app):
    if not (SAMPLE / "resume.txt").exists():
        pytest.skip("starter-kit candidate files are missing")
    started = app.start_session(_payload())
    sid = started["id"]
    session = app.sessions[sid]
    stub = _StubInterviewer(
        {
            "rephrase": {
                "kind": "rephrase",
                "text": "Rephrased: what did you build?",
                "question": "What did you build?",
            },
            "dont_know": {
                "kind": "dont_know",
                "text": "Let us start smaller.",
                "question": "Which file did you write first?",
            },
        }
    )
    session["interviewer"] = stub
    asked_at = integrity.iso_from(time.time())
    meta = {"number": 1, "level": 2, "area": "understanding"}
    session["current_question"] = "What did you build?"
    session["question_asked_at"] = asked_at
    session["question_limit_seconds"] = 180
    session["question_meta"] = dict(meta)
    timer_before = json.loads(json.dumps(session["timer"]))

    reply = app.clarify(sid, {"kind": "Rephrase"})
    assert reply["kind"] == "rephrase"
    assert reply["text"] == "Rephrased: what did you build?"
    assert reply["question"] == "What did you build?"
    assert reply["timer_state"]["question_remaining_seconds"] is not None
    assert stub.calls == ["rephrase"]
    assert session["current_question"] == "What did you build?"
    assert session["question_asked_at"] == asked_at
    assert session["question_limit_seconds"] == 180
    assert session["question_meta"] == meta
    assert session["timer"] == timer_before
    assert session["turns"] == []
    events = session["events"]
    assert events[-1]["type"] == "clarify"
    assert events[-1]["kind"] == "rephrase"
    assert events[-1]["question"] == "What did you build?"
    saved = _saved_session(app, sid)
    assert saved["current_question"] == "What did you build?"
    assert saved["events"][-1]["type"] == "clarify"

    reply2 = app.clarify(sid, {"kind": "DONT_KNOW"})
    assert reply2["kind"] == "dont_know"
    assert reply2["text"] == "Let us start smaller."
    assert reply2["question"] == "Which file did you write first?"
    assert stub.calls == ["rephrase", "dont_know"]
    assert session["current_question"] == "Which file did you write first?"
    assert session["question_asked_at"] == asked_at
    assert session["question_limit_seconds"] == 180
    assert session["question_meta"] == meta
    assert session["timer"] == timer_before
    assert session["turns"] == []
    assert session["events"][-1]["type"] == "clarify"
    assert session["events"][-1]["kind"] == "dont_know"
    assert session["events"][-1]["question"] == "Which file did you write first?"
    assert reply2["timer_state"]["question_remaining_seconds"] is not None


def test_clarify_validation_and_engine_errors(app):
    if not (SAMPLE / "resume.txt").exists():
        pytest.skip("starter-kit candidate files are missing")
    sid = app.start_session(_payload())["id"]
    session = app.sessions[sid]
    stub = _StubInterviewer()
    session["interviewer"] = stub

    # No open question at all.
    with pytest.raises(ui.UiError) as caught:
        app.clarify(sid, {"kind": "rephrase"})
    assert caught.value.status == 400
    assert "no question is open" in caught.value.message.lower()
    assert stub.calls == []

    session["current_question"] = "What did you build?"
    for payload in ({}, {"kind": ""}, {"kind": "hint"}, {"kind": "other"}):
        with pytest.raises(ui.UiError) as caught:
            app.clarify(sid, payload)
        assert caught.value.status == 400
    assert stub.calls == []

    stub.error = ValueError("no open question to clarify")
    before_events = len(session["events"])
    with pytest.raises(ui.UiError) as caught:
        app.clarify(sid, {"kind": "rephrase"})
    assert caught.value.status == 400
    assert "no open question" in caught.value.message.lower()
    assert stub.calls == ["rephrase"]
    assert len(session["events"]) == before_events
    assert session["current_question"] == "What did you build?"
    assert session["turns"] == []

    stub.error = None
    session["status"] = "finished"
    with pytest.raises(ui.UiError) as caught:
        app.clarify(sid, {"kind": "rephrase"})
    assert caught.value.status == 400
    assert "finished" in caught.value.message.lower()
    assert stub.calls == ["rephrase"]


def test_clarify_route_requires_token(server):
    base, app = server
    if not (SAMPLE / "resume.txt").exists():
        pytest.skip("starter-kit candidate files are missing")
    status, started = _json(base, "/api/session/start", _payload())
    assert status == 200, started
    sid, token = started["id"], started["token"]
    session = app.sessions[sid]
    stub = _StubInterviewer(
        {
            "dont_know": {
                "kind": "dont_know",
                "text": "Here is a smaller question.",
                "question": "Which test did you write first?",
            }
        }
    )
    session["interviewer"] = stub
    session["current_question"] = "Explain your project."
    session["question_asked_at"] = integrity.iso_from(time.time())
    session["question_limit_seconds"] = 180
    headers = {"X-Session-Token": token}

    status, _body = _json(base, "/api/session/%s/clarify" % sid, {"kind": "rephrase"})
    assert status == 401
    status, _body = _json(
        base,
        "/api/session/%s/clarify" % sid,
        {"kind": "rephrase"},
        headers={"X-Session-Token": "bad.token"},
    )
    assert status == 401
    assert stub.calls == []

    status, _body = _json(base, "/api/session/%s/clarify" % sid, {"kind": "hint"}, headers=headers)
    assert status == 400
    assert stub.calls == []

    status, body = _json(base, "/api/session/%s/clarify" % sid, {"kind": "dont_know", "token": token})
    assert status == 200, body
    assert body["kind"] == "dont_know"
    assert body["text"] == "Here is a smaller question."
    assert body["question"] == "Which test did you write first?"
    assert body["timer_state"]["question_limit_seconds"] == 180
    assert body["timer_state"]["question_remaining_seconds"] is not None
    assert stub.calls == ["dont_know"]
    assert session["current_question"] == "Which test did you write first?"
    assert session["turns"] == []
    assert session["events"][-1]["type"] == "clarify"
    assert session["events"][-1]["kind"] == "dont_know"


def test_clarify_works_on_a_real_started_session(app, monkeypatch):
    if not (SAMPLE / "resume.txt").exists():
        pytest.skip("starter-kit candidate files are missing")
    sid = app.start_session(_payload())["id"]
    asked = _asked(app, sid)
    session = app.sessions[sid]
    interviewer = session["interviewer"]
    seen = []

    def fake_clarify(kind):
        seen.append(kind)
        return {
            "kind": kind,
            "text": "Simpler now.",
            "question": "What is one thing you built in that project?",
        }

    monkeypatch.setattr(interviewer, "clarify", fake_clarify, raising=False)
    asked_at = session["question_asked_at"]
    limit = session["question_limit_seconds"]
    meta = dict(session["question_meta"])
    timer_before = json.loads(json.dumps(session["timer"]))

    reply = app.clarify(sid, {"kind": "dont_know"})
    assert seen == ["dont_know"]
    assert reply["kind"] == "dont_know"
    assert reply["text"] == "Simpler now."
    assert reply["question"] == "What is one thing you built in that project?"
    assert session["current_question"] == reply["question"]
    assert session["question_asked_at"] == asked_at
    assert session["question_limit_seconds"] == limit
    assert session["question_meta"] == meta
    assert session["timer"] == timer_before
    assert session["turns"] == []
    assert reply["timer_state"]["question_remaining_seconds"] is not None
    assert reply["question"] != asked["question"]
