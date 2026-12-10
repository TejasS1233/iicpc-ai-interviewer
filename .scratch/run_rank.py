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
JD = os.path.join("ranking", "job_description.md")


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

command = '"%s" "%s"' % (PY, COPILOT)
runs = []
for index in range(1, 7):
    candidate = "candidate_%02d" % index
    out = "runs/rank-%02d" % index
    remove(os.path.join(KIT, out))
    argv = [
        PY, "-m", "harness", "run",
        "--cmd", command,
        "--candidate", "candidates/" + candidate,
        "--job-description", JD,
        "--script", os.path.join(SCRIPTS, "%s_rank.json" % candidate),
        "--out", out,
    ]
    done = subprocess.run(argv, cwd=KIT, capture_output=True, text=True)
    folder = os.path.join(KIT, out)
    data = json.load(open(os.path.join(folder, "validation.json"), encoding="utf-8")) if os.path.exists(
        os.path.join(folder, "validation.json")) else {}
    print("%s exit=%d valid=%s problems=%d warnings=%d" % (
        candidate, done.returncode, data.get("valid"), len(data.get("problems", [])), len(data.get("warnings", []))))
    if done.returncode not in (0, 1):
        print("   stdout:", done.stdout[-600:])
        print("   stderr:", done.stderr[-600:])
    for problem in data.get("problems", [])[:5]:
        print("   PROBLEM", json.dumps(problem, ensure_ascii=False)[:240])
    runs.append(out)

argv = [PY, "-m", "harness", "rank", "--cmd", command, "--runs"] + runs + ["--out", "runs/ranking"]
remove(os.path.join(KIT, "runs/ranking"))
done = subprocess.run(argv, cwd=KIT, capture_output=True, text=True)
print("=" * 70)
print(done.stdout[-4000:])
print("RANK EXIT", done.returncode)
if done.stderr:
    print(done.stderr[-1500:])
