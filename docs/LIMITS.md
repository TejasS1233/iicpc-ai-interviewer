# Limits and threat model

This file states what the system can and cannot prove, and who or what it
assumes. If a result seems stronger than this list allows, trust this list.

## What a verdict means

- `verified`: the default branch of the linked repository contains the code
  evidence the checks looked for. It does **not** prove the candidate wrote the
  code, that the code works, or that it was ever deployed.
- `contradicted`: a check found a clear conflict, for example a required
  technology absent from code and manifests, a test count far above the real
  count, a failed captured build, or the repository's own docs saying a feature
  is not implemented. A contradiction is a probe target for the interview, not
  a final fraud ruling.
- `unverifiable`: the code cannot confirm or refute the claim (usage, awards,
  metrics, collaboration, deployments), or the evidence is missing or partial.
- No verdict is produced by a language model. All verdicts come from
  deterministic checks and cite code lines, a commit or a build quote.

## Threats

- **Resume text is untrusted.** It can contain prompt injection, hidden text
  and inflated claims. Injection text is scanned and reported, never obeyed.
- **Repository text is untrusted.** README files, comments and docs are data.
  A README mention is not positive evidence for a technology claim, and a
  "not started" note or unchecked checkbox is evidence against it.
- **Model output is untrusted.** Each reader task validates shape, types and
  fields. A rejected reply is retried once with the reason, then the
  deterministic fallback is used. Replies are cached by content. The model
  cannot set a claim verdict.
- **Network:** the engine runs offline. Optional model and fetch layers are
  opt-in and isolated.

## Known limits

### Repository reading

- Only the default branch (or configured scope) is read. Deleted code,
  uncommitted work, other branches, submodules, Git LFS objects and private
  repositories are out of scope.
- Reads are capped by file count, commit count and total bytes. A truncated
  repository is flagged in the facts.
- Binary files, notebooks and generated/vendored code are not parsed as
  evidence. Monorepos are checked whole unless a scope path is given.
- Tests are counted statically. The suite is not executed by the engine;
  build/test results come from a captured build log, when present. Coverage is
  not measured and is always `unverifiable`.
- Commit authorship compares names on surname or full name. Changed author
  names, shared accounts, squash merges and bots can distort the share.

### Code index (IDE-style engine)

- Python is parsed with the standard-library `ast`. Imports, functions,
  methods, classes and identifiers are exact for syntactically valid files.
- JavaScript and TypeScript use a comment/string stripper and declaration
  patterns. Destructured assignments, dynamic imports and generated wrappers
  can be missed. C-family, Go, Rust, Java and similar languages use generic
  declaration patterns, also best-effort.
- Identifiers in comments and string literals are excluded for indexed
  languages. For languages without an index entry, the fallback is a text
  search, which is looser.
- Dynamic behaviour (Python `getattr`, `eval`, runtime imports, proxies) is
  never resolved. A missing index hit gives `unverifiable`, not `false`.

### Resume and job-description reading

- PDF: simple fonts, WinAnsi, ToUnicode CMaps and two-byte Type 0 / CID
  fonts are decoded. The CMap codespace decides whether codes are one or two
  bytes; a mixed or missing codespace falls back conservatively. Ligature
  fallbacks handle common TeX control codes; symbol bullets are mapped. The
  layout reader applies the `q`/`Q`/`cm` transformation stack, `Tm`/`Tlm` text
  matrices and glyph advances to recover effective font size, width and
  ordered lines, and joins soft hyphens. Encrypted PDFs and scanned images are
  not decoded directly. Local OCR is opt-in with `INTERVIEW_OCR=1` and needs
  Tesseract and Poppler on `PATH`; OCR text is unverified and its quotes should
  be checked against the scan. Without OCR, an image-only page produces a
  warning and an open question, not claims. PDF `/Link` annotations with a
  `/URI` action are read and attached to the line at the same height; when a
  title has several links, a code-host link wins. Form fields, JavaScript
  actions, outlines and scanned pages are not read. Link labels such as
  `Code` or `Website` are removed from a project description only when that
  line has a link annotation.
