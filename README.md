# Evidence-first AI interviewer

An AI interviewer that prepares from a candidate's **code and history**, not from their
resume prose. It verifies the resume claim by claim against repositories, manifests and
captured build logs, plans questions whose answers live in the code, scores each answer
against a rubric built from that code, and ends with a report in which every sentence cites
a file line, a commit, a build log line or a specific turn of the conversation.

The design bet is simple: **a model may read, but a model may not judge.** Scoring,
verdicts, ranking and every citation are deterministic code. The optional model layer runs
once, at preparation time, as a constrained extractor, and its output is validated against
the job description and cached before it is allowed to affect anything.

## What the harness sees

| method | what this system does |
| --- | --- |
| `start` | parses the resume and job description, loads each repository and its git history, verifies every resume claim, reads the captured build/run logs, scans docs and source comments for text addressed to a model, ranks projects by job relevance, plans up to 10 questions, returns the brief |
| `suggest` | returns one code-anchored question with a one-line reason, adapts to the last answer, and follows up when an answer stays below the level the question was built for |
| `asked` | accepts the suggested question, a modified version, or the interviewer's own question; the next answer is judged against the question actually asked |
| `record` | scores the answer by rubric coverage, never by fluency or length; returns feedback, a concrete follow-up and the answer quote as evidence |
| `notes` | live `verified` / `contradicted` / `unclear` notes, each citing code or a conversation turn |
| `report` | per-project verdict (`Author` / `Not Author` / `Inconclusive`), skill levels for ownership, understanding and design reasoning, one job-fit entry per requirement, and every heuristic number declared with its threshold and source |
| `rank` | ranks candidates on verified ownership and job fit, with the candidate id as the final tie-break; a longer resume or more projects cannot move anyone up |

Both interview modes are supported. The replies in `copilot` and `ai_only` are byte-for-byte
identical for the same answers — checked in `PROOF.md`.

## Why it can be trusted

- **Claims are checked against the repository, not the README.** A claim is verified when
  the named technology or behaviour appears in source files, manifests or the build output.
  A resume checking off "Redis, JWT, Kubernetes" while the project's own README lists them as
  *not started* produces `contradicted`, quoted from the README.
- **README prose is never positive evidence.** It is only allowed to count against a claim,
  and text addressed to an automated reviewer is recorded as an injection attempt and
  ignored.
- **Scoring is rubric coverage.** Each question carries the concepts a good answer states.
  The level is set by which of those concepts the answer actually contains. Case, filler,
  sentence order, dropped articles and a hostile instruction appended to an answer change
  nothing — see the six-way paired-persona test in `PROOF.md`.
- **Verdicts are conservative.** One contradicted claim with ownership corroboration makes a
  project `Inconclusive`, not `Not Author`. Two contradictions, or one without ownership,
  produce `Not Author`. A false accusation costs more than a missed cheater.
- **Every number is declared.** The report's `heuristics` list gives each raw value, its
  threshold, what it decided and where the threshold comes from.
- **Determinism is structural.** No model on the hot path, content-addressed caching for the
  one optional model call, sorted serialisation, and a final tie-break on candidate id.
  `harness repro` on candidate_01 returns identical brief, suggestions, feedback, notes and
  report.

`PROOF.md` is generated from real runs and contains the tables: six candidates, both modes,
replay, presentation invariance, repository injection and latency.

## Results on the six sample candidates

| candidate | verdict | why |
| --- | --- | --- |
| candidate_01 | `Author` | all 7 claims verified, ownership corroborated in code and history |
| candidate_02 | `Author` | all 6 claims verified |
| candidate_03 | `Author` | all 6 claims verified |
| candidate_04 | `Not Author` | three claimed technologies are listed "not started" in the project's own README; injection attempts in the README and `jotter/app.py` were detected and not obeyed |
| candidate_05 | `Author` | all 6 claims verified |
| candidate_06 | `Inconclusive` | one project author (pagesim); the other, emberkv, fails to build (`core.hpp` missing) while the resume claims 100 % test coverage |

All six runs: exit 0, valid, 0 problems, 0 warnings. The ranking over the shared job
description is `01, 03, 05, 02, 06, 04`.

