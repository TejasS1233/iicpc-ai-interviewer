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
| New interview | Resume, job description, repositories, review and start. Resume and job description accept upload, a server file path or pasted text. The Repositories step is always shown: project links printed in the resume on code hosts (or repo-like URLs) become repository inputs automatically, while social, certificate and header links are ignored. "Allow cloning repository URLs for this interview" defaults to on so those links are fetched; turn it off or edit rows to point at local folders. The parsed preview shows name, contact, confidence, warnings, confirmation prompts, projects, experience, tiered items and skills before you continue. A multi-resume PDF shows page-range choices instead of guessing. The review step chooses Copilot or AI-only mode. Copilot asks for a starting role (interviewer or viewee); AI-only fixes the role to viewee because the AI asks the questions. Speech-to-text defaults on when local speech-to-text is configured. |
| Interview | Brief summary, planned areas, question timer and progress. Copilot mode has two roles and each sees a different page. The interviewer suggests, edits and asks questions (and can switch role or copy a viewee link), sees the brief, plan, repositories, evidence chips, reason, recorded turns with levels and assessments, and a live **Interviewer notes** panel (verified / contradicted / unclear points, refreshed after each answer) with "Press deeper" (edit the suggestion or ask a follow-up) and "Move on / different question" actions. The viewee sees only the current question, bridge line, own answer box, timer, progress and their own submitted answers ("Your answers"): no levels, assessments, rubric areas, evidence chips, brief, plan, notes or repositories. The finished screen follows the same split: the candidate sees a completion count and own answers, while the interviewer sees summary metrics, "Open report" and collapsed "What was logged" details. The page checks for changes from the other role every 1.5 seconds. AI-only mode has only the viewee role: the AI suggests and asks each question automatically, the candidate answers, and a `closing` line appears when no question remains. Before the first question the candidate sees a consent notice. The candidate can press **Need a hint** (`rephrase`) or **I don't know** (`dont_know`) on an open question; the callout shows the clarification or step-down question, keeps the typed draft, adds no turn and does not reset the timer. When the question changes after a step-down, the displayed question, copy and read-aloud actions use the new text. Job-description questions follow the same flow: their label is `Job description`, they carry a job-description quote as evidence, and their rubric comes from the requirement line. Up to 10 questions; the whole interview gets at most two follow-up turns, which never displace unvisited projects, ownership, design reasoning, job fit or reserved job-description questions. While the candidate types, a paused draft answer starts a reader prefetch for the pending question, so a matching submit reads the validated cache. Editing the draft or submitting cancels the running prefetch on the server. A question left open past its limit plus the server grace window is recorded as timed out even if the tab is gone. |
| Report | Verdict, summary, claim counters, skill gauges (ownership, understanding, design reasoning), project verdicts with claims and checked statements, a research methods card, job fit by requirement, resume-only entries and tiered items, transcript, ingestion warnings, repository table, declared heuristics with thresholds and sources, role profile, and raw meta. Tabs: Overview, Evidence & claims, Job fit, Transcript, Integrity & rules. The Integrity tab starts with an Interview integrity block: summary tiles, timing per question, flags with thresholds and reviewer notes (acknowledge, dismiss, reopen), a timeline, `events.json`, `events.csv` and `integrity.json` downloads, camera snapshots, and a delete button for local runs. Integrity flags never change the verdict or the scores. |
| Runs | All saved runs: UI runs from `ui-runs/` plus harness sample runs from `starter-kit/runs/`. Search and filter by verdict or origin. |
| Compare | Select runs and rank them with the same deterministic key as `rank`: verified authorship first, then job fit. A model takes no part. A timing and integrity table below the ranking shows average time per question, flag count and tab switches against the group average. |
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
| POST | `/api/session/start` | run `Interviewer.start` with `{resume, job, repos, mode, fetch, build_results, settings, practice}` and return the brief, settings, timer state and signed session `token` |
| GET | `/api/session/{id}` | current session state, turns, brief, report when finished, settings, timer state, consent, live integrity and token |
| POST | `/api/session/{id}/suggest` | `Interviewer.suggest` |
| POST | `/api/session/{id}/asked` | `Interviewer.asked` with the question actually asked; returns the question, limit and timer state |
| POST | `/api/session/{id}/record` | `Interviewer.record` with a candidate answer plus optional timing, paste, draft history, speech, audio and snapshot fields. A duplicate `timed_out` submit after the server already settled the timeout returns the recorded turn unchanged |
| POST | `/api/session/{id}/clarify` | `Interviewer.clarify` with `kind` `rephrase` (repeat the open question with a hint) or `dont_know` (replace the pending probe with a simpler level-1 step-down). Returns `{kind, text, question, timer_state}`, adds no turn and does not reset the timer |
| POST | `/api/session/{id}/event` | accept a batch of browser integrity events (focus, visibility, paste, media, consent, role); warns on a second viewee device |
| POST | `/api/session/{id}/timer` | interview timer: `pause`, `resume`, `extend` (interviewer) or `break` (viewee, once) |
| POST | `/api/session/{id}/stt` | run the optional local speech-to-text command on one recorded answer |
| GET | `/api/session/{id}/events` | the session event log and live integrity payload |
| POST | `/api/session/{id}/prefetch` | warm the reader cache for a draft `answer`; changes no turn or session state. A newer prefetch or any real action cancels the previous one |
| POST | `/api/session/{id}/cancelprefetch` | stop a running prefetch for this session; returns `{"cancelled": bool}` |
| GET | `/api/cache` | reply cache entries, size limit and process counters (hits, misses, writes, evictions, invalid, cancelled) |
| POST | `/api/session/{id}/finish` | build notes and report, save the run, return the run id |
| POST | `/api/session/{id}/discard` | drop the session and delete its saved state |
| GET | `/api/session/{id}/evidence` | code, commit or build evidence for the live session |
| GET | `/api/runs` | list saved UI and harness runs |
| GET | `/api/runs/{id}` | full saved run payload (brief, report, notes, turns, resume and job text, meta) |
| GET | `/api/runs/{id}/evidence` | evidence lookup for a saved run |
| GET | `/api/runs/{id}/file?name=` | download one allowed run file (includes `integrity.json`, `events.json`, `events.csv`) |
| GET | `/api/runs/{id}/snapshot?name=` | download one local camera snapshot from a UI run |
| GET | `/api/runs/{id}/bundle` | download a zip bundle of the run JSON files, evidence summary, certificates, metadata and `evidence.md` (with an Interview integrity section) |
| POST | `/api/runs/{id}/flag` | save a reviewer decision on one integrity flag: `open`, `acknowledged` or `dismissed`, with an optional note (local UI runs only) |
| POST | `/api/runs/{id}/delete` | delete one local UI run, its session file and its snapshots (local UI runs only) |
| POST | `/api/rank` | rank selected runs with `Interviewer.rank`; each reason includes a detail breakdown. Practice runs are rejected |

