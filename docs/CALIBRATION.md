# Calibration

The interviewer makes claims that can cost a candidate a job: "this technology
is not in the repository", "this test count is wrong", "this candidate is not
the author". Those claims need a measured error rate, not a demonstration on
six hand-picked examples.

This document describes the construction-labelled calibration set, the metrics
the runner computes, the current numbers, and the limits of what those numbers
mean. `calibration/REPORT.md` is generated; this file is the explanation.

## What is labelled, and why construction labels

A label is only useful if it is independent of the thing being tested. Asking
the engine to grade its own output would measure consistency, not correctness.

Every candidate in the calibration set is generated from a specification that
is decided first. The generator chooses, before writing a single file:

- which technologies are really imported or declared;
- how many test functions exist in the test file;
- whether the captured build succeeded and whether tests ran;
- how much of the git history the candidate authored;
- which resume claims follow from those facts;
- whether each claim is `verified`, `contradicted` or `unverifiable`;
- the expected project verdict.

The resume, Markdown/PDF rendering, git history and build logs are then written
from that specification. A label can be checked by opening a generated file.
For example, a `verified` Redis claim has a Redis import in source or a Redis
dependency in a manifest, and a `contradicted` Kubernetes claim has neither.

This is stronger than a model-written label because the ground truth does not
depend on the parser or the verifier. It is weaker than a human-adjudicated
label because the generated world is simpler than a real repository. Both
limits are stated again below.

## Triads: one specification, three answers

The set contains 40 specifications. Each specification is interviewed three
times with a scripted strong, partial and weak answer. That produces 120
candidates.

The triad design exists for ranking. All three candidates in a triad have the
same repository, same resume facts and same claim labels. The only difference
is how well they answer. If the ranker cannot order strong above partial above
weak inside a triad, the bug is in the interview scoring or the ranking, not in
repository evidence. Pairwise ranking accuracy is therefore measured only
inside triads, where the comparison is controlled.

Every candidate has one project. This isolates claim verification and answer
scoring from project-count effects. The six adjudicated samples cover the
multi-project cases instead.

## Coverage

The set is deliberately wider than the sample candidates.

| dimension | values |
|---|---|
| specifications | 40 triads, 120 candidates |
| dev / test | 60 / 60 candidates, alternating triads |
| roles | 13: backend, frontend, fullstack, data, ml, devops, mobile, security, design, product, writing, research, general |
| resume formats | text, Markdown, single-column PDF, two-column PDF |
| repository shapes | solo, shared authorship, bulk commit, `master` branch, monorepo with scope, fork, none |
| profiles | honest, inflated test count, phantom technology, failing build, mixed, metric-only, standard-library-only |
| languages | Python, JavaScript, Java, C, none |
| claims | 498 labelled claims |

Non-code roles (design, product, writing, research, general) are interviewed
from resume claims only. They exercise the claim-only path, where a project can
still reach `Author` from interview evidence without a repository.

## Metrics

`scripts/run_calibration.py` computes the following.

### Claim confusion and status metrics

Every labelled claim is matched to the engine's claim by normalised text. A
missing claim is reported as `missing` rather than silently dropped. The
confusion matrix counts expected against actual for `verified`, `contradicted`,
`unverifiable` and `missing`.

Precision and recall are reported per status. The important class is
`contradicted`: a false contradiction is an accusation against a candidate,
while a missed contradiction lets an inflated claim through. Precision on that
class is therefore the first number to watch.

Per-type, per-format and per-role breakdowns use the same matching. Types with
zero contradicted support show `n/a` in the generated table; that means "there
was nothing of this type to contradict", not "the engine failed". The generated
report and this document should be read together for that reason.

### Extraction confidence

Each extracted claim carries a confidence. Calibration reports expected
calibration error (ECE) over confidence bins:

```
ECE = sum over bins of (share of claims in bin) * |mean confidence - accuracy|
```

Lower is better. A confidence of 0.94 with accuracy 1.00 means the parser is
conservative, not overconfident. ECE still matters because a future parser that
is confidently wrong will move this number.

### Verdict metrics

