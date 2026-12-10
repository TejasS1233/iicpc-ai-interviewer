import os
import sys

sys.path.insert(0, os.getcwd())

from app.engine import repo as repo_mod
from app.engine import resume as resume_mod
from app.engine import verify

totals = {"verified": 0, "contradicted": 0, "unverifiable": 0}
for cand in sorted(os.listdir(os.path.join("starter-kit", "candidates"))):
    base = os.path.join(".scratch", "repos", cand)
    if not os.path.isdir(base):
        continue
    doc = resume_mod.parse(os.path.join("starter-kit", "candidates", cand, "resume.txt"))
    for project in doc.projects:
        folder = os.path.join(base, os.path.basename(project.url or "none"))
        facts = repo_mod.RepoFacts.load(os.path.basename(folder), folder)
        for claim in project.claims:
            verdict = verify.verify_claim(facts, claim, doc.name)
            totals[verdict.status] += 1
            if verdict.status == "contradicted":
                print("CONTRADICTED %s/%s: %s" % (cand, facts.name, claim.text))
                for check in verdict.checks:
                    if check.status == "contradicted":
                        print("    ->", check.detail)
print(totals)
