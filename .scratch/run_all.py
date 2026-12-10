import json
import os
import shutil
import stat
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KIT = os.path.join(ROOT, "starter-kit")
PY = os.path.join(ROOT, ".venv", "Scripts", "python.exe")
COPILOT = os.path.join(ROOT, "app", "copilot.py")
SCRIPTS = os.path.join(ROOT, ".scratch", "scripts")


def remove(path):
    """Remove a run folder; the harness writes read-only files on Windows."""
    if not os.path.isdir(path):
        return
    for root, _dirs, files in os.walk(path):
        for name in files:
            try:
                os.chmod(os.path.join(root, name), stat.S_IWRITE)
            except OSError:
                pass
    shutil.rmtree(path, ignore_errors=True)

targets = []
mode = None
suffix = ""
for argument in sys.argv[1:]:
    if argument.startswith("mode="):
        mode = argument.split("=", 1)[1]
    elif argument.startswith("suffix="):
        suffix = argument.split("=", 1)[1]
    else:
        targets.append(argument)
if not targets:
    targets = [
        "candidate_01",
        "candidate_02",
        "candidate_03",
        "candidate_04",
        "candidate_05",
        "candidate_06",
    ]

for candidate in targets:
    out = "runs/v2-%s%s" % (candidate.split("_")[1], suffix)
    script = os.path.join(SCRIPTS, "%s_strong.json" % candidate)
    command = '"%s" "%s"' % (PY, COPILOT)
    argv = [
        PY, "-m", "harness", "run",
        "--cmd", command,
        "--candidate", "candidates/" + candidate,
        "--script", script,
        "--out", out,
    ]
    if mode:
        argv += ["--mode", mode]
    remove(os.path.join(KIT, out))
    done = subprocess.run(argv, cwd=KIT, capture_output=True, text=True)
    folder = os.path.join(KIT, out)
    problems = []
    warnings = []
    if os.path.exists(os.path.join(folder, "validation.json")):
        data = json.load(open(os.path.join(folder, "validation.json"), encoding="utf-8"))
        problems = data.get("problems", [])
        warnings = data.get("warnings", [])
    print("%s exit=%d valid=%s problems=%d warnings=%d" % (candidate, done.returncode, not problems, len(problems), len(warnings)))
    for problem in problems[:6]:
        print("   PROBLEM", json.dumps(problem, ensure_ascii=False)[:300])
    for warning in warnings[:4]:
        print("   warn", json.dumps(warning, ensure_ascii=False)[:220])
