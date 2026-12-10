import os
import sys

sys.path.insert(0, os.getcwd())

from app.engine import repo as repo_mod
from app.engine import resume as resume_mod
from app.engine import verify

for cand in ("candidate_02", "candidate_03", "candidate_05", "candidate_06"):
    base = os.path.join(".scratch", "repos", cand)
    doc = resume_mod.parse(os.path.join("starter-kit", "candidates", cand, "resume.txt"))
    print("=" * 70)
    print(cand, "|", doc.name, "| projects:", [project.name for project in doc.projects])
    for project in doc.projects:
        folder = os.path.join(base, os.path.basename(project.url or "none"))
        facts = repo_mod.RepoFacts.load(os.path.basename(folder), folder)
        share = facts.author_share(doc.name)
        print("-", project.name, "| repo", facts.name, "| commits", facts.commit_count,
              "| tests", facts.test_function_count(), "| author share %.0f%%" % (share * 100),
              "| bulk %.2f" % facts.bulk_ratio())
        for claim in project.claims:
            verdict = verify.verify_claim(facts, claim, doc.name)
            print("   [%s] %s" % (verdict.status, claim.text[:92]))
            for check in verdict.checks:
                if check.status != "unverifiable" or check.kind in ("number", "history"):
                    print("        %-11s %-9s %s" % (check.kind, check.status, check.detail[:120]))
        for check in verify.history_checks(facts, doc.name):
            print("   [history %s] %s" % (check.status, check.detail[:130]))
