# Local web UI

Evident is a local web UI for the whole interview flow: ingest a resume, job
description and repositories, run the interview, and read a report whose every
verdict, level and claim opens the evidence it cites. It is the same engine as
the harness and the CLI. No scoring logic lives in the UI.

```powershell
cd ai-interviewer
.venv\Scripts\python.exe -m app.cli ui --port 8770
```

The server binds `127.0.0.1` only and opens `http://127.0.0.1:8770/` in a
browser unless `--no-browser` is passed. Options:

| option | meaning |
| --- | --- |
| `--port` | port on 127.0.0.1, default 8770; `0` picks a free port |
| `--runs-dir` | folder for saved UI runs, default `ui-runs/` (or `INTERVIEW_UI_RUNS`) |
| `--no-browser` | do not open a browser |

The page is the built React app from `frontend/dist/` (React, TypeScript,
Vite and shadcn/ui). Its fonts, icons, scripts and styles are bundled locally,
so it makes no CDN or external request. The legacy single-page files in
`app/ui/` stay as a fallback when the build is missing. The Python runtime is
still the standard library only. To rebuild the UI, run `npm ci` and
`npm run build` in `frontend/`; `npm test` runs the frontend tests.

## Pages

| page | what it does |
| --- | --- |
| Overview | Saved run count, verified and contradicted claim totals, verdict mix, recent runs and quick actions |
| New interview | Resume, job description, review and start, plus a repositories step only when the resume has no repository links. Resume and job description accept upload, a server file path or pasted text. Repository links printed in the resume (project links and owner/repo links) become repository inputs automatically, so the setup goes straight from the job description to review; enable URL cloning there to fetch them, or edit the list to point at local folders. The parsed preview shows name, contact, confidence, warnings, confirmation prompts, projects, experience, tiered items and skills before you continue. A multi-resume PDF shows page-range choices instead of guessing. |
| Interview | Brief summary, planned areas, question timer and progress. Copilot mode shows an editable suggested question with its reason, evidence chips and, when the probe comes from a repository metric, a compact repo-metrics line; AI-only mode asks the suggested question directly. Each answer shows its assessment, follow-up and evidence. Job-description questions follow the same flow: their label is `Job description`, they carry a job-description quote as evidence, and their rubric comes from the requirement line. Up to 10 questions; a weak answer gets up to two follow-ups. While the candidate types, a paused draft answer starts a reader prefetch for the pending question, so a matching submit reads the validated cache. Editing the draft or submitting cancels the running prefetch on the server. |
| Report | Verdict, summary, claim counters, skill gauges (ownership, understanding, design reasoning), project verdicts with claims and checked statements, a research methods card, job fit by requirement, resume-only entries and tiered items, transcript, ingestion warnings, repository table, declared heuristics with thresholds and sources, role profile, and raw meta. Tabs: Overview, Evidence & claims, Job fit, Transcript, Integrity & rules. |
| Runs | All saved runs: UI runs from `ui-runs/` plus harness sample runs from `starter-kit/runs/`. Search and filter by verdict or origin. |
| Compare | Select runs and rank them with the same deterministic key as `rank`: verified authorship first, then job fit. A model takes no part. |
| Help & settings | Workspace paths, model-reader status, cache entries with size limit and hit/miss counters, fixed thresholds and links to the docs. |

The app also has a sidebar with recent runs, a `Ctrl+K` (`Cmd+K`) command
palette for pages, actions and recent runs, a light and dark theme toggle
(stored in the browser), and a narrow-screen layout with an off-canvas sidebar.

## Evidence

Every evidence chip opens a modal:

- `code` shows the cited file lines with line numbers and highlights the range;
- `commit` runs `git show --stat` on the checked-out repository;
- `build` shows the captured build or run log when one was supplied;
- `resume`, `job_description` and `answer` show the exact quote and turn number.

