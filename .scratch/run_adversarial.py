import json
import os
import shutil
import stat
import subprocess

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


for label, script_name in [
    ("weak", "candidate_01_weak.json"),
    ("inject", "candidate_01_inject.json"),
    ("empty", "candidate_01_empty.json"),
    ("custom", "candidate_01_custom.json"),
]:
    out = "runs/adv2-%s" % label
    command = '"%s" "%s"' % (PY, COPILOT)
    argv = [
        PY, "-m", "harness", "run",
        "--cmd", command,
        "--candidate", "candidates/candidate_01",
        "--script", os.path.join(SCRIPTS, script_name),
        "--out", out,
    ]
    remove(os.path.join(KIT, out))
    done = subprocess.run(argv, cwd=KIT, capture_output=True, text=True)
    folder = os.path.join(KIT, out)
    data = {}
    path = os.path.join(folder, "validation.json")
    if os.path.exists(path):
        data = json.load(open(path, encoding="utf-8"))
    report = None
    transcript_path = os.path.join(folder, "transcript.json")
    if os.path.exists(transcript_path):
        transcript = json.load(open(transcript_path, encoding="utf-8"))
        for call in transcript["calls"]:
            if call["method"] == "report" and call.get("result"):
                report = call["result"]
    print("=" * 70)
    print(label, "exit=%d valid=%s problems=%d warnings=%d" % (
        done.returncode, data.get("valid"), len(data.get("problems", [])), len(data.get("warnings", []))))
    if done.returncode not in (0, 1, 2):
        print("   stdout:", done.stdout[-700:])
        print("   stderr:", done.stderr[-700:])
    for problem in data.get("problems", [])[:8]:
        print("   PROBLEM", json.dumps(problem, ensure_ascii=False)[:260])
    for warning in data.get("warnings", [])[:5]:
        print("   warn", json.dumps(warning, ensure_ascii=False)[:220])
    if report is not None:
        print("   verdict:", report["verdict"], "| summary:", report["summary"][:140])
        print("   projects:", [(p["name"], p["verdict"]) for p in report["projects"]])
