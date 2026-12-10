import os
import sys

sys.path.insert(0, os.getcwd())

from app.engine import repo as repo_mod
from app.engine import resume as resume_mod
from app.engine.util import content_terms

doc = resume_mod.parse(os.path.join("starter-kit", "candidates", "candidate_06", "resume.txt"))
project = doc.projects[0]
facts = repo_mod.RepoFacts.load("emberkv", os.path.join(".scratch", "repos", "candidate_06", "emberkv"))
claim = project.claims[0]
terms = content_terms(claim.text)
source = facts.source_terms()
print("CLAIM:", claim.text)
print("terms:", sorted(terms))
print("matched:", sorted(terms & source))
print("missing:", sorted(terms - source))
print("test count:", facts.test_function_count())
for item in facts.source_files[:5]:
    print(item.path, item.kind, len(item.lines))