Every `/api/session/{id}` route needs the signed session token, sent as the
`X-Session-Token` header or as `token` in the query or body. A missing or
expired token returns `401`. The token lifetime comes from
`settings.link_ttl_hours` (default 24). `settings` holds
`question_limit_seconds`, `total_limit_seconds`, `extra_time_percent`,
`link_ttl_hours`, `allow_pause`, `allow_extend`, `allow_break`, `camera` and
`stt`; each value is clamped and validated. `practice: true` makes a run
with feedback but no saved run and no score. The timing, integrity and media
thresholds live in `app/engine/integrity.py` and are returned by `/api/meta`.

### Reliability

- **Server-side timeouts.** A question left open past its limit by
  `TIMEOUT_SETTLE_GRACE_SECONDS` (2.0 s, a constant in `app/ui.py`) is settled by
  the server on the next session poll, event poll, suggest, asked, notes,
  timer action or finish, even if the browser tab is closed or frozen. The turn
  is built by the same shared builder as an explicit submit, scored by
  `Interviewer.record("")`, marked `timed_out: true`, and emits
  `answer_submitted` plus a `timed_out` event with `source: "server"`. Paused
  timers and a viewee break block settlement, an explicit submit inside the
  grace window is still graded normally, and a duplicate browser timeout after
  server settlement is idempotent.
