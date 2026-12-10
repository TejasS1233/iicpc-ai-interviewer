import json
import os
import subprocess

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KIT = os.path.join(ROOT, "starter-kit")
PY = os.path.join(ROOT, ".venv", "Scripts", "python.exe")
SCRIPT = os.path.join(ROOT, ".scratch", "scripts", "candidate_01_strong.json")

out = "runs/class-01"
argv = [
    PY, "-m", "harness", "run",
    "--class", "../app/copilot.py:Interviewer",
    "--candidate", "candidates/candidate_01",
    "--script", SCRIPT,
    "--out", out,
]
done = subprocess.run(argv, cwd=KIT, capture_output=True, text=True)
print(done.stdout[-2500:])
print("EXIT", done.returncode)
if done.stderr:
    print("STDERR:", done.stderr[-1500:])
path = os.path.join(KIT, out, "validation.json")
if os.path.exists(path):
    print(json.dumps(json.load(open(path, encoding="utf-8")), indent=2)[:1200])
