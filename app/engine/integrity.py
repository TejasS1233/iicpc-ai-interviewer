"""Deterministic interview timing, integrity signals and link tokens.

Standard library only. Every flag is a fact built from a recorded event or a
turn metric. A flag never changes a verdict, a skill level or a ranking.
Thresholds are declared in THRESHOLDS and shown in the report.
"""
from __future__ import annotations

import base64
import csv
import datetime as dt
import hashlib
import hmac
import io
import json
import re

# ----------------------------------------------------------------- thresholds
THRESHOLDS = {
    "tab_switches": 3,
    "time_away_seconds": 30,
    "blur_events": 5,
    "fullscreen_exits": 3,
    "paste_chars": 200,
    "fast_answer_words": 60,
    "fast_answer_seconds": 15,
    "large_delete_fraction": 0.6,
    "large_delete_chars": 40,
    "rewrite_within_seconds": 10,
    "idle_seconds": 120,
    "style_word_length_delta": 1.0,
    "style_uppercase_delta": 0.25,
    "speech_overlap": 0.2,
    "second_device_window_seconds": 30,
    # Notice-level hints are merged per kind across answers. One aggregated
    # notice is emitted once the number of matching answers reaches this
    # count; the raw per-answer values stay on the question rows.
    "notice_min_occurrences": 1,
}

DEFAULT_SETTINGS = {
    "question_limit_seconds": 180,
    "total_limit_seconds": 1800,
    "level_limits": {"1": 120, "2": 180, "3": 240, "4": 300},
    "area_bonus_seconds": {"design_reasoning": 60},
    "warn_seconds": [60, 10],
    "extra_time_percent": 0,
    "allow_pause": True,
    "allow_extend": True,
    "allow_break": True,
    "break_seconds": 60,
    "camera": False,
    "stt": False,
    "link_ttl_hours": 24,
    "practice": False,
}

LIMITS = {
    "question_limit_seconds": (30, 3600),
    "total_limit_seconds": (60, 21600),
    "extra_time_percent": (0, 100),
    "link_ttl_hours": (1, 168),
    "break_seconds": (30, 300),
}

ALLOWED_EVENTS = {
    "consent",
    "role_joined",
    "role_change",
    "focus_lost",
    "focus_gained",
    "visibility_hidden",
    "visibility_visible",
    "blur",
    "fullscreen_enter",
    "fullscreen_exit",
    "online",
    "offline",
    "paste",
    "copy",
    "delete",
    "clear_answer",
    "camera_on",
    "camera_off",
    "screen_share_start",
    "screen_share_stop",
    "speech_start",
    "speech_stop",
    "second_device",
    "device_change",
    "timed_out",
    "total_time_up",
    "break",
    "timer_pause",
    "timer_resume",
    "timer_extend",
    "question_asked",
    "answer_submitted",
    "yield_view",
}

EVENT_LABELS = {
    "consent": "Consent given",
    "role_joined": "Joined",
    "role_change": "Role changed",
    "focus_lost": "Window lost focus",
    "focus_gained": "Window got focus",
    "visibility_hidden": "Tab hidden",
    "visibility_visible": "Tab visible",
    "blur": "Window blur",
    "fullscreen_enter": "Fullscreen on",
    "fullscreen_exit": "Fullscreen off",
    "online": "Back online",
    "offline": "Went offline",
    "paste": "Paste",
    "copy": "Copy",
    "delete": "Delete key",
    "clear_answer": "Answer cleared",
    "camera_on": "Camera on",
    "camera_off": "Camera off",
    "screen_share_start": "Screen share on",
    "screen_share_stop": "Screen share off",
    "speech_start": "Voice recording on",
    "speech_stop": "Voice recording off",
    "second_device": "Second viewee device",
    "device_change": "Device changed",
    "timed_out": "Question timed out",
    "total_time_up": "Total time ended",
    "break": "Break taken",
    "timer_pause": "Timer paused",
    "timer_resume": "Timer resumed",
    "timer_extend": "Time added",
    "question_asked": "Question asked",
    "answer_submitted": "Answer submitted",
    "yield_view": "Opened without role link",
}


# --------------------------------------------------------------- small helpers
def parse_iso(value) -> float | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = dt.datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=dt.datetime.now().astimezone().tzinfo)
    return parsed.timestamp()


def iso_from(epoch: float) -> str:
    return dt.datetime.fromtimestamp(epoch).astimezone().isoformat(timespec="seconds")


def _raw_seconds(pauses, start_ts: float, end_ts: float) -> float:
    """Seconds inside [start_ts, end_ts] that fall in a pause interval."""
    if end_ts <= start_ts:
        return 0.0
    total = 0.0
    for item in pauses or []:
        if not isinstance(item, dict):
            continue
        begin = parse_iso(item.get("start"))
        finish = parse_iso(item.get("end")) if item.get("end") else end_ts
        if begin is None:
            continue
        if finish is None:
            finish = end_ts
        lo = max(start_ts, begin)
        hi = min(end_ts, finish)
        if hi > lo:
            total += hi - lo
    return total


