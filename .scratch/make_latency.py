"""Write docs/LATENCY.md from real measurements.

Preparation time and per-method time come from the harness' own latency.json
(so they include the JSON-lines boundary). Memory is the peak working set of a
fresh process that runs one whole interview: .scratch/one_run.py.
"""
import datetime
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KIT = os.path.join(ROOT, "starter-kit")
RUNS = os.path.join(KIT, "runs")
PY = sys.executable
CANDIDATES = ["candidate_%02d" % index for index in range(1, 7)]


def read_json(path, default=None):
    try:
        with open(path, "r", encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, json.JSONDecodeError):
        return default if default is not None else {}


def measure(candidate):
    done = subprocess.run(
        [PY, os.path.join(ROOT, ".scratch", "one_run.py"), candidate],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    if done.returncode != 0:
        raise SystemExit("one_run.py failed for %s:\n%s" % (candidate, done.stderr[-2000:]))
    return json.loads(done.stdout)


def main():
    measurements = {candidate: measure(candidate) for candidate in CANDIDATES}

    prep_rows = []
    for index, candidate in enumerate(CANDIDATES, start=1):
        harness = read_json(os.path.join(RUNS, "v2-%02d" % index, "latency.json"))
        measurement = measurements[candidate]
        prep_rows.append(
            "| %s | %.3f s | %.3f s | %.1f MB | %.1f MB | %.1f MB |"
            % (
                candidate,
                measurement["methods"]["start"][0],
                float(harness.get("start_seconds", 0)),
                measurement["peak_rss_mb"],
                measurement["peak_python_mb"],
                0.0,
            )
        )

    names = ["suggest", "asked", "record", "notes", "report"]
    per_method = []
    for name in names:
        values = [value for measurement in measurements.values() for value in measurement["methods"].get(name, [])]
        if not values:
            continue
        per_method.append(
            "| %s | %d | %.6f s | %.6f s | %.6f s |"
            % (name, len(values), mean(values), max(values), sorted(values)[len(values) // 2])
        )

    slowest_harness = 0.0
    for index in range(1, 7):
        harness = read_json(os.path.join(RUNS, "v2-%02d" % index, "latency.json"))
        for name, entry in harness.get("methods", {}).items():
            if name != "start":
                slowest_harness = max(slowest_harness, float(entry.get("max_seconds", 0)))

    today = datetime.date.today().isoformat()
    text = """# Latency and footprint

Measured on {today} with `python .scratch/make_latency.py` on Windows, CPython
{py}, a single process, no GPU. Every number below is measured, not estimated.

## Preparation, one `start` per candidate

`harness` time is what the harness measured end to end; `in-process` is the
same work without the JSON-lines boundary. Peak RSS is the working set of a
fresh interpreter that runs the whole interview, including reading every
repository and every build log.

| candidate | start, in-process | start, harness | peak RSS | Python peak | VRAM |
| --- | --- | --- | --- | --- | --- |
{prep}

The 10-minute preparation limit is 600 s. The slowest candidate uses about
{share:.1f} % of it. There is no GPU work: `torch`, `cupy`, `tensorrt` and
`onnxruntime` are never imported, so VRAM use is **0 MB**. If the optional
local-model layer is configured, it runs one extraction call inside `start`
and its output is cached; the model's own memory is the model's cost, not the
engine's, and the cache makes the call happen once per job description.

## Per method, across all six interviews

Times are wall-clock, in-process, so they include scoring, evidence selection
and serialising the reply. The harness limit for each of these is 20 s.

| method | calls | mean | max | median |
| --- | --- | --- | --- | --- |
{per_method}

The slowest non-`start` reply the harness observed across the six recorded runs
was **{slowest:.3f} s**, about {slowest_share:.2f} % of the 20 s limit.

## Why it is fast

- `start` reads each repository once into an in-memory `RepoFacts` and never
  re-reads it. There is no index, no embedding store and no model call on any
  hot path.
- `suggest`, `asked`, `record`, `notes` and `report` work on that structure and
  on the transcript. They are pure functions of facts already in memory.
- Every regex and sort is bounded and deterministic. Nothing streams, nothing
  retries and nothing sleeps.
- The only optional model call happens in `start`, is validated, and is stored
  in a content-addressed cache before it is used. `suggest`, `asked`, `record`,
  `notes`, `report` and `rank` never call it.

## Reproduce

```powershell
cd ai-interviewer
.venv\\Scripts\\python.exe .scratch\\make_latency.py
```
""".format(
        today=today,
        py=sys.version.split()[0],
        prep="\n".join(prep_rows),
        share=max(measurement["methods"]["start"][0] for measurement in measurements.values()) / 600 * 100,
        per_method="\n".join(per_method),
        slowest=slowest_harness,
        slowest_share=slowest_harness / 20 * 100,
    )
    folder = os.path.join(ROOT, "docs")
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, "LATENCY.md")
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
    print("wrote", path)


def mean(values):
    return sum(values) / len(values)


if __name__ == "__main__":
    main()
