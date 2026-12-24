"""Bridge the engine's model contract to a local llama.cpp server.

The engine runs the command in INTERVIEW_MODEL_CMD once per request. Point it
at this file and start `llama-server` separately:

    llama-server -m model.gguf --host 127.0.0.1 --port 8080
    set INTERVIEW_MODEL_CMD="python" "scripts/model_bridge.py"

`LLAMA_SERVER_URL` overrides the server address (default
`http://127.0.0.1:8080`). Only localhost is used by default. `LLAMA_LOG_FILE`
writes each raw reply as one JSON line for debugging. This script does no
validation of its own: it asks the model for JSON and extracts the first JSON
object. `app/engine/llm.py` checks every reply against its input.

When the server supports JSON schemas, each task is constrained to its exact
shape (keys, concept labels, area names, terms, level range). That removes
malformed replies; it cannot make the model's reading correct.
"""
from __future__ import annotations

import json
import os
import re
import sys
import urllib.error
import urllib.request

URL = os.environ.get("LLAMA_SERVER_URL", "http://127.0.0.1:8080").rstrip("/")
LOG_FILE = os.environ.get("LLAMA_LOG_FILE", "").strip()
FENCE = re.compile(r"```(?:json)?\s*(.*?)```", re.DOTALL | re.IGNORECASE)
EMAIL = re.compile(r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b")
PHONE = re.compile(r"(?<!\w)(?:\+?\d{1,3}[\s.-]?)?(?:\(\d{2,4}\)[\s.-]?)?\d{3,5}[\s.-]\d{3,5}(?:[\s.-]\d{2,5})?(?!\w)")
YEAR_RANGE = re.compile(r"^(?:19|20)\d{2}\s*[-/]\s*(?:19|20)\d{2}$")


def redact(text: str) -> str:
    """Keep emails and phone numbers out of the debug log file."""

    def phone(match: re.Match[str]) -> str:
        value = match.group(0)
        if YEAR_RANGE.match(value.strip()) or sum(char.isdigit() for char in value) < 7:
            return value
        return "[phone]"

    return PHONE.sub(phone, EMAIL.sub("[email]", text))
MAX_TOKENS = {
    "extract_requirements": 800,
    "judge_answer": 400,
    "follow_up": 260,
    "classify_question": 160,
    "judge_answer_options": 220,
    "resume_structure": 1200,
    "paragraph_requirements": 900,
}


def user_body(request: dict) -> dict:
    task = request.get("task", "extract_requirements")
    if task == "extract_requirements":
        return {
            "job_description": request.get("job_description", ""),
            "requirements": request.get("requirements", []),
        }
    if task == "judge_answer":
        return {
            "question": request.get("question", ""),
            "answer": request.get("answer", ""),
            "concepts": request.get("concepts", []),
        }
    if task == "judge_answer_options":
        return {
            "question": request.get("question", ""),
            "answer": request.get("answer", ""),
            "options": request.get("options", []),
        }
    if task == "follow_up":
        return {
            "question": request.get("question", ""),
            "answer": request.get("answer", ""),
            "missing": request.get("missing", []),
            "identifiers": request.get("identifiers", []),
            "asked": request.get("asked", []),
            "anchors": request.get("anchors", []),
        }
    if task == "classify_question":
        return {
            "question": request.get("question", ""),
            "areas": request.get("areas", []),
            "terms": request.get("terms", []),
            "projects": request.get("projects", []),
        }
    if task == "resume_structure":
        return {"source": request.get("source", "text"), "lines": request.get("lines", [])}
    if task == "paragraph_requirements":
        return {"lines": request.get("lines", [])}
    return request


def schema_for(request: dict) -> dict | None:
    """The exact reply shape the engine's validator expects for this task."""
    task = request.get("task", "extract_requirements")
    if task == "extract_requirements":
        item = {
            "type": "object",
            "properties": {"text": {"type": "string"}, "quote": {"type": "string"}},
            "required": ["text", "quote"],
            "additionalProperties": False,
        }
        return _object({"requirements": {"type": "array", "items": item}})
    if task == "judge_answer":
        labels = [c["label"] for c in request.get("concepts", []) if isinstance(c, dict) and c.get("label")]
        if not labels:
            return None
        concept = {"type": "string", "enum": labels}
        item = {
            "type": "object",
            "properties": {"concept": concept, "quote": {"type": "string"}},
            "required": ["concept", "quote"],
            "additionalProperties": False,
        }
        return _object({"stated": {"type": "array", "items": item}})
    if task == "judge_answer_options":
        ids = [
            option["id"]
            for option in request.get("options", [])
            if isinstance(option, dict) and isinstance(option.get("id"), int)
        ]
        if not ids:
            return None
        item = {
            "type": "object",
            "properties": {
                "id": {"type": "integer", "enum": ids},
                "confidence": {"type": "number", "minimum": 0, "maximum": 1},
            },
            "required": ["id", "confidence"],
            "additionalProperties": False,
        }
        return _object({"choices": {"type": "array", "items": item}})
    if task == "follow_up":
        return _object({"question": {"type": "string"}, "reason": {"type": "string"}})
    if task == "resume_structure":
        claim = {
            "type": "object",
            "properties": {"text": {"type": "string"}, "quote": {"type": "string"}},
            "required": ["text", "quote"],
            "additionalProperties": False,
        }
        project = {
            "type": "object",
            "properties": {
                "name": {"type": "string"},
                "url": {"type": "string"},
                "claims": {"type": "array", "items": claim},
            },
            "required": ["name", "url", "claims"],
            "additionalProperties": False,
        }
        return _object({"projects": {"type": "array", "items": project, "minItems": 1, "maxItems": 12}})
    if task == "paragraph_requirements":
        item = {
            "type": "object",
            "properties": {
                "text": {"type": "string"},
                "quote": {"type": "string"},
                "category": {"type": "string", "enum": ["required", "preferred", "other"]},
            },
            "required": ["text", "quote", "category"],
            "additionalProperties": False,
        }
        return _object({"requirements": {"type": "array", "items": item, "minItems": 1, "maxItems": 20}})
    if task == "classify_question":
        areas = [area for area in request.get("areas", []) if isinstance(area, str)]
        terms = [term for term in request.get("terms", []) if isinstance(term, str)]
        if not areas or not terms:
            return None
        return _object(
            {
                "area": {"type": "string", "enum": areas},
                "level": {"type": "integer", "minimum": 1, "maximum": 4},
                "concepts": {
                    "type": "array",
                    "items": {"type": "string", "enum": terms},
                    "minItems": 1,
                    "maxItems": 8,
                    "uniqueItems": True,
                },
            }
        )
    return None


def _object(properties: dict) -> dict:
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }


def extract_json(text: str) -> dict:
    match = FENCE.search(text)
    if match:
        text = match.group(1)
    start = text.find("{")
    if start < 0:
        raise ValueError("no JSON object in the model reply")
    depth = 0
    in_string = False
    escape = False
    for index in range(start, len(text)):
        char = text[index]
        if in_string:
            if escape:
                escape = False
            elif char == "\\":
                escape = True
            elif char == '"':
                in_string = False
            continue
        if char == '"':
            in_string = True
        elif char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                payload = json.loads(text[start : index + 1])
                if not isinstance(payload, dict):
                    raise ValueError("the reply is not a JSON object")
                return payload
    raise ValueError("the JSON object in the model reply is not closed")


def ask(request: dict) -> str:
    task = request.get("task", "extract_requirements")
    body = {
        "model": "local",
        "seed": 0,
        "temperature": 0,
        "top_p": 0.1,
        "max_tokens": MAX_TOKENS.get(task, 400),
        "messages": [
            {"role": "system", "content": request.get("prompt", "")},
            {
                "role": "user",
                "content": json.dumps(user_body(request), ensure_ascii=False),
            },
        ],
    }
    schema = schema_for(request)
    if schema is None:
        body["response_format"] = {"type": "json_object"}
    else:
        body["response_format"] = {"type": "json_schema", "json_schema": {"schema": schema}}
    data = json.dumps(body, ensure_ascii=False).encode("utf-8")
    http_request = urllib.request.Request(
        URL + "/v1/chat/completions",
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(http_request, timeout=600) as response:
        reply = json.loads(response.read().decode("utf-8"))
    return reply["choices"][0]["message"]["content"]


def main() -> int:
    request = None
    content = ""
    try:
        request = json.load(sys.stdin)
        content = ask(request)
        payload = extract_json(content)
    except (ValueError, KeyError, OSError, urllib.error.URLError) as error:
        if LOG_FILE:
            try:
                with open(LOG_FILE, "a", encoding="utf-8") as handle:
                    handle.write(
                        json.dumps(
                            {
                                "task": (request or {}).get("task"),
                                "error": redact(str(error)),
                                "content": redact(content),
                            },
                            ensure_ascii=False,
                        )
                        + "\n"
                    )
            except OSError:
                pass
        sys.stderr.write("model bridge failed: %s\n" % error)
        return 1
    if LOG_FILE:
        try:
            with open(LOG_FILE, "a", encoding="utf-8") as handle:
                handle.write(
                    json.dumps(
                        {"task": request.get("task"), "content": redact(content)}, ensure_ascii=False
                    )
                    + "\n"
                )
        except OSError:
            pass
    sys.stdout.write(json.dumps(payload, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