def effective_seconds(start, end, pauses=None) -> float:
    """Wall-clock seconds between two times, minus paused time."""
    start_ts = parse_iso(start) if isinstance(start, str) else start
    end_ts = parse_iso(end) if isinstance(end, str) else end
    if start_ts is None or end_ts is None:
        return 0.0
    raw = max(0.0, end_ts - start_ts)
    return max(0.0, raw - _raw_seconds(pauses, start_ts, end_ts))


def is_paused_now(pauses, now_ts: float | None = None) -> bool:
    now = time_now(now_ts)
    for item in pauses or []:
        if not isinstance(item, dict):
            continue
        begin = parse_iso(item.get("start"))
        if begin is None or begin > now:
            continue
        finish = parse_iso(item.get("end")) if item.get("end") else None
        if finish is None or finish > now:
            return True
    return False


def time_now(now_ts: float | None = None) -> float:
    return now_ts if isinstance(now_ts, (int, float)) else dt.datetime.now().astimezone().timestamp()


# -------------------------------------------------------------------- settings
def _clamp(value, bounds, default):
    try:
        number = int(round(float(value)))
    except (TypeError, ValueError):
        return default
    low, high = bounds
    return max(low, min(high, number))


def _as_bool(value, default: bool) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() in ("1", "true", "yes", "on")
    if isinstance(value, (int, float)):
        return bool(value)
    return default


def default_settings() -> dict:
    return json.loads(json.dumps(DEFAULT_SETTINGS))


def parse_settings(raw) -> dict:
    """Merge validated settings over the defaults."""
    settings = default_settings()
    source = raw if isinstance(raw, dict) else {}
    for key, bounds in LIMITS.items():
        if key in source:
            settings[key] = _clamp(source.get(key), bounds, settings[key])
    for key in ("allow_pause", "allow_extend", "allow_break", "camera", "stt", "practice"):
        if key in source:
            settings[key] = _as_bool(source.get(key), settings[key])
    return settings


def question_limit(settings: dict, suggestion: dict | None) -> int:
    """Per-question soft limit in seconds for the suggested probe type."""
    settings = settings or DEFAULT_SETTINGS
    level = (suggestion or {}).get("level") if isinstance(suggestion, dict) else None
    area = str((suggestion or {}).get("area") or "") if isinstance(suggestion, dict) else ""
    limits = settings.get("level_limits") or DEFAULT_SETTINGS["level_limits"]
    base = settings.get("question_limit_seconds", DEFAULT_SETTINGS["question_limit_seconds"])
    if level is not None and str(level) in limits:
        base = limits[str(level)]
    bonus = (settings.get("area_bonus_seconds") or {}).get(area, 0)
    extra = 100 + int(settings.get("extra_time_percent") or 0)
    return int(round((int(base) + int(bonus)) * extra / 100.0))


def public_settings(settings: dict) -> dict:
    """Settings as shown to both sides in the brief and report."""
    settings = settings or default_settings()
    return {
        "question_limit_seconds": settings.get("question_limit_seconds"),
        "total_limit_seconds": settings.get("total_limit_seconds"),
        "level_limits": settings.get("level_limits"),
        "area_bonus_seconds": settings.get("area_bonus_seconds"),
        "warn_seconds": settings.get("warn_seconds"),
        "extra_time_percent": settings.get("extra_time_percent"),
        "allow_pause": settings.get("allow_pause"),
        "allow_extend": settings.get("allow_extend"),
        "allow_break": settings.get("allow_break"),
        "break_seconds": settings.get("break_seconds"),
        "camera": settings.get("camera"),
        "stt": settings.get("stt"),
        "link_ttl_hours": settings.get("link_ttl_hours"),
        "practice": settings.get("practice"),
    }


def new_timer() -> dict:
    return {
        "pauses": [],
        "extended_seconds": 0,
        "breaks_used": 0,
        "question_extension_seconds": 0,
    }


def timer_state(session: dict, now_ts: float | None = None) -> dict:
    """Remaining time from the server clock. The client ticks down between polls."""
    now = time_now(now_ts)
    settings = session.get("settings") or default_settings()
    timer = session.get("timer") or new_timer()
    pauses = timer.get("pauses") or []
    created = session.get("created")
    started_ts = parse_iso(session.get("started_at") or created) or now
    question_asked = session.get("question_asked_at")
    question_limit = session.get("question_limit_seconds")
    paused = is_paused_now(pauses, now)

    elapsed_total = effective_seconds(started_ts, now, pauses)
    total_limit = int(settings.get("total_limit_seconds") or 0) + int(timer.get("extended_seconds") or 0)
    remaining_total = max(0.0, total_limit - elapsed_total) if total_limit else None

    elapsed_question = None
    remaining_question = None
    if session.get("current_question") and question_asked and question_limit:
        elapsed_question = effective_seconds(question_asked, now, pauses)
        limit = int(question_limit) + int(timer.get("question_extension_seconds") or 0)
        remaining_question = max(0.0, limit - elapsed_question)

    return {
        "now": iso_from(now),
        "paused": paused,
        "breaks_used": int(timer.get("breaks_used") or 0),
        "allow_break": bool(settings.get("allow_break", True)) and int(timer.get("breaks_used") or 0) < 1,
        "paused_seconds": round(_raw_seconds(pauses, started_ts, now), 1),
        "extended_seconds": int(timer.get("extended_seconds") or 0),
        "elapsed_seconds": round(elapsed_total, 1),
        "total_limit_seconds": total_limit,
        "total_remaining_seconds": None if remaining_total is None else round(remaining_total, 1),
        "question_limit_seconds": (int(question_limit) + int(timer.get("question_extension_seconds") or 0))
        if question_limit
        else None,
        "question_remaining_seconds": None if remaining_question is None else round(remaining_question, 1),
        "question_elapsed_seconds": None if elapsed_question is None else round(elapsed_question, 1),
        "warn_seconds": list(settings.get("warn_seconds") or [60, 10]),
    }