- Undecodable PDF text: a font without a usable ToUnicode map can turn a page
  into symbol salad. A page with at least three corrupt lines and at least 25 %
  of its lines corrupt is dropped with a warning; isolated corrupt lines are
  dropped individually. The warning names the page, so a manually selected page
  range does not inherit warnings for pages it did not parse. OCR, if enabled,
  may recover the page afterwards.
- Two-column pages are reordered column by column only when a gutter is
  unambiguous. Complex layouts can still interleave lines or glue a section
  heading to the previous one; a jumbled page may yield no entries or an
  entry with the wrong section. Low confidence and warnings flag this for
  review. A known heading repeated inline after a different section already
  has content stays in the current section (an "Open Source Contribution:"
  line inside Awards is an entry, not a second Projects heading).
- Multi-resume PDFs are split only when the top lines of a page announce a
  plausible candidate name (beside contact details, in a larger font, under a
  resume title or beside a "Sample Resume N" label) that differs from the
  current person. Known section headings, including kerned headings such as
  "EDUCAT ION", are never read as names. Unnamed continuation pages, including
  a page dropped for undecodable text, stay with the current person. If several
  pages look like different resume titles but no name can be read, or the
  packet cannot be split safely, the parser raises `NeedsPageRange` and the
  caller must pass a page range (`pages='2-4'`, `"2,4"`, a pair of page numbers
  or the CLI `--pages 2-4`). It never merges different people or guesses
  boundaries. A cover page before the first named page is included in the
  first segment.
- Pages and human review: `--pages` selects one segment of a packet, and
  `--review` / `--write-review` load or create a versioned review payload. A
  reviewed document skips the optional `resume_structure` model task, because
  a human has already decided the structure.
- Template handling: unfilled placeholder lines ("Email address here",
  "Name of skill/expertise", "Bullet point of...", including bullet-prefixed
  template instructions), running page headers/footers such as
  "Name PAGE 2 OF 2", and trailing "Resume formatting notes" blocks are
  dropped with a warning, while the raw document text is retained. A document
  that needed placeholder removal has confidence capped at 0.25 and a template
  confirmation item. This can also trigger on a populated resume that uses
  `XXX-XXX-XXXX` as its contact line.
- Names and contact details are extracted conservatively across scripts:
  template labels ("Sample Resume 2"), placeholder names, locations, contact
  fragments, headings and job titles are rejected. Cased scripts require a
  capital; caseless scripts (CJK, Hangul, Arabic, Devanagari and similar) may
  be a single token of up to six characters, including two-character CJK
  names. Name particles and titles in those scripts are still heuristic, so an
  unusual name can be rejected. A page or resume with no readable name records
  an open question and confidence is capped at 0.5. Sample names that look like
  real names (for example a college-themed sample resume) can still be
  accepted. Phone detection accepts common international formats (`+91 ...`,
  `+44 ...`, `+81 ...`) and the country list covers many more locations, but a
  rare country or unusual punctuation can still leave a location line
  unrecognised.
- DOCX: paragraphs, table rows, content controls, complex-field results and
  text boxes are read. For `mc:AlternateContent`, the Choice branch is
  preferred and the Fallback branch is ignored so text is not doubled;
  `w:instrText` instructions are ignored. `altChunk` embedded objects,
  headers/footers and some template fields are still not read.
- Experience entries: parsed into the same shape as projects. When the title
  is written "Employer | Role", the role becomes the entry name only when the
  swap is unambiguous (an organisation word on one side, a role word on the
  other). For non-code roles an experience is a first-class project context.
  For code roles it enters verification and project reports only when a
  supplied repository matches it; an unmatched experience is kept out of
  project reports (so it cannot block an `Author` verdict) and its claims stay
  `unverifiable` and become resume-only claim probes.
