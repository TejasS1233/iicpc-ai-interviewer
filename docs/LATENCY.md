# Latency and footprint

Measured on 2026-12-10 with `python .scratch/make_latency.py` on Windows, CPython
3.12.13, a single process, no GPU. Every number below is measured, not estimated.

## Preparation, one `start` per candidate

`harness` time is what the harness measured end to end; `in-process` is the
same work without the JSON-lines boundary. Peak RSS is the working set of a
fresh interpreter that runs the whole interview, including reading every
repository and every build log.

| candidate | start, in-process | start, harness | peak RSS | Python peak | VRAM |
| --- | --- | --- | --- | --- | --- |
| candidate_01 | 0.953 s | 1.031 s | 23.2 MB | 0.7 MB | 0.0 MB |
| candidate_02 | 0.937 s | 1.109 s | 23.3 MB | 0.6 MB | 0.0 MB |
| candidate_03 | 0.974 s | 1.125 s | 23.4 MB | 0.6 MB | 0.0 MB |
| candidate_04 | 0.914 s | 1.156 s | 22.7 MB | 0.4 MB | 0.0 MB |
| candidate_05 | 0.865 s | 1.109 s | 23.2 MB | 0.5 MB | 0.0 MB |
| candidate_06 | 0.918 s | 0.984 s | 23.0 MB | 0.5 MB | 0.0 MB |

The 10-minute preparation limit is 600 s. The slowest candidate uses about
0.2 % of it. There is no GPU work: `torch`, `cupy`, `tensorrt` and
`onnxruntime` are never imported, so VRAM use is **0 MB**. If the optional
local-model layer is configured, it runs one extraction call inside `start`
and its output is cached; the model's own memory is the model's cost, not the
engine's, and the cache makes the call happen once per job description.

## Per method, across all six interviews

Times are wall-clock, in-process, so they include scoring, evidence selection
and serialising the reply. The harness limit for each of these is 20 s.

| method | calls | mean | max | median |
| --- | --- | --- | --- | --- |
| suggest | 60 | 0.000008 s | 0.000024 s | 0.000007 s |
| asked | 60 | 0.000064 s | 0.000176 s | 0.000056 s |
| record | 60 | 0.002083 s | 0.003537 s | 0.001957 s |
| notes | 60 | 0.000814 s | 0.001566 s | 0.000738 s |
| report | 6 | 0.017300 s | 0.021599 s | 0.018810 s |

The slowest non-`start` reply the harness observed across the six recorded runs
was **0.016 s**, about 0.08 % of the 20 s limit.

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
.venv\Scripts\python.exe .scratch\make_latency.py
```
