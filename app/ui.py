"""Local web UI for the evidence-first interviewer.

    .venv\\Scripts\\python.exe -m app.cli ui --port 8770

The server binds 127.0.0.1 only, serves the offline React build from
`frontend/dist/` (with the old `app/ui/` page as a fallback) and
forwards every action to the same `copilot.Interviewer` engine the harness and
the CLI use. It adds no scoring logic: the brief, the questions, the assessment,
the notes and the report all come from the engine.

Standard library only. No network assets. Every finished interview is saved as
a run folder (brief, notes, report, transcript, meta) under `ui-runs/`, so the
classic `app/viewer.py` can still open it and the library lists it next to the
harness runs in `starter-kit/runs/`.
"""
from __future__ import annotations

import argparse
import base64
import binascii
import copy
import datetime as dt
import io
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import traceback
import webbrowser
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlparse

if __package__ in (None, ""):
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import copilot, viewer
from app.engine import integrity as integrity_mod
from app.engine import llm, security
from app.engine import resume as resume_mod
from app.engine import stt as stt_mod
from app.ingest import items as items_mod
from app.ingest import roles
from app.ingest.resume import ReviewError
from app.ingest.split import NeedsPageRange

ROOT = viewer.ROOT
STATIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ui")
FRONTEND_DIR = os.path.join(ROOT, "frontend", "dist")
STARTER_RUNS = os.path.join(ROOT, "starter-kit", "runs")
MAX_BODY_BYTES = 40 * 1024 * 1024
MAX_UPLOAD_BYTES = 25 * 1024 * 1024
MAX_FILE_BYTES = 4 * 1024 * 1024
MAX_LOG_CHARS = 20000
MAX_COMMIT_CHARS = 12000
# A copy of each repository checkout is saved with the run so its code and
# commit evidence stays clickable after the original folder moves or is deleted.
MAX_SNAPSHOT_BYTES = 60 * 1024 * 1024
SNAPSHOT_SKIP = ("node_modules", ".venv", "venv", "__pycache__", ".pytest_cache", "dist", "build", ".next")
DEFAULT_PORT = 8770
# A question is only settled as timed out on the server once it is this many
# seconds past its limit, so an explicit submit at the deadline can still win.
TIMEOUT_SETTLE_GRACE_SECONDS = 2.0

STATIC_FILES = {
    "index.html": "text/html; charset=utf-8",
    "app.js": "text/javascript; charset=utf-8",
    "styles.css": "text/css; charset=utf-8",
    "favicon.svg": "image/svg+xml",
}
FRONTEND_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".svg": "image/svg+xml",
    ".woff2": "font/woff2",
    ".json": "application/json; charset=utf-8",
}
RUN_FILES = {
    "brief.json",
    "report.json",
    "notes.json",
    "transcript.json",
    "validation.json",
    "latency.json",
    "meta.json",
    "integrity.json",
    "events.json",
    "events.csv",
    "integrity_review.json",
    "data/resume.txt",
    "data/job_description.md",
}
SNAPSHOT_NAME = re.compile(r"^[A-Za-z0-9_-]{1,64}\.(jpg|jpeg|png)$")
CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data:; connect-src 'self'; base-uri 'none'; form-action 'self'; "
    "frame-ancestors 'none'"
)
SAFE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,120}$")
SAFE_COMPONENT = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._ -]{0,80}$")
SESSION_ROUTE = re.compile(r"^/api/session/([A-Za-z0-9_-]{1,64})/([a-z]+)$")
RUN_ROUTE = re.compile(r"^/api/runs/([A-Za-z0-9][A-Za-z0-9._-]{0,120})(/[a-z]+)?$")


class UiError(Exception):
    """An error the browser can show as-is."""

    def __init__(self, message: str, status: int = 400, extra: dict | None = None):
        super().__init__(message)
        self.message = message
        self.status = status
        self.extra = extra or {}


# --------------------------------------------------------------- small helpers
def _now_iso() -> str:
    return dt.datetime.now().astimezone().isoformat(timespec="seconds")


def _stamp() -> str:
    return dt.datetime.now().strftime("%Y%m%d-%H%M%S")


def _read_json(path: str, default):
    try:
        with open(path, "r", encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, json.JSONDecodeError):
        return default


def _write_json(path: str, value) -> None:
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(value, handle, indent=2, ensure_ascii=False)
        handle.write("\n")


def _read_text(path: str, limit: int = 60000) -> str:
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as handle:
            return handle.read(limit)
    except OSError:
        return ""