- Unlinked projects: every project listed in the resume appears once in the
  `projects` list of the brief and report, ordered by relevance. A project that
  does not match any supplied repository has `repo: null`, `build_status:
  unknown`, claims that stay `unverifiable` and an `Inconclusive` project
  verdict. It is still interviewed from its resume claims. Each repository
  belongs to at most one entry: a second entry that points at an already used
  repository is kept unlinked with a warning. For non-code roles every project
  and experience stays a first-class context. Unmatched experiences and
  credential/item probes fill spare question slots.
- Job-description questions: the role configs store no interview questions.
  Instead, up to three questions are built from the job description's
  requirement lines. They enter the 10-question script after the project
  ownership probes, with one early and the rest after a design-reasoning slot,
  and the planner never asks the same requirement key twice.
  Each cites the requirement quote, uses `Job description` as the project label,
  and is scored from the requirement rubric. A job-description question needs at
  least two rubric points for any credit, because with no code anchor one
  fluent keyword is not enough. These turns credit their own job-fit
  requirement and cite a real repository anchor when one exists, but they are
  excluded from project decision inputs and project notes, so they cannot
  verify a claim or change a project verdict. A level-3 job-description answer
  does not create a repository-verified note. Education,
  degree and other credential requirement lines do not become interview
  questions.
- Repository matching uses the project name, repository URL, contact links in
  the resume header (only when the name tokens overlap) and a monorepo `scope`
  leaf (exact leaf score 85, token score 65). Two supplied repositories that
  score equally are reported as ambiguous and the entry stays resume-only
  instead of being attached to the wrong repository. Matching is still lexical:
  an entry whose project lives in an unrelated repository name may stay
  unmatched, and a generic name can tie.
