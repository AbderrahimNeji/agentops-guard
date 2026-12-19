"""LLM-as-judge for the Diagnostic agent.

For every anomalous held-out block of demo/replay.jsonl (35), this script:
1. runs the Detector and Diagnostic agents (generator: GEMINI_MODEL) -> "llm" diagnosis;
2. builds the deterministic offline diagnosis for the same retrieval -> "template" baseline;
3. asks a JUDGE model (JUDGE_MODEL, a different model from the generator) to score each
   diagnosis, blind to which system wrote it, against the reference runbook of the
   anomaly family (reference-guided, pointwise, temperature 0, JSON output).

Rubric (1-5 each):
- grounded : every claim is supported by the observed evidence or the runbook; nothing invented
- correct  : the cause given matches the reference runbook's probable causes for this evidence
- specific : names the concrete events / components involved rather than generic advice
Plus "pass": the diagnosis would correctly orient an on-call engineer.

Objective check alongside the judge: does the diagnosis name the expected runbook?

Writes eval/judge_results.md and eval/judge_details.jsonl.
Usage: GEMINI_API_KEY=... JUDGE_MODEL=... python eval/judge_diagnoses.py [--limit N]
"""
import json
import os
from types import SimpleNamespace
import re
import statistics
import sys
import time

from agentops_guard.agents import llm
from agentops_guard.agents.detector_agent import detector_node
from agentops_guard.agents.diagnostic_agent import _offline_diagnosis, diagnostic_node
from agentops_guard.config import GEMINI_MODEL, ROOT, RUNBOOKS
from agentops_guard.rag.retriever import get_retriever

JUDGE_PROMPT = """You are grading an incident diagnosis written for an HDFS on-call engineer.
Grade ONLY against the evidence and the reference runbook below. Do not reward length or style.

Observed evidence (from the anomaly detector):
{evidence}

Reference runbook for this incident (ground truth family: {family}):
{runbook}

Diagnosis to grade:
\"\"\"{diagnosis}\"\"\"

Score each criterion from 1 (bad) to 5 (excellent):
- grounded: every claim is supported by the evidence or the runbook; 1 if it invents components, metrics or events.
- correct: the cause it gives matches the runbook's probable causes for this evidence; 1 if it blames the wrong failure family.
- specific: it names the concrete events/components involved; 1 if it is generic.
Then "pass": true if this diagnosis would correctly orient an on-call engineer, else false.

Answer with JSON only: {{"grounded": n, "correct": n, "specific": n, "pass": true|false, "reason": "one sentence"}}"""

CRITERIA = ["grounded", "correct", "specific"]


def judge_client(model: str):
    from langchain_google_genai import ChatGoogleGenerativeAI
    return ChatGoogleGenerativeAI(model=model, google_api_key=os.environ["GEMINI_API_KEY"], temperature=0.0,
                                  timeout=60, max_retries=1)


def parse_verdict(text: str) -> dict:
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        raise ValueError(f"no JSON in judge output: {text[:200]!r}")
    v = json.loads(m.group(0))
    out = {c: int(v[c]) for c in CRITERIA}
    if not all(1 <= out[c] <= 5 for c in CRITERIA):
        raise ValueError(f"score out of range: {v}")
    out["pass"] = bool(v["pass"])
    out["reason"] = str(v.get("reason", ""))[:300]
    return out


def strip_markers(diagnosis: str) -> str:
    """Blind the judge: remove the offline tag so it cannot tell which system wrote it."""
    return diagnosis.replace("[offline] ", "")


def mentions_runbook(diagnosis: str, family: str) -> bool:
    d = diagnosis.lower()
    return family in d or family.replace("_", " ") in d


