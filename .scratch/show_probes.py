import os
import sys

sys.path.insert(0, os.getcwd())

from app.engine import probes
from app.engine import resume as resume_mod
from app.engine.repo import RepoFacts

cand = sys.argv[1] if len(sys.argv) > 1 else "candidate_01"
base = os.path.join(".scratch", "repos", cand)
doc = resume_mod.parse(os.path.join("starter-kit", "candidates", cand, "resume.txt"))
reqs = resume_mod.requirement_lines(os.path.join("starter-kit", "candidates", cand, "job_description.md"))
for project in doc.projects:
    folder = os.path.join(base, os.path.basename(project.url))
    facts = RepoFacts.load(os.path.basename(folder), folder)
    print("=" * 100)
    print(project.name, "|", facts.name, "| core candidates")
    built = probes.build_probes(facts, project, reqs, doc.name)
    for probe in built:
        print("[%s L%d %s] %s" % (probe.area, probe.level, probe.key, probe.question))
        print("    rubric groups:", len(probe.rubric), [group[0] for group in probe.rubric][:8])
        print("    evidence:", [(e.get("type"), e.get("path") or e.get("commit", "")[:8], e.get("start_line")) for e in probe.evidence])