- Job-fit questions use a lexical match between one requirement line and one
  source file. The anchors are the requirement's own words plus the role
  profile's synonyms. A file matches when at least two anchors appear in it and
  either 34 % of all anchors or 34 % of the requirement's own words are present.
  A requirement written "Label: detail" is asked by its label ("The job asks
  for Python."). The match can miss a real link that the code states with
  other words, and a file can match on incidental words (for example an HTTP
  log parser that mentions status codes). A matched line is still scored from
  the answer, not from the match, and an unmatched line stays `Not assessed`.
- Non-project items: education, certifications, publications, activities,
  achievements, languages and coursework are parsed into tiered entries.
  Tier 1 is a recognised certification issuer, a licence, a peer-reviewed
  venue or a prestige award; tier 2 is a degree, course certificate, preprint
  or ordinary award; tier 3 is context (activities, languages, coursework,
  high school). Tiering is keyword and issuer based, so a course certificate
  from a recognised issuer can be promoted or a peer-reviewed article can be
  missed if its venue is written unusually. Item grouping uses blank lines,
  bullets and dates and can split or merge entries in unusual layouts.
- Skills extraction splits on commas and semicolons outside brackets. It can
  keep odd tokens ("(GitHub Actions)") or split a compound phrase.
- Job descriptions in prose are read using section headings (`What you'll
  bring`, `Requirements`, `Skills`, `Nice to have`, and similar), bullet or
  paragraph units and requirement cues; equal-opportunity, sponsorship,
  background-check and privacy boilerplate is skipped. Unusual headings,
  unstructured paragraphs with no cue phrase, or long narrative prose can
  still yield few requirement lines. The optional model reader handles messy
  prose when it is enabled.
- Aliases and typo data (`app/ingest/aliases.json`) are data-driven. Short
  aliases such as `js`, `ts`, `py`, `np` use word-boundary matching but can
  still match unintended tokens in unusual text.

### LLM reader tasks

- Optional. When no model is configured or it fails, every task falls back to
  the deterministic path.
- Time budget: 10 s per turn and 60 s for `start`, with one retry only for a
  rejected or unusable reply. Timeouts and command failures do not retry.
- Both follow-ups on a weak answer may be written by the model. The second
  sees the first follow-up question and falls back to the static follow-up if
  its reply is rejected or the model fails.
- The UI may run the same validated reader calls in advance while the
  candidate types (`/api/session/{id}/prefetch`). A prefetch adds no turn and
  changes no interview state; it only fills the content cache. If the typed
  text changes before submit, the UI cancels the running prefetch on the
  server (`/api/session/{id}/cancelprefetch`), the model subprocess stops and
  no partial result is cached; the real call for the new text runs fresh. A
  call for the same content waits for an in-flight prefetch and then reads
  the cache, so the request is not sent twice.
- Reply files in `INTERVIEW_CACHE_DIR` are capped by
  `INTERVIEW_CACHE_MAX_ENTRIES` (default 5000, `0` = no limit). When the limit
  is exceeded, the oldest files are removed first; the reply just written is
  never evicted. Hit, miss, write, eviction, invalid, cancelled and error
  counters are process-local and are shown on the Help page and at
  `/api/cache`; they are never written into a report.
- Validation limits the model to restating or structuring the given text. It
  still can produce a weak structure on unusual input; the reader heuristics
  report model use per run so a reviewer can see it.
- `resume_structure` runs during `start` only when the document has not been
  reviewed and either no project was found or the parse confidence is below
  0.6. Model entries that duplicate a deterministic project by normalised name,
  URL or majority-shared quote are dropped, and the resulting confidence is
  capped at 0.7. A reviewed document never calls the model.

### Local web UI

- The UI (`app/cli.py ui`, files in `frontend/` and `app/ui.py`) binds
  `127.0.0.1` only and has no login. It is a single-user local tool. Refuses
  non-loopback `Host` and `Origin`, non-JSON POST bodies and oversized bodies.
- An open session is saved after every step to `ui-runs/sessions/<id>.json`.
  After a server restart the UI lists and opens that session from the saved
  record without calling the model. It rebuilds the `Interviewer` by replaying
  the recorded calls on first use (suggest, asked, record, notes, report or
  prefetch). If an input file or repository path was moved or deleted, the
  replay fails on that first use, the session is removed, and the request
  returns a clear error; the server stays up. Finished runs are saved under
  `ui-runs/` (ignored by git).
- A saved run copies each local repository checkout under `data/repos/<name>`
  when the copy is 60 MB or smaller and has no `node_modules`, virtualenv,
  cache or build output. Larger repositories are not copied: their run keeps
  the checkout path in `meta.json`, and code or commit evidence needs that path
  to stay on disk.
- Uploads and pasted text are stored in `ui-runs/uploads/` without virus
  scanning or encryption. PDF, DOCX and text files are parsed untrusted and
  the same limits as the CLI apply.
- The UI adds no scoring logic. It calls the same `Interviewer` methods, so
  verdicts, thresholds and ranking stay in code. The page cannot set or change
  a threshold.
- Classic `app/viewer.py` opens a UI run for turns, verdict, notes and quotes.
  It does not follow the `meta.json` source paths, so code evidence in that
  viewer needs `data/repos/<name>` inside the run folder.
- Browser checks were made with headless Chrome on one desktop width and one
  420 px mobile width. Other browsers and screen readers are not certified.

### Research additions

These eight layers are opt-in or additive and are documented in
`docs/METHODS.md`. Their limits are part of the threat model.

- **Proof-carrying claim verification** certifies that a claim status follows
  from the recorded premises under a small decision rule, and that the
  certificate was not edited after issue (SHA-256 digest). It does not make a
  premise true. The underlying checks still read code, manifests and captured
  build logs within the repository limits above. `verify_certificate` needs no
  repository, so it checks internal consistency and tamper resistance, not the
  code lines the premises quote.
- **Mutation-grounded counterfactual probes** execute candidate code and are
  off unless `INTERVIEW_COUNTERFACTUAL=1`. The runner copies the repository to
  a temporary directory (caps: 2000 files and 40 MB; VCS folders, virtualenvs,
  `node_modules`, caches and build output skipped), runs an allowlisted
  command (`unittest`, `pytest`, `go test`, or `npm test` when test files
  exist) with a 12 s timeout per run, and caches by repository head, path,
  line, mutated text and command. This is a bounded local guard, not an
  operating-system sandbox: test commands run with the same user privileges as
  the interviewer, network access is not blocked, and no limit beyond the
  timeout and copy cap is enforced. Repositories over the copy limits, a red
  baseline, a missing command, a timeout or an unsupported language fall back
  to the static oracle, which only proposes a line whose identifiers appear in
  test text and tags the probe `static`. A `test-kill` shows only that some
  test in the suite distinguishes the mutated line from the original. It does
  not show the line is correct, the test is meaningful, or the candidate wrote
  either.   Surviving mutants, which may be equivalent mutants or untested
  lines, are dropped rather than turned into probes. The interview default
  scans 3 mutants, so a real repository can yield static probes even when its
  suite kills mutants later in the list; `build_counterfactual_probes`
  accepts `max_mutants` for a larger scan.
- **Information-gain adaptive interviewing** uses a declared uniform prior and
  monotone response model (`PRIOR`, `RESPONSE` in `active.py`), not parameters
  fitted to human answers. Expected-information-gain scores are therefore
  relative to that model. The method changes question order only, never a
  level, verdict or ranking key, and stores its posterior and selection trace
  in the report's `planner` snapshot. Rules force a warm-up `what` question
  and at least one probe for each project with a linked repository; follow-up
  probes do not satisfy coverage. The uniform-noise simulation in
  `docs/METHODS.md` shows that posterior entropy can fall while MAP level
  accuracy does not improve when the response model is wrong.
- **Candidate-constrained reader and conformal gate.** The model may return
  only rubric option ids with a confidence in 0..1. Invalid ids, duplicate
  ids, wrong types, out-of-range confidences and extra keys reject the whole
  reply, after which the one-retry rule and deterministic fallback apply. The
  fitted gate is a selective risk rule: the finite-sample correction
  `(errors + 1) / (accepted + 1) <= alpha` holds in expectation only if
  calibration and deployment choices are exchangeable. That assumption can
  fail for a different model, prompt, quantization, rubric or candidate
  population. A gate file named by `INTERVIEW_CONFORMAL_GATE` is trusted
  input: a missing or malformed file is treated as no gate fitted
  (`load_gate` returns `None`), so every valid option is accepted and there is
  no risk control. Operators must check that the file loaded if a gate is
  required. The option set itself comes from the rubric, so it can
  still omit a right concept or include a misleading one. The simulations in
  `docs/METHODS.md` use synthetic confidences. A real local reader check on
  Qwen2.5-1.5B-Instruct Q4_K_M over 350 construction-labeled questions
  (`calibration/REAL_LEVELS.md`) found the gate rejects every returned choice
  at alpha 0.05 and 0.10 and accepts 0.9952 of returned choices at alpha 0.20,
  where mean selective risk was 0.1560 and one of 20 splits reached 0.2047.
  The gate only filters returned choices and cannot recover concepts the
  reader omitted; only 59.58 percent of truly stated concepts were returned
  and accepted, and every question returned at least one choice, so no
  question fell back solely because the reader returned an empty list.
  Split-conformal prediction sets are evaluated for the three-class reader
  and the level calibration below; they do not change a claim verdict. A gate
  or level file records provenance (model, quant, runner, prompt hash,
  decoding, dataset digest, alpha and coverage); the UI warns when the live
  reader or prompt does not match, and when the live model name is missing.
  The warning does not block the run.
- **Whole-report proof chains and ranking certificates** re-derive the
  project, overall, derived and rank results from serialised inputs and
  digests. They prove internal consistency and tamper evidence relative to
  that serialisation, not that the underlying checks are correct or complete.
  The offline verifier does not reopen repositories or build logs, so a
  premise that was already wrong when certified stays wrong; PCV and the code
  checks above are what ground it. The decision rules are refactored versions
  of the live verdict logic, so a bug in `decide_project` or
  `decide_overall` would be reproduced by both sides. Ranking certificates
  bind the reports they were issued with; a report changed after ranking is
  detected only when the source reports are passed to the verifier.
- **Conformal rubric levels** turn option confidences into per-concept
  prediction sets and commit to a level only when the lower and upper level
  bounds agree. Two calibrations exist: the Bonferroni split
  (`alpha / max_concepts`) gives a union bound for any question size up to
  `max_concepts`, while the max-score calibration fits one quantile per
  concept count `m` on the maximum true-state nonconformity of each
  calibration question. The max-score guarantee is conditional on `m` and
  needs exchangeability of calibration and live questions within that concept
  count; a live count that was not calibrated (or had too few calibration
  questions for a finite quantile) abstains before calling the model. Both
  statements can fail for a different model, prompt, quantization, rubric,
  concept count or candidate population. The drift stress test in
  `docs/METHODS.md` reverses the test reader's confidence signal and shows
  joint concept coverage at alpha 0.10 falling from at least 0.90 to 0.039
  for max-score and 0.069 for Bonferroni, with committed levels correct only
  about 25 percent of the time. A calibration file is therefore evidence only
  for a reader and input distribution that match its calibration split; a
  real deployment should calibrate on that model's own answers, stratify by
  concept count and run a drift check. The main evaluation uses a simulated
  per-concept reader. A separate real local check on Qwen2.5-1.5B-Instruct
  Q4_K_M (`calibration/REAL_LEVELS.md`, 350 construction-labeled questions)
  observed only binary confidences: 514 returned choices at 1.0, 2 returned
  choices at 0.0 and 1052 unreturned concepts at 0.0, with stated recall
  0.5945 and raw level accuracy 0.5086. Both calibrations fit quantile 1.0
  at alpha 0.05, 0.10 and 0.20 and committed to no held-out level, abstaining
  to deterministic scoring on every question. That is the safe outcome, and it shows this
  reader's confidences do not support certified levels. The answers are
  scripted construction-labeled text, not human interview answers. The 7B run
  (`calibration/REAL_LEVELS_qwen2.5-7b.md`, 349 of 350 questions, one failed)
  returns graded confidences and has raw level accuracy 0.6905; max-score
  commits on 0.0468 of questions at alpha 0.20 with level coverage 0.9892, and
  on none at alpha 0.05 or 0.10. A gate fitted on 7B accepts every 1.5B choice
  at alpha 0.10 with selective risk 0.1570, and a gate fitted on 1.5B accepts
  no 7B choice. Calibration is therefore model, prompt, quantization and
  distribution specific. The hand-written natural answer benchmark uses 48
  rows from one annotator, 8 probes and 6 styles. Its 1.5B transfer result is
  negative: gates and level calibrations at alpha 0.05 and 0.10 fall back to
  keyword scoring on every row, and the gate at alpha 0.20 has exact row
  0.1042 against 0.583 for negation-aware keyword scoring with the lexical
  mechanism guard. This benchmark is
  small and not a human-interview sample. The 7B natural-answer collection was not run. A
  missing or malformed `INTERVIEW_CONFORMAL_LEVELS` file is treated as not
  configured (`load_level_calibration` returns `None`), so the reader runs
  without level-interval abstention. Abstention falls back to keyword scoring,
  so a wider interval can lower a level rather than raise it; it never changes
  the threshold constants or a verdict.
- **Evidence-necessity ablation** re-runs deterministic claim checks on an
  in-memory clone with cited lines blanked or build facts dropped. It measures
  sensitivity of those checks to the recorded citation, not whether the
  citation is a true or sufficient account of the code. Overlapping citations,
  generated files, syntax that breaks when lines are blanked and evidence
  whose re-check is weaker or stronger are all approximated by the same
  deterministic verifier. A fragile verdict only means one cited item was
  load-bearing for that check; it is not proof of fabrication. Commit
  evidence is not ablated, build evidence is ablated only when captured
  `BuildFacts` were supplied, and the method is opt-in so it never changes a
  verdict by default.
- **Robust cost-aware adaptive interviewing** carries four declared response
  models and a cost model, takes the worst-case expected information gain per
  unit cost, and stops early when the best remaining probe falls below the
  declared thresholds. These are priors, not fitted human-response or cost
  estimates. Worst-case gain can be overly conservative when some models carry
  only tiny remaining weight, the thresholds trade accuracy for fewer
  questions, and early stopping never skips a linked project but can stop
  before a deeper area is fully identified. It changes question order and
  stopping only, never a level, verdict or ranking key, and the report keeps
  its full trace.

### Scoring and fairness

- Calibration and thresholds are tuned on the six synthetic candidates in
  `starter-kit/`. Real-world accuracy is not claimed.
- Negation handling is lexical: a negation marker in the same clause cancels
  a rubric word. Sarcasm, long-range negation and a word repeated once
  positively and once negatively are approximated by clauses, not understood.
- The lexical mechanism guard (`LEXICAL_MECHANISM_MIN = 1`) is also a heuristic:
  a rubric word counts only in a clause that carries a function-word frame with
  a predicate/mechanism signal, or in a short clause with a mechanism word that
  is not itself a rubric label. Bare keyword lists earn nothing, but a fluent
  wrong sentence that does contain a mechanism word can still earn credit, and
  a very terse correct fragment without function words may be rejected. The
  guard is declared in the report's heuristics; the validated model `stated`
  path is unchanged.
- Repository metrics are deterministic counts from the branch read, not
  quality judgements. A high test-to-source ratio says nothing about test
  quality. GitHub issue and pull-request metrics are unavailable offline and
  are not shown. A metric probe only asks about a value that exists; it does
  not prove the candidate's answer is true, and it keeps the usual rubric
  thresholds.
- Cross-project probes claim a shared dependency or language only when both
  repositories contain it; otherwise they ask a design comparison without
  claiming a shared technology. Trace probes use the deterministic code index
  and report best-effort symbols for non-Python languages.
- No demographic features are read. Names are used only for commit-author
  comparison.
- Hold-out results on public resumes are in `docs/HOLDOUT.md`; they show the
  parser's known layout limits, not a security bypass. The labelled
  expectations in `scripts/holdout_labels.json` cover 20 rows: 16 parsed resume
  segments, one page-range packet row and 3 job descriptions. Each row records
  the name, contact channels, project, experience, skill and item counts,
  item tiers, confidence and (for job descriptions) requirement count.
  `scripts/check_holdout.py --check` reports per-field accuracy and exits
  non-zero on any mismatch or invariant violation: no parser crash or
  suspicious template name, every claim quote verbatim in the source text, no
  contradiction without a repository, confidence within 0..1, template
  confidence at most 0.25, unnamed confidence at most 0.5, and no entries
  extracted from a packet marked `needs_page_range`. A labelled corpus of
  synthetic text, Markdown and DOCX resumes in several scripts and job
  descriptions checks the same harness in `tests/test_holdout.py`.
- Non-project item claims are always `unverifiable`: a repository can neither
  confirm nor contradict a certification, publication, degree, activity,
  language or coursework. They become resume-only interview probes and are
  kept out of project reports so an unanswered credential cannot block an
  `Author` verdict for real project work.
- Item tiering orders resume-only probes when the question budget has spare
  slots, and becomes the whole script when no project context exists (for
  example a non-technical resume with no linked repository). A full project
  script is never displaced by an item probe. Tiering is data-driven
  vocabulary, not a judgement of a candidate's worth.
