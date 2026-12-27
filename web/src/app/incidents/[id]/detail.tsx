"use client";

import clsx from "clsx";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { use, useCallback, useEffect, useState } from "react";
import { ArrowLeft, BookOpen, FileClock, ListChecks, RefreshCw, SearchCheck, Terminal, ThumbsDown, ThumbsUp } from "lucide-react";
import { DecisionForm } from "@/components/decision-form";
import {
  ActionStatusBadge, Badge, Button, Card, CardHeader, IncidentStatusBadge, Kpi, RiskBadge, Skeleton,
  actionLabel, fmtDateTime, fmtMs, fmtTime, runbookLabel,
} from "@/components/ui";
import { api, type Incident } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useLiveRefresh } from "@/lib/live";

export function IncidentDetail({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const [inc, setInc] = useState<Incident | null>(null);
  const [error, setError] = useState(false);
  const load = useCallback(() => {
    api.incident(id).then(setInc).catch(() => setError(true));
  }, [id]);
  useEffect(load, [load]);
  useLiveRefresh(["incident.step", "incident.completed", "action.decided"], load);

  if (error) return <div className="text-sm text-muted">Incident {id} not found. <Link href="/incidents" className="text-info">Back</Link></div>;
  if (!inc) return <Skeleton className="h-96" />;

  const unusual = inc.unusual_events ?? [];
  // A line matches an unusual event when it contains every word of the event's template.
  const novel = inc.novel_events ?? [];
  const highlight = (l: string) =>
    novel.some((n) => l.includes(n)) ||
    unusual.some((u) => {
      const words = u.split(/\s+/).filter((w) => w.length > 2);
      return words.length > 0 && words.every((w) => l.includes(w));
    });

  return (
    <>
      <Link href="/incidents" className="mb-3 inline-flex items-center gap-1 text-xs text-muted hover:text-fg">
        <ArrowLeft className="h-3.5 w-3.5" aria-hidden /> Incidents
      </Link>
      <div className="mb-5 flex flex-wrap items-center gap-3">
        <h1 className="font-mono text-xl font-semibold">{inc.id}</h1>
        <IncidentStatusBadge status={inc.status} />
        {inc.degraded && <Badge tone="warning">degraded mode</Badge>}
        <span className="text-xs text-muted">{fmtDateTime(inc.created_at)} · source {inc.source} · LLM {inc.mode ?? "–"}
          {inc.llm_calls > 0 && ` · ${inc.llm_calls} calls, ${inc.tokens_in + inc.tokens_out} tokens`}</span>
        <LabelControl inc={inc} onDone={load} />
      </div>

      <Reevaluation inc={inc} />

      <div className="mb-5 grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Kpi label="Detector verdict" value={inc.is_anomaly == null ? "–" : inc.is_anomaly ? "Anomaly" : "Normal"}
          tone={inc.is_anomaly ? "warning" : undefined} hint={inc.confidence != null ? `confidence ${inc.confidence.toFixed(2)}` : undefined} />
        <Kpi label="Runbook" value={<span className="text-base">{inc.runbook_match === false ? "None matches" : runbookLabel(inc.sources[0])}</span>}
          tone={inc.runbook_match === false ? "warning" : undefined}
          hint={inc.expected_runbook ? (inc.expected_runbook === inc.sources[0] ? "matches ground truth" : `ground truth: ${runbookLabel(inc.expected_runbook)}`) : undefined} />
        <Kpi label="End-to-end latency" value={fmtMs(inc.latency_ms)} hint={inc.steps.map((s) => `${s.node} ${fmtMs(s.ms)}`).join(" · ")} />
        <Kpi label="Log lines" value={inc.log_lines?.length ?? 0} hint={inc.ground_truth != null ? `LogHub label: ${inc.ground_truth ? "anomaly" : "normal"}` : undefined} />
      </div>

      <div className="grid grid-cols-1 gap-5 xl:grid-cols-[1fr_420px]">
        <div className="space-y-5">
          <Card>
            <CardHeader title={<span className="inline-flex items-center gap-2"><BookOpen className="h-4 w-4 text-muted" aria-hidden /> Diagnosis</span>}
              subtitle={inc.sources.length ? `Retrieved runbooks: ${inc.sources.map(runbookLabel).join(", ")}` : undefined} />
            <div className="space-y-3 p-5 text-sm leading-relaxed">
              <p>{inc.diagnosis ?? <span className="text-muted">No diagnosis (no anomaly detected).</span>}</p>
              {novel.length > 0 && (
                <div className="rounded-lg border border-amber-900/70 bg-amber-950/30 p-3">
                  <div className="mb-1.5 text-xs font-medium text-amber-200">
                    Unrecognised log lines: event types the detector has never seen, so a human decides
                  </div>
                  {novel.map((n) => <div key={n} className="font-mono text-xs text-amber-100/90">{n}</div>)}
                </div>
              )}
              {unusual.length > 0 && (
                <div className="flex flex-wrap gap-1.5">
                  <span className="text-xs text-muted">Unusual events:</span>
                  {unusual.map((u) => <Badge key={u} tone="warning">{u}</Badge>)}
                </div>
              )}
              {inc.missing_events.length > 0 && (
                <div className="flex flex-wrap gap-1.5">
                  <span className="text-xs text-muted">Expected but missing:</span>
                  {inc.missing_events.map((u) => <Badge key={u}>{u}</Badge>)}
                </div>
              )}
              {inc.errors.length > 0 && (
                <div className="rounded-lg border border-amber-900/70 bg-amber-950/30 p-3 font-mono text-xs text-amber-200">{inc.errors.join("\n")}</div>
              )}
            </div>
          </Card>

          <Card>
            <CardHeader title={<span className="inline-flex items-center gap-2"><ListChecks className="h-4 w-4 text-muted" aria-hidden /> Actions & supervisor decisions</span>}
              subtitle="Low risk within mandate runs automatically; anything else waits for a human or is blocked" />
            <ul className="divide-y divide-line">
              {(inc.actions ?? []).length === 0 && <li className="px-5 py-6 text-sm text-muted">No action proposed.</li>}
              {inc.suppressed_actions.length > 0 && (
                <li className="px-5 py-3 text-xs text-muted">
                  Not proposed because operators kept rejecting it for this runbook:{" "}
                  {inc.suppressed_actions.map((a) => <Badge key={a}>{a}</Badge>)}
                </li>
              )}
              {(inc.actions ?? []).map((a) => (
                <li key={a.id} className="space-y-2.5 px-5 py-4">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-mono text-sm">{actionLabel(a.name, a.args)}</span>
                    <RiskBadge risk={a.risk} />
                    <ActionStatusBadge status={a.status} />
                  </div>
                  <div className="grid gap-1 text-xs text-muted sm:grid-cols-2">
                    <div><span className="text-zinc-500">Agent&apos;s reason:</span> {a.justification || "–"}</div>
                    <div><span className="text-zinc-500">Supervisor:</span> {a.reason}</div>
                    {a.decided_by && (
                      <div className="sm:col-span-2">
                        <span className="text-zinc-500">Decided by</span> {a.decided_by}{a.decided_at ? ` at ${fmtTime(a.decided_at)}` : ""}
                        {a.comment ? <> · “{a.comment}”</> : null}
                      </div>
                    )}
                    {a.result && <div className={`font-mono sm:col-span-2 ${a.status === "failed" ? "text-red-400" : a.status === "unknown" ? "text-amber-300" : "text-emerald-400"}`}>{a.result}</div>}
                  </div>
                  {a.status === "pending" && <DecisionForm actionId={a.id} onDone={load} compact />}
                  {a.status === "unknown" && <CheckTarget actionId={a.id} onDone={load} />}
                </li>
              ))}
            </ul>
          </Card>

          <Card>
            <CardHeader title={<span className="inline-flex items-center gap-2"><Terminal className="h-4 w-4 text-muted" aria-hidden /> Log window</span>}
              subtitle="Lines matching an unusual event are highlighted" />
            <div className="max-h-96 overflow-auto bg-black/40 px-4 py-3 font-mono text-[11.5px] leading-5">
              {(inc.log_lines ?? []).map((l, i) => (
                <div key={i} className={clsx("whitespace-pre-wrap break-all", highlight(l) ? "bg-amber-400/10 text-amber-200" : "text-zinc-400")}>
                  <span className="mr-3 select-none text-zinc-600">{String(i + 1).padStart(3, " ")}</span>{l}
                </div>
              ))}
            </div>
          </Card>
        </div>

        <Card className="h-fit">
          <CardHeader title={<span className="inline-flex items-center gap-2"><FileClock className="h-4 w-4 text-muted" aria-hidden /> Timeline</span>}
            subtitle="Audit events for this incident" />
          <ol className="relative space-y-4 px-5 py-4">
            {(inc.audit ?? []).map((e) => (
              <li key={e.id} className="relative pl-5">
                <span className={clsx("absolute left-0 top-1.5 h-2 w-2 rounded-full",
                  e.actor.startsWith("operator") ? "bg-amber-300" : e.actor === "system" ? "bg-zinc-500" : "bg-info")} aria-hidden />
                <div className="flex items-baseline justify-between gap-2">
                  <span className="text-sm font-medium">{e.actor}</span>
                  <span className="text-[11px] tabular-nums text-muted">{fmtTime(e.ts)}</span>
                </div>
                <div className="text-xs text-muted">{e.event.replaceAll("_", " ")}{describe(e.detail)}</div>
              </li>
            ))}
          </ol>
        </Card>
      </div>
    </>
  );
}

/** After an expired approval or an unknown outcome, the incident is analysed again before acting. */
function Reevaluation({ inc }: { inc: Incident }) {
  const { can } = useAuth();
  const router = useRouter();
  const [logs, setLogs] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const statuses = (inc.actions ?? []).map((a) => a.status);
  const expired = statuses.includes("expired");
  const due = (expired || statuses.includes("unknown")) && !statuses.some((s) => s === "pending" || s === "running");
  const link = (id: string) => <Link href={`/incidents/${id}`} className="font-mono text-info hover:underline">{id}</Link>;

  async function run() {
    setBusy(true);
    setError(null);
    try {
      const lines = logs.split("\n").filter((l) => l.trim());
      const next = await api.reevaluate(inc.id, lines.length ? lines : undefined);
      router.push(`/incidents/${next.id}`);
    } catch (e) {
      setError((e as Error).message);
      setBusy(false);
    }
  }

  if (inc.reevaluated_as) return <p className="mb-5 text-sm text-muted">Re-evaluated as incident {link(inc.reevaluated_as)}.</p>;
  if (inc.reevaluation_of && !due) return <p className="mb-5 text-sm text-muted">Re-evaluation of incident {link(inc.reevaluation_of)}.</p>;
  if (!due) return null;
  return (
    <Card className="mb-5 space-y-3 p-5">
      <div className="text-sm">{expired
        ? "Nobody decided in time, and the situation may have changed. Re-evaluate the incident before acting."
        : "An action may or may not have happened. Check the target first; to act again, re-evaluate the incident."}</div>
      {can("operator") && (
        <>
          <textarea aria-label="Current log lines" value={logs} onChange={(e) => setLogs(e.target.value)} rows={3}
            placeholder="Paste the current log lines. Left empty, the original lines are analysed again."
            className="w-full rounded-lg border border-line bg-bg px-3 py-2 font-mono text-xs placeholder:text-zinc-600 focus:border-zinc-500 focus:outline-none" />
          <div className="flex items-center gap-3">
            <Button disabled={busy} onClick={run}><RefreshCw className="h-4 w-4" aria-hidden /> Re-evaluate</Button>
            {error && <span className="text-xs text-red-400" role="alert">{error}</span>}
          </div>
        </>
      )}
    </Card>
  );
}

function CheckTarget({ actionId, onDone }: { actionId: number; onDone: () => void }) {
  const { can } = useAuth();
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<string | null>(null);
  if (!can("operator")) return null;
  async function check() {
    setBusy(true);
    setNote(null);
    try {
      const a = await api.check(actionId);
      if (a.status === "unknown") setNote("Still unknown: the target cannot confirm it yet.");
      onDone();
    } catch (e) {
      setNote((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="flex items-center gap-3">
      <Button disabled={busy} onClick={check}><SearchCheck className="h-4 w-4" aria-hidden /> Check the target</Button>
      <span className="text-xs text-muted" role="status">{note ?? "Read-only: nothing is run again."}</span>
    </div>
  );
}

function LabelControl({ inc, onDone }: { inc: Incident; onDone: () => void }) {
  const { can } = useAuth();
  const [busy, setBusy] = useState(false);
  if (!inc.is_anomaly && !inc.operator_label) return null;
  async function set(label: "confirmed" | "false_alarm") {
    setBusy(true);
    try {
      await api.label(inc.id, label);
      onDone();
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="ml-auto flex items-center gap-2">
      {inc.operator_label && (
        <Badge tone={inc.operator_label === "confirmed" ? "warning" : "neutral"}>
          {inc.operator_label === "confirmed" ? "Confirmed incident" : "False alarm"} · {inc.labelled_by}
        </Badge>
      )}
      {can("operator") && (
        <>
          <button disabled={busy} onClick={() => set("confirmed")} className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-line bg-panel-2 px-2.5 text-xs hover:bg-zinc-800">
            <ThumbsUp className="h-3.5 w-3.5" aria-hidden /> Confirm incident
          </button>
          <button disabled={busy} onClick={() => set("false_alarm")} className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-line bg-panel-2 px-2.5 text-xs hover:bg-zinc-800">
            <ThumbsDown className="h-3.5 w-3.5" aria-hidden /> False alarm
          </button>
        </>
      )}
    </div>
  );
}

function describe(d: Record<string, unknown>) {
  if (d.decisions) return ` · ${(d.decisions as { action: string; verdict: string }[]).map((x) => `${x.action}: ${x.verdict}`).join(", ")}`;
  if (d.proposed_actions) return ` · ${(d.proposed_actions as { name: string }[]).map((x) => x.name).join(", ")}`;
  if (d.sources) return ` · ${runbookLabel((d.sources as string[])[0])}`;
  if (d.is_anomaly !== undefined) return ` · ${d.is_anomaly ? "anomaly" : "normal"} (${Number(d.confidence ?? 0).toFixed(2)})`;
  if (d.result && d.format) return ` · ${d.format} webhook, ${d.result}`;
  if (d.label) return ` · ${String(d.label).replace("_", " ")}`;
  if (d.action) return ` · ${d.action}${d.comment ? ` – “${d.comment}”` : ""}`;
  if (d.status) return ` · ${String(d.status).replaceAll("_", " ")}`;
  return "";
}
