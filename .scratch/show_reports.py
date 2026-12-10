import json
import os

KIT = os.path.join(os.getcwd(), "starter-kit")

for candidate in sorted(os.listdir(os.path.join(KIT, "runs"))):
    if not candidate.startswith("v2-"):
        continue
    folder = os.path.join(KIT, "runs", candidate)
    transcript = json.load(open(os.path.join(folder, "transcript.json"), encoding="utf-8"))
    report = None
    for call in transcript["calls"]:
        if call["method"] == "report" and call.get("result"):
            report = call["result"]
    if report is None:
        continue
    print("=" * 80)
    print(candidate, "| overall verdict:", report["verdict"])
    for project in report["projects"]:
        print("   project %-14s %-12s evidence=%d" % (project["name"], project["verdict"], len(project.get("evidence") or [])))
    for area, skill in report["skills"].items():
        print("   skill %-18s level=%s evidence=%d" % (area, skill["level"], len(skill.get("evidence") or [])))
    for entry in report["job_fit"]:
        if entry["level"] is not None:
            print("   jobfit level=%s %s" % (entry["level"], entry["requirement"][:70]))
    notes = [call["result"] for call in transcript["calls"] if call["method"] == "notes" and call.get("result")]
    if notes:
        last = notes[-1]
        print("   notes verified=%d contradicted=%d unclear=%d" % (
            len(last["verified"]), len(last["contradicted"]), len(last["unclear"])))
        for note in last["contradicted"][:2]:
            print("      CONTRADICTED:", note["text"][:130])
    print("   summary:", report["summary"][:200])
