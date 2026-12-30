# Latency and footprint

Measured on 2026-12-29 with `python scripts/make_latency.py` on Windows, CPython
3.12.13, a single process, no GPU. Every number below is measured, not estimated.

## Preparation, one `start` per candidate

`harness` time is what the harness measured end to end; `in-process` is the
same work without the JSON-lines boundary. Peak RSS is the working set of a
fresh interpreter that runs the whole interview, including reading every
repository and every build log.

| candidate | start, in-process | start, harness | peak RSS | Python peak | VRAM |
| --- | --- | --- | --- | --- | --- |
| candidate_01 | 1.629 s | 6.047 s | 30.4 MB | 1.8 MB | 0.0 MB |
| candidate_02 | 3.072 s | 7.438 s | 30.3 MB | 1.3 MB | 0.0 MB |
| candidate_03 | 1.772 s | 7.203 s | 30.9 MB | 2.0 MB | 0.0 MB |
| candidate_04 | 1.688 s | 5.469 s | 30.0 MB | 1.2 MB | 0.0 MB |
| candidate_05 | 1.350 s | 5.843 s | 30.4 MB | 1.2 MB | 0.0 MB |
| candidate_06 | 1.274 s | 5.281 s | 29.8 MB | 1.1 MB | 0.0 MB |

The 10-minute preparation limit is 600 s. The slowest candidate uses about
0.5 % of it. There is no GPU work: `torch`, `cupy`, `tensorrt` and
`onnxruntime` are never imported, so VRAM use is **0 MB**. If the optional
local-model layer is configured, it runs one extraction call inside `start`
and its output is cached; the model's own memory is the model's cost, not the
engine's, and the cache makes the call happen once per job description.

## Per method, across all six interviews

Times are wall-clock, in-process, so they include scoring, evidence selection
and serialising the reply. The harness limit for each of these is 20 s.

| method | calls | mean | max | median |
| --- | --- | --- | --- | --- |
| suggest | 55 | 0.000044 s | 0.000115 s | 0.000040 s |
| asked | 49 | 0.000037 s | 0.000072 s | 0.000035 s |
| record | 49 | 0.002933 s | 0.004400 s | 0.002903 s |
| notes | 49 | 0.000612 s | 0.000922 s | 0.000626 s |
| report | 6 | 0.057797 s | 0.193502 s | 0.035741 s |

The slowest non-`start` reply the harness observed across the six recorded runs
was **0.234 s**, about 1.17 % of the 20 s limit.

## Optional local-model reader (not in the table above)

Every number above is for the deterministic path with **no model configured**.
When a local reader is enabled, its calls are cached by content and are not
part of the per-method figures above. Measured reader results are reported
separately and honestly:

- Qwen2.5-1.5B-Instruct Q4_K_M on CPU (llama.cpp b13718, 8 threads) produced
  350 accepted `judge_answer_options` payloads in 710.8 s, about 2.03 s per
  call (`docs/METHODS.md`). That is the reader call only, not a harness
  end-to-end timing.
- A 7B reader run on a Tesla T4 (Transformers 4.57.6, 4-bit NF4) is recorded
  in `calibration/REAL_LEVELS_qwen2.5-7b.md` (349 of 350 questions used),
  again for the reader task, not for harness method latency.
- A full harness interview with a model configured has not been timed in this
  table, so no per-method latency claim is made for that path.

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
.venv\Scripts\python.exe scripts\make_latency.py
```