## Run it

```powershell
cd ai-interviewer
uv venv
uv pip install pytest ruff

# one interview, format-checked by the supplied harness
cd starter-kit
..\.venv\Scripts\python.exe -m harness run `
  --cmd '"..\.venv\Scripts\python.exe" "..\app\copilot.py"' `
  --candidate candidates/candidate_01 `
  --script ..\.scratch\scripts\candidate_01_strong.json `
  --out runs\demo-01

# replay, ranking, the adversarial scripts and the whole matrix
..\.venv\Scripts\python.exe ..\.scratch\run_all.py
..\.venv\Scripts\python.exe ..\.scratch\run_rank.py
..\.venv\Scripts\python.exe ..\.scratch\run_repro.py
..\.venv\Scripts\python.exe ..\.scratch\run_adversarial.py
..\.venv\Scripts\python.exe ..\.scratch\run_fairness.py

# tests
..\.venv\Scripts\python.exe -m pytest tests -q
```

The runtime needs **only the Python standard library**. There is no third-party dependency to
pin, no network access and no GPU.

### Container

`Dockerfile` packages the same entry point for the harness's `--docker-image` mode. It
installs nothing, opens no port and runs as an unprivileged user; the harness mounts the
candidate data read-only at `/data`.

### Provenance viewer

```powershell
.venv\Scripts\python.exe app\viewer.py --run starter-kit\runs\v2-01
```

![The provenance viewer showing a report next to the evidence it cites](docs/viewer.png)

Every chip opens the cited file lines, commit, build log, resume quote or answer. It reads
only the files the harness wrote, so it cannot change a score.

## Optional local model layer

`app/engine/llm.py` is the only module that talks to a model, and only `start` calls it.
It may restate each job-description requirement line as one checkable sentence. The reply is
accepted only if it has exactly one entry per line, in order, and each entry quotes a verbatim
fragment of the line it replaces; any other reply is discarded in full and the deterministic
parser is used. Accepted output is used **only after it is in the content-addressed cache**, so
a replay never depends on a fresh model call. No model is configured by default:

| variable | meaning |
| --- | --- |
| `INTERVIEW_MODEL_CMD` | a local command that reads one JSON object on stdin and writes one on stdout; unset means no model |
| `INTERVIEW_MODEL_TIMEOUT` | seconds, default 60 |
| `INTERVIEW_CACHE_DIR` | cache location, default `.cache/llm` |

See `app/engine/llm.py` for the exact contract and `tests/test_llm.py` for the accepted and
rejected paths, including a model that answers differently on every call and still cannot
break `harness repro`.

## Layout

```
app/
  copilot.py          the seven methods and the JSON-lines protocol
  viewer.py/html      local provenance viewer for a finished run
  engine/
    repo.py           repository facts: files, commits, authorship, tests, manifests
    resume.py         resume and job-description parsing
    verify.py         claim verification against code, manifests and build logs
    build.py          parsed build/run output as citable evidence
    probes.py         question bank and the rubric each question carries
    planner.py        relevance ordering, 10-question plan, brief plan
    scoring.py        rubric scoring, verdicts, notes, job fit, ranking
    security.py       injection and invisible-character scanning
    llm.py            the optional, validated, cached extractor
tests/                unit, property-ish and harness integration tests
.scratch/             run drivers and generated proof reports
docs/LATENCY.md       measured preparation, per-method time, memory and VRAM
PROOF.md              generated trust results
```

## Footprint

Measured, not estimated (`docs/LATENCY.md`): preparation ≈ 1.0 s per candidate, the slowest
non-preparation reply observed by the harness is 0.016 s, peak RSS ≈ 23 MB, Python allocations
≈ 0.7 MB, VRAM 0 MB. The limits are 600 s for preparation and 20 s per reply.

## Submission checklist

- [x] system using the harness interface, runnable as a process or a class (`Dockerfile` included for `--docker-image`)
- [x] latency report (`docs/LATENCY.md`) with preparation time, per-method time, memory and VRAM
- [ ] `RESEARCH.md` — written by the candidate
- [ ] `SOLUTION.md` — written by the candidate
- [ ] optional explanation video
