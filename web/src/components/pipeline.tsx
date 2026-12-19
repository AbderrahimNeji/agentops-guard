"use client";

import clsx from "clsx";
import { Bot, BrainCircuit, CheckCircle2, Gavel, Radar, Wrench } from "lucide-react";
import type { Verdict } from "@/lib/api";
import { STAGES, type PipelineRun, type Stage } from "@/lib/live";
import { Badge, fmtMs, runbookLabel } from "./ui";

const META: Record<Stage, { title: string; icon: React.ElementType; role: string }> = {
  detector: { title: "Detector", icon: Radar, role: "ML model (RandomForest)" },
  diagnostic: { title: "Diagnostic", icon: BrainCircuit, role: "Hybrid RAG + LLM" },
  action: { title: "Action", icon: Wrench, role: "Proposes remediation" },
  supervisor: { title: "Supervisor", icon: Gavel, role: "Deterministic guard" },
};

const VERDICT: Record<Verdict, ["good" | "warning" | "critical", string]> = {
  executed: ["good", "executed"],
  needs_approval: ["warning", "needs approval"],
  blocked: ["critical", "blocked"],
};

type D = Record<string, unknown>;

function Summary({ stage, data }: { stage: Stage; data: D }) {
  if (stage === "detector") {
    const unusual = (data.unusual_events as string[]) ?? [];
    const novel = (data.novel_events as string[]) ?? [];
    return (
      <div className="space-y-1.5">
        {novel.length > 0 && <Badge tone="warning">{novel.length} unrecognised event type{novel.length > 1 ? "s" : ""}</Badge>}
        <div className="text-xs">
          {data.is_anomaly ? <span className="font-medium text-amber-300">Anomaly</span> : <span className="text-emerald-400">Normal</span>}
          <span className="text-muted"> · confidence {Number(data.confidence ?? 0).toFixed(2)}</span>
        </div>
        {novel.slice(0, 1).map((u) => (
          <div key={u} className="truncate font-mono text-[11px] text-amber-200/80" title={u}>{u}</div>
        ))}
        {unusual.slice(0, 2).map((u) => (
          <div key={u} className="truncate font-mono text-[11px] text-muted" title={u}>{u}</div>
        ))}
      </div>
    );
  }
  if (stage === "diagnostic") {
    const src = (data.sources as string[]) ?? [];
    return (
      <div className="space-y-1.5">
        {data.runbook_match === false ? <Badge tone="warning">no matching runbook</Badge> : <Badge tone="info">{runbookLabel(src[0])}</Badge>}
        <p className="line-clamp-3 text-xs text-muted">{String(data.diagnosis ?? "")}</p>
      </div>
    );
  }
  if (stage === "action") {
    const acts = (data.proposed_actions as { name: string; args?: { target?: string } }[]) ?? [];
    const dropped = (data.feedback_suppressed as string[]) ?? [];
    return (
      <ul className="space-y-1">
        {acts.map((a, i) => (
          <li key={i} className="truncate font-mono text-[11px]" title={a.name}>{a.name}({a.args?.target ?? ""})</li>
        ))}
        {dropped.map((d) => (
          <li key={d} className="truncate text-[11px] text-muted" title="Operators kept rejecting this action for this runbook">
            <span className="font-mono line-through">{d}</span> · dropped (operator feedback)
          </li>
        ))}
      </ul>
    );
  }
  const ds = (data.decisions as { action: string; verdict: Verdict }[]) ?? [];
  return (
    <ul className="space-y-1">
      {ds.map((d, i) => (
        <li key={i} className="flex items-center justify-between gap-2 text-[11px]">
          <span className="truncate font-mono">{d.action}</span>
          <Badge tone={VERDICT[d.verdict][0]}>{VERDICT[d.verdict][1]}</Badge>
        </li>
      ))}
    </ul>
  );
}

export function Pipeline({ run }: { run?: PipelineRun }) {
  const done = run ? STAGES.filter((s) => run.stages[s]) : [];
  const normal = run?.stages.detector && !run.stages.detector.data.is_anomaly;
  const activeIdx = run && run.status !== "done" ? done.length : -1;
  const progress = run ? (normal ? 4 : done.length) : 0;
  return (
    <div className="space-y-4">
    {/* progress rail: detector -> diagnostic -> action -> supervisor */}
    <div className="flex items-center gap-2 px-1" aria-hidden>
      {STAGES.map((s, i) => (
        <div key={s} className="flex flex-1 items-center gap-2 last:flex-none">
          <div className={clsx(
            "grid h-6 w-6 shrink-0 place-items-center rounded-full text-[11px] font-semibold tabular-nums ring-1 transition-colors",
            i < progress && !(normal && i > 0) ? "bg-emerald-500/15 text-emerald-300 ring-emerald-500/40"
              : i === activeIdx ? "pulse-ring bg-blue-500/15 text-blue-300 ring-blue-500/50"
              : "bg-white/[0.03] text-zinc-600 ring-white/10",
          )}>{i + 1}</div>
          {i < STAGES.length - 1 && (
            <div className="h-px flex-1 overflow-hidden rounded bg-white/[0.07]">
              <div className={clsx("h-full bg-gradient-to-r from-emerald-500/70 to-emerald-400/40 transition-all duration-500",
                i < progress - 1 && !normal ? "w-full" : "w-0")} />
            </div>
          )}
        </div>
      ))}
    </div>
    <ol className="grid grid-cols-1 gap-3 sm:grid-cols-2 min-[1700px]:grid-cols-4" aria-label="Agent pipeline">
      {STAGES.map((s, i) => {
        const { title, icon: Icon, role } = META[s];
        const st = run?.stages[s];
        const skipped = normal && i > 0;
        const active = i === activeIdx && run?.status === "running";
        return (
          <li
            key={s}
            className={clsx(
              "relative min-h-36 min-w-0 overflow-hidden rounded-xl border p-3.5 transition-colors",
              st ? "border-white/10 bg-white/[0.035]" : active ? "border-blue-500/50 bg-blue-500/[0.06] shadow-[0_0_24px_-8px_rgb(51_140_237/0.5)]" : "border-line bg-white/[0.012]",
              skipped && "opacity-40",
            )}
          >
            {st && <div className="absolute inset-x-0 top-0 h-px bg-gradient-to-r from-transparent via-emerald-400/60 to-transparent" aria-hidden />}
            <div className="mb-2.5 flex items-center gap-2">
              <div className={clsx("grid h-7 w-7 place-items-center rounded-lg",
                st ? "bg-emerald-500/15 text-emerald-400" : active ? "pulse-ring bg-info/15 text-info" : "bg-panel-2 text-zinc-500")}>
                {st ? <CheckCircle2 className="h-4 w-4" aria-hidden /> : <Icon className="h-4 w-4" aria-hidden />}
              </div>
              <div className="min-w-0 flex-1">
                <div className="text-sm font-medium leading-tight">{title}</div>
                <div className="truncate text-[11px] text-muted">{role}</div>
              </div>
              {st && <span className="text-[11px] tabular-nums text-muted">{fmtMs(st.ms)}</span>}
            </div>
            {st ? (
              <Summary stage={s} data={st.data} />
            ) : (
              <div className="text-xs text-zinc-600">
                {skipped ? "Skipped: no anomaly" : active ? (
                  <span className="inline-flex items-center gap-1.5 text-blue-300"><Bot className="h-3.5 w-3.5 animate-pulse" aria-hidden /> working…</span>
                ) : "Waiting"}
              </div>
            )}
          </li>
        );
      })}
    </ol>
    </div>
  );
}
