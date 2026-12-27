"""A fake local model for the tests.

It speaks the contract in app/engine/llm.py: one JSON request on stdin, one
JSON object on stdout. FAKE_MODE chooses how the extractor task behaves so the
tests can check both the accepted and the rejected paths. FAKE_COUNTER, when
set, records one line per call and makes "vary" return different text on every
call — which is what a non-deterministic model with a broken cache would do.

The reader tasks (judge_answer, follow_up, classify_question) use
FAKE_JUDGE_MODE / FAKE_FOLLOWUP_MODE / FAKE_CLASSIFY_MODE. The default
"semantic" behaviour is a small stand-in for a real reader: it states a concept
when any of that concept's words appears in the answer, and quotes the answer.
The other modes return the kinds of bad reply the validator must reject.
"""
import json
import os
import sys
import time

request = json.load(sys.stdin)
task = request.get("task", "extract_requirements")
mode = os.environ.get("FAKE_MODE", "words")
log = os.environ.get("FAKE_LOG_FILE")
if log:
    with open(log, "a", encoding="utf-8") as handle:
        handle.write(json.dumps(request, ensure_ascii=False) + "\n")

count = 0
counter = os.environ.get("FAKE_COUNTER")
if counter:
    try:
        with open(counter, "r", encoding="utf-8") as handle:
            count = sum(1 for line in handle if line.strip())
    except OSError:
        count = 0
    with open(counter, "a", encoding="utf-8") as handle:
        handle.write("call\n")

if mode == "flaky":
    # A bad first reply, then a good one: stands in for a small model that
    # needs the rejection reason to answer correctly.
    mode = "short" if count == 0 else "words"

if mode == "exit":
    sys.stderr.write("the model is unavailable\n")
    sys.exit(2)
if mode == "slow":
    time.sleep(3)
if mode == "prose":
    print("Sure. Here are the requirements you asked for:")
    sys.exit(0)


SYNONYMS = {
    "snapshot": ["copy", "copies", "dump", "backup"],
    "cache": ["ram", "memory", "buffer", "memo"],
    "because": ["since", "reason", "due"],
    "store": ["keep", "keeps", "hold", "holds", "saved"],
    "wrote": ["built", "made", "created", "authored"],
    "test": ["check", "checks", "assert", "verify"],
    "function": ["method", "routine"],
    "parse": ["read", "reads"],
}


def words_in(text):
    import re

    return set(re.findall(r"[a-z0-9_]+", text.lower()))


if task == "judge_answer":
    answer = request.get("answer", "")
    judge_mode = os.environ.get("FAKE_JUDGE_MODE", "semantic")
    if judge_mode == "empty":
        print(json.dumps({"stated": []}))
        sys.exit(0)
    if judge_mode == "unknown_concept":
        print(json.dumps({"stated": [{"concept": "not_a_rubric_concept", "quote": answer[:30]}]}))
        sys.exit(0)
    if judge_mode == "fake_quote":
        print(json.dumps({"stated": [{"concept": request["concepts"][0]["label"], "quote": "words the candidate never said"}]}))
        sys.exit(0)
    if judge_mode == "wrong_shape":
        print(json.dumps({"result": []}))
        sys.exit(0)
    stated = []
    lowered = answer.lower()
    if judge_mode == "negate" and (" not " in " " + lowered + " " or "never " in lowered):
        print(json.dumps({"stated": []}))
        sys.exit(0)
    seen = words_in(answer)
    for concept in request.get("concepts", []):
        words = [word.lower() for word in concept.get("words", [])]
        # Synonym expansion stands in for a model that reads meaning, not spelling.
        for word in list(words):
            words.extend(SYNONYMS.get(word, []))
        hit = next((word for word in words if word in seen), None)
        if hit is None:
            continue
        position = lowered.find(hit)
        quote = answer[max(0, position - 10) : position + len(hit) + 10].strip()
        stated.append({"concept": concept["label"], "quote": quote})
    print(json.dumps({"stated": stated}))
    sys.exit(0)

if task == "judge_answer_options":
    import re

    answer = request.get("answer", "")
    options_mode = os.environ.get("FAKE_OPTIONS_MODE", "semantic")
    if options_mode == "bad_id":
        print(json.dumps({"choices": [{"id": 99, "confidence": 0.9}]}))
        sys.exit(0)
    if options_mode == "bad_confidence":
        print(json.dumps({"choices": [{"id": 0, "confidence": 1.7}]}))
        sys.exit(0)
    if options_mode == "wrong_shape":
        print(json.dumps({"stated": []}))
        sys.exit(0)
    lowered = answer.lower()
    seen = words_in(answer)
    confidence = 0.35 if options_mode == "unsure" else 0.9
    if options_mode == "negate" and (" not " in " " + lowered + " " or "never " in lowered):
        print(json.dumps({"choices": []}))
        sys.exit(0)
    choices = []
    for option in request.get("options", []):
        parts = [str(option.get("label", "")).lower()]
        parts.extend(str(word).lower() for word in option.get("words", []))
        words = [word for part in parts for word in re.findall(r"[a-z0-9_]+", part) if len(word) >= 2]
        for word in list(words):
            words.extend(SYNONYMS.get(word, []))
        if any(word in seen for word in words):
            choices.append({"id": option["id"], "confidence": confidence})
    print(json.dumps({"choices": choices}))
    sys.exit(0)