def _read_git_blob(root: str, rel_path: str, ref: str = "", limit: int = 60000) -> str | None:
    """Read a file from a bare git repository at the recorded commit (or HEAD)."""
    if not os.path.isfile(os.path.join(root, "HEAD")) or not os.path.isdir(os.path.join(root, "objects")):
        return None
    posix = rel_path.replace("\\", "/").lstrip("/")
    if not posix or "\x00" in posix or posix.startswith("-"):
        return None
    parts = posix.split("/")
    if any(part in ("", ".", "..") for part in parts):
        return None
    safe_ref = ref.strip() if isinstance(ref, str) and re.fullmatch(r"[0-9a-f]{7,40}", ref.strip()) else "HEAD"
    try:
        done = subprocess.run(
            ["git", "-c", "safe.directory=*", "-C", root, "show", "%s:%s" % (safe_ref, posix)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=20,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if done.returncode != 0:
        return None
    return done.stdout[:limit]


def _slugify(text: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9]+", "-", (text or "").strip().lower()).strip("-")
    return cleaned[:48]


def _tree_size(root: str, limit: int) -> int:
    """Approximate folder size; stops counting once the limit is passed."""
    total = 0
    for base, dirs, files in os.walk(root):
        dirs[:] = [name for name in dirs if name not in SNAPSHOT_SKIP]
        for name in files:
            try:
                total += os.path.getsize(os.path.join(base, name))
            except OSError:
                continue
            if total > limit:
                return total
    return total


def _safe_filename(filename: str) -> str:
    base = os.path.basename((filename or "").replace("\\", "/")).strip()
    base = re.sub(r"[^A-Za-z0-9._ ()\-]", "_", base)
    base = base.strip(". ") or "upload.txt"
    stem, ext = os.path.splitext(base)
    return (stem[:80] or "upload") + ext[:12].lower()


def _resume_params(path: str, pages: str | None = None, review_path: str | None = None) -> dict:
    lower = path.lower()
    return {
        "text_path": "" if lower.endswith((".pdf", ".docx")) else path,
        "pdf_path": path if lower.endswith(".pdf") else "",
        "docx_path": path if lower.endswith(".docx") else "",
        "pages": pages or None,
        "review_path": review_path or None,
    }


def _job_title(path: str) -> str:
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as handle:
            for line in handle:
                stripped = line.strip().lstrip("#").strip()
                if stripped:
                    return stripped
    except OSError:
        pass
    return ""


def _resume_payload(doc) -> dict:
    return {
        "name": doc.name,
        "contact": doc.contact,
        "source": doc.source,
        "confidence": round(doc.confidence, 3),
        "reviewed": doc.reviewed,
        "warnings": list(doc.warnings),
        "needs_confirmation": list(doc.needs_confirmation),
        "skills": list(doc.skills),
        "links": list(doc.links),
        "projects": [project.to_dict() for project in doc.projects],
        "experiences": [experience.to_dict() for experience in doc.experiences],
        "items": [items_mod.item_summary(item) for item in doc.items],
        "sections": {key: len(value) for key, value in doc.sections.items()},
        "review": resume_mod.review_payload(doc),
        "text_chars": len(doc.text or ""),
        "text_preview": (doc.text or "")[:6000],
    }


def _job_payload(path: str) -> dict:
    text = resume_mod.read_text(path)
    requirements = resume_mod.requirement_lines(path)
    profile = roles.detect_profile(" ".join([text] + [item.text for item in requirements]))
    findings = security.scan_text(text, "job_description")
    return {
        "path": path,
        "title": _job_title(path) or "Untitled role",
        "role": roles.role_payload(profile),
        "requirements": [item.to_dict() for item in requirements],
        "injection": [
            {"line": finding.start_line, "kind": finding.kind, "quote": finding.quote}
            for finding in findings
        ],
        "text_chars": len(text),
        "text_preview": text[:6000],
    }


def _inside(root: str, *parts: str) -> str | None:
    """Resolve a path and refuse to leave `root`."""
    parts = [part for part in parts if part]
    for part in parts:
        if os.path.isabs(part) or ".." in part.replace("\\", "/").split("/"):
            return None
    target = os.path.realpath(os.path.join(root, *parts))
    guard = os.path.realpath(root) + os.sep
    if not target.startswith(guard):
        return None
    return target


def _claims_counts(brief: dict) -> dict:
    counts = {"verified": 0, "contradicted": 0, "unverifiable": 0}
    for project in brief.get("projects") or []:
        if not isinstance(project, dict):
            continue
        for claim in project.get("claims") or []:
            if not isinstance(claim, dict):
                continue
            status = str(claim.get("status") or "").lower()
            if status in counts:
                counts[status] += 1
    return counts


def _turn_count(transcript) -> int:
    if isinstance(transcript, dict):
        return sum(1 for call in transcript.get("calls") or [] if isinstance(call, dict) and call.get("method") == "record")
    if isinstance(transcript, list):
        return len(transcript)
    return 0


# ------------------------------------------------------------------- the app
class UiApp:
    """State for one local UI server: sessions in memory, finished runs on disk."""

    def __init__(self, runs_dir: str | None = None) -> None:
        explicit = runs_dir or os.environ.get("INTERVIEW_UI_RUNS", "").strip()
        self.runs_dir = os.path.abspath(explicit or os.path.join(ROOT, "ui-runs"))
        self.uploads_dir = os.path.join(self.runs_dir, "uploads")
        self.sessions_dir = os.path.join(self.runs_dir, "sessions")
        self.sessions: dict[str, dict] = {}
        self.lock = threading.RLock()
        self.secret = self._load_secret()
        self._load_sessions()

    def _load_secret(self) -> bytes:
        """A local signing key for session links; kept beside the session files."""
        os.makedirs(self.sessions_dir, exist_ok=True)
        path = os.path.join(self.sessions_dir, ".secret")
        try:
            with open(path, "rb") as handle:
                data = handle.read().strip()
            if len(data) >= 32:
                return data
        except OSError:
            pass
        data = os.urandom(32)
        try:
            with open(path, "wb") as handle:
                handle.write(data)
            if os.name == "posix":
                os.chmod(path, 0o600)
        except OSError:
            pass
        return data

    # ------------------------------------------------------------- metadata
    def meta(self) -> dict:
        sample_dir = os.path.join(ROOT, "starter-kit", "candidates", "candidate_01")
        sample = {}
        for key, name in (("resume", "resume.txt"), ("job", "job_description.md")):
            path = os.path.join(sample_dir, name)
            if os.path.isfile(path):
                sample[key] = path
        model_cmd = os.environ.get("INTERVIEW_MODEL_CMD", "").strip()
        return {
            "name": "Evident",
            "tagline": "Evidence-first AI interviewer",
            "version": "1.0",
            "max_questions": copilot.MAX_QUESTIONS,
            "offline": True,
            "bind": "127.0.0.1",
            "runs_dir": self.runs_dir,
            "harness_dir": STARTER_RUNS if os.path.isdir(STARTER_RUNS) else "",
            "model": {
                "configured": bool(model_cmd),
                "hint": (
                    "A local model command is configured. Every model reply is validated, "
                    "cached by content and discarded on doubt; the deterministic path is the fallback."
                    if model_cmd
                    else "No model is configured. Everything runs on the deterministic code path."
                ),
            },
            "cache": llm.cache_stats(),
            "sample": sample,
            "stt": stt_mod.status(),
            "face": stt_mod.face_status(),
            "integrity_thresholds": integrity_mod.THRESHOLDS,
            "constants": {
                "rubric_pass": 0.50,
                "rubric_partial": 0.25,
                "rubric_min_hits": 2,
                "author_min_verified": 2,
                "not_author_contradictions": 2,
            },
        }

    # -------------------------------------------------------------- uploads
    def upload(self, payload: dict) -> dict:
        filename = str(payload.get("filename") or "").strip()
        raw_value = payload.get("content_base64")
        if not isinstance(raw_value, str) or not raw_value.strip():
            raise UiError("no file content was sent")
        if raw_value.startswith("data:") and "," in raw_value:
            raw_value = raw_value.split(",", 1)[1]
        try:
            raw = base64.b64decode(raw_value, validate=False)
        except (binascii.Error, ValueError):
            raise UiError("the uploaded file is not valid base64 data")
        if not raw:
            raise UiError("the uploaded file is empty")
        if len(raw) > MAX_UPLOAD_BYTES:
            raise UiError("the uploaded file is larger than %d MB" % (MAX_UPLOAD_BYTES // (1024 * 1024)))
        safe = _safe_filename(filename)
        stem, ext = os.path.splitext(safe)
        os.makedirs(self.uploads_dir, exist_ok=True)
        target = os.path.join(self.uploads_dir, "%s-%s%s" % (stem[:60], _stamp(), ext))
        suffix = 2
        while os.path.exists(target):
            target = os.path.join(self.uploads_dir, "%s-%s-%d%s" % (stem[:60], _stamp(), suffix, ext))
            suffix += 1
        with open(target, "wb") as handle:
            handle.write(raw)
        return {"path": target, "filename": safe, "bytes": len(raw)}

    def _materialize_text(self, text: str, prefix: str, ext: str) -> str:
        os.makedirs(self.uploads_dir, exist_ok=True)
        target = os.path.join(self.uploads_dir, "%s-%s%s" % (prefix, _stamp(), ext))
        suffix = 2
        while os.path.exists(target):
            target = os.path.join(self.uploads_dir, "%s-%s-%d%s" % (prefix, _stamp(), suffix, ext))
            suffix += 1
        with open(target, "w", encoding="utf-8") as handle:
            handle.write(text)
        return target

    def _input_path(self, payload: dict, prefix: str, default_ext: str = ".txt") -> str:
        text = payload.get("text")
        if isinstance(text, str) and text.strip():
            return self._materialize_text(text, prefix, default_ext)
        path = str(payload.get("path") or "").strip()
        if not path:
            raise UiError("provide a file path or paste the text")
        path = os.path.abspath(os.path.expanduser(path))
        if not os.path.isfile(path):
            raise UiError("file not found: %s" % path)
        return path

    # ----------------------------------------------------------- parsing API
    def parse_resume(self, payload: dict) -> dict:
        path = self._input_path(payload, "resume")
        pages = str(payload.get("pages") or "").strip() or None
        review_path = str(payload.get("review_path") or "").strip() or None
        if review_path:
            review_path = os.path.abspath(os.path.expanduser(review_path))
            if not os.path.isfile(review_path):
                raise UiError("review file not found: %s" % review_path)
        try:
            doc = resume_mod.parse(path, review_path=review_path, pages=pages)
        except NeedsPageRange as error:
            raise self._page_range_error(error)
        except (ReviewError, ValueError, OSError) as error:
            raise UiError(str(error))
        data = _resume_payload(doc)
        data["path"] = path
        data["pages"] = pages or ""
        data["review_path"] = review_path or ""
        return data

    def parse_job(self, payload: dict) -> dict:
        path = self._input_path(payload, "job", default_ext=".md")
        try:
            data = _job_payload(path)
        except (ValueError, OSError) as error:
            raise UiError(str(error))
        return data

    def _page_range_error(self, error: NeedsPageRange) -> UiError:
        extra = {"needs_pages": True, "page_count": error.page_count}
        if error.plan is not None:
            extra["plan"] = error.plan.to_dict()
        return UiError(str(error), 409, extra)

    # ----------------------------------------------------------- start/flow
    def start_session(self, payload: dict) -> dict:
        amp = self._parse_start_payload(payload)
        old_network = os.environ.get("INTERVIEW_ALLOW_NETWORK")
        if amp["fetch"]:
            os.environ["INTERVIEW_ALLOW_NETWORK"] = "1"
        try:
            interviewer = copilot.Interviewer()
            started = time.time()
            try:
                brief = interviewer.start(
                    amp["resume_params"],
                    amp["repos"],
                    {"path": amp["job_path"]},
                    amp["build_results"],
                    amp["mode"],
                )
            except NeedsPageRange as error:
                raise self._page_range_error(error)
            except (ReviewError, ValueError, OSError) as error:
                raise UiError(str(error))
            elapsed = round(time.time() - started, 3)
        finally:
            if amp["fetch"]:
                if old_network is None:
                    os.environ.pop("INTERVIEW_ALLOW_NETWORK", None)
                else:
                    os.environ["INTERVIEW_ALLOW_NETWORK"] = old_network
        candidate = interviewer.resume.name if interviewer.resume is not None else ""
        sid = "s-" + os.urandom(8).hex()
        settings_in = payload.get("settings") if isinstance(payload.get("settings"), dict) else {}
        practice = bool(payload.get("practice")) or bool(settings_in.get("practice"))
        settings = integrity_mod.parse_settings({**settings_in, "practice": practice})
        created = _now_iso()
        token_info = integrity_mod.issue_token(self.secret, sid, created, settings["link_ttl_hours"])
        brief_with_settings = dict(brief)
        brief_with_settings["interview_settings"] = integrity_mod.public_settings(settings)
        sources = {}
        for name, facts in interviewer.repos.items():
            sources[name] = {
                "path": facts.path,
                "branch": facts.branch,
                "commit": facts.head or "",
                "scope": facts.scope or "",
            }
        session = {
            "id": sid,
            "created": created,
            "started_at": created,
            "status": "active",
            "mode": amp["mode"],
            "role": amp["role"],
            "practice": practice,
            "settings": settings,
            "token": token_info["token"],
            "token_expires_at": token_info["expires_at"],
            "candidate": candidate or "candidate",
            "interviewer": interviewer,
            "brief": brief_with_settings,
            "turns": [],
            "events": [],
            "devices": {},
            "timer": integrity_mod.new_timer(),
            "question_asked_at": None,
            "question_limit_seconds": None,
            "question_meta": None,
            "snapshots": [],
            "consent": False,
            "calls": [
                {
                    "method": "start",
                    "params": {
                        "resume": {"path": amp["resume_path"], "pages": amp["pages"], "review_path": amp["review_path"]},
                        "job": {"path": amp["job_path"]},
                        "repos": amp["repos"],
                        "mode": amp["mode"],
                        "role": amp["role"],
                        "settings": integrity_mod.public_settings(settings),
                        "practice": practice,
                    },
                    "result": brief,
                    "seconds": elapsed,
                }
            ],
            "suggestion": None,
            "current_question": "",
            "notes": None,
            "report": None,
            "run_id": None,
            "start_seconds": elapsed,
            "inputs": {
                "resume": {"path": amp["resume_path"], "pages": amp["pages"], "review_path": amp["review_path"]},
                "job": {"path": amp["job_path"], "title": _job_title(amp["job_path"])},
                "repos": amp["repos"],
                "mode": amp["mode"],
                "role": amp["role"],
                "fetch": amp["fetch"],
                "settings": integrity_mod.public_settings(settings),
            },
            "sources": sources,
            "build_results": amp["build_results"],
            "resume_text": interviewer.resume.text if interviewer.resume is not None else "",
            "job_text": resume_mod.read_text(amp["job_path"]),
            "lock": threading.Lock(),
            "prefetch_cancel": None,
        }
        with self.lock:
            self.sessions[sid] = session
        self._persist_session(session)
        return self._session_view(session)

    def _parse_start_payload(self, payload: dict) -> dict:
        resume_in = payload.get("resume") or {}
        job_in = payload.get("job") or {}
        if not isinstance(resume_in, dict):
            raise UiError("resume must be an object with a path")
        if not isinstance(job_in, dict):
            raise UiError("job must be an object with a path")
        resume_path = str(resume_in.get("path") or "").strip()
        if not resume_path:
            raise UiError("a resume file is required")
        resume_path = os.path.abspath(os.path.expanduser(resume_path))
        if not os.path.isfile(resume_path):
            raise UiError("resume file not found: %s" % resume_path)
        pages = str(resume_in.get("pages") or "").strip() or None
        review_path = str(resume_in.get("review_path") or "").strip() or None
        if review_path:
            review_path = os.path.abspath(os.path.expanduser(review_path))
            if not os.path.isfile(review_path):
                raise UiError("review file not found: %s" % review_path)
        job_path = str(job_in.get("path") or "").strip()
        if not job_path:
            raise UiError("a job description file is required")
        job_path = os.path.abspath(os.path.expanduser(job_path))
        if not os.path.isfile(job_path):
            raise UiError("job description file not found: %s" % job_path)
        mode = str(payload.get("mode") or "copilot").strip()
        if mode not in ("copilot", "ai_only"):
            raise UiError("mode must be copilot or ai_only")
        role = str(payload.get("role") or "").strip()
        if not role:
            role = "interviewer" if mode == "copilot" else "viewee"
        if role not in ("interviewer", "viewee"):
            raise UiError("role must be interviewer or viewee")
        if mode == "ai_only" and role == "interviewer":
            raise UiError("ai_only mode has no interviewer role; the AI asks the questions and the human is the viewee")
        repos = []
        raw_repos = payload.get("repos") or []
        if not isinstance(raw_repos, list):
            raise UiError("repos must be a list")
        for index, row in enumerate(raw_repos):
            if not isinstance(row, dict):
                raise UiError("repository row %d is not an object" % (index + 1))
            name = str(row.get("name") or "").strip()
            url = str(row.get("url") or "").strip()
            local = str(row.get("path") or "").strip() or str(row.get("target") or "").strip()
            ref = str(row.get("ref") or "").strip() or "auto"
            scope = str(row.get("scope") or "").strip() or None
            if not name and not url and not local:
                continue
            url_is_remote = url.startswith(("http://", "https://", "ssh://", "git://", "git@"))
            if url and not url_is_remote and not local:
                local, url = url, ""
            if not name:
                source = url or local
                leaf = source.rstrip("/\\").replace("\\", "/").split("/")[-1]
                if leaf.endswith(".git"):
                    leaf = leaf[:-4]
                name = leaf
            if not name:
                raise UiError("repository row %d needs a name or a URL or path" % (index + 1))
            if not url and not local:
                raise UiError("repository %s needs a URL or a local path" % name)
            if local:
                local = os.path.abspath(os.path.expanduser(local))
                if not os.path.isdir(local):
                    raise UiError("repository %s path does not exist: %s" % (name, local))
                repos.append({"name": name, "url": "", "path": local, "ref": ref, "scope": scope})
            else:
                repos.append({"name": name, "url": url, "path": "", "ref": ref, "scope": scope})
        build_results = payload.get("build_results") or []
        if not isinstance(build_results, list) or not all(isinstance(item, dict) for item in build_results):
            raise UiError("build_results must be a list of objects")
        return {
            "resume_path": resume_path,
            "resume_params": _resume_params(resume_path, pages, review_path),
            "pages": pages or "",
            "review_path": review_path or "",
            "job_path": job_path,
            "mode": mode,
            "role": role,
            "repos": repos,
            "build_results": build_results,
            "fetch": bool(payload.get("fetch")),
        }

    def _session(self, sid: str) -> dict:
        with self.lock:
            session = self.sessions.get(sid)
        if session is None:
            raise UiError("that interview session is not open; start a new interview", 404)
        return session

    @staticmethod
    def _roles_for_mode(mode: str) -> list:
        return ["interviewer", "viewee"] if mode == "copilot" else ["viewee"]

    def _session_settings(self, session: dict) -> dict:
        settings = session.get("settings")
        return settings if isinstance(settings, dict) else integrity_mod.default_settings()

    def _session_timer(self, session: dict) -> dict:
        timer = session.get("timer")
        return timer if isinstance(timer, dict) else integrity_mod.new_timer()

    def _next_event_seq(self, session: dict) -> int:
        events = session.get("events") or []
        if not events:
            return 1
        last = events[-1]
        return int(last.get("seq") or len(events)) + 1 if isinstance(last, dict) else len(events) + 1

    def _append_event(self, session: dict, event_type: str, **fields) -> dict:
        events = session.setdefault("events", [])
        event = {
            "seq": self._next_event_seq(session),
            "type": event_type,
            "received_at": _now_iso(),
        }
        for key, value in fields.items():
            if value is not None:
                event[key] = value
        events.append(event)
        if len(events) > 5000:
            del events[: len(events) - 5000]
        return event

    def _consent_given(self, session: dict) -> bool:
        if session.get("consent"):
            return True
        return any(isinstance(e, dict) and e.get("type") == "consent" for e in session.get("events") or [])

    def _integrity_now(self, session: dict, wall_now: float) -> float:
        """The clock `integrity_mod.evaluate` uses: finish time once finished, else now."""
        finished = session.get("finished")
        if finished:
            finished_ts = integrity_mod.parse_iso(finished)
            if finished_ts is not None:
                return finished_ts
        return wall_now

    @staticmethod
    def _integrity_time_dependent(session: dict) -> bool:
        """True when evaluate's output depends on the clock beyond the live overlay.

        An open (unclosed) `visibility_hidden` event keeps growing its time-away
        totals with the clock, and a turn without `submitted_at` would fall back
        to now as its window end. Those sessions skip the cache.
        """
        hidden_open = False
        for event in session.get("events") or []:
            if not isinstance(event, dict):
                continue
            kind = event.get("type")
            if kind == "visibility_hidden":
                hidden_open = True
            elif kind in ("visibility_visible", "blur") and hidden_open:
                hidden_open = False
        if hidden_open:
            return True
        for turn in session.get("turns") or []:
            if isinstance(turn, dict) and not turn.get("submitted_at"):
                return True
        return False

    def _integrity_fingerprint(self, session: dict) -> tuple:
        turns = session.get("turns") or []
        events = session.get("events") or []
        timer = self._session_timer(session)
        last_turn = turns[-1] if turns and isinstance(turns[-1], dict) else None
        last_event = events[-1] if events and isinstance(events[-1], dict) else None
        pauses = []
        for item in timer.get("pauses") or []:
            if isinstance(item, dict):
                pauses.append((item.get("start"), item.get("end"), item.get("kind")))
            else:
                pauses.append(item)
        devices = session.get("devices") or {}
        device_rows = []
        if isinstance(devices, dict):
            for device_id in sorted(devices, key=str):
                row = devices.get(device_id)
                if isinstance(row, dict):
                    device_rows.append(
                        (
                            device_id,
                            row.get("role"),
                            row.get("first_seen"),
                            row.get("last_seen"),
                            row.get("user_agent"),
                            row.get("platform"),
                            row.get("screen"),
                        )
                    )
                else:
                    device_rows.append((device_id, row))
        settings = self._session_settings(session)
        try:
            settings_key = json.dumps(settings, sort_keys=True, default=str)
        except (TypeError, ValueError):
            settings_key = repr(settings)
        return (
            len(turns),
            last_turn.get("number") if last_turn else None,
            last_turn.get("submitted_at") if last_turn else None,
            last_turn.get("waiting_seconds") if last_turn else None,
            len(events),
            last_event.get("seq") if last_event else None,
            last_event.get("type") if last_event else None,
            tuple(pauses),
            int(timer.get("extended_seconds") or 0),
            int(timer.get("question_extension_seconds") or 0),
            int(timer.get("breaks_used") or 0),
            session.get("status"),
            session.get("finished"),
            bool(session.get("consent")),
            settings_key,
            session.get("mode") or "",
            bool(session.get("practice")),
            tuple(device_rows),
        )

    def _session_integrity(self, session: dict) -> dict:
        wall_now = time.time()
        now_ts = self._integrity_now(session, wall_now)
        fingerprint = self._integrity_fingerprint(session)
        cacheable = not self._integrity_time_dependent(session)
        cache = session.get("_integrity_cache")
        if cacheable and isinstance(cache, dict) and cache.get("fingerprint") == fingerprint:
            integrity = copy.deepcopy(cache.get("value") or {})
        else:
            timer = dict(self._session_timer(session))
            timer["paused_seconds"] = integrity_mod.timer_state(session, wall_now).get("paused_seconds")
            integrity = integrity_mod.evaluate(
                session.get("turns") or [],
                session.get("events") or [],
                self._session_settings(session),
                timer,
                session.get("created"),
                session.get("finished"),
                session.get("devices") or {},
                mode=session.get("mode") or "",
                practice=bool(session.get("practice")),
            )
            if cacheable:
                session["_integrity_cache"] = {
                    "fingerprint": fingerprint,
                    "value": copy.deepcopy(integrity),
                }
            else:
                session.pop("_integrity_cache", None)
        # Overlay the fields `evaluate` derives from the ticking clock so a
        # cached entry still reports live elapsed/paused time and timestamp.
        paused_seconds = integrity_mod.timer_state(session, wall_now).get("paused_seconds")
        signals = integrity.get("signals")
        summary = integrity.get("summary")
        if isinstance(signals, dict):
            if "paused_seconds" in signals and isinstance(paused_seconds, (int, float)):
                signals["paused_seconds"] = round(paused_seconds, 1)
            live_paused = signals.get("paused_seconds")
        else:
            live_paused = paused_seconds
        if isinstance(summary, dict):
            pauses = self._session_timer(session).get("pauses") or []
            elapsed_total = integrity_mod.effective_seconds(session.get("created"), now_ts, pauses)
            summary["total_seconds"] = round(max(0.0, elapsed_total), 1)
            if "paused_seconds" in summary and isinstance(live_paused, (int, float)):
                summary["paused_seconds"] = live_paused
        if "generated_at" in integrity:
            integrity["generated_at"] = integrity_mod.iso_from(now_ts)
        return integrity

    def _session_view(self, session: dict, include_brief: bool = True) -> dict:
        default_role = "interviewer" if session["mode"] == "copilot" else "viewee"
        settings = self._session_settings(session)
        view = {
            "id": session["id"],
            "created": session["created"],
            "status": session["status"],
            "mode": session["mode"],
            "role": session.get("role") or default_role,
            "roles": self._roles_for_mode(session["mode"]),
            "candidate": session["candidate"],
            "turns": list(session["turns"]),
            "question": session["current_question"],
            "suggestion": session["suggestion"],
            "run_id": session["run_id"],
            "inputs": session["inputs"],
            "max_questions": copilot.MAX_QUESTIONS,
            "start_seconds": session.get("start_seconds"),
            "settings": integrity_mod.public_settings(settings),
            "practice": bool(session.get("practice") or settings.get("practice")),
            "timer_state": integrity_mod.timer_state(session),
            "consent": self._consent_given(session),
            "token": session.get("token") or "",
            "token_expires_at": session.get("token_expires_at") or "",
            "integrity": self._session_integrity(session),
        }
        if include_brief:
            view["brief"] = session["brief"]
        if session["notes"] is not None:
            view["notes"] = session["notes"]
        if session["report"] is not None:
            view["report"] = session["report"]
        return view

    def session_detail(self, sid: str) -> dict:
        session = self._session(sid)
        with session["lock"]:
            self._settle_timeouts_locked(session)
            return self._session_view(session)

    def check_token(self, sid: str, token: str | None) -> None:
        """A session link must carry a valid signed token. Raises 401 otherwise."""
        session = self._session(sid)
        if not integrity_mod.verify_token(self.secret, token or "", session["id"]):
            raise UiError("this session link is missing or expired", 401)

    def sessions_list(self) -> dict:
        with self.lock:
            items = [
                {
                    "id": session["id"],
                    "created": session["created"],
                    "status": session["status"],
                    "mode": session["mode"],
                    "candidate": session["candidate"],
                    "turns": len(session["turns"]),
                    "run_id": session["run_id"],
                    "practice": bool(session.get("practice")),
                }
                for session in self.sessions.values()
            ]
        items.sort(key=lambda item: item["created"], reverse=True)
        return {"sessions": items}

    def _cancel_prefetch(self, session: dict) -> bool:
        """Stop any running or queued prefetch for this session."""
        event = session.get("prefetch_cancel")
        session["prefetch_cancel"] = None
        if event is None:
            return False
        event.set()
        return True

    def _ensure_interviewer(self, session: dict):
        """Rebuild a restored session's Interviewer on first use, not at startup.

        Caller holds session["lock"]. A failed replay removes the session and
        raises a clear error (the server stays up).
        """
        interviewer = session.get("interviewer")
        if interviewer is not None:
            return interviewer
        record = session.get("_record")
        if not isinstance(record, dict):
            raise UiError("that interview session has no interviewer; start a new interview", 500)
        try:
            interviewer = self._replay_interviewer(record)
        except Exception as error:  # noqa: BLE001 - keep the server up; drop a broken session
            with self.lock:
                self.sessions.pop(session["id"], None)
            raise UiError(
                "session %s could not be restored: %s: %s"
                % (session["id"], type(error).__name__, error),
                500,
            )
        session["interviewer"] = interviewer
        session["_record"] = None
        return interviewer

    def suggest(self, sid: str) -> dict:
        session = self._session(sid)
        with session["lock"]:
            self._cancel_prefetch(session)
            if session["status"] == "finished":
                raise UiError("this interview is finished; start a new one or open its report")
            self._settle_timeouts_locked(session)
            if len(session["turns"]) >= copilot.MAX_QUESTIONS:
                return {
                    "question": None,
                    "reason": "The interview reached its %d-question limit. Finish to see the report."
                    % copilot.MAX_QUESTIONS,
                }
            interviewer = self._ensure_interviewer(session)
            started = time.time()
            suggestion = interviewer.suggest()
            elapsed = round(time.time() - started, 3)
            session["suggestion"] = suggestion
            session["calls"].append({"method": "suggest", "result": suggestion, "seconds": elapsed})
            self._persist_session(session)
            return suggestion

    def prefetch(self, sid: str, payload: dict) -> dict:
        """Warm the reader cache for a draft answer; change no session state.

        A newer prefetch or any real action cancels the previous one, and the
        running model subprocess is stopped instead of finishing unused work.
        """
        session = self._session(sid)
        answer = str(payload.get("answer") or "")
        with session["lock"]:
            if session["status"] == "finished":
                return {"prefetched": False, "reason": "this interview is finished"}
            if not session.get("current_question"):
                return {"prefetched": False, "reason": "no question is awaiting an answer"}
            self._cancel_prefetch(session)
            event = threading.Event()
            session["prefetch_cancel"] = event
            interviewer = self._ensure_interviewer(session)
        try:
            return interviewer.prefetch(answer, cancel=event)
        finally:
            with session["lock"]:
                if session.get("prefetch_cancel") is event:
                    session["prefetch_cancel"] = None

    def cancel_prefetch(self, sid: str) -> dict:
        session = self._session(sid)
        with session["lock"]:
            stopped = self._cancel_prefetch(session)
        return {"cancelled": stopped}

    def asked(self, sid: str, payload: dict) -> dict:
        session = self._session(sid)
        question = str(payload.get("question") or "").strip()
        if not question:
            suggestion = session.get("suggestion") or {}
            question = str(suggestion.get("question") or "").strip()
        if not question:
            raise UiError("ask for a suggested question first, or type a question")
        with session["lock"]:
            self._cancel_prefetch(session)
            if session["status"] == "finished":
                raise UiError("this interview is finished")
            self._settle_timeouts_locked(session)
            interviewer = self._ensure_interviewer(session)
            started = time.time()
            interviewer.asked(question)
            elapsed = round(time.time() - started, 3)
            now = _now_iso()
            now_ts = time.time()
            timers = self._session_timer(session)
            probe = interviewer.pending or interviewer.last_suggested
            probe_kind = {
                "level": getattr(probe, "level", None) if probe is not None else None,
                "area": getattr(probe, "area", "") if probe is not None else "",
            }
            limit = integrity_mod.question_limit(self._session_settings(session), probe_kind)
            number = len(session["turns"]) + 1
            previous = session["turns"][-1] if session["turns"] else None
            if isinstance(previous, dict) and previous.get("submitted_at"):
                waiting = integrity_mod.effective_seconds(previous["submitted_at"], now_ts, timers.get("pauses") or [])
                previous["waiting_seconds"] = round(waiting, 1)
            session["current_question"] = question
            session["question_asked_at"] = now
            session["question_limit_seconds"] = limit
            session["question_meta"] = {
                "number": number,
                "level": probe_kind["level"],
                "area": probe_kind["area"],
            }
            timers["question_extension_seconds"] = 0
            session["calls"].append({"method": "asked", "params": {"question": question}, "seconds": elapsed})
            self._append_event(session, "question_asked", turn=number, question=question[:200], limit_seconds=limit)
            self._persist_session(session)
            return {
                "question": question,
                "asked_at": now,
                "limit_seconds": limit,
                "number": number,
                "timer_state": integrity_mod.timer_state(session, now_ts),
            }

    @staticmethod
    def _clamp_number(value, low: float = 0.0, high: float = 86400.0) -> float | None:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return None
        try:
            number = float(value)
        except (TypeError, ValueError):
            return None
        if number != number:  # NaN
            return None
        return max(low, min(high, number))

    @staticmethod
    def _clamp_int(value, low: int = 0, high: int = 100000) -> int:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return 0
        try:
            return max(low, min(high, int(value)))
        except (TypeError, ValueError, OverflowError):
            return 0

    @staticmethod
    def _clean_text(value, limit: int = 5000) -> str:
        if not isinstance(value, str):
            return ""
        return value[:limit]

    def _clean_draft_history(self, raw) -> list[dict]:
        rows = []
        if not isinstance(raw, list):
            return rows
        for item in raw[-120:]:
            if not isinstance(item, dict):
                continue
            ms = self._clamp_int(item.get("ms"), 0, 24 * 3600 * 1000)
            text = self._clean_text(item.get("text"), 4000)
            rows.append({"ms": ms, "text": text})
        return rows

    def _clean_audio(self, raw) -> dict | None:
        if not isinstance(raw, dict):
            return None
        result = {}
        for key in ("avg_rms", "peak"):
            value = self._clamp_number(raw.get(key), 0.0, 1.0)
            if value is not None:
                result[key] = round(value, 4)
        ratio = self._clamp_number(raw.get("silence_ratio"), 0.0, 1.0)
        if ratio is not None:
            result["silence_ratio"] = round(ratio, 3)
        seconds = self._clamp_number(raw.get("seconds"), 0.0, 3600.0)
        if seconds is not None:
            result["seconds"] = round(seconds, 1)
        return result or None

    def _save_snapshot(self, session: dict, turn_number: int, image_base64) -> tuple[str | None, int | None]:
        if not image_base64:
            return None, None
        data, _problem = stt_mod.decode_image(image_base64)
        if data is None:
            return None, None
        folder = os.path.join(self.sessions_dir, "snapshots", session["id"])
        name = "turn-%d.jpg" % turn_number
        try:
            os.makedirs(folder, exist_ok=True)
            target = os.path.join(folder, name)
            with open(target, "wb") as handle:
                handle.write(data)
        except OSError:
            return None, None
        session.setdefault("snapshots", []).append({"turn": turn_number, "name": name})
        return name, stt_mod.count_faces(target)

    def _build_turn(
        self,
        session: dict,
        *,
        number: int,
        question: str,
        answer: str,
        result: dict,
        elapsed: float,
        area: str,
        level,
        project: str,
        asked_at: str,
        now: str,
        now_ts: float,
        payload: dict,
        timed_out: bool,
    ) -> dict:
        """Build one turn dict; shared by explicit `record` and server timeouts."""
        timers = self._session_timer(session)
        pauses = timers.get("pauses") or []
        duration = round(integrity_mod.effective_seconds(asked_at, now_ts, pauses), 1)
        words = integrity_mod.word_count(answer)
        typing_seconds = self._clamp_number(payload.get("typing_seconds"), 0.0, 86400.0)
        wpm = round(words / (typing_seconds / 60.0), 1) if typing_seconds and typing_seconds >= 1 else None
        pasted_samples = [self._clean_text(item, 500) for item in (payload.get("pasted_samples") or [])[:10] if isinstance(item, str)]
        draft_history = self._clean_draft_history(payload.get("draft_history"))
        speech_text = self._clean_text(payload.get("speech_text"), 5000).strip()
        snapshot_name, snapshot_faces = self._save_snapshot(session, number, payload.get("snapshot_base64"))
        turn = {
            "number": number,
            "question": question,
            "answer": answer,
            "assessment": result.get("assessment", ""),
            "follow_up": result.get("follow_up"),
            "evidence": result.get("evidence") or [],
            "seconds": elapsed,
            "area": area,
            "level": level,
            "project": project,
            "asked_at": asked_at,
            "submitted_at": now,
            "duration_seconds": duration,
            "question_limit_seconds": session.get("question_limit_seconds"),
            "timed_out": timed_out,
            "word_count": words,
            "char_count": len(answer),
            "empty_answer": not answer.strip(),
            "wpm": wpm,
            "typing_seconds": None if typing_seconds is None else round(typing_seconds, 1),
            "first_keystroke_seconds": self._clamp_number(payload.get("first_keystroke_seconds"), 0.0, 86400.0),
            "idle_seconds": self._clamp_number(payload.get("idle_seconds"), 0.0, 86400.0),
            "max_idle_seconds": self._clamp_number(payload.get("max_idle_seconds"), 0.0, 86400.0),
            "paste_count": self._clamp_int(payload.get("paste_count"), 0, 1000),
            "pasted_chars": self._clamp_int(payload.get("pasted_chars"), 0, 1000000),
            "max_paste_chars": self._clamp_int(payload.get("max_paste_chars"), 0, 1000000),
            "copy_count": self._clamp_int(payload.get("copy_count"), 0, 1000),
            "edit_count": self._clamp_int(payload.get("edit_count"), 0, 1000000),
            "delete_count": self._clamp_int(payload.get("delete_count"), 0, 1000000),
            "clear_count": self._clamp_int(payload.get("clear_count"), 0, 1000),
            "pasted_samples": pasted_samples,
            "large_delete_rewrite": integrity_mod.detect_large_delete_rewrite(draft_history),
            "style_shift": integrity_mod.style_shift(pasted_samples, answer),
            "snapshot": snapshot_name,
            "snapshot_faces": snapshot_faces,
            "speech_text": speech_text or None,
            "speech_overlap": integrity_mod.speech_overlap(speech_text, answer) if speech_text else None,
            "audio": self._clean_audio(payload.get("audio")),
        }
        if draft_history and len(answer) <= 4000:
            turn["draft_history"] = draft_history
        if result.get("reader"):
            turn["reader"] = result["reader"]
        return turn

    def _commit_turn_locked(
        self,
        session: dict,
        *,
        turn: dict,
        answer: str,
        result: dict,
        elapsed: float,
        area: str,
        level,
        project: str,
        timed_out: bool,
        timeout_source: str | None = None,
    ) -> dict:
        """Append a built turn, close the open question, emit events and persist."""
        number = turn["number"]
        session["turns"].append(turn)
        session["calls"].append(
            {
                "method": "record",
                "params": {"candidate_answer": answer},
                "result": result,
                "seconds": elapsed,
                "area": area,
                "level": level,
                "project": project,
            }
        )
        session["current_question"] = ""
        session["suggestion"] = None
        session["question_asked_at"] = None
        session["question_limit_seconds"] = None
        session["question_meta"] = None
        self._append_event(
            session,
            "answer_submitted",
            turn=number,
            detail="%d words in %.0f s" % (turn["word_count"], turn["duration_seconds"]),
        )
        if timed_out:
            if timeout_source:
                self._append_event(session, "timed_out", turn=number, source=timeout_source)
            else:
                self._append_event(session, "timed_out", turn=number)
        self._persist_session(session)
        return turn

    def _record_timeout_locked(self, session: dict, *, question: str, asked_at: str, now_ts: float) -> dict:
        """Record the empty timed-out turn for the open question (caller holds lock)."""
        interviewer = self._ensure_interviewer(session)
        probe = interviewer.pending or interviewer.last_suggested
        area = getattr(probe, "area", "") if probe is not None else ""
        level = getattr(probe, "level", None) if probe is not None else None
        project = getattr(probe, "project", "") if probe is not None else ""
        started = time.time()
        result = interviewer.record("")
        elapsed = round(time.time() - started, 3)
        number = len(session["turns"]) + 1
        now = integrity_mod.iso_from(now_ts)
        turn = self._build_turn(
            session,
            number=number,
            question=question,
            answer="",
            result=result,
            elapsed=elapsed,
            area=area,
            level=level,
            project=project,
            asked_at=asked_at,
            now=now,
            now_ts=now_ts,
            payload={},
            timed_out=True,
        )
        return self._commit_turn_locked(
            session,
            turn=turn,
            answer="",
            result=result,
            elapsed=elapsed,
            area=area,
            level=level,
            project=project,
            timed_out=True,
            timeout_source="server",
        )

    def _settle_timeouts_locked(self, session: dict, now_ts: float | None = None) -> dict | None:
        """Server-side question timeout settlement, independent of the browser.

        Caller holds session["lock"]. A question still inside its limit plus
        grace, or paused/on a break, is left alone. Never called from `record`:
        an explicit submit inside the grace window must win.
        """
        if session.get("status") != "active":
            return None
        question = session.get("current_question")
        asked_at = session.get("question_asked_at")
        limit = session.get("question_limit_seconds")
        if not question or not asked_at:
            return None
        if isinstance(limit, bool) or not isinstance(limit, int) or limit <= 0:
            return None
        now = time.time() if now_ts is None else float(now_ts)
        pauses = self._session_timer(session).get("pauses") or []
        if integrity_mod.is_paused_now(pauses, now):
            return None
        state = integrity_mod.timer_state(session, now)
        remaining = state.get("question_remaining_seconds")
        if remaining is None:
            return None
        expired = remaining <= -TIMEOUT_SETTLE_GRACE_SECONDS
        if not expired and remaining <= 0:
            elapsed = state.get("question_elapsed_seconds")
            effective_limit = state.get("question_limit_seconds")
            if isinstance(elapsed, (int, float)) and isinstance(effective_limit, (int, float)):
                expired = (elapsed - effective_limit) >= TIMEOUT_SETTLE_GRACE_SECONDS
        if not expired:
            return None
        return self._record_timeout_locked(session, question=question, asked_at=asked_at, now_ts=now)

    def record(self, sid: str, payload: dict) -> dict:
        session = self._session(sid)
        answer = payload.get("answer")
        if answer is None:
            answer = ""
        answer = str(answer)
        timed_out = bool(payload.get("timed_out"))
        with session["lock"]:
            self._cancel_prefetch(session)
            if session["status"] == "finished":
                raise UiError("this interview is finished")
            if not session.get("current_question") and timed_out:
                turns = session.get("turns") or []
                last = turns[-1] if turns else None
                if isinstance(last, dict) and last.get("timed_out"):
                    # The server already settled this timeout; ignore the browser's duplicate.
                    return last
            question = session["current_question"] or str((session.get("suggestion") or {}).get("question") or "")
            if not question:
                raise UiError("ask a question before recording an answer")
            interviewer = self._ensure_interviewer(session)
            probe = interviewer.pending or interviewer.last_suggested
            area = getattr(probe, "area", "") if probe is not None else ""
            level = getattr(probe, "level", None) if probe is not None else None
            project = getattr(probe, "project", "") if probe is not None else ""
            started = time.time()
            result = interviewer.record(answer)
            elapsed = round(time.time() - started, 3)
            number = len(session["turns"]) + 1
            now = _now_iso()
            now_ts = time.time()
            asked_at = session.get("question_asked_at") or now
            turn = self._build_turn(
                session,
                number=number,
                question=question,
                answer=answer,
                result=result,
                elapsed=elapsed,
                area=area,
                level=level,
                project=project,
                asked_at=asked_at,
                now=now,
                now_ts=now_ts,
                payload=payload,
                timed_out=timed_out,
            )
            return self._commit_turn_locked(
                session,
                turn=turn,
                answer=answer,
                result=result,
                elapsed=elapsed,
                area=area,
                level=level,
                project=project,
                timed_out=timed_out,
            )

    def clarify(self, sid: str, payload: dict) -> dict:
        """Rephrase the open question or step down to a simpler probe.

        Never adds a turn and never touches the timers: the same question stays
        open with its clock still running.
        """
        session = self._session(sid)
        with session["lock"]:
            if session["status"] == "finished":
                raise UiError("this interview is finished")
            kind = str(payload.get("kind") or "").strip().lower()
            if kind not in ("rephrase", "dont_know"):
                raise UiError("kind must be rephrase or dont_know")
            interviewer = self._ensure_interviewer(session)
            if not session.get("current_question") and not (interviewer.pending or interviewer.last_suggested):
                raise UiError("no question is open")
            try:
                reply = interviewer.clarify(kind)
            except ValueError as error:
                raise UiError(str(error) or "no question is open")
            if not isinstance(reply, dict):
                raise UiError("the interviewer returned an invalid clarification", 500)
            returned_question = reply.get("question")
            if (
                isinstance(returned_question, str)
                and returned_question.strip()
                and returned_question != session.get("current_question")
            ):
                session["current_question"] = returned_question
            question = session.get("current_question") or ""
            self._append_event(session, "clarify", kind=kind, question=question[:200])
            self._persist_session(session)
            return {
                "kind": kind,
                "text": str(reply.get("text") or ""),
                "question": question,
                "timer_state": integrity_mod.timer_state(session),
            }

    def preview_notes(self, sid: str) -> dict:
        session = self._session(sid)
        with session["lock"]:
            self._settle_timeouts_locked(session)
            return self._ensure_interviewer(session).notes()

    def finish(self, sid: str) -> dict:
        session = self._session(sid)
        with session["lock"]:
            self._cancel_prefetch(session)
            self._settle_timeouts_locked(session)
            if session["status"] != "finished":
                interviewer = self._ensure_interviewer(session)
                started = time.time()
                notes = interviewer.notes()
                report = interviewer.report()
                elapsed = round(time.time() - started, 3)
                session["notes"] = notes
                session["report"] = report
                session["calls"].append({"method": "notes", "result": notes, "seconds": elapsed})
                session["calls"].append({"method": "report", "result": report, "seconds": elapsed})
                session["status"] = "finished"
                session["finished"] = _now_iso()
                practice = bool(session.get("practice") or self._session_settings(session).get("practice"))
                integrity = self._session_integrity(session)
                session["integrity"] = integrity
                if practice:
                    session["run_id"] = None
                else:
                    session["run_id"] = self._save_run(session, integrity)
                self._persist_session(session)
            return {
                "run_id": session["run_id"],
                "notes": session["notes"],
                "report": session["report"],
                "status": session["status"],
                "practice": bool(session.get("practice")),
                "integrity": session.get("integrity") or self._session_integrity(session),
            }

    # ---------------------------------------------- integrity, media, links
    def record_event(self, sid: str, payload: dict) -> dict:
        """Accept a batch of browser integrity events for this session."""
        session = self._session(sid)
        raw_events = payload.get("events")
        if isinstance(raw_events, dict):
            raw_events = [raw_events]
        if not isinstance(raw_events, list):
            raw_events = [payload] if payload.get("type") else []
        role = str(payload.get("role") or "").strip().lower()
        roles = self._roles_for_mode(session["mode"])
        if role not in roles:
            role = ""
        device_id = str(payload.get("device_id") or "").strip()[:80]
        device_in = payload.get("device") if isinstance(payload.get("device"), dict) else {}
        now_ts = time.time()
        now = integrity_mod.iso_from(now_ts)
        with session["lock"]:
            if session["status"] == "finished":
                return {"ok": False, "accepted": 0, "warning": "this interview is finished"}
            warning = None
            devices = session.setdefault("devices", {})
            if device_id:
                previous = devices.get(device_id) if isinstance(devices.get(device_id), dict) else None
                entry = dict(previous or {})
                ua = self._clean_text(device_in.get("ua") or device_in.get("user_agent"), 240).strip()
                platform = self._clean_text(device_in.get("platform"), 120).strip()
                screen = self._clean_text(device_in.get("screen"), 60).strip()
                changed = previous is not None and (
                    (ua and previous.get("user_agent") and ua != previous.get("user_agent"))
                    or (platform and previous.get("platform") and platform != previous.get("platform"))
                    or (screen and previous.get("screen") and screen != previous.get("screen"))
                )
                entry.update(
                    {
                        "device_id": device_id,
                        "role": role or entry.get("role") or "",
                        "first_seen": entry.get("first_seen") or now,
                        "last_seen": now,
                        "user_agent": ua or entry.get("user_agent") or "",
                        "platform": platform or entry.get("platform") or "",
                        "screen": screen or entry.get("screen") or "",
                    }
                )
                devices[device_id] = entry
                if changed:
                    self._append_event(session, "device_change", device_id=device_id, detail="browser or device changed")
                if role == "viewee":
                    window = integrity_mod.THRESHOLDS["second_device_window_seconds"]
                    for other_id, other in devices.items():
                        if other_id == device_id or not isinstance(other, dict):
                            continue
                        if other.get("role") != "viewee":
                            continue
                        seen_ts = integrity_mod.parse_iso(other.get("last_seen"))
                        if seen_ts is not None and now_ts - seen_ts <= window:
                            self._append_event(session, "second_device", device_id=device_id, detail="another viewee device was active")
                            warning = "This viewee link is already open on another device. Use one device for the interview."
                            break
            accepted = 0
            for raw in raw_events[:200]:
                event = integrity_mod.normalize_event(raw, now, self._next_event_seq(session))
                if event is None:
                    continue
                if role and not event.get("role"):
                    event["role"] = role
                if device_id and not event.get("device_id"):
                    event["device_id"] = device_id
                session.setdefault("events", []).append(event)
                accepted += 1
                if event.get("type") == "consent":
                    session["consent"] = True
            events = session.get("events") or []
            if len(events) > 5000:
                del events[: len(events) - 5000]
            self._persist_session(session)
            return {
                "ok": True,
                "accepted": accepted,
                "warning": warning,
                "consent": self._consent_given(session),
                "timer_state": integrity_mod.timer_state(session, now_ts),
            }

    def timer_control(self, sid: str, payload: dict) -> dict:
        """Pause, resume or extend the timer (interviewer), or take one view break."""
        session = self._session(sid)
        action = str(payload.get("action") or "").strip().lower()
        role = str(payload.get("role") or "").strip().lower()
        with session["lock"]:
            if session["status"] == "finished":
                raise UiError("this interview is finished")
            settings = self._session_settings(session)
            timers = self._session_timer(session)
            now_ts = time.time()
            now = integrity_mod.iso_from(now_ts)
            if action not in ("pause", "resume", "extend", "break"):
                raise UiError("timer action must be pause, resume, extend or break")
            if action in ("pause", "resume", "extend"):
                if role != "interviewer" or session["mode"] != "copilot":
                    raise UiError("only the interviewer can %s the timer" % action, 403)
            if action == "pause":
                if not settings.get("allow_pause"):
                    raise UiError("timer pause is off for this interview")
                self._settle_timeouts_locked(session, now_ts)
                if not integrity_mod.is_paused_now(timers.get("pauses") or [], now_ts):
                    timers.setdefault("pauses", []).append({"start": now, "end": None})
                self._append_event(session, "timer_pause", role=role)
            elif action == "resume":
                self._settle_timeouts_locked(session, now_ts)
                for item in reversed(timers.get("pauses") or []):
                    if isinstance(item, dict) and item.get("end") is None:
                        item["end"] = now
                        break
                self._append_event(session, "timer_resume", role=role)
            elif action == "extend":
                if not settings.get("allow_extend"):
                    raise UiError("adding time is off for this interview")
                seconds = self._clamp_int(payload.get("seconds"), 30, 1800)
                if seconds < 30:
                    raise UiError("send 30 seconds or more to extend")
                self._settle_timeouts_locked(session, now_ts)
                timers["extended_seconds"] = int(timers.get("extended_seconds") or 0) + seconds
                if session.get("current_question"):
                    timers["question_extension_seconds"] = int(timers.get("question_extension_seconds") or 0) + seconds
                self._append_event(session, "timer_extend", role=role, detail="+%d s" % seconds)
            else:
                if role != "viewee":
                    raise UiError("only the viewee can take a break", 403)
                if not settings.get("allow_break"):
                    raise UiError("breaks are off for this interview")
                if int(timers.get("breaks_used") or 0) >= 1:
                    raise UiError("the viewee already used the one short break")
                seconds = self._clamp_int(settings.get("break_seconds"), 30, 300) or 60
                self._settle_timeouts_locked(session, now_ts)
                timers["pauses"].append(
                    {"start": now, "end": integrity_mod.iso_from(now_ts + seconds), "kind": "break"}
                )
                timers["breaks_used"] = int(timers.get("breaks_used") or 0) + 1
                self._append_event(session, "break", role=role, detail="%d s" % seconds)
            self._persist_session(session)
            return {
                "action": action,
                "timer_state": integrity_mod.timer_state(session, now_ts),
                "breaks_used": int(timers.get("breaks_used") or 0),
            }

    def transcribe(self, sid: str, payload: dict) -> dict:
        """Run the optional local speech-to-text command on one recorded answer."""
        session = self._session(sid)
        with session["lock"]:
            if session["status"] == "finished":
                raise UiError("this interview is finished")
        return stt_mod.transcribe(payload.get("audio_base64"), str(payload.get("mime") or "audio/webm"))

    def session_events(self, sid: str) -> dict:
        session = self._session(sid)
        with session["lock"]:
            self._settle_timeouts_locked(session)
            return {
                "events": list(session.get("events") or []),
                "integrity": self._session_integrity(session),
                "consent": self._consent_given(session),
            }

    # ------------------------------------------------------ session persistence
    # An active interview is written to `runs_dir/sessions/<id>.json` after every
    # step. A server restart replays the recorded calls on a fresh Interviewer,
    # so an open interview is not lost. Finished sessions need no replay: the
    # report, notes and transcript are already on disk as a run.
    PERSISTED_KEYS = (
        "id",
        "created",
        "started_at",
        "finished",
        "status",
        "mode",
        "role",
        "practice",
        "settings",
        "token",
        "token_expires_at",
        "candidate",
        "brief",
        "turns",
        "calls",
        "events",
        "devices",
        "timer",
        "question_asked_at",
        "question_limit_seconds",
        "question_meta",
        "snapshots",
        "consent",
        "integrity",
        "suggestion",
        "current_question",
        "notes",
        "report",
        "run_id",
        "start_seconds",
        "inputs",
        "sources",
        "build_results",
        "resume_text",
        "job_text",
    )

    def _persist_session(self, session: dict) -> None:
        record = {key: session.get(key) for key in self.PERSISTED_KEYS}
        try:
            os.makedirs(self.sessions_dir, exist_ok=True)
            target = os.path.join(self.sessions_dir, "%s.json" % session["id"])
            temp = target + ".tmp"
            with open(temp, "w", encoding="utf-8") as handle:
                json.dump(record, handle, indent=2, ensure_ascii=False)
                handle.write("\n")
            os.replace(temp, target)
        except OSError as error:
            # A read-only or full disk must not break the live interview.
            print("session %s was not saved: %s" % (session.get("id"), error), file=sys.stderr)

    def discard(self, sid: str) -> dict:
        session = self._session(sid)
        with session["lock"]:
            self._cancel_prefetch(session)
        with self.lock:
            self.sessions.pop(sid, None)
        try:
            os.remove(os.path.join(self.sessions_dir, "%s.json" % session["id"]))
        except OSError:
            pass
        return {"discarded": True}

    def _load_sessions(self) -> None:
        if not os.path.isdir(self.sessions_dir):
            return
        for name in sorted(os.listdir(self.sessions_dir)):
            if not re.fullmatch(r"s-[0-9a-f]{16}\.json", name):
                continue
            record = _read_json(os.path.join(self.sessions_dir, name), None)
            if not isinstance(record, dict) or not record.get("id"):
                continue
            session = self._restore_session(record)
            if session is not None:
                self.sessions[session["id"]] = session

    def _restore_session(self, record: dict) -> dict | None:
        status = record.get("status")
        if status not in ("active", "finished"):
            return None
        session = {key: record.get(key) for key in self.PERSISTED_KEYS}
        if not session.get("role"):
            session["role"] = "interviewer" if session.get("mode") == "copilot" else "viewee"
        session["turns"] = list(session.get("turns") or [])
        session["calls"] = list(session.get("calls") or [])
        session["sources"] = session.get("sources") or {}
        session["build_results"] = session.get("build_results") or []
        session["events"] = list(session.get("events") or [])
        session["devices"] = session.get("devices") or {}
        session["settings"] = integrity_mod.parse_settings(session.get("settings"))
        session["timer"] = session.get("timer") if isinstance(session.get("timer"), dict) else integrity_mod.new_timer()
        session["snapshots"] = list(session.get("snapshots") or [])
        session["practice"] = bool(session.get("practice") or session["settings"].get("practice"))
        if not session.get("started_at"):
            session["started_at"] = session.get("created")
        if not session.get("token"):
            issued = integrity_mod.issue_token(
                self.secret,
                session["id"],
                session.get("created") or _now_iso(),
                int(session["settings"].get("link_ttl_hours") or 24),
            )
            session["token"] = issued["token"]
            session["token_expires_at"] = issued["expires_at"]
        session["lock"] = threading.Lock()
        session["interviewer"] = None
        session["prefetch_cancel"] = None
        if status == "finished":
            return session
        # Lazy restore: keep the saved record and replay the calls only when
        # this session is used again. Server startup spends no model calls.
        session["_record"] = record
        return session

    def _replay_interviewer(self, record: dict):
        """Rebuild an Interviewer by replaying the recorded calls in order."""
        inputs = record.get("inputs") or {}
        resume_in = inputs.get("resume") or {}
        job_in = inputs.get("job") or {}
        resume_path = resume_in.get("path") or ""
        job_path = job_in.get("path") or ""
        if not resume_path or not job_path:
            raise ValueError("the saved session has no input paths")
        interviewer = copilot.Interviewer()
        old_network = os.environ.get("INTERVIEW_ALLOW_NETWORK")
        if inputs.get("fetch"):
            os.environ["INTERVIEW_ALLOW_NETWORK"] = "1"
        try:
            interviewer.start(
                _resume_params(resume_path, resume_in.get("pages"), resume_in.get("review_path")),
                inputs.get("repos") or [],
                {"path": job_path},
                record.get("build_results") or [],
                inputs.get("mode") or "copilot",
            )
        finally:
            if inputs.get("fetch"):
                if old_network is None:
                    os.environ.pop("INTERVIEW_ALLOW_NETWORK", None)
                else:
                    os.environ["INTERVIEW_ALLOW_NETWORK"] = old_network
        for call in (record.get("calls") or [])[1:]:
            if not isinstance(call, dict):
                continue
            method = call.get("method")
            if method == "suggest":
                interviewer.suggest()
            elif method == "asked":
                interviewer.asked(str((call.get("params") or {}).get("question") or ""))
            elif method == "record":
                interviewer.record(str((call.get("params") or {}).get("candidate_answer") or ""))
            elif method in ("notes", "report"):
                break
        return interviewer

    def _save_run(self, session: dict, integrity: dict | None = None) -> str:
        os.makedirs(self.runs_dir, exist_ok=True)
        base = "ui-%s-%s" % (_stamp(), _slugify(session["candidate"]) or "candidate")
        run_id = base
        suffix = 2
        while os.path.exists(os.path.join(self.runs_dir, run_id)):
            run_id = "%s-%d" % (base, suffix)
            suffix += 1
        folder = os.path.join(self.runs_dir, run_id)
        os.makedirs(os.path.join(folder, "data"), exist_ok=True)
        integrity = integrity or session.get("integrity") or self._session_integrity(session)
        report = dict(session["report"] or {})
        report["integrity"] = integrity
        _write_json(os.path.join(folder, "brief.json"), session["brief"])
        _write_json(os.path.join(folder, "notes.json"), session["notes"])
        _write_json(os.path.join(folder, "report.json"), report)
        _write_json(os.path.join(folder, "integrity.json"), integrity)
        _write_json(os.path.join(folder, "events.json"), {"events": list(session.get("events") or [])})
        with open(os.path.join(folder, "events.csv"), "w", encoding="utf-8", newline="") as handle:
            handle.write(integrity_mod.events_csv(session.get("events") or []))
        _write_json(
            os.path.join(folder, "transcript.json"),
            {
                "candidate": session["candidate"],
                "mode": "class",
                "interview_mode": session["mode"],
                "calls": session["calls"],
            },
        )
        meta = {
            "version": 1,
            "id": run_id,
            "origin": "ui",
            "session_id": session.get("id") or "",
            "created": session["created"],
            "finished": session.get("finished") or _now_iso(),
            "candidate": session["candidate"],
            "mode": session["mode"],
            "practice": bool(session.get("practice")),
            "settings": integrity_mod.public_settings(self._session_settings(session)),
            "integrity_summary": integrity.get("summary") or {},
            "inputs": session["inputs"],
            "sources": session["sources"],
            "build_results": session["build_results"],
            "start_seconds": session.get("start_seconds"),
        }
        snapshots = self._snapshot_repos(session, folder)
        if snapshots:
            meta["snapshots"] = snapshots
        builds = self._snapshot_build_logs(session, folder)
        if builds:
            meta["build_snapshots"] = builds
        copied = self._snapshot_camera(session, folder)
        if copied:
            meta["camera_snapshots"] = copied
        _write_json(os.path.join(folder, "meta.json"), meta)
        with open(os.path.join(folder, "data", "resume.txt"), "w", encoding="utf-8") as handle:
            handle.write(session.get("resume_text") or "")
        with open(os.path.join(folder, "data", "job_description.md"), "w", encoding="utf-8") as handle:
            handle.write(session.get("job_text") or "")
        return run_id

    def _snapshot_camera(self, session: dict, folder: str) -> list[str]:
        """Copy local camera snapshots into the saved run folder."""
        source = os.path.join(self.sessions_dir, "snapshots", session["id"])
        if not os.path.isdir(source):
            return []
        target = os.path.join(folder, "data", "snapshots")
        copied = []
        for row in session.get("snapshots") or []:
            name = row.get("name") if isinstance(row, dict) else ""
            if not isinstance(name, str) or not SNAPSHOT_NAME.match(name):
                continue
            src = os.path.join(source, name)
            if not os.path.isfile(src):
                continue
            try:
                os.makedirs(target, exist_ok=True)
                shutil.copy2(src, os.path.join(target, name))
                copied.append(name)
            except OSError:
                continue
        return copied

    def _snapshot_build_logs(self, session: dict, folder: str) -> dict:
        """Copy captured build logs to `data/build_results/<repo>` so evidence survives."""
        results = session.get("build_results") or []
        if not isinstance(results, list):
            return {}
        dest_root = os.path.join(folder, "data", "build_results")
        saved: dict[str, bool] = {}
        for item in results:
            if not isinstance(item, dict):
                continue
            repo = item.get("repo")
            if not isinstance(repo, str) or not SAFE_COMPONENT.match(repo) or ".." in repo:
                continue
            target = os.path.join(dest_root, repo)
            wrote = False
            for key, name in (("build_log", "build.log"), ("run_output", "run_output.txt")):
                text = item.get(key)
                if not (isinstance(text, str) and text.strip()):
                    path = item.get(key + "_path")
                    text = _read_text(path, MAX_LOG_CHARS) if isinstance(path, str) and path else ""
                if not (isinstance(text, str) and text.strip()):
                    continue
                try:
                    os.makedirs(target, exist_ok=True)
                    with open(os.path.join(target, name), "w", encoding="utf-8") as handle:
                        handle.write(text[:MAX_LOG_CHARS])
                    wrote = True
                except OSError:
                    pass
            saved[repo] = wrote
        return saved

    def _snapshot_repos(self, session: dict, folder: str) -> dict:
        """Copy local checkouts to `data/repos/<name>` so run evidence stays available."""
        sources = session.get("sources") or {}
        result: dict[str, bool] = {}
        if not sources:
            return result
        dest_root = os.path.join(folder, "data", "repos")
        for name, entry in sources.items():
            path = entry.get("path") if isinstance(entry, dict) else None
            if not isinstance(name, str) or not SAFE_COMPONENT.match(name) or ".." in name:
                continue
            if not isinstance(path, str) or not os.path.isdir(path):
                result[name] = False
                continue
            if _tree_size(path, MAX_SNAPSHOT_BYTES) > MAX_SNAPSHOT_BYTES:
                result[name] = False
                continue
            target = os.path.join(dest_root, name)
            try:
                os.makedirs(dest_root, exist_ok=True)
                shutil.copytree(path, target, ignore=shutil.ignore_patterns(*SNAPSHOT_SKIP), symlinks=True)
                result[name] = True
            except (OSError, shutil.Error):
                shutil.rmtree(target, ignore_errors=True)
                result[name] = False
        return result

    # ------------------------------------------------------------- run library
    def _resolve_run(self, run_id: str) -> str | None:
        if not isinstance(run_id, str) or not SAFE_ID.match(run_id):
            return None
        if run_id.startswith("harness--"):
            name = run_id[len("harness--") :]
            candidate = os.path.join(STARTER_RUNS, name)
            return candidate if os.path.isdir(candidate) else None
        candidate = os.path.join(self.runs_dir, run_id)
        if os.path.isdir(candidate) and run_id not in ("uploads", "sessions"):
            return candidate
        candidate = os.path.join(STARTER_RUNS, run_id)
        if os.path.isdir(candidate):
            return candidate
        return None

    def _run_entry(self, folder: str, origin: str, run_id: str) -> dict | None:
        if not os.path.isdir(folder):
            return None
        brief = _read_json(os.path.join(folder, "brief.json"), {})
        report = _read_json(os.path.join(folder, "report.json"), {})
        transcript = _read_json(os.path.join(folder, "transcript.json"), {})
        meta = _read_json(os.path.join(folder, "meta.json"), {})
        if not any(isinstance(value, dict) and value for value in (brief, report)):
            return None
        candidate = ""
        if isinstance(transcript, dict):
            candidate = transcript.get("candidate") or ""
        name = meta.get("candidate") or candidate or os.path.basename(folder)
        mode = ""
        if isinstance(transcript, dict):
            mode = transcript.get("interview_mode") or transcript.get("mode") or ""
        if meta.get("mode"):
            mode = meta.get("mode")
        role = (report.get("role") or brief.get("role") or {}) if isinstance(report, dict) else {}
        job_fit = report.get("job_fit") if isinstance(report, dict) else []
        assessed = sum(
            1 for item in (job_fit or []) if isinstance(item, dict) and item.get("level") is not None
        )
        created = meta.get("finished") or meta.get("created") or ""
        if not created:
            newest = max(
                (os.path.getmtime(os.path.join(folder, name)) for name in ("report.json", "transcript.json", "brief.json") if os.path.isfile(os.path.join(folder, name))),
                default=os.path.getmtime(folder),
            )
            created = dt.datetime.fromtimestamp(newest).astimezone().isoformat(timespec="seconds")
        claims = _claims_counts(brief if isinstance(brief, dict) else {})
        integrity = report.get("integrity") if isinstance(report, dict) else None
        if not isinstance(integrity, dict):
            integrity = _read_json(os.path.join(folder, "integrity.json"), None)
        summary = integrity.get("summary") if isinstance(integrity, dict) else {}
        summary = summary if isinstance(summary, dict) else {}
        return {
            "id": run_id,
            "origin": origin,
            "name": name,
            "candidate": candidate or name,
            "mode": mode,
            "created": created,
            "verdict": (report.get("verdict") if isinstance(report, dict) else "") or "",
            "summary": ((report.get("summary") if isinstance(report, dict) else "") or (brief.get("summary") if isinstance(brief, dict) else "") or ""),
            "role": role.get("title", "") if isinstance(role, dict) else "",
            "turns": _turn_count(transcript),
            "claims": claims,
            "job_fit_assessed": assessed,
            "job_fit_total": len(job_fit or []),
            "practice": bool(meta.get("practice") if isinstance(meta, dict) else False),
            "integrity": {
                "flagged": summary.get("flagged"),
                "notices": summary.get("notices"),
                "avg_question_seconds": summary.get("average_question_seconds"),
                "tab_switches": summary.get("tab_switches"),
            },
        }

    def list_runs(self) -> dict:
        ui_names: set[str] = set()
        runs: list[dict] = []
        if os.path.isdir(self.runs_dir):
            for name in sorted(os.listdir(self.runs_dir)):
                if name == "uploads" or not SAFE_ID.match(name):
                    continue
                folder = os.path.join(self.runs_dir, name)
                if not os.path.isdir(folder):
                    continue
                entry = self._run_entry(folder, "ui", name)
                if entry is not None:
                    ui_names.add(name)
                    runs.append(entry)
        if os.path.isdir(STARTER_RUNS):
            for name in sorted(os.listdir(STARTER_RUNS)):
                if not SAFE_ID.match(name):
                    continue
                folder = os.path.join(STARTER_RUNS, name)
                if not os.path.isdir(folder):
                    continue
                run_id = name if name not in ui_names else "harness--" + name
                entry = self._run_entry(folder, "harness", run_id)
                if entry is not None:
                    runs.append(entry)
        runs.sort(key=lambda item: (item.get("created") or "", item["id"]), reverse=True)
        return {"runs": runs}

    def _load_run_payload(self, folder: str, run_id: str = "") -> dict:
        transcript = _read_json(os.path.join(folder, "transcript.json"), {})
        brief = _read_json(os.path.join(folder, "brief.json"), {})
        notes = _read_json(os.path.join(folder, "notes.json"), {})
        report = _read_json(os.path.join(folder, "report.json"), {})
        validation = _read_json(os.path.join(folder, "validation.json"), {})
        latency = _read_json(os.path.join(folder, "latency.json"), {})
        meta = _read_json(os.path.join(folder, "meta.json"), {})
        if not isinstance(brief, dict):
            brief = {}
        if not isinstance(notes, dict):
            notes = {}
        if not isinstance(report, dict):
            report = {}
        turns: list[dict] = []
        candidate = ""
        interview_mode = ""
        mode = ""
        failure = None
        if isinstance(transcript, dict):
            try:
                turns = viewer._turns(transcript)
            except Exception:
                turns = []
            record_calls = [
                call
                for call in transcript.get("calls") or []
                if isinstance(call, dict) and call.get("method") == "record"
            ]
            for index, call in enumerate(record_calls):
                if index >= len(turns):
                    break
                for key in ("area", "project"):
                    if key in call and not turns[index].get(key):
                        turns[index][key] = call.get(key)
                if turns[index].get("level") is None and call.get("level") is not None:
                    turns[index]["level"] = call.get("level")
            candidate = transcript.get("candidate") or ""
            interview_mode = transcript.get("interview_mode") or ""
            mode = transcript.get("mode") or ""
            failure = transcript.get("failure")
        elif isinstance(transcript, list):
            for index, item in enumerate(transcript):
                if not isinstance(item, dict):
                    continue
                turns.append(
                    {
                        "number": item.get("turn") or index + 1,
                        "question": item.get("question") or "",
                        "answer": item.get("answer") or "",
                        "assessment": item.get("assessment") or "",
                        "follow_up": item.get("follow_up"),
                        "evidence": item.get("evidence") or [],
                        "level": None,
                        "seconds": None,
                    }
                )
        if not candidate:
            candidate = meta.get("candidate") or brief.get("candidate") or os.path.basename(folder)
        data_dir = os.path.join(folder, "data")
        stored_integrity = report.get("integrity") if isinstance(report.get("integrity"), dict) else None
        if stored_integrity is None:
            stored_integrity = _read_json(os.path.join(folder, "integrity.json"), None)
        reviews = _read_json(os.path.join(folder, "integrity_review.json"), {})
        if isinstance(stored_integrity, dict):
            stored_integrity = integrity_mod.apply_reviews(stored_integrity, reviews)
            report["integrity"] = stored_integrity
            rows = stored_integrity.get("questions") if isinstance(stored_integrity.get("questions"), list) else []
            for row in rows:
                if not isinstance(row, dict):
                    continue
                number = row.get("turn")
                turn = next((item for item in turns if item.get("number") == number), None)
                if turn is None:
                    continue
                for key, value in row.items():
                    if key in ("turn", "question"):
                        continue
                    if key not in turn or turn.get(key) is None:
                        turn[key] = value
        data = {
            "run": {
                "id": run_id or os.path.basename(folder),
                "folder": os.path.basename(folder),
                "candidate": candidate,
                "interview_mode": interview_mode or meta.get("mode") or "",
                "mode": mode,
                "failure": failure,
                "has_data": os.path.isdir(data_dir),
                "practice": bool(meta.get("practice") if isinstance(meta, dict) else False),
            },
            "validation": validation,
            "latency": latency,
            "brief": brief,
            "notes": notes,
            "report": report,
            "turns": turns,
            "resume": _read_text(os.path.join(data_dir, "resume.txt")),
            "job_description": _read_text(os.path.join(data_dir, "job_description.md")),
            "model_note": viewer._model_note(brief),
            "meta": meta if isinstance(meta, dict) else {},
            "sources": (meta.get("sources") if isinstance(meta.get("sources"), dict) else {}),
            "created": meta.get("finished") or meta.get("created") or "",
            "integrity": stored_integrity if isinstance(stored_integrity, dict) else None,
        }
        ui_prefix = os.path.realpath(self.runs_dir) + os.sep
        data["origin"] = "ui" if os.path.realpath(folder + os.sep).startswith(ui_prefix) else "harness"
        return data

    def run_detail(self, run_id: str) -> dict:
        folder = self._resolve_run(run_id)
        if folder is None:
            raise UiError("no such run: %s" % run_id, 404)
        return self._load_run_payload(folder, run_id)

    def run_bundle(self, run_id: str) -> tuple[bytes, str]:
        """A zip with the report, evidence appendix, certificates and metadata."""
        folder = self._resolve_run(run_id)
        if folder is None:
            raise UiError("no such run: %s" % run_id, 404)
        data = self._load_run_payload(folder, run_id)
        report = data.get("report") or {}
        certificate_payload = {
            "schema": "bundle-certificates1",
            "claim_certificates": report.get("certificates") or {},
            "claim_certificate_summary": report.get("certificate_summary") or {},
            "report_certificate": report.get("report_certificate"),
            "report_certificate_summary": report.get("report_certificate_summary") or {},
        }
        buffer = io.BytesIO()
        included: list[str] = []
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
            for name in sorted(RUN_FILES):
                target = _inside(folder, *name.split("/"))
                if target is not None and os.path.isfile(target):
                    archive.write(target, name)
                    included.append(name)
            archive.writestr("evidence.md", _bundle_evidence(data))
            archive.writestr("certificates.json", json.dumps(certificate_payload, indent=2, ensure_ascii=False) + "\n")
            metadata = {
                "schema": "bundle-metadata1",
                "run_id": run_id,
                "candidate": data["run"].get("candidate") or "",
                "origin": data.get("origin") or "",
                "created": data.get("created") or "",
                "files": included + ["evidence.md", "certificates.json", "run_metadata.json"],
                "meta": data.get("meta") or {},
                "sources": data.get("sources") or {},
                "reader": ((report.get("methods") or {}).get("grounded_reader") or {}),
            }
            archive.writestr("run_metadata.json", json.dumps(metadata, indent=2, ensure_ascii=False) + "\n")
        return buffer.getvalue(), "%s-bundle.zip" % run_id

    def run_file(self, run_id: str, name: str) -> tuple[bytes, str]:
        folder = self._resolve_run(run_id)
        if folder is None:
            raise UiError("no such run: %s" % run_id, 404)
        if not name or name not in RUN_FILES:
            raise UiError("that file is not part of a run", 404)
        target = _inside(folder, *name.split("/"))
        if target is None or not os.path.isfile(target):
            raise UiError("file not found in the run: %s" % name, 404)
        raw = _read_text(target, MAX_FILE_BYTES)
        kind = "application/json; charset=utf-8" if name.endswith(".json") else "text/plain; charset=utf-8"
        return raw.encode("utf-8"), kind

    # -------------------------------------------------------------- evidence
    def _repo_root(self, folder: str | None, meta: dict, repo: str) -> str | None:
        if not repo or not SAFE_COMPONENT.match(repo) or ".." in repo:
            return None
        if folder:
            candidate = os.path.join(folder, "data", "repos")
            if os.path.isdir(candidate):
                direct = os.path.join(candidate, repo)
                if os.path.isdir(direct):
                    return direct
        sources = meta.get("sources") if isinstance(meta, dict) else None
        if isinstance(sources, dict):
            entry = sources.get(repo)
            if isinstance(entry, dict) and isinstance(entry.get("path"), str):
                root = entry["path"]
                if os.path.isdir(root):
                    return root
        return None

    def session_evidence(self, sid: str, query: dict) -> dict:
        session = self._session(sid)
        return self._evidence_payload(None, {"sources": session.get("sources") or {}, "build_results": session.get("build_results") or []}, query)

    def evidence(self, run_id: str, query: dict) -> dict:
        folder = self._resolve_run(run_id)
        if folder is None:
            return {"error": "no such run: %s" % run_id}
        meta = _read_json(os.path.join(folder, "meta.json"), {})
        if not isinstance(meta, dict):
            meta = {}
        return self._evidence_payload(folder, meta, query)

    def _evidence_payload(self, folder: str | None, meta: dict, query: dict) -> dict:
        kind = (query.get("kind") or [""])[0]
        repo = (query.get("repo") or [""])[0]
        if kind == "code":
            path = (query.get("path") or [""])[0]
            try:
                start = int((query.get("start") or ["1"])[0])
                end = int((query.get("end") or ["1"])[0])
            except ValueError:
                start, end = 1, 1
            root = self._repo_root(folder, meta, repo)
            if root is None:
                return {"error": "The checked-out repository %r is not available for this run." % repo}
            target = _inside(root, path)
            if target is None:
                return {"error": "That path is outside the repository."}
            if os.path.isfile(target):
                raw_text = _read_text(target, MAX_FILE_BYTES)
            else:
                sources = meta.get("sources") if isinstance(meta, dict) else None
                entry = sources.get(repo) if isinstance(sources, dict) else None
                ref = entry.get("commit", "") if isinstance(entry, dict) else ""
                git_text = _read_git_blob(root, path, ref, MAX_FILE_BYTES)
                if git_text is None:
                    return {"error": "No such file in the checked-out repository: %s/%s" % (repo, path)}
                raw_text = git_text
            lines = raw_text.splitlines()
            start = max(1, start)
            end = min(max(start, end), len(lines))
            return {
                "kind": "code",
                "title": "%s/%s lines %d-%d" % (repo, path, start, end),
                "lines": [{"number": number, "text": lines[number - 1]} for number in range(start, end + 1)],
                "highlight": [start, end],
            }
        if kind == "commit":
            commit = (query.get("commit") or [""])[0]
            root = self._repo_root(folder, meta, repo)
            if root is None:
                return {"error": "The checked-out repository %r is not available for this run." % repo}
            if not re.fullmatch(r"[0-9a-f]{7,40}", commit or ""):
                return {"error": "That is not a commit id."}
            try:
                done = subprocess.run(
                    ["git", "-c", "safe.directory=*", "-C", root, "show", "--stat", "--format=%H%n%an <%ae>%n%ad%n%s", commit],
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
        if kind == "build":
            if not repo or not SAFE_COMPONENT.match(repo):
                return {"error": "No build result for the repo %r." % repo}
            root = os.path.join(folder, "data", "build_results") if folder else ""
            target = _inside(root, repo) if root and os.path.isdir(root) else None
            if target is not None and os.path.isdir(target):
                pieces = []
                for name in ("build.log", "run_output.txt"):
                    text = _read_text(os.path.join(target, name), MAX_LOG_CHARS)
                    if text:
                        pieces.append("=== %s ===\n%s" % (name, text))
                if pieces:
                    return {"kind": "build", "title": "build output: %s" % repo, "text": "\n\n".join(pieces)}
            results = meta.get("build_results")
            if isinstance(results, list):
                for item in results:
                    if isinstance(item, dict) and item.get("repo") == repo:
                        pieces = []
                        for key in ("build_log", "run_output"):
                            text = item.get(key)
                            if not (isinstance(text, str) and text.strip()):
                                path = item.get(key + "_path")
                                text = _read_text(path, MAX_LOG_CHARS) if isinstance(path, str) and path else ""
                            if isinstance(text, str) and text.strip():
                                pieces.append("=== %s ===\n%s" % (key, text[:MAX_LOG_CHARS]))
                        if pieces:
                            return {"kind": "build", "title": "build output: %s" % repo, "text": "\n\n".join(pieces)}
            return {"error": "No captured build log is stored for this run."}
        return {"error": "Unknown evidence kind."}

    # ------------------------------------------------------------------ rank
    def rank(self, payload: dict) -> dict:
        ids = payload.get("runs")
        if not isinstance(ids, list) or not ids:
            raise UiError("select at least one saved run to compare")
        entries = []
        info: dict[str, dict] = {}
        seen: set[str] = set()
        for raw in ids:
            rid = str(raw)
            if rid in seen:
                continue
            seen.add(rid)
            folder = self._resolve_run(rid)
            if folder is None:
                raise UiError("no such run: %s" % rid)
            data = self._load_run_payload(folder, rid)
            report = data.get("report") or {}
            if not report:
                raise UiError("run %s has no report yet" % rid)
            if data["run"].get("practice"):
                raise UiError("run %s is a practice run and has no score" % rid)
            entries.append({"candidate": rid, "report": report})
            skills = report.get("skills") or {}
            info[rid] = {
                "run_id": rid,
                "name": data["run"]["candidate"] or rid,
                "verdict": report.get("verdict") or "",
                "origin": data.get("origin") or "",
                "skills": {
                    key: (skills.get(key) or {}).get("level") if isinstance(skills.get(key), dict) else None
                    for key in ("ownership", "understanding", "design_reasoning")
                },
                "detail": {
                    "skills": {
                        key: {
                            "level": (skills.get(key) or {}).get("level") if isinstance(skills.get(key), dict) else None,
                            "evidence": (skills.get(key) or {}).get("evidence") or [] if isinstance(skills.get(key), dict) else [],
                        }
                        for key in ("ownership", "understanding", "design_reasoning")
                    },
                    "job_fit": [
                        {
                            "requirement": item.get("requirement") or "",
                            "level": item.get("level"),
                            "evidence": item.get("evidence") or [],
                        }
                        for item in (report.get("job_fit") or [])
                        if isinstance(item, dict)
                    ],
                    "projects": [
                        {
                            "name": item.get("name") or "",
                            "verdict": item.get("verdict") or "",
                            "reason": item.get("reason") or "",
                            "change_verdict": item.get("change_verdict") or [],
                        }
                        for item in (report.get("projects") or [])
                        if isinstance(item, dict)
                    ],
                },
            }
        result = copilot.Interviewer().rank({"path": str(payload.get("job") or "")}, entries)
        ranking = []
        for entry in result.get("ranking") or []:
            merged = dict(info.get(entry["candidate"], {"run_id": entry["candidate"], "name": entry["candidate"]}))
            merged["reason"] = entry.get("reason") or ""
            ranking.append(merged)
        return {"ranking": ranking}

    # ------------------------------------------------------- integrity review
    def _ui_run_folder(self, run_id: str) -> str:
        folder = self._resolve_run(run_id)
        if folder is None:
            raise UiError("no such run: %s" % run_id, 404)
        ui_root = os.path.realpath(self.runs_dir) + os.sep
        if not os.path.realpath(folder + os.sep).startswith(ui_root) or os.path.basename(folder) in ("sessions", "uploads"):
            raise UiError("only local UI runs can be changed; harness runs stay read-only", 400)
        return folder

    def review_flag(self, run_id: str, payload: dict) -> dict:
        """A reviewer marks one integrity flag as acknowledged, dismissed or open."""
        folder = self._ui_run_folder(run_id)
        flag_id = str(payload.get("flag_id") or "").strip()[:120]
        status = str(payload.get("status") or "open").strip().lower()
        note = self._clean_text(payload.get("note"), 500).strip()
        if status not in ("open", "acknowledged", "dismissed"):
            raise UiError("status must be open, acknowledged or dismissed")
        report = _read_json(os.path.join(folder, "report.json"), {})
        integrity = report.get("integrity") if isinstance(report, dict) else None
        if not isinstance(integrity, dict):
            integrity = _read_json(os.path.join(folder, "integrity.json"), None)
        flags = integrity.get("flags") if isinstance(integrity, dict) else []
        known = {item.get("id") for item in (flags or []) if isinstance(item, dict)}
        if flag_id not in known:
            raise UiError("no such integrity flag in this run: %s" % flag_id, 404)
        saved = _read_json(os.path.join(folder, "integrity_review.json"), {})
        flags_review = saved.get("flags") if isinstance(saved, dict) and isinstance(saved.get("flags"), dict) else {}
        entry = None
        if status == "open":
            flags_review.pop(flag_id, None)
        else:
            entry = {"status": status, "note": note, "at": _now_iso()}
            flags_review[flag_id] = entry
        _write_json(os.path.join(folder, "integrity_review.json"), {"flags": flags_review})
        return {"saved": True, "flag_id": flag_id, "review": entry}

    def delete_run(self, run_id: str, payload: dict | None = None) -> dict:
        """Remove one local UI run and its session files."""
        folder = self._ui_run_folder(run_id)
        meta = _read_json(os.path.join(folder, "meta.json"), {})
        session_id = meta.get("session_id") if isinstance(meta, dict) else ""
        shutil.rmtree(folder, ignore_errors=True)
        if isinstance(session_id, str) and re.fullmatch(r"s-[0-9a-f]{16}", session_id):
            with self.lock:
                self.sessions.pop(session_id, None)
            try:
                os.remove(os.path.join(self.sessions_dir, "%s.json" % session_id))
            except OSError:
                pass
            shutil.rmtree(os.path.join(self.sessions_dir, "snapshots", session_id), ignore_errors=True)
        return {"deleted": True, "run_id": run_id}

    def run_snapshot(self, run_id: str, name: str) -> tuple[bytes, str]:
        folder = self._resolve_run(run_id)
        if folder is None:
            raise UiError("no such run: %s" % run_id, 404)
        if not isinstance(name, str) or not SNAPSHOT_NAME.match(name):
            raise UiError("that snapshot name is not valid", 404)
        target = os.path.join(folder, "data", "snapshots", name)
        if not os.path.isfile(target):
            raise UiError("snapshot not found in the run: %s" % name, 404)
        try:
            with open(target, "rb") as handle:
                body = handle.read()
        except OSError:
            raise UiError("snapshot not found in the run: %s" % name, 404)
        kind = "image/png" if name.lower().endswith(".png") else "image/jpeg"
        return body, kind


# ------------------------------------------------------------------- server
class Handler(BaseHTTPRequestHandler):
    app: UiApp | None = None
    server_version = "EvidentUI/1.0"
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):  # keep the terminal quiet
        pass

    # ------------------------------------------------------------- responses
    def _local_ok(self) -> bool:
        host = (self.headers.get("Host") or "").strip().lower()
        if host:
            hostname = host.split(":")[0].strip("[]")
            if hostname not in ("127.0.0.1", "localhost", "::1"):
                return False
        origin = (self.headers.get("Origin") or "").strip().lower()
        if origin:
            parsed = urlparse(origin)
            if parsed.hostname not in ("127.0.0.1", "localhost", "::1"):
                return False
            if host and parsed.netloc != host:
                return False
        return True

    def _send(self, body: bytes, kind: str, code: int = 200, extra: dict | None = None) -> None:
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        if self.close_connection:
            self.send_header("Connection", "close")
        for key, value in (extra or {}).items():
            self.send_header(key, value)
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _json(self, payload, code: int = 200) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self._send(body, "application/json; charset=utf-8", code)

    def _error(self, error: Exception) -> None:
        if isinstance(error, UiError):
            body = {"error": error.message}
            body.update(error.extra)
            self._json(body, error.status)
            return
        traceback.print_exc(file=sys.stderr)
        self._json({"error": "internal error: %s: %s" % (type(error).__name__, error)}, 500)

    def _body(self) -> dict:
        raw_length = self.headers.get("Content-Length")
        try:
            length = int(raw_length or 0)
        except ValueError:
            raise UiError("invalid Content-Length")
        if length < 0 or length > MAX_BODY_BYTES:
            self.close_connection = True
            raise UiError("the request body is too large", 413)
        # Read the body before any other check so an error reply never leaves
        # unread bytes on a kept-alive connection (the client would see a reset).
        raw = self.rfile.read(length) if length else b""
        kind = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
        if kind and kind != "application/json":
            raise UiError("requests must be JSON")
        if not raw:
            return {}
        try:
            data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise UiError("the request body is not valid JSON")
        if not isinstance(data, dict):
            raise UiError("the request body must be a JSON object")
        return data

    def _refuse_nonlocal(self) -> None:
        self.close_connection = True
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = 0
        if 0 < length <= 1024 * 1024:
            try:
                self.rfile.read(length)
            except OSError:
                pass
        self._send(
            json.dumps({"error": "this server only answers local requests"}).encode("utf-8"),
            "application/json; charset=utf-8",
            403,
        )

    def _static(self, name: str) -> None:
        if name not in STATIC_FILES:
            raise UiError("not found", 404)
        path = os.path.join(STATIC_DIR, name)
        try:
            with open(path, "rb") as handle:
                body = handle.read()
        except OSError:
            raise UiError("not found", 404)
        extra = {"Content-Security-Policy": CSP} if name == "index.html" else None
        self._send(body, STATIC_FILES[name], 200, extra)

    def _frontend(self, rel_path: str) -> bool:
        """Serve one file from the built React app; False when it is missing."""
        target = _inside(FRONTEND_DIR, rel_path)
        if target is None or not os.path.isfile(target):
            return False
        kind = FRONTEND_TYPES.get(os.path.splitext(target)[1].lower())
        if kind is None:
            return False
        try:
            with open(target, "rb") as handle:
                body = handle.read()
        except OSError:
            return False
        extra = {"Content-Security-Policy": CSP} if rel_path.endswith(".html") else None
        self._send(body, kind, 200, extra)
        return True
    # ------------------------------------------------------------------- GET
    def do_GET(self) -> None:  # noqa: N802 - name fixed by the base class
        if not self._local_ok():
            self._refuse_nonlocal()
            return
        parsed = urlparse(self.path)
        path = unquote(parsed.path)
        query = parse_qs(parsed.query)
        app = self.app
        try:
            if app is None:
                raise UiError("the UI app is not attached", 500)
            if path in ("/", "/index.html"):
                if not self._frontend("index.html"):
                    self._static("index.html")
                return
            if path.startswith("/assets/"):
                if not self._frontend(path[len("/") :]):
                    raise UiError("not found", 404)
                return
            if path in ("/favicon.ico", "/favicon.svg"):
                if self._frontend("favicon.svg"):
                    return
                if os.path.isfile(os.path.join(STATIC_DIR, "favicon.svg")):
                    self._static("favicon.svg")
                else:
                    self._send(b"", "image/svg+xml", 204)
                return
            if path.startswith("/static/"):
                self._static(path[len("/static/") :])
                return
            if path == "/api/health":
                self._json({"ok": True})
                return
            if path == "/api/meta":
                self._json(app.meta())
                return
            if path == "/api/sessions":
                self._json(app.sessions_list())
                return
            if path == "/api/cache":
                self._json(llm.cache_stats())
                return
            if path == "/api/runs":
                self._json(app.list_runs())
                return
            match = re.match(r"^/api/session/([A-Za-z0-9_-]{1,64})(/[a-z]+)?$", path)
            if match:
                sid = match.group(1)
                action = match.group(2) or ""
                token = (query.get("token") or [""])[0] or (self.headers.get("X-Session-Token") or "")
                app.check_token(sid, token)
                if not action:
                    self._json(app.session_detail(sid))
                    return
                if action == "/evidence":
                    self._json(app.session_evidence(sid, query))
                    return
                if action == "/events":
                    self._json(app.session_events(sid))
                    return
            match = RUN_ROUTE.match(path)
            if match:
                run_id = match.group(1)
                action = match.group(2) or ""
                if not action:
                    self._json(app.run_detail(run_id))
                    return
                if action == "/evidence":
                    self._json(app.evidence(run_id, query))
                    return
                if action == "/file":
                    name = (query.get("name") or [""])[0]
                    body, kind = app.run_file(run_id, name)
                    self._send(body, kind)
                    return
                if action == "/bundle":
                    body, filename = app.run_bundle(run_id)
                    self._send(
                        body,
                        "application/zip",
                        200,
                        {"Content-Disposition": 'attachment; filename="%s"' % filename},
                    )
                    return
                if action == "/snapshot":
                    name = (query.get("name") or [""])[0]
                    body, kind = app.run_snapshot(run_id, name)
                    self._send(body, kind)
                    return
            raise UiError("not found", 404)
        except Exception as error:  # noqa: BLE001 - every route returns JSON on failure
            self._error(error)

    # ------------------------------------------------------------------ POST
    def do_POST(self) -> None:  # noqa: N802 - name fixed by the base class
        if not self._local_ok():
            self._refuse_nonlocal()
            return
        parsed = urlparse(self.path)
        path = unquote(parsed.path)
        app = self.app
        try:
            if app is None:
                raise UiError("the UI app is not attached", 500)
            body = self._body()
            if path == "/api/upload":
                self._json(app.upload(body))
                return
            if path == "/api/resume/parse":
                self._json(app.parse_resume(body))
                return
            if path == "/api/job/parse":
                self._json(app.parse_job(body))
                return
            if path == "/api/session/start":
                self._json(app.start_session(body))
                return
            match = SESSION_ROUTE.match(path)
            if match:
                sid, action = match.group(1), match.group(2)
                token = body.get("token") if isinstance(body.get("token"), str) else ""
                if not token:
                    token = self.headers.get("X-Session-Token") or ""
                app.check_token(sid, token)
                if action == "event":
                    self._json(app.record_event(sid, body))
                    return
                if action == "timer":
                    self._json(app.timer_control(sid, body))
                    return
                if action == "stt":
                    self._json(app.transcribe(sid, body))
                    return
                if action == "suggest":
                    self._json(app.suggest(sid))
                    return
                if action == "asked":
                    self._json(app.asked(sid, body))
                    return
                if action == "record":
                    self._json(app.record(sid, body))
                    return
                if action == "prefetch":
                    self._json(app.prefetch(sid, body))
                    return
                if action == "cancelprefetch":
                    self._json(app.cancel_prefetch(sid))
                    return
                if action == "clarify":
                    self._json(app.clarify(sid, body))
                    return
                if action == "notes":
                    self._json(app.preview_notes(sid))
                    return
                if action == "finish":
                    self._json(app.finish(sid))
                    return
                if action == "discard":
                    self._json(app.discard(sid))
                    return
            run_match = RUN_ROUTE.match(path)
            if run_match:
                run_id, action = run_match.group(1), run_match.group(2) or ""
                if action == "/flag":
                    self._json(app.review_flag(run_id, body))
                    return
                if action == "/delete":
                    self._json(app.delete_run(run_id, body))
                    return
            if path == "/api/rank":
                self._json(app.rank(body))
                return
            raise UiError("not found", 404)
        except Exception as error:  # noqa: BLE001 - every route returns JSON on failure
            self._error(error)


# ------------------------------------------------------------------ lifecycle
def _bundle_evidence(data: dict) -> str:
    """A readable evidence appendix built from the saved brief and report."""
    report = data.get("report") or {}
    brief = data.get("brief") or {}
    run = data.get("run") or {}
    lines = [
        "# Evidence appendix",
        "",
        "- Run: %s" % run.get("id", ""),
        "- Candidate: %s" % (run.get("candidate") or ""),
        "- Created: %s" % (data.get("created") or ""),
        "- Verdict: %s" % (report.get("verdict") or "No verdict"),
        "- Summary: %s" % (report.get("summary") or brief.get("summary") or ""),
        "",
        "## Skills",
        "",
    ]
    skills = report.get("skills") or {}
    for area in ("ownership", "understanding", "design_reasoning"):
        entry = skills.get(area) or {}
        lines.append("- %s: %s" % (area, "not assessed" if entry.get("level") is None else entry.get("level")))
    lines += ["", "## Job fit", ""]
    job_fit = report.get("job_fit") or []
    if job_fit:
        lines += ["| requirement | level | evidence |", "| --- | --- | --- |"]
        for entry in job_fit:
            evidence = " ".join(
                json.dumps(item, sort_keys=True, ensure_ascii=False) for item in (entry.get("evidence") or [])
            )
            lines.append(
                "| %s | %s | %s |"
                % (
                    str(entry.get("requirement") or "").replace("|", "\\|"),
                    "not assessed" if entry.get("level") is None else entry.get("level"),
                    evidence.replace("|", "\\|") or "none",
                )
            )
    else:
        lines.append("No job-fit entries.")
    lines += ["", "## Projects and claims", ""]
    brief_projects = {item.get("name"): item for item in (brief.get("projects") or []) if isinstance(item, dict)}
    projects = report.get("projects") or []
    if not projects:
        lines.append("No repository-linked project verdicts.")
    for project in projects:
        lines += ["### %s: %s" % (project.get("name") or "Project", project.get("verdict") or ""), ""]
        source = brief_projects.get(project.get("name")) or {}
        for claim in source.get("claims") or []:
            lines.append("- **%s** %s" % (claim.get("status") or "", claim.get("claim") or ""))
            for item in claim.get("evidence") or []:
                lines.append("  - `%s`" % json.dumps(item, sort_keys=True, ensure_ascii=False))
            ablation = claim.get("ablation")
            if isinstance(ablation, dict) and ablation.get("fragile"):
                single = ablation.get("single_point") or {}
                lines.append(
                    "  - fragile: the load-bearing item is `%s` (%s)"
                    % (
                        json.dumps(single.get("evidence"), sort_keys=True, ensure_ascii=False),
                        single.get("effect") or "status changes when removed",
                    )
                )
        for statement in source.get("statements") or []:
            lines.append("- statement: %s" % (statement.get("text") or ""))
            for item in statement.get("evidence") or []:
                lines.append("  - `%s`" % json.dumps(item, sort_keys=True, ensure_ascii=False))
        lines.append("")
    lines += ["## Reader calibration", ""]
    grounded = (report.get("methods") or {}).get("grounded_reader") or {}
    lines.append("- Enabled: %s" % grounded.get("enabled"))
    lines.append("- Warnings: %s" % ("; ".join(grounded.get("warnings") or []) or "none"))
    for key in ("gate", "level_calibration"):
        value = grounded.get(key)
        if isinstance(value, dict):
            provenance = value.get("provenance") or {}
            lines.append(
                "- %s: alpha %s, provenance model %s %s, prompt hash %s, declared coverage %s"
                % (
                    key,
                    value.get("alpha"),
                    provenance.get("model", "unknown"),
                    provenance.get("quant", ""),
                    str(provenance.get("prompt_hash", ""))[:12] or "unknown",
                    provenance.get("declared_coverage", "unknown"),
                )
            )
    integrity = report.get("integrity") if isinstance(report.get("integrity"), dict) else None
    if integrity:
        summary = integrity.get("summary") or {}
        lines += ["", "## Interview integrity", ""]
        lines.append("- Policy: %s" % (integrity.get("rank_policy") or ""))
        lines.append("- Flagged items: %s, notices: %s, questions: %s" % (
            summary.get("flagged"), summary.get("notices"), summary.get("total_questions")
        ))
        lines.append("- Average question time: %s s, total answer time: %s s" % (
            summary.get("average_question_seconds"), summary.get("total_answer_seconds")
        ))
        lines.append("- Tab switches: %s, time away: %s s, paste events: %s" % (
            summary.get("tab_switches"), summary.get("time_away_seconds"), summary.get("paste_events")
        ))
        flags = integrity.get("flags") or []
        if flags:
            lines += ["", "| severity | flag | observed | threshold | time | review |", "| --- | --- | --- | --- | --- | --- |"]
            for flag in flags:
                if not isinstance(flag, dict):
                    continue
                review = flag.get("review") if isinstance(flag.get("review"), dict) else {}
                lines.append(
                    "| %s | %s | %s | %s | %s | %s |"
                    % (
                        flag.get("severity") or "",
                        str(flag.get("title") or "").replace("|", "\\|"),
                        str(flag.get("observed") or "").replace("|", "\\|")[:120],
                        str(flag.get("threshold") or "").replace("|", "\\|"),
                        flag.get("time") or "",
                        str(review.get("status") or "open") + ((": " + str(review.get("note"))) if review.get("note") else ""),
                    )
                )
        questions = integrity.get("questions") or []
        if questions:
            lines += ["", "| turn | seconds | limit | words | pastes | tab switches | timed out |", "| --- | --- | --- | --- | --- | --- | --- |"]
            for row in questions:
                if not isinstance(row, dict):
                    continue
                lines.append(
                    "| %s | %s | %s | %s | %s | %s | %s |"
                    % (
                        row.get("turn"),
                        row.get("duration_seconds"),
                        row.get("limit_seconds"),
                        row.get("word_count"),
                        row.get("paste_count"),
                        row.get("tab_switches"),
                        "yes" if row.get("timed_out") else "no",
                    )
                )
    lines += ["", "## Key evidence", ""]
    for item in report.get("evidence") or []:
        lines.append("- `%s`" % json.dumps(item, sort_keys=True, ensure_ascii=False))
    lines.append("")
    return "\n".join(lines)


def make_server(port: int = 0, runs_dir: str | None = None, app: UiApp | None = None):
    """Build a local server for tests or `main`; port 0 picks a free port."""
    application = app or UiApp(runs_dir)
    handler = type("BoundUiHandler", (Handler,), {"app": application})
    server = ThreadingHTTPServer(("127.0.0.1", port), handler)
    server.daemon_threads = True
    return server, application


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m app.cli ui",
        description="Run the local evidence-first interview UI on 127.0.0.1.",
    )
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help="port to listen on (0 picks a free one)")
    parser.add_argument("--runs-dir", default="", help="folder for saved UI runs (default: ui-runs/)")
    parser.add_argument("--no-browser", action="store_true", help="do not open a browser")
    args = parser.parse_args(argv)

    app = UiApp(args.runs_dir or None)
    server, _ = make_server(args.port, app=app)
    url = "http://127.0.0.1:%d/" % server.server_address[1]
    print("Evidence-first interview UI")
    print("Open %s (Ctrl-C to stop)" % url)
    print("Saved runs: %s" % app.runs_dir)
    if not args.no_browser:
        try:
            webbrowser.open(url)
        except Exception:  # noqa: BLE001 - a missing browser is not fatal
            pass
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
