import os
import sys

sys.path.insert(0, os.getcwd())

from app.engine import probes
from app.engine import resume as resume_mod
from app.engine.repo import RepoFacts
from app.engine.util import content_terms

cand = sys.argv[1] if len(sys.argv) > 1 else "candidate_01"
base = os.path.join(".scratch", "repos", cand)
doc = resume_mod.parse(os.path.join("starter-kit", "candidates", cand, "resume.txt"))
reqs = resume_mod.requirement_lines(os.path.join("starter-kit", "candidates", cand, "job_description.md"))
for project in doc.projects:
    folder = os.path.join(base, os.path.basename(project.url))
    facts = RepoFacts.load(os.path.basename(folder), folder)
    print("=" * 90)
    print(project.name, "|", facts.name)
    for index, req in enumerate(reqs):
        anchors = content_terms(req.text) - probes.REQUIREMENT_WORDS
        per_file = {}
        for item in facts.source_files:
            if item.kind != "source":
                continue
            low = item.text.lower()
            present = {a for a in anchors if a in low}
            if present:
                per_file[item.path] = present
        print("\nREQ", index, repr(req.text[:70]))
        print("   anchors:", sorted(anchors))
        for path, present in sorted(per_file.items(), key=lambda kv: (-len(kv[1]), kv[0]))[:3]:
            print("      %-40s %d %s" % (path, len(present), sorted(present)))
        print("   matched:", probes._requirement_match(facts, req))