# ---------------------------------------------------------------------- tokens
def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


def _unb64(text: str) -> bytes:
    padded = text + "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode(padded.encode("ascii"))


def issue_token(secret: bytes, sid: str, created_iso: str, ttl_hours: int = 24) -> dict:
    created_ts = parse_iso(created_iso) or dt.datetime.now().astimezone().timestamp()
    expires_ts = created_ts + max(1, int(ttl_hours or 24)) * 3600
    payload = {"sid": sid, "iat": int(created_ts), "exp": int(expires_ts)}
    raw = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    body = _b64(raw)
    sig = hmac.new(secret, body.encode("ascii"), hashlib.sha256).hexdigest()
    return {"token": "%s.%s" % (body, sig), "expires_at": iso_from(expires_ts)}


def verify_token(secret: bytes, token: str, sid: str, now_ts: float | None = None) -> bool:
    if not isinstance(token, str) or "." not in token:
        return False
    body, sig = token.rsplit(".", 1)
    expected = hmac.new(secret, body.encode("ascii"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(sig, expected):
        return False
    try:
        payload = json.loads(_unb64(body).decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return False
    if not isinstance(payload, dict) or payload.get("sid") != sid:
        return False
    exp = payload.get("exp")
    if not isinstance(exp, (int, float)) or exp <= time_now(now_ts):
        return False
    return True


# --------------------------------------------------------------- event helpers
def normalize_event(raw, received_iso: str, sequence: int) -> dict | None:
    """Accept one browser event, keep only known types and small scalar fields."""
    if not isinstance(raw, dict):
        return None
    kind = str(raw.get("type") or "").strip().lower()
    if kind not in ALLOWED_EVENTS:
        return None
    event = {"seq": sequence, "type": kind, "received_at": received_iso}
    for key in ("role", "source", "detail", "question", "device_id"):
        value = raw.get(key)
        if isinstance(value, str) and value.strip():
            event[key] = value.strip()[:200]
    for key in ("turn", "chars", "limit_seconds"):
        value = raw.get(key)
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            event[key] = int(value)
    at = raw.get("at")
    if isinstance(at, (int, float)) and not isinstance(at, bool):
        event["at"] = int(at)
    elif isinstance(at, str) and at.strip():
        event["at"] = at.strip()[:40]
    return event


def events_csv(events: list) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(["seq", "received_at", "type", "label", "turn", "role", "detail"])
    for event in events or []:
        if not isinstance(event, dict):
            continue
        writer.writerow(
            [
                event.get("seq", ""),
                event.get("received_at", ""),
                event.get("type", ""),
                EVENT_LABELS.get(event.get("type", ""), event.get("type", "")),
                event.get("turn", ""),
                event.get("role", ""),
                event.get("detail", ""),
            ]
        )
    return buffer.getvalue()


def build_timeline(events: list, limit: int = 400) -> list[dict]:
    rows = []
    for event in events or []:
        if not isinstance(event, dict):
            continue
        kind = event.get("type") or ""
        row = {
            "at": event.get("received_at") or "",
            "type": kind,
            "label": EVENT_LABELS.get(kind, kind.replace("_", " ")),
        }
        if isinstance(event.get("turn"), int):
            row["turn"] = event["turn"]
        for key in ("role", "detail", "chars", "limit_seconds"):
            if key in event:
                row[key] = event[key]
        rows.append(row)
    rows.sort(key=lambda item: (item.get("at") or "", item.get("type") or ""))
    if len(rows) > limit:
        rows = rows[: limit // 2] + rows[-(limit // 2) :]
    return rows


# ------------------------------------------------------------- turn signals
def word_count(text) -> int:
    return len(re.findall(r"[A-Za-z0-9_']+", str(text or "")))


def detect_large_delete_rewrite(history, thresholds: dict | None = None) -> bool:
    """A single change removes most of the draft, then the text is rebuilt fast."""
    limits = thresholds or THRESHOLDS
    if not isinstance(history, list) or len(history) < 3:
        return False
    rows = [row for row in history if isinstance(row, dict) and isinstance(row.get("text"), str)]
    for index in range(1, len(rows)):
        before = rows[index - 1].get("text") or ""
        after = rows[index].get("text") or ""
        removed = len(before) - len(after)
        if len(before) < limits["large_delete_chars"]:
            continue
        if removed < limits["large_delete_chars"] or removed < limits["large_delete_fraction"] * len(before):
            continue
        start_ms = rows[index].get("ms") or 0
        deadline = start_ms + limits["rewrite_within_seconds"] * 1000
        for later in rows[index + 1 :]:
            if (later.get("ms") or 0) > deadline:
                break
            text = later.get("text") or ""
            if len(text) >= len(before) * 0.8 and text.strip() != before.strip():
                return True
    return False


def style_shift(pasted_samples, answer) -> dict | None:
    """Compare average word length and uppercase share of pasted and typed text."""
    pasted = "\n".join(str(item) for item in (pasted_samples or []) if isinstance(item, str))
    answer = str(answer or "")
    if len(pasted.strip()) < 20 or len(answer) <= len(pasted) + 20:
        return None
    typed = answer.replace(pasted.strip(), " ", 1)

    def _stats(text: str) -> tuple[float, float] | None:
        words = re.findall(r"[A-Za-z]+", text)
        if len(words) < 5:
            return None
        avg = sum(len(word) for word in words) / len(words)
        letters = [ch for ch in text if ch.isalpha()]
        upper = sum(1 for ch in letters if ch.isupper()) / max(1, len(letters))
        return avg, upper

    a = _stats(pasted)
    b = _stats(typed)
    if a is None or b is None:
        return None
    word_delta = round(abs(a[0] - b[0]), 2)
    case_delta = round(abs(a[1] - b[1]), 2)
    shifted = (
        word_delta >= THRESHOLDS["style_word_length_delta"]
        or case_delta >= THRESHOLDS["style_uppercase_delta"]
    )
    return {"pasted_avg_word_length": round(a[0], 2), "typed_avg_word_length": round(b[0], 2),
            "pasted_uppercase_ratio": round(a[1], 2), "typed_uppercase_ratio": round(b[1], 2),
            "word_length_delta": word_delta, "uppercase_delta": case_delta, "shifted": shifted}


def speech_overlap(speech_text, answer) -> float | None:
    """Share of spoken words that also appear in the typed answer."""
    spoken = re.findall(r"[a-z0-9']+", str(speech_text or "").lower())
    typed = set(re.findall(r"[a-z0-9']+", str(answer or "").lower()))
    if len(spoken) < 3:
        return None
    hits = sum(1 for word in spoken if word in typed)
    return round(hits / len(spoken), 3)


# ------------------------------------------------------------------ evaluation
def evaluate(
    turns,
    events,
    settings,
    timer,
    created,
    finished=None,
    devices=None,
    mode="",
    practice=False,
) -> dict:
    """Build the integrity section from recorded turns and events."""
    settings = settings or default_settings()
    turns = [t for t in (turns or []) if isinstance(t, dict)]
    events = [e for e in (events or []) if isinstance(e, dict)]
    timer = timer or new_timer()
    now_ts = (parse_iso(finished) if finished else None) or time_now()
    start_ts = parse_iso(created) or now_ts

    questions = []
    for index, turn in enumerate(turns):
        row = {
            "turn": turn.get("number") or index + 1,
            "question": turn.get("question") or "",
            "area": turn.get("area") or "",
            "project": turn.get("project") or "",
            "asked_at": turn.get("asked_at"),
            "submitted_at": turn.get("submitted_at"),
            "duration_seconds": turn.get("duration_seconds"),
            "limit_seconds": turn.get("question_limit_seconds"),
            "timed_out": bool(turn.get("timed_out")),
            "word_count": turn.get("word_count") if turn.get("word_count") is not None else word_count(turn.get("answer")),
            "wpm": turn.get("wpm"),
            "first_keystroke_seconds": turn.get("first_keystroke_seconds"),
            "idle_seconds": turn.get("idle_seconds"),
            "max_idle_seconds": turn.get("max_idle_seconds"),
            "typing_seconds": turn.get("typing_seconds"),
            "paste_count": turn.get("paste_count") or 0,
            "pasted_chars": turn.get("pasted_chars") or 0,
            "max_paste_chars": turn.get("max_paste_chars") or 0,
            "copy_count": turn.get("copy_count") or 0,
            "edit_count": turn.get("edit_count") or 0,
            "delete_count": turn.get("delete_count") or 0,
            "clear_count": turn.get("clear_count") or 0,
            "empty_answer": not str(turn.get("answer") or "").strip(),
            "large_delete_rewrite": bool(turn.get("large_delete_rewrite")),
            "style_shift": turn.get("style_shift"),
            "snapshot": turn.get("snapshot"),
            "snapshot_faces": turn.get("snapshot_faces"),
            "speech_text": turn.get("speech_text"),
            "speech_overlap": turn.get("speech_overlap"),
            "audio": turn.get("audio"),
            "waiting_seconds": turn.get("waiting_seconds"),
            "tab_switches": 0,
            "time_away_seconds": 0.0,
        }
        questions.append(row)

    # Focus/time-away from events, attributed to the active question window.
    tab_switches = 0
    blur_events = 0
    fullscreen_exits = 0
    offline_events = 0
    online_events = 0
    role_changes = 0
    consent = False
    hidden_since = None
    total_away = 0.0
    longest_away = 0.0
    away_rows: list[dict] = []
    first_switch_notice = None
    first_blur_at = None
    first_fullscreen_exit_at = None
    turn_windows = []
    for row in questions:
        asked = parse_iso(row.get("asked_at"))
        submitted = parse_iso(row.get("submitted_at")) or now_ts
        if asked is not None:
            turn_windows.append((asked, submitted, row))

    def _row_for(ts: float) -> dict | None:
        for asked, submitted, row in turn_windows:
            if asked <= ts <= submitted + 1:
                return row
        return None

    for event in events:
        kind = event.get("type")
        ts = parse_iso(event.get("received_at")) or ts_fallback(start_ts, event)
        row = _row_for(ts) if ts is not None else None
        if kind == "visibility_hidden":
            tab_switches += 1
            hidden_since = event.get("received_at")
            if first_switch_notice is None:
                first_switch_notice = event.get("received_at")
            if row is not None:
                row["tab_switches"] += 1
        elif kind in ("visibility_visible", "blur") and hidden_since is not None:
            began = parse_iso(hidden_since)
            ended = parse_iso(event.get("received_at"))
            if began is not None and ended is not None and ended >= began:
                away = ended - began
                total_away += away
                longest_away = max(longest_away, away)
                away_rows.append({"from": hidden_since, "to": event.get("received_at"), "seconds": round(away, 1)})
                if row is not None:
                    row["time_away_seconds"] = round((row["time_away_seconds"] or 0) + away, 1)
                for _, _, other in turn_windows:
                    if other is not row and _overlaps(other, began, ended):
                        other["time_away_seconds"] = round((other["time_away_seconds"] or 0) + away, 1)
                hidden_since = None
        elif kind == "blur":
            blur_events += 1
            if first_blur_at is None:
                first_blur_at = event.get("received_at")
        elif kind == "fullscreen_exit":
            fullscreen_exits += 1
            if first_fullscreen_exit_at is None:
                first_fullscreen_exit_at = event.get("received_at")
        elif kind == "offline":
            offline_events += 1
        elif kind == "online":
            online_events += 1
        elif kind in ("role_change",):
            role_changes += 1
        elif kind == "consent":
            consent = True

    if hidden_since is not None:
        began = parse_iso(hidden_since)
        if began is not None and now_ts > began:
            away = now_ts - began
            total_away += away
            longest_away = max(longest_away, away)
            away_rows.append({"from": hidden_since, "to": None, "seconds": round(away, 1)})

    def _device_rows():
        return [d for d in (devices or {}).values() if isinstance(d, dict)]

    device_rows = _device_rows()
    fingerprints = set()
    for row in device_rows:
        fp = "|".join(str(row.get(key) or "") for key in ("user_agent", "platform", "screen"))
        if fp.strip("|"):
            fingerprints.add(fp)
    device_changes = len(fingerprints) > 1 or any(e.get("type") == "device_change" for e in events)
    second_device_events = [e for e in events if e.get("type") == "second_device"]
    role_joins = [e for e in events if e.get("type") == "role_joined"]
    yields = [e for e in events if e.get("type") == "yield_view"]

    paste_events = sum(int(q.get("paste_count") or 0) for q in questions)
    pasted_chars = sum(int(q.get("pasted_chars") or 0) for q in questions)
    copy_events = sum(int(q.get("copy_count") or 0) for q in questions)
    edit_events = sum(int(q.get("edit_count") or 0) for q in questions)
    delete_events = sum(int(q.get("delete_count") or 0) for q in questions)
    clear_events = sum(int(q.get("clear_count") or 0) for q in questions)

    durations = [q["duration_seconds"] for q in questions if isinstance(q.get("duration_seconds"), (int, float))]
    total_answer_seconds = round(sum(durations), 1) if durations else 0.0
    average_question_seconds = round(sum(durations) / len(durations), 1) if durations else None
    timed_out_turns = [q["turn"] for q in questions if q.get("timed_out")]
    empty_turns = [q["turn"] for q in questions if q.get("empty_answer") and not q.get("timed_out")]

    flags: list[dict] = []

    def add_flag(kind, title, detail, threshold, observed, time=None, turn=None, severity="flag", evidence=None, flag_id=None):
        flags.append(
            {
                "id": flag_id or "%s-%s" % (kind, turn if turn is not None else len(flags) + 1),
                "kind": kind,
                "severity": severity,
                "title": title,
                "detail": detail,
                "threshold": threshold,
                "observed": observed,
                "time": time,
                "turn": turn,
                "evidence": evidence or {},
            }
        )

    if second_device_events:
        add_flag(
            "second_device",
            "Second viewee device opened the link",
            "Another device sent viewee events while this link was active.",
            "one active viewee device per link (%d second window)" % THRESHOLDS["second_device_window_seconds"],
            len(second_device_events),
            time=second_device_events[0].get("received_at"),
            severity="flag",
            evidence={"source": "events", "type": "second_device"},
        )
    if device_changes:
        add_flag(
            "device_change",
            "Browser or device changed during the session",
            "The session saw more than one browser, platform or screen setup.",
            "more than one device fingerprint",
            len(fingerprints),
            time=first_switch_notice or (events[0].get("received_at") if events else None),
            severity="flag",
            evidence={"source": "devices/events", "fingerprints": len(fingerprints)},
        )
    if tab_switches >= THRESHOLDS["tab_switches"] or longest_away >= THRESHOLDS["time_away_seconds"]:
        add_flag(
            "tab_switches",
            "Tab switches or time away",
            "%d tab switch(es), %.0f s total away, longest %.0f s." % (tab_switches, total_away, longest_away),
            "switches >= %d or longest away >= %d s"
            % (THRESHOLDS["tab_switches"], THRESHOLDS["time_away_seconds"]),
            {"switches": tab_switches, "total_away_seconds": round(total_away, 1), "longest_away_seconds": round(longest_away, 1)},
            time=first_switch_notice,
            severity="flag",
            evidence={"source": "events", "type": "visibility_hidden"},
        )
    if blur_events >= THRESHOLDS["blur_events"]:
        add_flag(
            "blur_events",
            "Many window focus losses",
            "%d window blur event(s). A notification or a second screen can also cause a blur." % blur_events,
            "blur events >= %d" % THRESHOLDS["blur_events"],
            blur_events,
            time=first_blur_at,
            severity="flag",
            evidence={"source": "events", "type": "blur"},
        )
    if fullscreen_exits >= THRESHOLDS["fullscreen_exits"]:
        add_flag(
            "fullscreen_exits",
            "Left fullscreen several times",
            "%d fullscreen exit(s)." % fullscreen_exits,
            "fullscreen exits >= %d" % THRESHOLDS["fullscreen_exits"],
            fullscreen_exits,
            time=first_fullscreen_exit_at,
            severity="flag",
            evidence={"source": "events", "type": "fullscreen_exit"},
        )
    # Notice-level hints are collected per kind and merged into one notice
    # per kind below, so repeated hints across answers cannot bury real flags.
    style_hits: list[dict] = []
    idle_hits: list[dict] = []
    timeout_hits: list[dict] = []
    empty_hits: list[dict] = []
    speech_hits: list[dict] = []

    for row in questions:
        number = row["turn"]
        stamp = row.get("submitted_at")
        if row.get("max_paste_chars", 0) >= THRESHOLDS["paste_chars"]:
            add_flag(
                "paste_large",
                "Large paste in answer %d" % number,
                "%d characters pasted in one answer." % row["max_paste_chars"],
                "one paste >= %d characters" % THRESHOLDS["paste_chars"],
                row["max_paste_chars"],
                time=stamp,
                turn=number,
                evidence={"source": "turn.paste", "turn": number},
            )
        if (
            row.get("word_count", 0) >= THRESHOLDS["fast_answer_words"]
            and isinstance(row.get("duration_seconds"), (int, float))
            and row["duration_seconds"] <= THRESHOLDS["fast_answer_seconds"]
        ):
            add_flag(
                "fast_long_answer",
                "Long answer in a few seconds (%d)" % number,
                "%d words in %.0f s." % (row["word_count"], row["duration_seconds"]),
                "words >= %d and duration <= %d s"
                % (THRESHOLDS["fast_answer_words"], THRESHOLDS["fast_answer_seconds"]),
                {"words": row["word_count"], "seconds": row["duration_seconds"]},
                time=stamp,
                turn=number,
                evidence={"source": "turn.word_count/duration_seconds", "turn": number},
            )
        if row.get("large_delete_rewrite"):
            add_flag(
                "large_delete_rewrite",
                "Large delete then quick rewrite (%d)" % number,
                "Most of the answer was deleted and rebuilt within a few seconds.",
                "removed >= %d chars and >= %d%% of the draft, rebuilt within %d s"
                % (
                    THRESHOLDS["large_delete_chars"],
                    int(THRESHOLDS["large_delete_fraction"] * 100),
                    THRESHOLDS["rewrite_within_seconds"],
                ),
                "detected",
                time=stamp,
                turn=number,
                evidence={"source": "turn.draft_history", "turn": number},
            )
        shift = row.get("style_shift")
        if isinstance(shift, dict) and shift.get("shifted"):
            style_hits.append(
                {
                    "turn": number,
                    "time": stamp,
                    "word_length_delta": shift.get("word_length_delta"),
                    "uppercase_delta": shift.get("uppercase_delta"),
                }
            )
        if isinstance(row.get("idle_seconds"), (int, float)) and row["idle_seconds"] >= THRESHOLDS["idle_seconds"]:
            idle_hits.append({"turn": number, "time": stamp, "seconds": row["idle_seconds"]})
        if row.get("timed_out"):
            timeout_hits.append({"turn": number, "time": stamp, "limit_seconds": row.get("limit_seconds")})
        if row.get("empty_answer") and not row.get("timed_out"):
            empty_hits.append({"turn": number, "time": stamp})
        if isinstance(row.get("speech_overlap"), (int, float)) and row["speech_overlap"] < THRESHOLDS["speech_overlap"]:
            speech_hits.append({"turn": number, "time": stamp, "overlap": row["speech_overlap"]})
        if isinstance(row.get("snapshot_faces"), int) and row["snapshot_faces"] != 1:
            add_flag(
                "face_count",
                "Camera snapshot face count on question %d" % number,
                "%d face(s) seen at answer submit." % row["snapshot_faces"],
                "exactly 1 face in the snapshot",
                row["snapshot_faces"],
                time=stamp,
                turn=number,
                evidence={"source": "turn.snapshot_faces", "turn": number},
            )

    min_notice_hits = THRESHOLDS["notice_min_occurrences"]

    def _hits_claim(hits: list[dict]) -> str:
        turns = [hit["turn"] for hit in hits]
        return "answer %d" % turns[0] if len(turns) == 1 else "%d answers" % len(turns)

    if len(style_hits) >= min_notice_hits:
        turns = [hit["turn"] for hit in style_hits]
        max_word_delta = max(float(hit.get("word_length_delta") or 0) for hit in style_hits)
        max_upper_delta = max(float(hit.get("uppercase_delta") or 0) for hit in style_hits)
        add_flag(
            "style_shift",
            "Typed and pasted text differ in style (%s)" % ("question %d" % turns[0] if len(turns) == 1 else "%d questions" % len(turns)),
            "Soft hint only. Pasting a different text can change word length or capital letters. "
            "%d answer(s) showed a shift." % len(style_hits),
            "average word length delta >= %.1f or uppercase ratio delta >= %.2f; at least %d answer(s)"
            % (
                THRESHOLDS["style_word_length_delta"],
                THRESHOLDS["style_uppercase_delta"],
                min_notice_hits,
            ),
            {
                "count": len(style_hits),
                "turns": turns,
                "max_word_length_delta": max_word_delta,
                "max_uppercase_delta": max_upper_delta,
            },
            time=style_hits[0].get("time"),
            turn=turns[0] if len(turns) == 1 else None,
            severity="notice",
            evidence={"source": "turn.style_shift", "occurrences": style_hits},
            flag_id="style_shift",
        )
    if len(idle_hits) >= min_notice_hits:
        turns = [hit["turn"] for hit in idle_hits]
        worst_idle = max(hit["seconds"] for hit in idle_hits)
        add_flag(
            "long_idle",
            "Long idle time in %s" % _hits_claim(idle_hits),
            "%d answer(s) with long idle time; longest %.0f s with no key press or mouse move."
            % (len(idle_hits), worst_idle),
            "per answer idle >= %d s; at least %d answer(s)" % (THRESHOLDS["idle_seconds"], min_notice_hits),
            {"count": len(idle_hits), "max_seconds": worst_idle, "turns": turns, "seconds": [hit["seconds"] for hit in idle_hits]},
            time=idle_hits[0].get("time"),
            turn=turns[0] if len(turns) == 1 else None,
            severity="notice",
            evidence={"source": "turn.idle_seconds", "occurrences": idle_hits},
            flag_id="long_idle",
        )
    if len(timeout_hits) >= min_notice_hits:
        turns = [hit["turn"] for hit in timeout_hits]
        add_flag(
            "timed_out",
            "Question %d timed out" % turns[0] if len(turns) == 1 else "%d questions timed out" % len(turns),
            "No answer was submitted before the question limit. %d question(s) timed out." % len(timeout_hits),
            "question limit reached; at least %d question(s)" % min_notice_hits,
            {
                "count": len(timeout_hits),
                "turns": turns,
                "limits_seconds": [hit.get("limit_seconds") for hit in timeout_hits],
            },
            time=timeout_hits[0].get("time"),
            turn=turns[0] if len(turns) == 1 else None,
            severity="notice",
            evidence={"source": "turn.timed_out", "occurrences": timeout_hits},
            flag_id="timed_out",
        )
    if len(empty_hits) >= min_notice_hits:
        turns = [hit["turn"] for hit in empty_hits]
        add_flag(
            "empty_answer",
            "Empty answer on question %d" % turns[0] if len(turns) == 1 else "Empty answers on %d questions" % len(turns),
            "The viewee submitted an empty answer. %d answer(s) were empty." % len(empty_hits),
            "answer with no text; at least %d answer(s)" % min_notice_hits,
            {"count": len(empty_hits), "turns": turns},
            time=empty_hits[0].get("time"),
            turn=turns[0] if len(turns) == 1 else None,
            severity="info",
            evidence={"source": "turn.empty_answer", "occurrences": empty_hits},
            flag_id="empty_answer",
        )
    if len(speech_hits) >= min_notice_hits:
        turns = [hit["turn"] for hit in speech_hits]
        min_overlap = min(hit["overlap"] for hit in speech_hits)
        add_flag(
            "speech_mismatch",
            "Spoken text and typed answer differ (%s)" % ("question %d" % turns[0] if len(turns) == 1 else "%d questions" % len(turns)),
            "Only %d%% of the spoken words appear in the typed answer on the lowest match; "
            "%d answer(s) were below the overlap threshold." % (int(min_overlap * 100), len(speech_hits)),
            "spoken word overlap < %.2f; at least %d answer(s)" % (THRESHOLDS["speech_overlap"], min_notice_hits),
            {"count": len(speech_hits), "turns": turns, "min_overlap": min_overlap, "overlaps": [hit["overlap"] for hit in speech_hits]},
            time=speech_hits[0].get("time"),
            turn=turns[0] if len(turns) == 1 else None,
            severity="notice",
            evidence={"source": "turn.speech_overlap", "occurrences": speech_hits},
            flag_id="speech_mismatch",
        )

    flagged = sum(1 for flag in flags if flag["severity"] == "flag")
    notices = sum(1 for flag in flags if flag["severity"] == "notice")

    signals = {
        "consent": consent,
        "role_joins": [
            {"at": e.get("received_at"), "role": e.get("role"), "source": e.get("source")}
            for e in role_joins
        ],
        "role_changes": role_changes,
        "opened_without_role_link": [
            {"at": e.get("received_at"), "role": e.get("role"), "detail": e.get("detail") or ""}
            for e in yields
        ],
        "device_fingerprints": len(fingerprints),
        "devices": [
            {
                "device_id": row.get("device_id"),
                "role": row.get("role"),
                "first_seen": row.get("first_seen"),
                "last_seen": row.get("last_seen"),
                "user_agent": row.get("user_agent"),
                "platform": row.get("platform"),
                "screen": row.get("screen"),
            }
            for row in device_rows
        ],
        "second_device_events": len(second_device_events),
        "tab_switches": tab_switches,
        "time_away_seconds": round(total_away, 1),
        "longest_away_seconds": round(longest_away, 1),
        "stay_away": away_rows,
        "blur_events": blur_events,
        "fullscreen_exits": fullscreen_exits,
        "offline_events": offline_events,
        "online_events": online_events,
        "paste_events": paste_events,
        "pasted_chars": pasted_chars,
        "copy_events": copy_events,
        "edit_events": edit_events,
        "delete_events": delete_events,
        "clear_events": clear_events,
        "timed_out_turns": timed_out_turns,
        "empty_answer_turns": empty_turns,
        "paused_seconds": round(timer.get("paused_seconds") if isinstance(timer.get("paused_seconds"), (int, float)) else sum(
            (parse_iso(p.get("end")) or now_ts) - (parse_iso(p.get("start")) or now_ts)
            for p in (timer.get("pauses") or [])
            if isinstance(p, dict)
        ), 1),
        "extended_seconds": int(timer.get("extended_seconds") or 0),
        "breaks_used": int(timer.get("breaks_used") or 0),
    }

    return {
        "schema": "integrity1",
        "generated_at": iso_from(now_ts),
        "mode": mode,
        "practice": bool(practice or settings.get("practice")),
        "rank_policy": "Integrity flags are shown beside the verdict. They never change the verdict, the skill levels or the ranking.",
        "settings": public_settings(settings),
        "thresholds": dict(THRESHOLDS),
        "summary": {
            "flagged": flagged,
            "notices": notices,
            "total_questions": len(questions),
            "total_seconds": round(max(0.0, now_ts - start_ts - _raw_seconds(timer.get("pauses") or [], start_ts, now_ts)), 1),
            "total_answer_seconds": total_answer_seconds,
            "average_question_seconds": average_question_seconds,
            "tab_switches": tab_switches,
            "time_away_seconds": round(total_away, 1),
            "longest_away_seconds": round(longest_away, 1),
            "paste_events": paste_events,
            "pasted_chars": pasted_chars,
            "copy_events": copy_events,
            "timed_out_turns": timed_out_turns,
            "device_changes": len(fingerprints) > 1,
            "offline_events": offline_events,
            "fullscreen_exits": fullscreen_exits,
            "breaks_used": int(timer.get("breaks_used") or 0),
            "paused_seconds": signals["paused_seconds"],
            "extended_seconds": int(timer.get("extended_seconds") or 0),
            "practice": bool(practice or settings.get("practice")),
        },
        "flags": flags,
        "questions": questions,
        "timeline": build_timeline(events),
        "signals": signals,
        "notes": [
            "A browser cannot see other apps or other tabs. Focus, paste and device signals are weak hints.",
            "A blur event can come from a notification or a second screen. Never fail a candidate on one blur.",
            "Every flag is deterministic: event, time, threshold, value. The model never decides a flag.",
        ],
    }


def ts_fallback(start_ts: float, event: dict) -> float:
    at = event.get("at")
    if isinstance(at, (int, float)):
        return float(at) / 1000.0 if at > 10_000_000_000 else float(at)
    return start_ts


def _overlaps(row: dict, began: float, ended: float) -> bool:
    asked = parse_iso(row.get("asked_at"))
    submitted = parse_iso(row.get("submitted_at"))
    if asked is None or submitted is None:
        return False
    return asked <= ended and submitted >= began


def apply_reviews(integrity: dict, reviews) -> dict:
    """Attach stored reviewer notes to each flag."""
    if not isinstance(integrity, dict):
        return integrity
    saved = reviews.get("flags") if isinstance(reviews, dict) else None
    if not isinstance(saved, dict):
        return integrity
    for flag in integrity.get("flags") or []:
        if not isinstance(flag, dict):
            continue
        review = saved.get(flag.get("id"))
        if isinstance(review, dict):
            flag["review"] = review
    return integrity
