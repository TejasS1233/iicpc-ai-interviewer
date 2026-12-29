"""Optional local speech-to-text and face count helpers.

Standard library only. Nothing here calls the network. Both helpers are opt-in
and use an external local command that the user installs:

- Speech-to-text: set ``INTERVIEW_STT=1`` and install whisper.cpp. The model
  path comes from ``INTERVIEW_STT_MODEL`` (default ``models/ggml-base.en.bin``)
  or from a full command template in ``INTERVIEW_STT_CMD`` with ``{audio}``.
- Face count: set ``INTERVIEW_FACE_CMD`` to a local command template with
  ``{image}`` that prints an integer or JSON ``{"faces": n}``.

When the command or model is missing the reply says ``available: false`` and
the interview keeps working. A missing local tool never fails a candidate.
"""
from __future__ import annotations

import base64
import binascii
import json
import os
import re
import shlex
import shutil
import subprocess
import tempfile

MAX_AUDIO_BYTES = 12 * 1024 * 1024
MAX_IMAGE_BYTES = 3 * 1024 * 1024
MAX_TEXT_CHARS = 6000
_STT_BINARIES = ("whisper-cli", "whisper-cpp", "whisper.cpp")
_MIME_EXT = {
    "audio/webm": ".webm",
    "audio/webm;codecs=opus": ".webm",
    "audio/ogg": ".ogg",
    "audio/ogg;codecs=opus": ".ogg",
    "audio/wav": ".wav",
    "audio/x-wav": ".wav",
    "audio/mp4": ".m4a",
    "audio/mpeg": ".mp3",
}
_STAMP = re.compile(r"\[?\d{1,2}:\d{2}(?::\d{2})?[.,]\d{3}\s*-->\s*\d{1,2}:\d{2}(?::\d{2})?[.,]\d{3}\]?")


def _flag(name: str) -> bool:
    return os.environ.get(name, "").strip().lower() in ("1", "true", "yes", "auto")


def enabled() -> bool:
    return _flag("INTERVIEW_STT")


def _stt_template() -> list[str] | None:
    template = os.environ.get("INTERVIEW_STT_CMD", "").strip()
    if not template:
        return None
    try:
        return shlex.split(template)
    except ValueError:
        return None


def _stt_binary() -> tuple[str | None, str]:
    for name in _STT_BINARIES:
        found = shutil.which(name)
        if found:
            return found, ""
    return None, "Install whisper.cpp (whisper-cli) or set INTERVIEW_STT_CMD."


def status() -> dict:
    """Report whether local speech-to-text is ready, without running anything."""
    if not enabled():
        return {
            "configured": False,
            "hint": "Local speech-to-text is off. Set INTERVIEW_STT=1 and install whisper.cpp to turn it on.",
        }
    if _stt_template():
        return {"configured": True, "hint": "Local speech-to-text runs through INTERVIEW_STT_CMD."}
    binary, problem = _stt_binary()
    if binary is None:
        return {"configured": False, "hint": problem}
    model = os.environ.get("INTERVIEW_STT_MODEL", "").strip() or os.path.join("models", "ggml-base.en.bin")
    if not os.path.isfile(model):
        return {
            "configured": False,
            "hint": "The local speech-to-text model file is missing: %s. Set INTERVIEW_STT_MODEL." % model,
        }
    return {"configured": True, "hint": "Local speech-to-text uses whisper.cpp."}


