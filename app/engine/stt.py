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
_BUNDLED_ROOT = ".tools"


def _repo_root() -> str:
    return str(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))


def _bundled_candidates(relative_globs: list[str]) -> list[str]:
    import glob

    root = _repo_root()
    found: list[str] = []
    for pattern in relative_globs:
        found.extend(sorted(glob.glob(os.path.join(root, pattern), recursive=True)))
    return found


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
    for candidate in _bundled_candidates(
        [
            os.path.join(_BUNDLED_ROOT, "stt", "whisper", "Release", "whisper-cli.exe"),
            os.path.join(_BUNDLED_ROOT, "stt", "whisper", "*", "whisper-cli.exe"),
            os.path.join(_BUNDLED_ROOT, "stt", "**", "whisper-cli.exe"),
            os.path.join(_BUNDLED_ROOT, "stt", "**", "whisper-cli"),
        ]
    ):
        if os.path.isfile(candidate):
            return candidate, ""
    return None, "Install whisper.cpp (whisper-cli) or set INTERVIEW_STT_CMD."


def _ffmpeg_binary() -> str | None:
    found = shutil.which("ffmpeg")
    if found:
        return found
    for candidate in _bundled_candidates(
        [
            os.path.join(_BUNDLED_ROOT, "ffmpeg", "**", "ffmpeg.exe"),
            os.path.join(_BUNDLED_ROOT, "ffmpeg", "**", "ffmpeg"),
        ]
    ):
        if os.path.isfile(candidate):
            return candidate
    return None


def _model_path() -> str:
    explicit = os.environ.get("INTERVIEW_STT_MODEL", "").strip()
    if explicit:
        return explicit
    root = _repo_root()
    for relative in (
        os.path.join(_BUNDLED_ROOT, "models", "ggml-base.en.bin"),
        os.path.join("models", "ggml-base.en.bin"),
    ):
        candidate = os.path.join(root, relative)
        if os.path.isfile(candidate):
            return candidate
    return os.path.join(root, "models", "ggml-base.en.bin")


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
    model = _model_path()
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
        if not text or text.startswith(("whisper_", "system_info", "main:", "ggml_")):
            continue
        # whisper-cli wraps each segment in double quotes; drop only the
        # wrapping pair so quoted speech inside an answer survives.
        if len(text) >= 2 and text[0] == '"' and text[-1] == '"':
            text = text[1:-1].strip()
        if not text or re.fullmatch(r"\[[^\]]+\]", text):
            continue
        lines.append(text)
    joined = " ".join(" ".join(lines).split())
    if len(joined) >= 2 and joined[0] == '"' and joined[-1] == '"':
        joined = joined[1:-1].strip()
    return joined[:MAX_TEXT_CHARS]


def _to_wav(source: str, extension: str) -> tuple[str | None, str]:
    """Convert a browser recording to 16 kHz mono WAV when needed."""
    if extension == ".wav":
        return source, ""
    binary = _ffmpeg_binary()
    if not binary:
        return None, "ffmpeg is required to convert recorded audio; install ffmpeg or add it under .tools/ffmpeg."
    converted = source + ".16k.wav"
    argv = [
        binary,
        "-y",
        "-loglevel",
        "error",
        "-i",
        source,
        "-ar",
        "16000",
        "-ac",
        "1",
        "-c:a",
        "pcm_s16le",
        converted,
    ]
    try:
        done = subprocess.run(
            argv,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=120,
            env=dict(os.environ, INTERVIEW_ALLOW_NETWORK="0"),
        )
    except (OSError, subprocess.SubprocessError) as error:
        return None, "Audio conversion could not run: %s" % error
    if done.returncode != 0 or not os.path.isfile(converted):
        try:
            if os.path.isfile(converted):
                os.remove(converted)
        except OSError:
            pass
        return None, "Audio conversion failed: %s" % (done.stderr or done.stdout)[-300:].strip()
    return converted, ""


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
    converted = ""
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
            model = _model_path()
            if not os.path.isfile(model):
                reply["error"] = "The local speech-to-text model file is missing: %s" % model
                return reply
            audio_path, problem = _to_wav(path, extension)
            if audio_path is None:
                reply["error"] = problem
                return reply
            if audio_path != path:
                converted = audio_path
            argv = [binary, "-m", model, "-f", audio_path, "-nt"]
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
        for leftover in (path, converted):
            if leftover:
                try:
                    os.remove(leftover)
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
