"""C4 integrity UX: notice aggregation keeps flags visible and raw counts intact."""
from __future__ import annotations

from app.engine import integrity

CREATED = "2026-01-01T10:00:00+00:00"
FINISHED = "2026-01-01T11:00:00+00:00"

OLD_SUMMARY_KEYS = {
    "flagged",
    "notices",
    "total_questions",
    "total_seconds",
    "total_answer_seconds",
    "average_question_seconds",
    "tab_switches",
    "time_away_seconds",
    "longest_away_seconds",
    "paste_events",
    "pasted_chars",
    "copy_events",
    "timed_out_turns",
    "device_changes",
    "offline_events",
    "fullscreen_exits",
    "breaks_used",
    "paused_seconds",
    "extended_seconds",
    "practice",
}


def _turn(number: int, **extra) -> dict:
    minute = (number - 1) * 5
    row = {
        "number": number,
        "question": "Question %d" % number,
        "answer": "A short answer for question %d." % number,
        "asked_at": "2026-01-01T10:%02d:00+00:00" % minute,
        "submitted_at": "2026-01-01T10:%02d:50+00:00" % minute,
        "duration_seconds": 60,
        "question_limit_seconds": 120,
    }
    row.update(extra)
    return row


def _evaluate(turns, events=None, **kwargs) -> dict:
    return integrity.evaluate(
        turns,
        events or [],
        integrity.default_settings(),
        integrity.new_timer(),
        CREATED,
        FINISHED,
        **kwargs,
    )


def _kinds(result: dict, severity: str | None = None) -> list[str]:
    return [
        flag["kind"]
        for flag in result["flags"]
        if severity is None or flag["severity"] == severity
    ]


def test_repeated_question_hints_become_one_notice_per_kind():
    style_shift = {"shifted": True, "word_length_delta": 1.4, "uppercase_delta": 0.1}
    turns = [
        _turn(
            number,
            answer="",
            timed_out=True,
            idle_seconds=150 + number,
            style_shift=style_shift,
            speech_overlap=0.05,
        )
        for number in range(1, 6)
    ]
    turns += [_turn(number, answer="", timed_out=False) for number in range(6, 9)]

    result = _evaluate(turns)
    flags = result["flags"]

    # Before aggregation this run produced 5 x 4 notices plus 3 info rows (23).
    # Now each notice kind is merged into one entry with its raw count.
    assert len(flags) == 5
    assert result["summary"]["notices"] == 4
    assert result["summary"]["flagged"] == 0
    assert sorted(_kinds(result)) == ["empty_answer", "long_idle", "speech_mismatch", "style_shift", "timed_out"]
    for kind in ("long_idle", "speech_mismatch", "style_shift", "timed_out"):
        matching = [flag for flag in flags if flag["kind"] == kind]
        assert len(matching) == 1
        notice = matching[0]
        assert notice["severity"] == "notice"
        assert notice["observed"]["count"] == 5
        assert notice["observed"]["turns"] == [1, 2, 3, 4, 5]
        assert len(notice["evidence"]["occurrences"]) == 5
        assert notice["threshold"] and notice["time"]
    long_idle = next(flag for flag in flags if flag["kind"] == "long_idle")
    assert long_idle["observed"]["max_seconds"] == 155
    assert long_idle["observed"]["seconds"] == [151, 152, 153, 154, 155]
    empty = next(flag for flag in flags if flag["kind"] == "empty_answer")
    assert empty["severity"] == "info"
    assert empty["observed"] == {"count": 3, "turns": [6, 7, 8]}