def _decode_audio(audio_base64) -> tuple[bytes | None, str]:
    if not isinstance(audio_base64, str) or not audio_base64.strip():
        return None, "no audio was sent"
    raw = audio_base64.strip()
    if raw.startswith("data:") and "," in raw:
        raw = raw.split(",", 1)[1]
    try:
        data = base64.b64decode(raw, validate=False)
    except (binascii.Error, ValueError):
        return None, "the audio is not valid base64 data"
    if not data:
        return None, "the audio is empty"
    if len(data) > MAX_AUDIO_BYTES:
        return None, "the audio is larger than %d MB" % (MAX_AUDIO_BYTES // (1024 * 1024))
    return data, ""


def _clean_transcript(stdout: str) -> str:
    lines = []
    for line in (stdout or "").splitlines():
        text = _STAMP.sub(" ", line).strip()
        if text and not text.startswith(("whisper_", "system_info", "main:", "ggml_")):
            lines.append(text)
    return " ".join(" ".join(lines).split())[:MAX_TEXT_CHARS]


def transcribe(audio_base64, mime: str = "audio/webm") -> dict:
    """Run the local speech-to-text command on one recorded answer."""
    reply = {"available": False, "configured": enabled(), "text": "", "error": "", "method": "local"}
    if not enabled():
        reply["error"] = status()["hint"]
        return reply
    data, problem = _decode_audio(audio_base64)
    if data is None:
        reply["error"] = problem
        return reply
    extension = _MIME_EXT.get((mime or "").split(";")[0].strip().lower(), ".webm")
    path = ""
    try:
        with tempfile.NamedTemporaryFile(prefix="evident-stt-", suffix=extension, delete=False) as handle:
            handle.write(data)
            path = handle.name
        template = _stt_template()
        if template:
            argv = [part.replace("{audio}", path) for part in template]
        else:
            binary, missing = _stt_binary()
            if binary is None:
                reply["error"] = missing
                return reply
            model = os.environ.get("INTERVIEW_STT_MODEL", "").strip() or os.path.join("models", "ggml-base.en.bin")
            if not os.path.isfile(model):
                reply["error"] = "The local speech-to-text model file is missing: %s" % model
                return reply
            argv = [binary, "-m", model, "-f", path, "-nt"]
        try:
            done = subprocess.run(
                argv,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=180,
                env=dict(os.environ, INTERVIEW_ALLOW_NETWORK="0"),
            )
        except (OSError, subprocess.SubprocessError) as error:
            reply["error"] = "The local speech-to-text command could not run: %s" % error
            return reply
        if done.returncode != 0:
            reply["error"] = "The local speech-to-text command failed: %s" % (done.stderr or done.stdout)[-300:].strip()
            return reply
        text = _clean_transcript(done.stdout)
        reply["available"] = True
        reply["text"] = text
        if not text:
            reply["error"] = "The local speech-to-text command returned no text."
        return reply
    finally:
        if path:
            try:
                os.remove(path)
            except OSError:
                pass


# ------------------------------------------------------------------ face count
def face_status() -> dict:
    template = os.environ.get("INTERVIEW_FACE_CMD", "").strip()
    if not template:
        return {
            "configured": False,
            "hint": "Face count is off. Set INTERVIEW_FACE_CMD to a local command that prints a face count.",
        }
    return {"configured": True, "hint": "Camera snapshots use the local face count command."}


def count_faces(image_path: str) -> int | None:
    """Face count from a local command, or None when it is not configured."""
    template = os.environ.get("INTERVIEW_FACE_CMD", "").strip()
    if not template or not image_path or not os.path.isfile(image_path):
        return None
    try:
        argv = [part.replace("{image}", image_path) for part in shlex.split(template)]
    except ValueError:
        return None
    try:
        done = subprocess.run(
            argv,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=60,
            env=dict(os.environ, INTERVIEW_ALLOW_NETWORK="0"),
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if done.returncode != 0:
        return None
    output = (done.stdout or "").strip()
    if not output:
        return None
    try:
        parsed = json.loads(output)
        if isinstance(parsed, dict) and isinstance(parsed.get("faces"), (int, float)):
            return int(parsed["faces"])
        if isinstance(parsed, (int, float)):
            return int(parsed)
    except ValueError:
        pass
    digits = re.search(r"-?\d+", output)
    return int(digits.group(0)) if digits else None


def decode_image(image_base64) -> tuple[bytes | None, str]:
    if not isinstance(image_base64, str) or not image_base64.strip():
        return None, "no image was sent"
    raw = image_base64.strip()
    if raw.startswith("data:") and "," in raw:
        raw = raw.split(",", 1)[1]
    try:
        data = base64.b64decode(raw, validate=False)
    except (binascii.Error, ValueError):
        return None, "the snapshot is not valid base64 data"
    if not data:
        return None, "the snapshot is empty"
    if len(data) > MAX_IMAGE_BYTES:
        return None, "the snapshot is larger than %d MB" % (MAX_IMAGE_BYTES // (1024 * 1024))
    return data, ""