Project verdicts are `Author`, `Inconclusive` or `Not Author`. The runner
reports accuracy, macro F1 and the full confusion matrix. Accuracy alone can
hide a class that is never predicted; macro F1 does not.

Expected verdicts follow the rules the engine is supposed to implement:

- two or more contradicted claims: `Not Author`;
- one contradicted claim with a level-3 ownership answer elsewhere:
  `Inconclusive`;
- one contradicted claim without that ownership evidence: `Not Author`;
- no contradictions, strong answers, at least two verified claims: `Author`;
- otherwise: `Inconclusive`.

For claim-only roles, a strong answer with a level-3 ownership answer and a
second scored area is `Author`; a strong answer without the second area stays
`Inconclusive`.

### Ranking

Within each triad, all three candidates must rank in answer order: strong
first, partial second, weak third. The metric is pairwise: for each pair in the
triad, does the better answer rank higher? Ties are not credited. The final
tie-break is candidate id, which is deterministic but arbitrary; it must not
decide a triad, and the pairwise metric will show it if it does.

## Results

From the current `calibration/results.json`:

| metric | dev | test |
|---|---|---|
| candidates | 60 | 60 |
| claims | 252 | 246 |
| claim accuracy | 1.0 | 1.0 |
| contradiction precision | 1.0 | 1.0 |
| contradiction recall | 1.0 | 1.0 |
| verdict accuracy | 1.0 | 1.0 |
| verdict macro F1 | 1.0 | 1.0 |
| ranking pairwise accuracy | 1.0 | 1.0 |
| extraction ECE | 0.0629 | 0.0605 |

Test verdict confusion:

| expected \ predicted | Author | Inconclusive | Not Author |
|---|---|---|---|
| Author | 13 | 0 | 0 |
| Inconclusive | 0 | 32 | 0 |
| Not Author | 0 | 0 | 15 |

Role detection is a separate check. The latest run detects the intended role
for all 120 candidates, and every one of the 13 roles is represented in both
splits. The generated job descriptions are formulaic, so this is a check that
the keyword configs are internally consistent, not a claim about arbitrary
real-world job ads.

All four resume formats parse to the same structure in the sample parity test
and in calibration. The two splits do not contain the same formats: dev uses
text and two-column PDF, test uses Markdown and single-column PDF. Format
accuracy is therefore a within-format check, not a dev-versus-test comparison.

## Reading these numbers honestly

The perfect scores are not an unbiased estimate of production accuracy. They
are a regression check.

The test split was consulted while fixing failures during development. That is
normal engineering, but it means the test set has informed the code. A score of
1.0 says the current rules reproduce the construction labels consistently; it
does not say a new, unseen repository will be judged correctly. The honest
claim is: "on a controlled construction set of 120 candidates, with test
failures used to drive fixes, the engine reproduces every label." Anything
stronger would require a fresh held-out set that no fix has seen.

Other limits:

- **The world is synthetic.** Repositories are small, builds are captured
  logs, and histories have at most a few commits. Fork detection, monorepo
  scoping and bulk-commit ownership are exercised, but not at real-repo scale.
- **Answers are scripted.** Strong, partial and weak answers test scoring
  consistency. They do not estimate how real candidates speak, ramble, change
  their minds or answer a different question.
- **Labels are construction facts.** They are auditable but not adjudicated by
  a human reviewer. A real candidate can make a claim that is true in a way the
  construction model did not anticipate.
- **One project per candidate.** Project-count and cross-project ranking
  effects are covered only by the six adjudicated samples.
- **Fairness is not audited here.** The separate fairness test checks style
  invariance on four candidates. It is not a demographic adverse-impact audit.
- **The job descriptions are generated from templates.** Role detection on
  these descriptions is a config consistency check, not a benchmark on real
  postings.

## Changing a threshold

A scoring or verification threshold is changed only when both conditions hold:

1. held-out (test) accuracy improves or stays at 1.0 with no regression in
   contradiction precision;
2. the six adjudicated sample verdicts are unchanged.

