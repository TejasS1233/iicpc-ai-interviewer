import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KIT = os.path.join(ROOT, "starter-kit")
PY = os.path.join(ROOT, ".venv", "Scripts", "python.exe")
COPILOT = os.path.join(ROOT, "app", "copilot.py")

candidate = sys.argv[1] if len(sys.argv) > 1 else "candidate_01"
out = sys.argv[2] if len(sys.argv) > 2 else "runs/v1-%s" % candidate

command = '"%s" "%s"' % (PY, COPILOT)
argv = [
    PY, "-m", "harness", "run",
    "--cmd", command,
    "--candidate", "candidates/" + candidate,
    "--script", "examples/scripts/demo_script.json",
    "--out", out,
]
done = subprocess.run(argv, cwd=KIT, capture_output=True, text=True)
print(done.stdout)
print(done.stderr[-4000:] if done.stderr else "")
print("exit:", done.returncode)
