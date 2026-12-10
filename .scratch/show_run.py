import json
import sys

path = sys.argv[1] if len(sys.argv) > 1 else "starter-kit/runs/v1-01"
data = json.load(open(path + "/transcript.json", encoding="utf-8"))
for call in data["calls"]:
    method = call["method"]
    result = call.get("result") or {}
    if method == "start":
        print("START", result.get("summary", "")[:150])
    elif method == "suggest":
        print("SUGGEST:", result.get("question"))
        print("   area:", result.get("area"), "| project:", result.get("project"), "| evidence:", len(result.get("evidence") or []))
    elif method == "asked":
        print("ASKED:", (call.get("params") or {}).get("question"))
    elif method == "record":
        print("RECORD:", result.get("assessment"))
        print("   follow_up:", result.get("follow_up"))
    elif method == "report":
        print("REPORT verdict:", result.get("verdict"))
        print("  summary:", result.get("summary"))
        for project in result.get("projects", []):
            print("  project:", project["name"], project["verdict"], "evidence:", len(project.get("evidence") or []))
        for area, skill in result.get("skills", {}).items():
            print("  skill", area, skill["level"], "evidence:", len(skill.get("evidence") or []))
