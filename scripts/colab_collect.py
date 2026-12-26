"""Collect real reader confidences from a Hugging Face model on a Colab GPU.

This is the GPU/Colab counterpart of ``scripts/run_real_levels.py collect``.
It reads the labeled question specs collected locally (question, answer,
rubric, labels and true concept states), runs the engine's exact
``judge_answer_options`` prompt and user payload through a local
Transformers model loaded in 4-bit, validates the JSON reply with the same
contract as ``app/engine/llm.py``, and writes a file in the same schema so
``scripts/run_real_levels.py report`` can evaluate it without changes.

Differences from the llama.cpp path: decoding is greedy Transformers
generation without grammar constrained JSON schema; malformed replies are
retried once with the engine's correction hint and then recorded as an empty
choice list. The engine validator still decides what counts as valid.

Usage on Colab (T4, after installing transformers/accelerate/bitsandbytes):

    python scripts/colab_collect.py \\
        --input calibration/real_levels.json \\
        --output /content/real_levels_qwen2.5-7b.json \\
        --model Qwen/Qwen2.5-7B-Instruct
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import model_bridge  # noqa: E402

from app.engine import llm  # noqa: E402
from app.engine.util import normalize_ws  # noqa: E402

MAX_NEW_TOKENS = 220


def _options(row: dict) -> tuple[list[dict], list[int]]:
    words_by_label: dict[str, list[str]] = {}
    labels: list[str] = []
    for group in row.get("rubric", []):
        words = [str(word) for word in group if isinstance(word, str)]
        if not words:
            continue
        label = words[0]
        if label not in words_by_label:
            labels.append(label)
            words_by_label[label] = []
        merged = words_by_label[label]
        merged.extend(word for word in words if word not in merged)
    options = [
        {"id": index, "label": label, "words": words_by_label[label]}
        for index, label in enumerate(labels)
    ]
    return options, list(range(len(options)))


def _validate(payload: object, ids: list[int]) -> tuple[dict | None, str]:
    if not isinstance(payload, dict):
        return None, "the reply is not a JSON object"
    if set(payload) != {"choices"}:
        return None, 'the reply must have exactly one key, "choices"'
    items = payload["choices"]
    if not isinstance(items, list):
        return None, '"choices" is not a list'
    choices = []
    seen: set[int] = set()
    for index, item in enumerate(items, 1):
        where = "choice %d" % index
        if not isinstance(item, dict) or set(item) != {"id", "confidence"}:
            return None, '%s must have exactly "id" and "confidence"' % where
        choice_id = item["id"]
        if isinstance(choice_id, bool) or not isinstance(choice_id, int) or choice_id not in ids:
            return None, "%s id is not one of the given options" % where
        if choice_id in seen:
            return None, "%s repeats an option id" % where
        confidence = item["confidence"]
        if isinstance(confidence, bool) or not isinstance(confidence, (int, float)):
            return None, "%s confidence is not a number" % where
        if not math.isfinite(float(confidence)) or not 0.0 <= float(confidence) <= 1.0:
            return None, "%s confidence is outside 0..1" % where
        seen.add(choice_id)
        choices.append({"id": choice_id, "confidence": float(confidence)})
    choices.sort(key=lambda entry: entry["id"])
    return {"choices": choices}, ""


def _body(row: dict) -> tuple[dict, list[str], list[int]]:
    options, ids = _options(row)
    labels = [option["label"] for option in options]
    body = {
        "question": normalize_ws(llm._redact(normalize_ws(str(row.get("question", ""))))),
        "answer": normalize_ws(llm._redact(normalize_ws(str(row.get("answer", ""))))),
        "options": options,
    }
    return body, labels, ids


def _generate(model, tokenizer, prompt: str, body: dict, device: str, max_new_tokens: int) -> str:
    import torch

    messages = [
        {"role": "system", "content": prompt},
        {"role": "user", "content": json.dumps(body, ensure_ascii=False)},
    ]
    rendered = tokenizer.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)
    inputs = tokenizer(rendered, return_tensors="pt").to(device)
    with torch.no_grad():
        generated = model.generate(
            **inputs,
            max_new_tokens=max_new_tokens,
            do_sample=False,
            pad_token_id=tokenizer.eos_token_id,
        )
    new_tokens = generated[0][inputs["input_ids"].shape[1] :]
    return tokenizer.decode(new_tokens, skip_special_tokens=True)


def _atomic_write(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(payload, indent=1) + "\n", encoding="utf-8")
    os.replace(temporary, path)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", default=str(ROOT / "calibration" / "real_levels.json"))
    parser.add_argument("--output", default="/content/real_levels_colab.json")
    parser.add_argument("--model", default="Qwen/Qwen2.5-7B-Instruct")
    parser.add_argument("--quant", default="4-bit NF4")
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--rows", default="", help="comma separated row ids for a smoke test")
    parser.add_argument("--max-new-tokens", type=int, default=MAX_NEW_TOKENS)
    args = parser.parse_args(argv)

    import torch
    import transformers
    from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig

    input_path = Path(args.input)
    payload = json.loads(input_path.read_text(encoding="utf-8"))
    rows = payload.get("rows", [])
    if args.rows:
        wanted = {item.strip() for item in args.rows.split(",") if item.strip()}
        rows = [row for row in rows if row.get("id") in wanted]
    if args.limit:
        rows = rows[: args.limit]
    if not rows:
        print("no rows to collect")
        return 2

    torch.manual_seed(0)
    device = "cuda" if torch.cuda.is_available() else "cpu"
    print("device:", device, torch.cuda.get_device_name(0) if device == "cuda" else "")
    quantization = BitsAndBytesConfig(
        load_in_4bit=True,
        bnb_4bit_quant_type="nf4",
        bnb_4bit_compute_dtype=torch.float16,
        bnb_4bit_use_double_quant=True,
    )
    tokenizer = AutoTokenizer.from_pretrained(args.model)
    model = AutoModelForCausalLM.from_pretrained(
        args.model,
        quantization_config=quantization if device == "cuda" else None,
        torch_dtype=torch.float16 if device == "cuda" else torch.float32,
        device_map={"": 0} if device == "cuda" else None,
    )
    model.eval()

    collected = []
    rejected_reasons: Counter[str] = Counter()
    started = time.monotonic()
    for index, row in enumerate(rows, 1):
        body, labels, ids = _body(row)
        prompt = llm.JUDGE_OPTIONS_PROMPT
        checked = None
        last_reason = ""
        for _attempt in range(2):
            reply_text = _generate(model, tokenizer, prompt, body, device, args.max_new_tokens)
            try:
                decoded = model_bridge.extract_json(reply_text)
            except ValueError as error:
                last_reason = str(error)
                prompt = llm.JUDGE_OPTIONS_PROMPT + llm.RETRY_HINT % last_reason
                continue
            checked, last_reason = _validate(decoded, ids)
            if checked is not None:
                break
            prompt = llm.JUDGE_OPTIONS_PROMPT + llm.RETRY_HINT % last_reason
        choices = {}
        if checked is not None:
            for choice in checked["choices"]:
                choices[labels[choice["id"]]] = round(float(choice["confidence"]), 6)
        else:
            rejected_reasons[last_reason] += 1
        collected.append(
            {
                **{key: value for key, value in row.items() if key not in {"choices", "used", "status"}},
                "choices": choices,
                "used": checked is not None,
                "status": "transformers accepted" if checked is not None else "transformers rejected: " + last_reason,
            }
        )
        if index % 10 == 0 or index == len(rows):
            payload_out = {
                "version": 1,
                "generated_by": "scripts/colab_collect.py",
                "model": args.model,
                "model_quant": args.quant,
                "runner": "Transformers %s on %s"
                % (transformers.__version__, torch.cuda.get_device_name(0) if device == "cuda" else "CPU"),
                "decoding": "Transformers greedy decoding, no grammar constraint (one retry on invalid JSON)",
                "prompt_task": "judge_answer_options",
                "answer_seed": payload.get("answer_seed"),
                "requested": len(rows),
                "failed": sum(1 for item in collected if not item["used"]),
                "rows": collected,
            }
            _atomic_write(Path(args.output), payload_out)
            elapsed = time.monotonic() - started
            print(
                "collected %d/%d (%d rejected, %.0fs)"
                % (len(collected), len(rows), payload_out["failed"], elapsed),
                flush=True,
            )
    if rejected_reasons:
        for reason, count in rejected_reasons.most_common():
            print("rejected %d: %s" % (count, reason))
    if args.rows and payload.get("model"):
        print("note: smoke output only; run without --rows for the evaluation file")
    print("wrote", args.output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
