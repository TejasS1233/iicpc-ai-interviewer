# Real-model check of the six reader tasks

Date: 2026-12-22. Model: Qwen2.5-1.5B-Instruct (Q4_K_M) through
`scripts/model_bridge.py` on a local llama.cpp server. Run:

```
INTERVIEW_MODEL_CMD='".venv/Scripts/python.exe" "scripts/model_bridge.py"' \
  .venv/Scripts/python.exe scripts/check_reader_tasks.py
```

| Task | Result | Time | Detail |
| --- | --- | ---: | --- |
| `refine` (extract_requirements) | accepted | 5.08 s | restatements validated against the job description; cached on rerun |
| `paragraph_requirements` | fallback | 6.14 s | model reply rejected: requirement 1.quote does not state a requirement |
| `resume_structure` | accepted | 6.14 s | fresh after the first run timed out at 10.38 s |
| `follow_up` | accepted | 2.53 s | cached on rerun |
| `classify_question` | accepted | 2.64 s | cached on rerun |
| `judge_answer` | accepted | 3.27 s | cached on rerun |

Five of six tasks accepted a validated reply. `paragraph_requirements` fell
back to the deterministic parser when the small model quoted a line that did
not carry a requirement cue; the validator rejected it as designed. The first
`resume_structure` call exceeded the 10 s turn budget and also fell back; the
second attempt passed. On this machine the 1.5B model is close to the time
limit for the heavier tasks.

Every reply is checked before use, cached by content, and never sets a claim
verdict. When a reply is rejected or missing, the deterministic result is used.
