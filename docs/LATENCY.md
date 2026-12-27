# Latency and footprint

Measured on 2026-12-15 with `python scripts/make_latency.py` on Windows, CPython
3.12.13, a single process, no GPU. Every number below is measured, not estimated.

## Preparation, one `start` per candidate

`harness` time is what the harness measured end to end; `in-process` is the
same work without the JSON-lines boundary. Peak RSS is the working set of a
fresh interpreter that runs the whole interview, including reading every
repository and every build log.

| candidate | start, in-process | start, harness | peak RSS | Python peak | VRAM |
| --- | --- | --- | --- | --- | --- |
| candidate_01 | 5.104 s | 5.937 s | 26.2 MB | 1.0 MB | 0.0 MB |
| candidate_02 | 5.516 s | 4.844 s | 25.9 MB | 0.9 MB | 0.0 MB |
| candidate_03 | 5.367 s | 6.547 s | 25.9 MB | 0.9 MB | 0.0 MB |
| candidate_04 | 5.240 s | 6.391 s | 25.3 MB | 0.7 MB | 0.0 MB |
| candidate_05 | 5.188 s | 7.250 s | 25.7 MB | 0.8 MB | 0.0 MB |
| candidate_06 | 4.818 s | 4.672 s | 25.5 MB | 0.8 MB | 0.0 MB |

The 10-minute preparation limit is 600 s. The slowest candidate uses about
0.9 % of it. There is no GPU work: `torch`, `cupy`, `tensorrt` and
`onnxruntime` are never imported, so VRAM use is **0 MB**. If the optional
local-model layer is configured, it runs one extraction call inside `start`
and its output is cached; the model's own memory is the model's cost, not the
engine's, and the cache makes the call happen once per job description.

## Per method, across all six interviews

Times are wall-clock, in-process, so they include scoring, evidence selection
and serialising the reply. The harness limit for each of these is 20 s.

| method | calls | mean | max | median |
| --- | --- | --- | --- | --- |
| suggest | 60 | 0.000019 s | 0.000047 s | 0.000018 s |
| asked | 60 | 0.000150 s | 0.000708 s | 0.000134 s |
| record | 60 | 0.005568 s | 0.012172 s | 0.005284 s |
| notes | 60 | 0.002339 s | 0.005357 s | 0.002117 s |
| report | 6 | 0.108660 s | 0.154335 s | 0.102532 s |

The slowest non-`start` reply the harness observed across the six recorded runs
was **0.094 s**, about 0.47 % of the 20 s limit.

## Why it is fast

- `start` reads each repository once into an in-memory `RepoFacts` and never
  re-reads it. There is no index and no embedding store.
- `suggest`, `asked`, `record`, `notes` and `report` work on that structure and
  on the transcript. With no model configured they are pure functions of facts
  already in memory.
- Every regex and sort is bounded and deterministic. Nothing streams, nothing
  retries and nothing sleeps.
- All numbers in this file were measured with no model configured. When a local
  model is configured (`INTERVIEW_MODEL_CMD`), each reader call has its own
  timeout (default 10 s, capped at 15 s), is validated, and is stored in a
  content-addressed cache before it is used. A replay reads the cache. A local
  reader check on 2026-12-26 with Qwen2.5-1.5B-Instruct Q4_K_M served by
  llama.cpp b13718 on CPU (8 threads, context 2048) over 350 rows (350 fresh
  `judge_answer_options` calls and no content-cache hits) took 710.8 s in
  total (2.03 s mean per row, including process spawn and bridge overhead)
  with 0 failed replies; see `docs/METHODS.md` and
  `calibration/REAL_LEVELS.md`. Real-model latency on a
  GPU is not measured in this repository; the Colab path is provided without a
  committed GPU result. In the UI, the same reader calls start after the
  candidate pauses typing (900 ms debounce). A matching submit reads the
  cache, so the model wait moves into typing time; a changed answer cancels
  the running prefetch and runs a new call. Restored open sessions replay
  their recorded calls on first use, so a server restart spends no model
  calls up front. On 2026-12-27, a headless Chrome run against the local UI with
  the same model on CPU (8 threads, context 2048) measured one weak answer
  after the prefetch finished: the prefetch request took **4.80 s** with 2
  fresh validated calls (`judge_answer` and `follow_up`), then the matching
  `record` took **49 ms** with 0 new model calls, and the next `suggest` took
  **59 ms** with 0 new model calls. The same answer submitted immediately
  after typing, before the 900 ms debounce, took **1.56 s** for `record` and
  **3.34 s** for the next `suggest`, each with 1 fresh model call. This is one
  answer on one machine, not a benchmark.

## Reproduce

```powershell
cd ai-interviewer
.venv\Scripts\python.exe scripts\make_latency.py
```
