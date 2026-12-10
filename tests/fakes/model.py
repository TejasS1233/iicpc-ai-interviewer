"""A fake local model for the tests.

It speaks the contract in app/engine/llm.py: one JSON request on stdin, one
JSON object on stdout. FAKE_MODE chooses how it behaves so the tests can check
both the accepted and the rejected paths. FAKE_COUNTER, when set, records one
line per call and makes "vary" return different text on every call — which is
what a non-deterministic model with a broken cache would do.
"""
import json
import os
import sys
import time

request = json.load(sys.stdin)
mode = os.environ.get("FAKE_MODE", "words")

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

if mode == "exit":
    sys.stderr.write("the model is unavailable\n")
    sys.exit(2)
if mode == "slow":
    time.sleep(3)
if mode == "prose":
    print("Sure. Here are the requirements you asked for:")
    sys.exit(0)

items = []
for index, requirement in enumerate(request["requirements"]):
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