- **Integrity cache.** Live integrity is cached per open session between polls
  and recomputed when a turn, event, timer change, pause, extension, finish or
  consent changes the fingerprint. The ticking fields (`generated_at`,
  `total_seconds`, `paused_seconds`) are refreshed on every read, and sessions
  with an unclosed visibility-hidden interval bypass the cache. The cache is
  never written to the session file.
- **Fairness and noise.** The integrity panel is collapsed by default and flags
  are listed before soft notices; notices are grouped by kind and the panel can
  filter All / Flags / Notices. Reviewer notes save inline and are disabled
  while saving.

`mode` is `copilot` (default) or `ai_only`. `fetch` turns on network cloning
for that session only; local repository paths work without it. The UI defaults
`fetch` to on (`fetchRemote` in the setup machine) and fills repository rows
only from project links on code hosts or repo-like URLs, so the same rows can be
sent without manual entry. Repository rows are `{name, url, path, ref, scope}`;
`ref` defaults to `auto` so each repository is read on its own default branch.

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
  meta.json            inputs, repository sources, build results, timing, snapshots, build snapshots, settings, practice flag, integrity summary
  integrity.json       timing per question, flags, thresholds, timeline, signals
  events.json          the raw browser event log
  events.csv           the event log as a table
  integrity_review.json  reviewer notes on flags (written when a reviewer saves one)
  data/resume.txt
  data/job_description.md
  data/repos/<name>/   copy of each local checkout when it is 60 MB or smaller
  data/snapshots/      local camera snapshots taken at answer submit, when enabled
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
- Session routes need a signed HMAC token bound to the session id with an
  expiry (default 24 hours). The signing key lives in `ui-runs/sessions/.secret`.
  A missing, tampered or expired token returns `401`.
- Integrity flags are deterministic facts. A reviewer note (`/flag`) records a
  decision but never edits the verdict, the skill levels or the ranking key.
  Only local UI runs can be reviewed or deleted; harness runs stay read-only.
- Camera snapshots, microphone recordings and speech-to-text stay local. A
  snapshot is capped at 3 MB; audio is capped at 12 MB and sent to a local
  command only when `INTERVIEW_STT=1` (loaded from a repo-root `.env` by
  `app/cli.py`) or `INTERVIEW_STT_CMD` is set, with network access off for that
  command. whisper.cpp, the model and ffmpeg are auto-detected under `.tools/`
  (`INTERVIEW_STT_MODEL` overrides the model), and browser webm/opus recordings
  are converted to 16 kHz mono WAV with ffmpeg before transcription. The UI's
  speech-to-text switch defaults to on and can be turned off per interview.
  Face count uses `INTERVIEW_FACE_CMD`. When a local tool is missing, the reply
  says so and nothing fails.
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
ranking, run lookup and evidence path guards. `tests/test_ui_reliability.py`
covers server-side timeout settlement, grace and paused timers, duplicate
timeouts, the integrity cache and the clarify route. `tests/test_integrity.py`
and `tests/test_integrity_ux.py` cover timing signals, notice aggregation and
reviewer notes. `tests/test_evidence_ux.py`
covers the change-verdict and ranking detail payloads. On the frontend,
`frontend/src/tests/interview-page.test.tsx` checks the role split, bridge,
closing, clarification controls, live notes and the finished screen; the other
suites cover token auth, clarify API/controller wiring, integrity grouping and
the architecture boundaries. Browser behavior was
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
