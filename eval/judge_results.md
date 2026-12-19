# Diagnosis quality: LLM-as-judge

- Generator: `gemini-3.1-flash-lite` (Diagnostic agent, RAG over runbooks). Baseline: the deterministic offline template.
- Judge: `gemini-3.7-flash`, a different model from the generator, temperature 0, blind to which system wrote the text,
  graded against the reference runbook of the anomaly family. Run on 2026-12-19.
- Data: the 3 anomalous held-out blocks of `demo/replay.jsonl` (write_pipeline_failure).

| System | Judged | Pass | Grounded (1-5) | Correct (1-5) | Specific (1-5) | Names the right runbook |
|---|---|---|---|---|---|---|
| LLM (`gemini-3.1-flash-lite`) | 2/3 | 2/2 | 5.00 | 5.00 | 4.00 | 3/3 |
| Offline template | 3/3 | 3/3 | 5.00 | 5.00 | 4.00 | 3/3 |

LLM failures during generation: 0. Judge calls that failed after retries: 1 (not counted in the scores). Tokens: generator 1074 in / 147 out over 3 calls; judge 2125 in / 1460 out.

Caveats: one judge model, one run, 35 blocks from 4 runbook families; an LLM judge can share blind spots with
the generator. Per-item verdicts and reasons are in `eval/judge_details.jsonl` for manual review.
