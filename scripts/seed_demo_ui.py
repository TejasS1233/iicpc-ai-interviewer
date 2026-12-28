"""Seed one complete demo interview run for the local web UI.

Run this once, then open the UI:

    python -m app.cli demo --runs-dir ui-runs
    python -m app.cli ui --runs-dir ui-runs

The script clones the two local candidate_01 repository bundles into a
temporary folder, runs a deterministic 10-turn interview through the same
``UiApp`` methods the browser calls, and writes the finished run under the
runs folder. It needs no model and no network.
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app import ui  # noqa: E402

CANDIDATE = ROOT / "starter-kit" / "candidates" / "candidate_01"

ANSWERS = {
    "what_selfchat": (
        "selfchat is a Python command-line notes tool that I wrote using only the standard library. "
        "It stores notes in an append-only file with one JSON object per line, so a cut-off save cannot damage older notes. "
        "It has tags such as #shopp, word search, pinning, a chat mode and a Markdown export."
    ),
    "what_raft": (
        "Tlawng Raft is a browser game I built in plain JavaScript with a canvas and no libraries or build step. "
        "You move the raft left and right with the arrow keys or touch. It uses a fixed timestep of 1/60 second "
        "and a seeded random number generator, so any river can be replayed from its number. It has pause, touch controls "
        "and a best score kept in the browser."
    ),
    "how_search": (
        "find first calls words(query) to split the query into query_words with a regex. If there are no query words, "
        "it returns an empty list. Then a loop over messages calls score for each message. score reads the words of the "
        "note text and checks that every query word matches a note word by startswith; if one query word has zero hits "
        "it returns 0. find keeps the messages with points above 0, then sorts them by points and message id in reverse "
        "and returns the messages."
    ),
    "own_selfchat": (
        "The word search and the append-only store took the longest. My first commits added the basic add and list "
        "commands; then I changed the store to skip a cut-off JSON line and wrote more tests; later I added tags and "
        "the Markdown export. I wrote the first version in one file, then refactored it into selfchat/store.py and "
        "selfchat/search.py. I rewrote the search so every query word matches by startswith and newer notes come first."
    ),
    "why_repl": (
        "The constant LAST_DEFAULT = 5 is the default count for /last. I chose 5 instead of a bigger number because "
        "five notes fit on one short screen. Search uses its own query words separately, so the default only affects "
        "display. If it were halved to 2 or 3, /last would show fewer notes and you would type /last 10 more often; "
        "the cost is one extra argument and memory is tiny."
    ),
    "tests": (
        "test_notes_survive_a_new_store_object protects that notes and their #keep tag survive when a new Store object "
        "reads the file again. It calls add, then creates a new Store on the same path and checks the text and tags with "
        "assertEqual. If the store stopped writing tags to disk or read the file in the wrong place, the assertion would "
        "fail and the test would break. The temporary folder in setUp gives each test a clean notes.jsonl file."
    ),
    "adapt": (
        "If the daily run has to finish in half the time, the first bottleneck is search: find reads every message and "
        "every word of each note on each query, so the cost grows with the file. I would add an index from word to note "
        "id so a query does not scan all notes, then cache the store in memory and limit the scan. I would know it "
        "helped by timing the same query words before and after on a large notes.jsonl file."
    ),
    "own_raft": (
        "The rendering and the game loop took the longest. My first commits drew a simple raft; then I changed the "
        "physics and added rocks and the seeded random world. I wrote a bot and tests, and later refactored the drawing "
        "into src/render.js, where I changed the canvas fillStyle calls. The commit history shows the balance fixes and "
        "the test additions."
    ),
    "render": (
        "render reads the current world and raft state. It sets ctx.fillStyle and calls ctx.fillRect for each element: "
        "the river, the logs and the raft. The function clears the canvas, then loops over the rocks to draw them, then "
        "draws the raft and the HUD, and returns nothing."
    ),
    "why_config": (
        "1 / 60 is the fixed timestep because I chose a fixed step of 1/60 second so the physics runs the same on any "
        "screen. The alternative is a variable step, but that makes the raft faster or slower on a slow machine and the "
        "seeded world replay would differ. The trade-off is that rendering must skip or repeat frames on a fast display."
    ),
    "job_python": (
        "The Python requirement is shown by selfchat, which is a set of clear, tested scripts written in Python. "
        "The store reads and writes JSON data files, one JSON object per line, so a partial write cannot corrupt "
        "older notes, and the export script transforms notes into a Markdown file. I built it that way because the "
        "standard library is enough for small data files and a plain text format is easy to test; the unittest "
        "tests cover the store, the parser and the export."
    ),
    "data_pipeline": (
        "The input is the notes file and the output is a sorted list from find, so the result is a set of matching notes. "
        "First extract reads each JSON line, then transform splits the query words, then load returns the result list. "
        "I also validate each line with a check and a test that skips a cut-off line."
    ),
    "data_quality": (
        "I wrote the data quality check myself and added it to the store tests. The check catches a duplicate note id "
        "or a missing tag in the JSON line, and it raises an alert in the test. I fixed the store and changed the parser "
        "so a bad line is skipped."
    ),
    "data_choice": (
        "I chose an append-only JSON Lines file because it is cheap and the reason is that the notes are small and a "
        "plain file is easy to test. I rejected a SQL database or warehouse because the cost and scale of a server was "
        "too much, and the file is faster to start."
    ),
    "data_sql": (
        "I wrote SQL queries with joins and grouping against a relational database in my data project. I used "
        "subqueries to filter rows, and I can explain what a query returns and how the database runs it."
    ),
    "data_etl": (
        "I built an ETL pipeline that runs the extract, transform and load steps. It reads each JSON line, then "
        "cleans the rows, then loads the result. If a run fails, the pipeline can run again and behaves the same "
        "after a failure because it skips a cut-off line."
    ),
    "data_database": (
        "In my own project I have experience with a relational database: I used SQLite to design the tables and "
        "stored notes there, and PostgreSQL in a course project. I chose the types and keys for each table."
    ),
    "data_schedule": (
        "I wrote a cron job that scheduled the export as an automated workflow tool. For example, it runs every "
        "night and retries a job that fails, so the scheduling experience is concrete."
    ),
    "fallback": (
        "I wrote selfchat by myself in Python with 61 unittest tests, and Tlawng Raft by myself in JavaScript with 30 "
        "Node.js tests. I chose a fixed timestep and a seeded random generator for the game, and an append-only JSON "
        "Lines file for the notes so a cut-off save cannot corrupt older notes."
    ),
}


def answer_for(question: str) -> str:
    lowered = question.lower()
    if "selfchat do" in lowered:
        return ANSWERS["what_selfchat"]
    if "tlawng raft do" in lowered:
        return ANSWERS["what_raft"]
    if "selfchat/search.py" in lowered:
        return ANSWERS["how_search"]
    if "src/render.js" in lowered:
        return ANSWERS["render"]
    if "repl.py" in lowered:
        return ANSWERS["why_repl"]
    if "config.js" in lowered:
        return ANSWERS["why_config"]
    if "test_store.py" in lowered:
        return ANSWERS["tests"]
    if "daily run" in lowered:
        return ANSWERS["adapt"]
    if "13 commits" in lowered:
        return ANSWERS["own_selfchat"]
    if "21 commits" in lowered:
        return ANSWERS["own_raft"]
    if "the job asks for python" in lowered:
        return ANSWERS["job_python"]
    if "the job asks for sql" in lowered:
        return ANSWERS["data_sql"]
    if "etl or data pipeline" in lowered or "the job asks for etl" in lowered:
        return ANSWERS["data_pipeline"] if "etl pipelines" not in lowered else ANSWERS["data_etl"]
    if "data quality check" in lowered or "the job asks for data quality" in lowered:
        return ANSWERS["data_quality"]
    if "storage or processing tool" in lowered:
        return ANSWERS["data_choice"]
    if "the job asks for experience with a relational database" in lowered:
        return ANSWERS["data_database"]
    if "the job asks for experience with scheduling" in lowered:
        return ANSWERS["data_schedule"]
    return ANSWERS["fallback"]


def _clone_bundle(bundle: Path, target: Path) -> None:
    if shutil.which("git") is None:
        raise OSError("git is needed to seed the demo repositories")
    done = subprocess.run(
        ["git", "-c", "safe.directory=*", "clone", "--quiet", "--template=", "-c", "core.logAllRefUpdates=false", str(bundle), str(target)],
        capture_output=True,
        text=True,
        timeout=60,
    )
    if done.returncode != 0:
        raise OSError("could not clone %s: %s" % (bundle, done.stderr.strip()))


def seed(runs_dir: str, max_questions: int = 10) -> dict:
    runs_path = os.path.abspath(runs_dir)
    os.makedirs(runs_path, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="evident-demo-") as workspace:
        repos = []
        for name, bundle_name in (("Tlawng Raft", "tlawng-raft.bundle"), ("selfchat", "selfchat.bundle")):
            target = Path(workspace) / bundle_name.replace(".bundle", "")
            _clone_bundle(CANDIDATE / "repos" / bundle_name, target)
            repos.append({"name": name, "path": str(target)})
        app = ui.UiApp(runs_dir=runs_path)
        session = app.start_session(
            {
                "resume": {"path": str(CANDIDATE / "resume.txt")},
                "job": {"path": str(CANDIDATE / "job_description.md")},
                "mode": "copilot",
                "repos": repos,
                "build_results": [],
            }
        )
        sid = session["id"]
        for _turn in range(max_questions):
            suggestion = app.suggest(sid)
            question = suggestion.get("question")
            if not question:
                break
            app.asked(sid, {})
            app.record(sid, {"answer": answer_for(question)})
        finished = app.finish(sid)
        report = finished.get("report") or {}
        return {
            "run_id": finished.get("id") or finished.get("run_id"),
            "runs_dir": runs_path,
            "verdict": report.get("verdict"),
            "questions": report.get("answers_graded", 0),
        }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs-dir", default=os.path.join(ROOT, "ui-runs"))
    args = parser.parse_args(argv)
    result = seed(args.runs_dir)
    print("seeded run %s under %s" % (result["run_id"], result["runs_dir"]))
    print("verdict: %s, questions: %s" % (result["verdict"], result["questions"]))
    print("open the UI with: python -m app.cli ui --runs-dir %s" % args.runs_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
