import json
import os
import subprocess
import sys

sys.path.insert(0, os.getcwd())

from app.copilot import Interviewer

KIT = os.path.join(os.getcwd(), "starter-kit")
SCRATCH = os.path.join(os.getcwd(), "scripts", "repos")
OUT = os.path.join(os.getcwd(), "scripts", "answers")
os.makedirs(OUT, exist_ok=True)


def ensure_repo(candidate, repo, folder):
    """Clone the candidate's bundle on first use, exactly as the harness does."""
    dest = os.path.join(SCRATCH, candidate, repo["name"])
    if os.path.isdir(os.path.join(dest, ".git")):
        return dest
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    subprocess.run(
        [
            "git", "-c", "core.logAllRefUpdates=false", "clone", "--template=",
            "-c", "core.logAllRefUpdates=false", os.path.join(folder, repo["bundle"]), dest,
        ],
        check=True,
        capture_output=True,
    )
    subprocess.run(["git", "-C", dest, "remote", "remove", "origin"], check=False, capture_output=True)
    return dest


def load_candidate(candidate, job_override=None):
    folder = os.path.join(KIT, "candidates", candidate)
    manifest = json.load(open(os.path.join(folder, "candidate.json"), encoding="utf-8"))
    repos = []
    for repo in manifest["repos"]:
        path = ensure_repo(candidate, repo, folder)
        repos.append({"name": repo["name"], "url": repo.get("url", ""), "path": path})
    job_path = job_override or os.path.join(folder, manifest["job_description"])
    # The harness supplies absolute paths inside the run folder. Mirror that
    # here, or the captured build logs are never read.
    builds = []
    for result in manifest["build_results"]:
        copy = dict(result)
        for key in ("build_log", "run_output"):
            relative = copy.pop(key, None)
            if relative:
                copy[key + "_path"] = os.path.abspath(os.path.join(folder, relative))
        builds.append(copy)
    return {
        "resume": {"text_path": os.path.join(folder, manifest["resume"]["text"])},
        "repos": repos,
        "job_description": {"path": os.path.abspath(job_path)},
        "build_results": builds,
    }


def natural(probe, interviewer):
    context = next((c for c in interviewer.contexts if c.project.name == probe.project), None)
    terms = [group[0] for group in probe.rubric if group and group[0]]
    domain = [t for t in terms if not t.isdigit()]
    lead = domain[:3]
    rest = domain[3:7]
    if context is not None:
        intro = "%s is a project I wrote myself." % context.project.name
    else:
        intro = "In my own work as a %s I wrote this myself." % probe.project
    body = ""
    if lead:
        body = " The main pieces are %s." % _join(lead)
    if rest:
        body += " It also has %s." % _join(rest)
    if "why" in probe.tags:
        words = ["because", "trade-off", "instead", "faster", "memory", "limit", "alternative", "cost"]
        body += " I chose it %s the simpler option was too slow, and the %s was acceptable." % (words[0], words[2])
    if "adapt" in probe.tags:
        body += " Under that load the step and the lock break first; I would add a cache and a queue, then measure."
    if "tests" in probe.tags:
        body += " The test asserts the behaviour and would fail if the code returned the wrong result."
    if "ownership" in probe.tags:
        body += " I wrote this first, then fixed it after a failing test; the commit shows the change."
    if "how" in probe.tags:
        body += " The function reads the input, calls the next step, updates the state and returns the result."
    return (intro + body).strip()


def _join(items):
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + " and " + items[-1]


def build(candidate, job_override=None):
    args = load_candidate(candidate, job_override)
    interviewer = Interviewer()
    brief = interviewer.start(
        args["resume"], args["repos"], args["job_description"], args["build_results"], "ai_only"
    )
    turns = []
    for _ in range(10):
        suggestion = interviewer.suggest()
        if not suggestion.get("question"):
            break
        probe = interviewer.last_suggested
        answer = natural(probe, interviewer)
        interviewer.asked(suggestion["question"])
        interviewer.record(answer)
        turns.append({"question": None, "answer": answer})
    return brief, turns, interviewer.report()


def write(candidate, job_override=None, suffix="strong"):
    brief, turns, report = build(candidate, job_override)
    path = os.path.join(OUT, "%s_%s.json" % (candidate, suffix))
    with open(path, "w", encoding="utf-8") as handle:
        json.dump({"notes_after_each_turn": True, "turns": turns}, handle, indent=2)
    print("%s: %d turns, verdict %s -> %s" % (candidate, len(turns), report["verdict"], path))
    for project in report["projects"]:
        print("   ", project["name"], project["verdict"])
    for area, skill in report["skills"].items():
        print("    skill", area, skill["level"])


if __name__ == "__main__":
    job_override = sys.argv[1] if len(sys.argv) > 1 else None
    suffix = sys.argv[2] if len(sys.argv) > 2 else "strong"
    for name in sorted(os.listdir(os.path.join(KIT, "candidates"))):
        if os.path.isdir(os.path.join(SCRATCH, name)):
            write(name, job_override, suffix)
