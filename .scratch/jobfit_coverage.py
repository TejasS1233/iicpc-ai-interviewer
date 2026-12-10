import os
import sys

sys.path.insert(0, os.getcwd())

from app.engine import probes
from app.engine import resume as resume_mod
from app.engine.repo import RepoFacts

KIT = os.path.join(os.getcwd(), "starter-kit")
for cand in sorted(os.listdir(os.path.join(KIT, "candidates"))):
    base = os.path.join(".scratch", "repos", cand)
    if not os.path.isdir(base):
        continue
    doc = resume_mod.parse(os.path.join(KIT, "candidates", cand, "resume.txt"))
    reqs = resume_mod.requirement_lines(os.path.join(KIT, "candidates", cand, "job_description.md"))
    print("=" * 70)
    print(cand, doc.name, "| %d requirements" % len(reqs))
    for project in doc.projects:
        folder = os.path.join(base, os.path.basename(project.url))
        facts = RepoFacts.load(os.path.basename(folder), folder)
        matched = []
        for index, req in enumerate(reqs):
            if probes._requirement_match(facts, req) is not None:
                matched.append(index)
        print("   %-16s matched %s" % (project.name, matched))