During an active interview the modal reads the repository path recorded in the
session. When a run is saved, each local checkout is copied into the run folder
as `data/repos/<name>` (up to 60 MB, skipping `node_modules`, virtualenvs,
caches and build output), and captured build and run logs are copied to
`data/build_results/<repo>/build.log` and `run_output.txt`, and the modal reads
those copies first. If no copy was made, it falls back to the source paths in
`meta.json`, including `build_log_path` and `run_output_path` for build
evidence. Repository paths are checked so a citation cannot leave the
repository folder. If evidence was never supplied, the modal says so and never
invents content.

## Research methods

The report shows the eight additive methods from `docs/METHODS.md` without any
new UI scoring logic:

- Every claim badge sits next to a proof-carrying certificate badge:
  `witness p1` for a verified claim, `refutation p1` for a contradicted
  claim, and `open audit` for an unverifiable claim. The tooltip carries the
  certificate schema and the first 12 characters of its digest. The full
  certificate is in `claim.certificate` in the brief and report JSON.
- The **Research methods** card on the report overview summarizes how many of
  the run's certificates validate (witness, refutation and open counts), the
  whole-report proof chain (valid or invalid, project premise count, overall
  rule, digest prefix), whether counterfactual probes were active and how many
  were built, whether evidence-necessity ablation was enabled (fragile verdict
  count, load-bearing evidence items and targeted probes), and whether active
  selection used expected information gain or robust cost-aware EIG (selection
  count, skipped probes, early-stop state). When a grounded reader uses a gate
  or conformal level calibration, the card shows the gate alpha and threshold
  with the calibration accepted count, and the level calibration mode
  (Bonferroni or max-score), alpha, the applied quantile (per concept count for max-score, listed as `m=2`, `m=3`, ...) and the calibration question
  count. It also shows calibration provenance (model, quant, runner, prompt
  hash, dataset digest) and any mismatch warning against the live reader. A
  warning does not block the run.
- Conformal level intervals add a badge to each transcript turn: `reader:
  level interval committed`, `reader: level interval abstained`, `reader: gate
  abstained` or `reader: option ids`, with the full status text in the
  tooltip. Committed or abstained reader status is also recorded on the turn
  in session state and saved runs.
- The report's raw payload (Integrity tab) contains `report_certificate`,
  `ablation_summary`, `ablation` on claim verdicts, and the robust planner
  trace under `planner`. Compare uses the same deterministic key as `rank`;
  the rank response and the saved run metadata keep the ranking certificate
  produced by `Interviewer.rank`.

The report also shows evidence-necessity ablation results as fragile and
load-bearing lines, change-verdict conditions, rank reason details, and a
reader fallback callout when a gate or level interval abstains. Each project
card carries the conditions that would change its verdict. The Compare table
can expand each rank reason to show the skill, job-fit and project evidence
behind the order.