def test_repeated_low_level_events_make_no_notice_but_raw_counts_remain():
    events = [
        {"type": "visibility_hidden", "received_at": "2026-01-01T10:00:05+00:00"},
        {"type": "visibility_visible", "received_at": "2026-01-01T10:00:07+00:00"},
        {"type": "visibility_hidden", "received_at": "2026-01-01T10:00:10+00:00"},
        {"type": "visibility_visible", "received_at": "2026-01-01T10:00:13+00:00"},
        *[
            {"type": "blur", "received_at": "2026-01-01T10:00:%02d+00:00" % second}
            for second in (20, 21, 22, 23)
        ],
        *[
            {"type": "fullscreen_exit", "received_at": "2026-01-01T10:00:%02d+00:00" % second}
            for second in (25, 26)
        ],
        {"type": "offline", "received_at": "2026-01-01T10:00:30+00:00"},
        {"type": "online", "received_at": "2026-01-01T10:00:31+00:00"},
        *[
            {"type": "focus_lost" if index % 2 == 0 else "focus_gained", "received_at": "2026-01-01T10:00:35+00:00"}
            for index in range(4)
        ],
        {"type": "copy", "received_at": "2026-01-01T10:00:36+00:00"},
        {"type": "copy", "received_at": "2026-01-01T10:00:37+00:00"},
    ]
    turn = _turn(
        1,
        copy_count=3,
        paste_count=1,
        pasted_chars=50,
        max_paste_chars=50,
        idle_seconds=10,
    )
    result = _evaluate([turn], events)

    # Below every flag/notice threshold: nothing is promoted to a signal.
    assert result["flags"] == []
    summary = result["summary"]
    assert summary["flagged"] == 0 and summary["notices"] == 0
    assert summary["tab_switches"] == 2
    assert summary["time_away_seconds"] == 5.0
    assert summary["longest_away_seconds"] == 3.0
    assert summary["fullscreen_exits"] == 2
    assert summary["offline_events"] == 1
    assert summary["copy_events"] == 3
    assert summary["paste_events"] == 1
    assert summary["pasted_chars"] == 50
    assert result["signals"]["blur_events"] == 4
    assert result["signals"]["online_events"] == 1
    assert result["signals"]["tab_switches"] == 2
    assert len(result["signals"]["stay_away"]) == 2

    row = result["questions"][0]
    assert row["tab_switches"] == 2
    assert row["time_away_seconds"] == 5.0
    assert row["copy_count"] == 3
    assert row["paste_count"] == 1
    assert row["pasted_chars"] == 50
    assert row["idle_seconds"] == 10


def test_real_flags_keep_their_thresholds_and_are_unaffected_by_notices():
    events = [
        {"type": "visibility_hidden", "received_at": "2026-01-01T10:00:01+00:00"},
        {"type": "visibility_visible", "received_at": "2026-01-01T10:00:02+00:00"},
        {"type": "visibility_hidden", "received_at": "2026-01-01T10:00:03+00:00"},
        {"type": "visibility_visible", "received_at": "2026-01-01T10:00:04+00:00"},
        {"type": "visibility_hidden", "received_at": "2026-01-01T10:00:05+00:00"},
        {"type": "visibility_visible", "received_at": "2026-01-01T10:00:06+00:00"},
        *[
            {"type": "blur", "received_at": "2026-01-01T10:00:%02d+00:00" % second}
            for second in (10, 11, 12, 13, 14)
        ],
        *[
            {"type": "fullscreen_exit", "received_at": "2026-01-01T10:00:%02d+00:00" % second}
            for second in (20, 21, 22)
        ],
        {"type": "second_device", "received_at": "2026-01-01T10:00:25+00:00"},
    ]
    devices = {
        "dev-1": {"user_agent": "A", "platform": "Win32", "screen": "1920x1080"},
        "dev-2": {"user_agent": "B", "platform": "Linux", "screen": "1280x720"},
    }
    turn = _turn(
        1,
        answer="word " * 70,
        duration_seconds=10,
        max_paste_chars=250,
        large_delete_rewrite=True,
        snapshot_faces=0,
        idle_seconds=150,
        style_shift={"shifted": True, "word_length_delta": 1.3, "uppercase_delta": 0.2},
        speech_overlap=0.05,
    )
    result = _evaluate([turn], events, devices=devices)
    flag_kinds = sorted(_kinds(result, "flag"))
    assert flag_kinds == sorted(
        [
            "second_device",
            "device_change",
            "tab_switches",
            "blur_events",
            "fullscreen_exits",
            "paste_large",
            "fast_long_answer",
            "large_delete_rewrite",
            "face_count",
        ]
    )
    assert sorted(_kinds(result, "notice")) == ["long_idle", "speech_mismatch", "style_shift"]
    assert result["summary"]["flagged"] == 9
    assert result["summary"]["notices"] == 3

    by_kind = {flag["kind"]: flag for flag in result["flags"]}
    assert str(integrity.THRESHOLDS["tab_switches"]) in by_kind["tab_switches"]["threshold"]
    assert by_kind["tab_switches"]["observed"]["switches"] == 3
    assert str(integrity.THRESHOLDS["blur_events"]) in by_kind["blur_events"]["threshold"]
    assert by_kind["blur_events"]["observed"] == 5
    assert str(integrity.THRESHOLDS["fullscreen_exits"]) in by_kind["fullscreen_exits"]["threshold"]
    assert by_kind["fullscreen_exits"]["observed"] == 3
    assert str(integrity.THRESHOLDS["paste_chars"]) in by_kind["paste_large"]["threshold"]
    assert by_kind["paste_large"]["observed"] == 250
    assert str(integrity.THRESHOLDS["fast_answer_words"]) in by_kind["fast_long_answer"]["threshold"]
    assert by_kind["fast_long_answer"]["observed"] == {"words": 70, "seconds": 10}
    assert by_kind["face_count"]["observed"] == 0
    assert by_kind["second_device"]["observed"] == 1
    assert by_kind["device_change"]["observed"] == 2

    # Removing the notice-only inputs changes no flag-severity signal.
    quiet_turn = {
        key: value
        for key, value in turn.items()
        if key not in ("idle_seconds", "style_shift", "speech_overlap")
    }
    quiet = _evaluate([quiet_turn], events, devices=devices)
    assert sorted(_kinds(quiet, "flag")) == flag_kinds
    assert _kinds(quiet, "notice") == []


