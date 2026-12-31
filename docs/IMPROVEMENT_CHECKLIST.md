# Improvement checklist

Working checklist for the follow-up improvements after the integrity and web-UI
work. Items are grouped by area; ticked when implemented, tested and reviewed.

Status: all code and documentation items are done and verified, including the
follow-up fixes from the first real UI run (section E). D3 is blocked on the
candidate writing `RESEARCH.md` and `SOLUTION.md` by hand. D5 is verified except
the offline Docker build, which could not run on the development machine because
the Docker daemon was unavailable (Docker client 29.4.3; daemon returned 500).
`Dockerfile` is unchanged.

## A. Interview feel

- [x] A1. Viewee role isolation: candidate sees only question, answer box, timer,
  progress and own submitted answers. No levels, assessments, rubric areas,
  evidence chips, brief, or plan.
- [x] A2. Conversational continuity: follow-ups quote or reference the candidate's
  own answer and point to concrete code/repo identifiers.
- [x] A3. Short transitions: AI-only and copilot show a brief unscored
  acknowledgement between turns instead of jumping straight to the next question.
- [x] A4. Clarification and "I don't know": candidate can ask for a rephrase or
  say they do not know; the engine steps down without scoring it as a failed turn.
- [x] A5. Copilot live notes: interviewer sees verified / contradicted / unclear
  notes while the interview runs, plus clear "press deeper" and "move on" actions.
- [x] A6. Pacing: AI-only stop rule considers remaining-question value and does
  not stop on a vague key answer.

## B. Better questions

- [x] B1. Grounded deterministic follow-up fallback (no generic "point to one
  file" repetition; use the answer, identifiers and code evidence).
- [x] B2. Follow-up budget: protect follow-up turns for weak primary-project
  answers and allow depth-2 on persistent vagueness.
- [x] B3. Ground interviewer-asked questions in repository code (relevant file,
  function/symbols and rubric anchors).
- [x] B4. Replace trivia-style count probes with reasoning probes (trace, change
  a constant, largest/reworked commit, what breaks).
- [x] B5. Tighten the lexical rubric so bare keyword lists without a causal or
  mechanism statement do not earn credit; declare any new threshold in heuristics.

## C. Working better / reliability

- [x] C1. Server-side timeouts: a timed-out question is recorded even if the
  candidate's tab is closed or frozen (with grace for in-flight submits and
  idempotent duplicate timeouts).
- [x] C2. Integrity evaluation cached between polls; live timer fields stay fresh.
- [x] C3. UI/controller tests for role split, signed-token expiry, timer controls
  and timeout path.
- [x] C4. Integrity UX fairness: panel collapsed by default for candidates,
  noisy notices pruned or grouped, reviewer notes easy to save.

## D. Submission readiness

- [x] D1. Fix docs references to the gitignored `docs/INTEGRITY_CHECKLIST.md`.
- [x] D2. Update README and docs/UI.md for the new behaviour.
- [ ] D3. `RESEARCH.md` and `SOLUTION.md` present in repo root. **Blocked: must be
  hand-written by the candidate; AI must not draft them.**
- [x] D4. Latency docs honest about local model and GPU measurements (no invented
  numbers).
- [x] D5. Re-run submission checks: `scripts/run_all.py`, `scripts/run_repro.py`,
  ranking, tests and offline Docker check.
  - `scripts/run_all.py`: 6 / 6 copilot runs valid, 0 problems, 0 warnings.
  - `scripts/run_all.py mode=ai_only suffix=ai`: 6 / 6 runs valid, 0 problems,
    0 warnings.
  - `scripts/run_rank.py`: 6 / 6 runs valid, ranking order unchanged
    (`01, 02, 03, 05, 06, 04`).
  - `scripts/run_repro.py`: brief, suggestions, feedback, notes and report
    identical.
  - `scripts/run_fairness.py`: PASS, 24 / 24 variants identical.
  - `scripts/run_adversarial.py`: 4 / 4 valid, 0 problems, 0 warnings.
  - `pytest tests -q`: 541 collected, 540 passed, 1 skipped.
  - Frontend: 92 tests passed, typecheck and lint clean; `uvx ruff check app
    tests scripts` passed.
  - Offline Docker build: **not run**, Docker daemon unreachable on this
    machine; `Dockerfile` unchanged.

## E. First real run follow-up fixes

- [x] E1. Local speech-to-text works end to end. `.env` is loaded by
  `app/cli.py` (`INTERVIEW_STT=1`); whisper.cpp, the model and ffmpeg are
  auto-detected under `.tools/`; browser `webm/opus` audio is converted to 16 kHz
  mono WAV before transcription. Verified live through `/api/session/{id}/stt`
  (`available: true`, transcribed text returned). `.env` and `.tools/` stay
  gitignored. UI defaults speech-to-text on and the interviewer can turn it off.
- [x] E2. Repository fetch defaults fixed. The UI now always shows the
  Repositories step, fills rows only from project links on code hosts or
  repo-like URLs (not social/certificate/header links), and defaults "Allow
  cloning repository URLs for this interview" to on (`fetch: true`). The
  Aetheris link `https://github.com/TejasS1233/Aetheris` was cloned and matched
  to its project live (35 files, 6 commits, 3 claims verified).
- [x] E3. Resume PDF and open-source parsing fixed. PDF run-boundary spacing no
  longer glues words together, and a standalone "Open Source Contributions"
  heading becomes a non-project `open_source` item instead of a fake project.
- [x] E4. Level-1 "what does it do" rubric tightened: six disjoint groups
  (project identifier, language, and up to four ranked distinctive domain terms
  from the descriptor, claims and README intro only). The README overview stops
  at the first section heading or code fence. Level-1 probes now need
  `RUBRIC_PASS` (0.50) and cannot pass by partial credit. Term matching treats
  hyphen/slash/space compounds as equal and allows one edit for words of seven or
  more characters with the same first letter; short technical tokens are never
  fuzzy-matched. Tests added in `test_util.py`, `test_scoring.py`,
  `test_engine_redesign.py`.
- [x] E5. Planner: follow-ups are capped at `MAX_FOLLOW_UPS = 2` for the whole
  interview; ownership, design reasoning, job fit and at least
  `JD_MIN_QUESTIONS = 3` job-description probes are reserved before a follow-up
  may spend slack; repo-less projects never get follow-ups asking for a file,
  function or commit. Replay of the real interview now asks ownership, design
  reasoning and job-description questions inside the 10-turn budget. Tests added
  in `test_followup_quality.py`.
- [x] E6. Whole-answer refusal handling: "I don't know", "same q" and
  "Irrelevant?!" are recorded as `outcome="unanswered"`, score nothing, earn no
  follow-up and are excluded from `attempted` decision inputs. `no_answer`
  reasons now say whether answers were attempted and did not reach level 1.
  Job-fit reporting and the Report/Compare pages show assessed/total coverage
  and state that coverage is not a fit score.
- [x] E7. All 16 `app/roles/*.json` `role_what` templates normalized to "In a
  few sentences, what is {project}?".
- [x] E8. Verification for section E: `pytest -q` collected 548 tests, 547
  passed and 1 skipped (up from 541; 6 new regression tests). Regenerated the
  strong answer scripts and `calibration/NATURAL_ANSWERS.md` from the updated
  engine. Frontend 93 tests, typecheck, lint and `npm run build` pass and the
  rebuilt `frontend/dist` is served by the restarted UI server on
  `127.0.0.1:8770` (`/api/health` ok, `/api/meta` reports
  `stt.configured: true` and the new bundle `index-L54Pp21k.js`).