The method flags below are read from the environment of the server process
when an interview starts, so the same flags work for the CLI, the harness and
the UI. They are stored in `brief.methods` and `report.methods`, so a saved run
records which paths were active even if the server environment changes later.
Older runs without these fields still open; the methods card is omitted and
certificate badges simply do not render. The full planner trace for adaptive
selection (single-model or robust) is available in `report.planner` and in
the raw payload shown on the report's Integrity tab. `python -m app.cli
verify-report <report-or-rank.json>` checks the same chain from the command
line without opening the UI.

The conformal files are ordinary calibration JSON, so a real-model calibration
fitted by `scripts/run_real_levels.py report` is displayed by the same card
and turn badges when named by `INTERVIEW_CONFORMAL_LEVELS` or
`INTERVIEW_CONFORMAL_GATE`; no UI code changes are needed to switch from the
synthetic evaluation to a locally collected calibration. The report card
shows the loaded mode, alpha, applied quantiles and calibration size, so an
all-ambiguous calibration that abstains on every turn is visible rather than
silently treated as a pass.

## API

All endpoints are JSON under `/api`. The server only answers when the `Host`
header and an optional `Origin` header name `127.0.0.1` or `localhost`. POST
bodies must be `application/json`; this blocks cross-origin form posts and
simple requests without CORS preflight.

| method | path | purpose |
| --- | --- | --- |
| GET | `/api/health` | liveness |
| GET | `/api/meta` | version, limits, question budget, model-reader state, demo input paths |
| POST | `/api/upload` | save a base64 file into `ui-runs/uploads/` and return its path |
| POST | `/api/resume/parse` | parse a resume from `path` or pasted `text`; returns the structured preview and review template. Returns `409` with `needs_pages` and a split plan when a PDF holds several resumes. |
| POST | `/api/job/parse` | parse a job description from `path` or pasted `text`; returns title, role, requirements and injection findings |
| POST | `/api/session/start` | run `Interviewer.start` with `{resume, job, repos, mode, fetch, build_results}` and return the brief |
| GET | `/api/session/{id}` | current session state, turns, brief and report when finished |
| POST | `/api/session/{id}/suggest` | `Interviewer.suggest` |
| POST | `/api/session/{id}/asked` | `Interviewer.asked` with the question actually asked |
| POST | `/api/session/{id}/record` | `Interviewer.record` with a candidate answer |
| POST | `/api/session/{id}/prefetch` | warm the reader cache for a draft `answer`; changes no turn or session state. A newer prefetch or any real action cancels the previous one |
| POST | `/api/session/{id}/cancelprefetch` | stop a running prefetch for this session; returns `{"cancelled": bool}` |
| GET | `/api/cache` | reply cache entries, size limit and process counters (hits, misses, writes, evictions, invalid, cancelled) |
| POST | `/api/session/{id}/finish` | build notes and report, save the run, return the run id |
| POST | `/api/session/{id}/discard` | drop the session and delete its saved state |
| GET | `/api/session/{id}/evidence` | code, commit or build evidence for the live session |
| GET | `/api/runs` | list saved UI and harness runs |
| GET | `/api/runs/{id}` | full saved run payload (brief, report, notes, turns, resume and job text, meta) |
| GET | `/api/runs/{id}/evidence` | evidence lookup for a saved run |
| GET | `/api/runs/{id}/file?name=` | download one allowed run file |
| GET | `/api/runs/{id}/bundle` | download a zip bundle of the run JSON files, evidence summary, certificates, metadata and `evidence.md` |
| POST | `/api/rank` | rank selected runs with `Interviewer.rank`; each reason includes a detail breakdown |

`mode` is `copilot` (default) or `ai_only`. `fetch` turns on network cloning
for that session only; local repository paths work without it. Repository rows
are `{name, url, path, ref, scope}`; `ref` defaults to `auto` so each
repository is read on its own default branch. The UI fills repository rows
from resume links before the session starts, so the same rows can be sent
without a separate repository step.

## Saved runs

A finished UI interview is written to `ui-runs/<run-id>/`. `python -m app.cli
demo` seeds one complete run by cloning the sample repositories into a
temporary folder and running the ten-turn scripted flow:

```text
ui-runs/<run-id>/

```text
ui-runs/ui-20261223-160625-tejas-sidhwani/
  brief.json
  notes.json
  report.json
  transcript.json      harness-shaped: candidate, mode, interview_mode, calls[]
  meta.json            inputs, repository sources, build results, timing, snapshots, build snapshots
  data/resume.txt
  data/job_description.md
  data/repos/<name>/   copy of each local checkout when it is 60 MB or smaller
```

`transcript.json` uses the harness shape (`calls` with `method`, `params`,
`result`), so `app/viewer.py` can open a UI run for its turns, verdict, notes,
resume and job quotes. To open code lines in the classic viewer, copy or clone
the repository under `data/repos/<name>`; the UI already saves that copy for
local checkouts.

Temporary uploads and pasted text live in `ui-runs/uploads/`. Both folders are
ignored by git.

An open interview is written to `ui-runs/sessions/<session-id>.json` after
every step. When the server starts again it lists that interview in the sidebar
and rebuilds the `Interviewer` by replaying the recorded calls in order, so
turns, the pending question and the next suggestion continue where they
stopped. Restoring needs the resume, job description and repository paths from
the session to still exist. A session that cannot be replayed is skipped with a
message on stderr and its file is kept. Finished sessions need no replay: their
report and notes come from the saved run. `discard` removes both the session
and its file.