A change that moves the sample ranking is allowed only when the ranking
scripts are rerun unchanged, the new order is recorded in `README.md`, and the
move comes from a stricter rule or a corrected tie-break, not from a changed
script. A change that alters an adjudicated sample verdict needs a written
justification in the commit or pull request. A threshold that improves the
synthetic score while changing an adjudicated sample verdict is not accepted by
default.

The current constants are printed in `calibration/REPORT.md` and stored in
`results.json`:

| constant | value | meaning |
|---|---|---|
| `RUBRIC_PASS` | 0.50 | coverage needed for the probe's full level |
| `RUBRIC_PARTIAL` | 0.25 | coverage needed for one level below |
| `RUBRIC_MIN_HITS` | 2 | minimum rubric groups hit on a multi-point probe |
| `SPECIFIC_MIN` | 2 | specific details needed before an answer scores |
| `TEST_TOLERANCE` | 1.5 | relative test-count tolerance |
| `TEST_SLACK` | 3 | absolute test-count slack |
| `COVERAGE_VERIFIED` | 0.60 | coverage threshold for a coverage claim |

## Reproducing

From `ai-interviewer/`:

```bat
.venv\Scripts\python.exe scripts\build_calibration.py --write-manifest
.venv\Scripts\python.exe scripts\run_calibration.py
```

The runner materialises candidates under `calibration/generated/`, which is
gitignored, and writes:

- `calibration/manifest.json`: the 120 construction specifications and labels;
- `calibration/results.json`: aggregate metrics plus one audit row per
  candidate and claim;
- `calibration/REPORT.md`: the generated tables.

For a quick check without writing results:

```bat
.venv\Scripts\python.exe scripts\run_calibration.py --limit 12 --no-write
```

A full run takes several minutes on Windows because it creates and reads 120
git repositories. Setting `--root` reuses or moves the generated tree.

## Files

| path | role |
|---|---|
| `scripts/build_calibration.py` | decides the facts, writes the manifest, materialises resumes, PDFs, repos and builds |
| `scripts/run_calibration.py` | runs the engine, matches claims, computes metrics, writes results and report |
| `scripts/build_role_configs.py` | generates the 13 validated role configs |
| `scripts/run_real_levels.py` | collects or reports real reader choices, exports gates, compares models and measures transfer |
| `scripts/eval_natural.py` | builds and reports the hand-written natural answer benchmark |
| `app/roles/*.json` | role definitions consumed at runtime |
| `calibration/manifest.json` | labelled specifications |
| `calibration/results.json` | metrics and per-candidate audit rows |
| `calibration/REPORT.md` | generated summary |
| `tests/test_calibration.py` | manifest invariants and a three-candidate end-to-end smoke run |

## Fitted gate and level files

`scripts/run_real_levels.py report` writes one gate file per alpha
(`gate_<slug>_a0.05.json`, `a0.10`, `a0.20`) and two level files
(`levels_<slug>_bonferroni.json`, `levels_<slug>_max_score.json`). A gate file
stores `alpha`, `threshold`, `acceptance`, `errors`, `total`, `empirical_risk`
and `method`. A level file stores `alpha`, `calibration`, `max_concepts`,
`method`, `quantile` (Bonferroni) or `quantiles` (max-score).

When the input JSON has provenance, the files include a `provenance` block:

| field | meaning |
| --- | --- |
| `version` | provenance schema version, currently `1` |
| `model`, `quant`, `runner` | reader identity from the collected JSON |
| `prompt_task`, `prompt_hash` | task name and SHA-256 of the reader prompt |
| `decoding`, `answer_seed` | decoding description and seed used for answers |
| `dataset`, `dataset_sha256` | relative dataset path and its SHA-256 |
| `alpha`, `declared_coverage` | gate or level target |

The block is added only when it is non-empty, so older exact-dictionary tests
still pass. At runtime the UI compares the live reader model and prompt hash
with this block and lists mismatches in the methods card. It also warns when
the live model name is unknown. These warnings are informative; they do not
change a score.

`--calibration-dir <folder>` writes generated files to another folder. A
reproducibility test uses it to compare the five generated JSON files and
`REAL_LEVELS.md` against the committed versions.
