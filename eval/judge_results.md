# Diagnosis quality: LLM-as-judge

- Generator: `gemini-3.1-flash-lite` (Diagnostic agent, RAG over runbooks). Baseline: the deterministic offline template.
- Negative control: the template diagnosis of a different runbook for each block. A judge that passes these is not discriminating.
- Judge: `gemini-3.5-flash-lite`, a different model from the generator, temperature 0, blind to which system wrote the text,
  graded against the reference runbook of the anomaly family. Run on 2026-12-19.
- Data: the 35 anomalous held-out blocks of `demo/replay.jsonl` (incomplete_block_write, replication_and_deletion, write_pipeline_failure).

| System | Judged | Pass | Grounded (1-5) | Correct (1-5) | Specific (1-5) | Names the right runbook |
|---|---|---|---|---|---|---|
| LLM (`gemini-3.1-flash-lite`) | 35/35 | 35/35 | 5.00 | 5.00 | 5.00 | 35/35 |
| Offline template | 35/35 | 35/35 | 5.00 | 5.00 | 4.97 | 35/35 |
| Negative control: another runbook's diagnosis | 35/35 | 0/35 | 1.11 | 1.00 | 1.74 | 0/35 |

LLM failures during generation: 0. Judge calls that failed after retries: 0 (not counted in the scores). Tokens: generator 12433 in / 1984 out over 35 calls; judge 44442 in / 5560 out.

Caveats: one judge model, one run, 35 blocks from 3 runbook families; an LLM judge can share blind spots with
the generator. Per-item verdicts and reasons are in `eval/judge_details.jsonl` for manual review.
