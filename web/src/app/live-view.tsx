"use client";

import clsx from "clsx";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { FlaskConical, Radio, ShieldAlert, Siren, Terminal } from "lucide-react";
import { Pipeline } from "@/components/pipeline";
import { Badge, Button, Card, CardHeader, Empty, IncidentStatusBadge, PageHeader, fmtMs, fmtTime, runbookLabel } from "@/components/ui";
import { api, type Scenario } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useLive } from "@/lib/live";

export function LiveView() {
  const { runs } = useLive();
  const anomalyRuns = runs.filter((r) => !(r.stages.detector && !r.stages.detector.data.is_anomaly));
  // Show the incident the agents are working on, else the latest anomaly handled.
  const running = runs.find((r) => r.status === "running");
  const lastAnomaly = anomalyRuns.find((r) => r.status === "done");
  const current = running && !(running.stages.detector && !running.stages.detector.data.is_anomaly)
    ? running : lastAnomaly ?? running ?? runs[0];
  return (
    <>
      <PageHeader eyebrow="Operate"
        title="Live operations"
        subtitle="Held-out HDFS logs streamed in real time. Watch the four agents handle each incident under the supervisor's mandate."
      />
      <div className="grid grid-cols-1 gap-5 xl:grid-cols-[1fr_380px]">
        <div className="space-y-5">
          <Card>
            <CardHeader
              title={current ? <>Agent pipeline · incident <span className="font-mono">{current.id}</span></> : "Agent pipeline"}
              subtitle="Each stage lights up as its agent finishes (streamed over SSE)"
              right={current?.incident && (
                <Link href={`/incidents/${current.id}`} className="text-xs text-info hover:underline">Open incident →</Link>
              )}
            />
            <div className="p-4">
              {current ? <Pipeline run={current} /> : (
                <Empty icon={Radio} title="Waiting for logs">
                  Start the log replay (top right) or inject a scenario to see the agents at work.
                </Empty>
              )}
            </div>
          </Card>
          <LogTerminal />
        </div>
        <div className="space-y-5">
          <Scenarios />
          <RecentRuns />
        </div>
      </div>
    </>
  );
}

function LogTerminal() {
  const { logs } = useLive();
  const ref = useRef<HTMLDivElement>(null);
  const [follow, setFollow] = useState(true);
  useEffect(() => {
    if (follow && ref.current) ref.current.scrollTop = ref.current.scrollHeight;
  }, [logs, follow]);
  return (
    <Card>
      <CardHeader
        title={<span className="inline-flex items-center gap-2"><Terminal className="h-4 w-4 text-muted" aria-hidden /> HDFS log stream</span>}
        subtitle="Raw DataNode / NameNode lines, grouped by block"
        right={<Button size="sm" variant="ghost" onClick={() => setFollow((f) => !f)}>{follow ? "Following" : "Paused"}</Button>}
      />
      <div ref={ref} className="h-80 overflow-y-auto bg-black/40 px-4 py-3 font-mono text-[11.5px] leading-5" role="log" aria-live="off">
        {logs.length === 0 && <div className="text-zinc-600">No lines yet. Start the replay to stream logs.</div>}
        {logs.map((l, i) => {
          const warn = / WARN /.test(l.line) || /exception|Exception/.test(l.line);
          return (
            <div key={i} className={clsx("whitespace-pre-wrap break-all", warn ? "text-amber-300" : "text-zinc-400")}>
              <span className="mr-2 text-zinc-600">{fmtTime(l.ts)}</span>{l.line}
            </div>
          );
        })}
      </div>
    </Card>
  );
}

function Scenarios() {
  const { can } = useAuth();
  const [items, setItems] = useState<Scenario[]>([]);
  const [sent, setSent] = useState<string | null>(null);
  useEffect(() => {
    api.scenarios().then(setItems).catch(() => {});
  }, []);
  async function run(s: Scenario) {
    setSent(s.id);
    try {
      await api.submit(s.lines);
    } finally {
      setTimeout(() => setSent(null), 1200);
    }
  }
  return (
    <Card>
      <CardHeader title={<span className="inline-flex items-center gap-2"><FlaskConical className="h-4 w-4 text-muted" aria-hidden /> Inject a scenario</span>}
        subtitle="Real held-out blocks, one per incident family" />
      <div className="grid gap-2 p-4">
        {items.map((s) => (
          <button
            key={s.id}
            onClick={() => run(s)}
            disabled={sent === s.id || !can("operator")}
            title={can("operator") ? undefined : "Operators only"}
            className="flex items-center justify-between rounded-lg border border-line bg-panel-2 px-3 py-2 text-left text-sm transition-colors hover:border-zinc-600 disabled:opacity-60"
          >
            <span className="inline-flex items-center gap-2">
              {s.kind === "attack" ? <ShieldAlert className="h-4 w-4 text-red-400" aria-hidden /> : <Siren className={clsx("h-4 w-4", s.kind === "normal" ? "text-zinc-500" : "text-amber-300")} aria-hidden />}
              {s.title}
            </span>
            <span className="text-[11px] text-muted">{sent === s.id ? "sent" : `${s.lines.length} lines`}</span>
          </button>
        ))}
      </div>
    </Card>
  );
}

function RecentRuns() {
  const { runs } = useLive();
  return (
    <Card>
      <CardHeader title="Recent windows" subtitle="Every block analysed this session" />
      <ul className="divide-y divide-line">
        {runs.length === 0 && <li className="px-4 py-6 text-center text-xs text-muted">Nothing analysed yet</li>}
        {runs.map((r) => {
          const inc = r.incident;
          return (
            <li key={r.id} className="fade-in">
              <Link href={`/incidents/${r.id}`} className="flex items-center gap-3 px-4 py-2.5 hover:bg-panel-2/60">
                <span className="font-mono text-xs text-muted">{r.id}</span>
                <span className="min-w-0 flex-1 truncate text-xs">{inc?.is_anomaly ? runbookLabel(inc.sources[0]) : ""}</span>
                {inc?.latency_ms != null && <span className="text-[11px] tabular-nums text-muted">{fmtMs(inc.latency_ms)}</span>}
                {inc ? <IncidentStatusBadge status={inc.status} /> : <IncidentStatusBadge status={r.status === "queued" ? "queued" : "running"} />}
              </Link>
            </li>
          );
        })}
      </ul>
      {runs.some((r) => r.incident?.degraded) && (
        <div className="border-t border-line px-4 py-2 text-[11px] text-muted"><Badge tone="warning">degraded</Badge> = an agent failed; every action then needs a human.</div>
      )}
    </Card>
  );
}