def test_summary_keeps_existing_raw_fields_and_old_turns_still_load():
    result = _evaluate([_turn(1)], [])
    assert OLD_SUMMARY_KEYS <= set(result["summary"].keys())

    old_result = integrity.evaluate(
        [{"number": 1, "question": "Old question", "answer": "Old answer"}],
        [],
        None,
        None,
        CREATED,
        FINISHED,
    )
    assert old_result["schema"] == "integrity1"
    assert OLD_SUMMARY_KEYS <= set(old_result["summary"].keys())
    assert old_result["flags"] == []
    assert old_result["summary"]["flagged"] == 0
    assert old_result["summary"]["notices"] == 0
    assert old_result["summary"]["total_questions"] == 1


def test_thresholds_are_declared_and_every_signal_carries_evidence():
    assert "notice_min_occurrences" in integrity.THRESHOLDS
    assert integrity.THRESHOLDS["notice_min_occurrences"] == 1
    assert all(isinstance(value, (int, float)) and not isinstance(value, bool) for value in integrity.THRESHOLDS.values())

    turn = _turn(
        1,
        answer="word " * 70,
        duration_seconds=10,
        max_paste_chars=250,
        large_delete_rewrite=True,
        snapshot_faces=2,
        idle_seconds=150,
        style_shift={"shifted": True, "word_length_delta": 1.3, "uppercase_delta": 0.2},
        speech_overlap=0.05,
        timed_out=False,
    )
    events = [
        {"type": "visibility_hidden", "received_at": "2026-01-01T10:00:01+00:00"},
        {"type": "visibility_visible", "received_at": "2026-01-01T10:00:40+00:00"},
        {"type": "second_device", "received_at": "2026-01-01T10:00:42+00:00"},
    ]
    result = _evaluate([turn], events)
    assert result["thresholds"] == integrity.THRESHOLDS

    assert result["flags"], "expected flags and notices in this scenario"
    for item in result["flags"]:
        assert item["id"] and item["kind"]
        assert item["severity"] in ("flag", "notice", "info")
        assert item["title"] and item["detail"]
        assert item["threshold"], item
        assert "observed" in item
        assert item["time"], item
        assert isinstance(item["evidence"], dict) and item["evidence"].get("source"), item

    # Aggregated notice thresholds name the declared numbers they come from.
    by_kind = {flag["kind"]: flag for flag in result["flags"]}
    assert str(integrity.THRESHOLDS["idle_seconds"]) in by_kind["long_idle"]["threshold"]
    assert str(integrity.THRESHOLDS["notice_min_occurrences"]) in by_kind["long_idle"]["threshold"]
    assert ("%.1f" % integrity.THRESHOLDS["style_word_length_delta"]) in by_kind["style_shift"]["threshold"]
    assert ("%.2f" % integrity.THRESHOLDS["speech_overlap"]) in by_kind["speech_mismatch"]["threshold"]
