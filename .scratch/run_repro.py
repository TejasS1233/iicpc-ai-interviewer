import os
import subprocess

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KIT = os.path.join(ROOT, "starter-kit")
PY = os.path.join(ROOT, ".venv", "Scripts", "python.exe")
COPILOT = os.path.join(ROOT, "app", "copilot.py")
SCRIPT = os.path.join(ROOT, ".scratch", "scripts", "candidate_01_strong.json")

command = '"%s" "%s"' % (PY, COPILOT)
argv = [PY, "-m", "harness", "repro", "--cmd", command, "--candidate", "candidates/candidate_01", "--script", SCRIPT]
done = subprocess.run(argv, cwd=KIT, capture_output=True, text=True)
print(done.stdout[-3000:])
print("EXIT", done.returncode)
if done.stderr:
    print(done.stderr[-1000:])