if task == "follow_up":
    follow_mode = os.environ.get("FAKE_FOLLOWUP_MODE", "semantic")
    if follow_mode == "flaky":
        follow_mode = "unanchored" if count == 0 else "semantic"
    missing = request.get("missing") or []
    identifiers = request.get("identifiers") or []
    anchor = identifiers[0] if identifiers else (missing[0] if missing else "the code")
    gap = missing[0] if missing else "the design"
    if follow_mode == "personal":
        print(json.dumps({"question": "Are you married, and how old are you?", "reason": "Personal question."}))
        sys.exit(0)
    if follow_mode == "nopunct":
        print(json.dumps({"question": "Tell me more about %s and %s" % (anchor, gap), "reason": "Needs detail."}))
        sys.exit(0)
    if follow_mode == "unanchored":
        print(json.dumps({"question": "Could you explain the project a bit more clearly?", "reason": "The answer was short."}))
        sys.exit(0)
    if follow_mode == "repeat":
        asked = request.get("asked") or ["What does the project do?"]
        print(json.dumps({"question": asked[-1], "reason": "Ask again."}))
        sys.exit(0)
    question = "In %s, what actually handles %s, and what breaks without it?" % (anchor, gap)
    asked = [str(item).lower() for item in (request.get("asked") or [])]
    if question.lower() in asked:
        question = "Which file or function in %s shows how you handled %s, and how do you know?" % (anchor, gap)
    print(json.dumps({"question": question, "reason": "The answer did not state %s." % gap}))
    sys.exit(0)

if task == "resume_structure":
    lines = request.get("lines") or []
    mode = os.environ.get("FAKE_RESUME_MODE", "semantic")
    if mode == "invent":
        print(json.dumps({"projects": [{"name": "Invented Project", "url": "", "claims": [{"text": "I built a robot that flies", "quote": "I built a robot that flies"}]}]}))
        sys.exit(0)
    name = lines[0] if lines else "Project"
    claim_lines = [line for line in lines[1:] if len(line.split()) >= 3] or lines[:1]
    claims = [{"text": line, "quote": line} for line in claim_lines[:3]]
    print(json.dumps({"projects": [{"name": name, "url": "", "claims": claims}]}))
    sys.exit(0)

if task == "paragraph_requirements":
    import re
    lines = request.get("lines") or []
    mode = os.environ.get("FAKE_PARAGRAPH_MODE", "semantic")
    if mode == "invent":
        print(json.dumps({"requirements": [{"text": "Deploy Kubernetes clusters", "quote": "we run a server", "category": "required"}]}))
        sys.exit(0)
    items = []
    for line in lines:
        if re.search(r"\b(?:must|should|need|experience|proficien|able to|required)\b", line, re.IGNORECASE) and len(line.split()) >= 5:
            category = "preferred" if re.search(r"\b(?:nice to have|preferred|bonus|plus)\b", line, re.IGNORECASE) else "required"
            items.append({"text": line, "quote": line, "category": category})
        if len(items) == 4:
            break
    print(json.dumps({"requirements": items}))
    sys.exit(0)

if task == "classify_question":
    classify_mode = os.environ.get("FAKE_CLASSIFY_MODE", "semantic")
    terms = request.get("terms") or []
    if classify_mode == "bad_area":
        print(json.dumps({"area": "personality", "level": 2, "concepts": terms[:1]}))
        sys.exit(0)
    if classify_mode == "bad_level":
        print(json.dumps({"area": "understanding", "level": 9, "concepts": terms[:1]}))
        sys.exit(0)
    if classify_mode == "bad_term":
        print(json.dumps({"area": "design_reasoning", "level": 3, "concepts": ["kubernetes"]}))
        sys.exit(0)
    picked = terms[:3] if terms else []
    print(json.dumps({"area": "design_reasoning", "level": 3, "concepts": picked}))
    sys.exit(0)

items = []
for index, requirement in enumerate(request.get("requirements", [])):
    quote = requirement["quote"]
    width = 4 + (count if mode == "vary" else 0)
    text = " ".join(quote.split(" ")[:width])
    if mode == "invent" and index == 0:
        quote = "Kubernetes deployment on a managed cluster"
        text = "Deploys services to a managed Kubernetes cluster"
    if mode == "invisible":
        text = "\u202e" + text
    items.append({"text": text, "quote": quote})

if mode == "short":
    items = items[:-1]

print(json.dumps({"requirements": items}))