def main(limit: int | None = None) -> None:
    if llm.llm_mode() != "online":
        sys.exit("needs GEMINI_API_KEY (the generator and the judge are LLM calls)")
    judge_model = os.getenv("JUDGE_MODEL", "")
    if not judge_model:
        sys.exit("set JUDGE_MODEL to a model different from GEMINI_MODEL")
    judge = judge_client(judge_model)
    blocks = [json.loads(line) for line in open(ROOT / "demo/replay.jsonl")]
    blocks = [b for b in blocks if b["label"] == 1][:limit]
    retriever = get_retriever()
    rows, gen_usage, judge_usage = [], {"calls": 0, "input_tokens": 0, "output_tokens": 0}, {"input_tokens": 0, "output_tokens": 0}

    for n, b in enumerate(blocks, 1):
        state = {"incident_id": f"judge-{b['block']}", "log_lines": b["lines"], "degraded": False, "errors": []}
        state.update(detector_node(state))
        with llm.track_usage() as u:
            diag = diagnostic_node(state)
        for k in gen_usage:
            gen_usage[k] += u[k]
        chunks = retriever.search(" ".join(state.get("unusual_events") or state.get("missing_events") or []) or
                                  " ".join(b["lines"][:20]), k=2)
        # negative control: a well-formed diagnosis from ANOTHER runbook; a useful judge must fail it
        others = sorted(p.stem for p in RUNBOOKS.glob("*.md") if p.stem != b["expected_runbook"])
        wrong = others[n % len(others)]
        wrong_chunk = SimpleNamespace(source=wrong, text=(RUNBOOKS / f"{wrong}.md").read_text())
        candidates = {"llm": diag["diagnosis"], "template": _offline_diagnosis(chunks[0]),
                      "control": _offline_diagnosis(wrong_chunk)}
        evidence = (f"Unusual events: {state.get('unusual_events') or 'none'}\n"
                    f"Missing expected events: {state.get('missing_events') or 'none'}")
        runbook = (RUNBOOKS / f"{b['expected_runbook']}.md").read_text()
        for system, text in candidates.items():
            row = {"block": b["block"], "family": b["expected_runbook"], "system": system, "diagnosis": text,
                   "names_runbook": mentions_runbook(text, b["expected_runbook"]),
                   "llm_failed": system == "llm" and bool(diag.get("degraded"))}
            if row["llm_failed"]:
                rows.append({**row, "verdict": None})
                continue
            prompt = JUDGE_PROMPT.format(evidence=evidence, family=b["expected_runbook"], runbook=runbook,
                                         diagnosis=strip_markers(text))
            msg = None
            for attempt in range(4):  # the judge API returns transient 503/504 under load
                llm._pace()
                try:
                    msg = judge.invoke(prompt)
                    break
                except Exception as e:
                    row["judge_error"] = repr(e)[:200]
                    time.sleep(10 * (attempt + 1))
            if msg is None:
                row["verdict"] = None
                rows.append(row)
                continue
            row.pop("judge_error", None)
            meta = getattr(msg, "usage_metadata", None) or {}
            judge_usage["input_tokens"] += meta.get("input_tokens", 0)
            judge_usage["output_tokens"] += meta.get("output_tokens", 0)
            content = msg.content if isinstance(msg.content, str) else "".join(
                p.get("text", "") if isinstance(p, dict) else str(p) for p in msg.content)
            try:
                row["verdict"] = parse_verdict(content)
            except (ValueError, KeyError, json.JSONDecodeError) as e:
                row["verdict"], row["judge_error"] = None, repr(e)[:200]
            rows.append(row)
        print(f"[{n}/{len(blocks)}] {b['expected_runbook']}: "
              + ", ".join(f"{r['system']}={r['verdict']['pass'] if r.get('verdict') else 'n/a'}" for r in rows[-3:]),
              flush=True)

    write_report(rows, judge_model, gen_usage, judge_usage)


def summarise(rows: list[dict], system: str) -> dict:
    mine = [r for r in rows if r["system"] == system]
    judged = [r for r in mine if r.get("verdict")]
    s = {"n": len(mine), "judged": len(judged), "llm_failed": sum(r["llm_failed"] for r in mine),
         "judge_failed": sum(1 for r in mine if r.get("judge_error")),
         "names_runbook": sum(r["names_runbook"] for r in mine),
         "pass": sum(r["verdict"]["pass"] for r in judged)}
    for c in CRITERIA:
        s[c] = statistics.mean(r["verdict"][c] for r in judged) if judged else None
    return s


def write_report(rows, judge_model, gen_usage, judge_usage) -> None:
    with open(ROOT / "eval/judge_details.jsonl", "w") as f:
        for r in rows:
            f.write(json.dumps(r) + "\n")
    s = {sys_: summarise(rows, sys_) for sys_ in ("llm", "template", "control")}
    fam = sorted({r["family"] for r in rows})
    lines = [
        "# Diagnosis quality: LLM-as-judge",
        "",
        f"- Generator: `{GEMINI_MODEL}` (Diagnostic agent, RAG over runbooks). Baseline: the deterministic offline template.",
        "- Negative control: the template diagnosis of a different runbook for each block. A judge that passes these is not discriminating.",
        f"- Judge: `{judge_model}`, a different model from the generator, temperature 0, blind to which system wrote the text,",
        "  graded against the reference runbook of the anomaly family. Run on " + time.strftime("%Y-%m-%d") + ".",
        f"- Data: the {s['llm']['n']} anomalous held-out blocks of `demo/replay.jsonl` ({', '.join(fam)}).",
        "",
        "| System | Judged | Pass | Grounded (1-5) | Correct (1-5) | Specific (1-5) | Names the right runbook |",
        "|---|---|---|---|---|---|---|",
    ]
    for name, label in [("llm", f"LLM (`{GEMINI_MODEL}`)"), ("template", "Offline template"),
                        ("control", "Negative control: another runbook's diagnosis")]:
        x = s[name]
        f2 = lambda v: f"{v:.2f}" if v is not None else "–"  # noqa: E731
        lines.append(f"| {label} | {x['judged']}/{x['n']} | {x['pass']}/{x['judged']} | {f2(x['grounded'])} | "
                     f"{f2(x['correct'])} | {f2(x['specific'])} | {x['names_runbook']}/{x['n']} |")
    lines += [
        "",
        f"LLM failures during generation: {s['llm']['llm_failed']}. Judge calls that failed after retries: "
        f"{sum(x['judge_failed'] for x in s.values())} (not counted in the scores). "
        f"Tokens: generator {gen_usage['input_tokens']} in / {gen_usage['output_tokens']} out over {gen_usage['calls']} calls; "
        f"judge {judge_usage['input_tokens']} in / {judge_usage['output_tokens']} out.",
        "",
        f"Caveats: one judge model, one run, {s['llm']['n']} blocks from {len(fam)} runbook families; an LLM judge can share blind spots with",
        "the generator. Per-item verdicts and reasons are in `eval/judge_details.jsonl` for manual review.",
    ]
    (ROOT / "eval/judge_results.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    lim = int(sys.argv[sys.argv.index("--limit") + 1]) if "--limit" in sys.argv else None
    main(lim)