## Security model

- The server binds `127.0.0.1`. It refuses requests whose `Host` or `Origin` is
  not a loopback name, and sends `Connection: close`.
- Static files are served from `frontend/dist/` through a root jail and a
  content-type allowlist (the legacy `/static/` allowlist stays for fallback);
  the index page sends a strict Content-Security-Policy with `default-src 'self'`.
- POST bodies must be JSON, capped at 40 MB; uploads are capped at 25 MB and
  stored under names stripped to a safe character set and a short extension.
- Run ids come from a strict pattern and are resolved only inside the UI runs
  folder or `starter-kit/runs/`. Run file downloads accept eight exact names.
- Evidence reads resolve through a root jail and refuse absolute paths or
  `..`. Commit ids must be 7 to 40 hex characters.
- Resume, job and repository text are untrusted. Injection text detected by
  the engine appears as a warning in the preview and the report, and is never
  followed.
- No model is called by the UI code itself. If `INTERVIEW_MODEL_CMD` is set
  for the server, the existing validated, cached and fallback-protected reader
  path applies, including the option-constrained reader when
  `INTERVIEW_GROUNDED_READER=1` and the gate file named by
  `INTERVIEW_CONFORMAL_GATE`. The UI exposes no endpoint that changes a flag,
  threshold or ranking key.
- `INTERVIEW_COUNTERFACTUAL=1` runs the allowlisted test command on a bounded
  temporary copy of candidate code inside the server process. It is off by
  default; review `docs/LIMITS.md` before enabling it on untrusted
  repositories. That runner is not an operating-system sandbox. On Windows,
  the Docker harness converts a drive path such as `C:\data` to `/c/data`-style
  host syntax and rejects paths with a colon that it cannot convert.

The UI is a single-user local tool. It has no login because it binds loopback
only. Do not expose it on a network interface. The server does not support
remote hosting in this version.

## Tests

`tests/test_ui.py` covers the built UI page and headers, the built asset files
and the legacy static files, Origin and content-type refusals, meta, resume/job parsing from text
and upload, the multi-resume page-range response, the full start to report flow
and saved files (including the methods snapshot and certificate counts),
bundle download, rank detail, session reload and clean errors, lazy session
restore after a restart, repo snapshot evidence after the checkout is removed,
ranking, run lookup and evidence path guards. `tests/test_evidence_ux.py`
covers the change-verdict and ranking detail payloads. Browser behavior was
checked manually with headless Chrome over the DevTools protocol, including a
real resume, two repositories, ten turns, the report tabs, the evidence modal,
the runs library, comparison, the command palette, the theme toggle and a
420 px layout.

## Component references

Component ideas came from searches on the public shadcn registry index at
https://shoogle.dev (MCP endpoint `https://mcp.shoogle.dev/mcp`, tools
`search_registry_items` and `search_registry_items_scoped`). The searches
covered chat, chat composer and shell, file upload, score cards, data tables,
steppers, sidebar navigation, command palette, dialogs and toasts. Useful hits
used as design references:

| idea | registry item | registry |
| --- | --- | --- |
| chat surface with pinned composer | `chat-1` | `@shadcncraft` |
| sidebar with grouped run history and search | `chat-shell` | `@prestige` |
| drag-and-drop upload zone | `file-upload-1`, `file-upload-2`, `file-upload-3` | `@shadcncraft` |
| headline score with breakdown bars | `score-gauge-card` | `@dashboardcn` |
| verdict with its arithmetic | `elements-score-breakdown` | `@assistant-ui` |
| multi-step intake with numbered stepper | `form-6` | `@shadcncraft` |
| sortable data table | `data-table` | `@knowns-ui` |
| command palette | `command-palette-1`, `command-palette-2` | `@shadcncraft` |
| multi-step progress rail | `stepper` | `@knowns-ui` |
| app sidebar | `sidebar` | `@knowns-ui` |

These React registry ideas now inform the React frontend in `frontend/`, which
uses shadcn/ui components and the Radix base (see `frontend/PRESET.md`). All
runtime assets stay local, so the UI remains offline.
