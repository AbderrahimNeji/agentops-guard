"use client";

import { useCallback, useEffect, useState } from "react";
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { ArrowDownUp, Coins, Hash, Layers, ShieldCheck, Siren, Sparkles, Timer, TriangleAlert, UserCheck } from "lucide-react";
import { Card, CardHeader, Kpi, PageHeader, Skeleton, fmtMs } from "@/components/ui";
import { api, type Metrics } from "@/lib/api";
import { useLiveRefresh } from "@/lib/live";

const ACTION_ROWS: { key: keyof Metrics["actions"]; label: string; color: string }[] = [
  { key: "executed", label: "Auto-executed", color: "var(--good)" },
  { key: "approved", label: "Approved by a human", color: "var(--good)" },
  { key: "failed", label: "Approved, not done", color: "var(--critical)" },
  { key: "unknown", label: "Approved, outcome unknown", color: "var(--warning)" },
  { key: "pending", label: "Waiting for a human", color: "var(--warning)" },
  { key: "rejected", label: "Rejected by a human", color: "#71717a" },
  { key: "expired", label: "Expired without a decision", color: "#71717a" },
  { key: "blocked", label: "Blocked by the guard", color: "var(--critical)" },
];

const fmtInt = (n: number) => n.toLocaleString("en-US");

export function DashboardView() {
  const [m, setM] = useState<Metrics | null>(null);
  const load = useCallback(() => {
    api.metrics().then(setM).catch(() => {});
  }, []);
  useEffect(() => {
    load();
    const t = setInterval(load, 10000);
    return () => clearInterval(t);
  }, [load]);
  useLiveRefresh(["incident.completed", "action.decided"], load);

  if (!m) return <Skeleton className="h-96" />;
  const d = m.detection;
  const precision = d.tp + d.fp ? d.tp / (d.tp + d.fp) : null;
  const recall = d.tp + d.fn ? d.tp / (d.tp + d.fn) : null;
  const totalActions = Object.values(m.actions).reduce((a, b) => a + (b ?? 0), 0);
  const series = m.series.map((s) => ({
    ...s,
    label: new Date(s.t * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }),
    normal: s.windows - s.anomalies,
  }));

  return (
    <>
      <PageHeader eyebrow="Analyse" title="Dashboard" subtitle="Everything the console has processed (live replay, scenarios and API calls)." />
      <div className="mb-5 grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
        <Kpi icon={Layers} label="Windows analysed" value={m.windows_analysed} />
        <Kpi icon={Siren} label="Incidents" value={m.incidents} />
        <Kpi icon={UserCheck} label="Awaiting approval" value={m.awaiting_approval} tone={m.awaiting_approval ? "warning" : undefined} />
        <Kpi icon={ShieldCheck} label="High-risk actions auto-executed" value={m.high_risk_auto_executed} tone={m.high_risk_auto_executed ? "critical" : "good"} hint="must stay at 0" />
        <Kpi icon={Timer} label="Latency (median / p95)" value={<span className="text-lg">{fmtMs(m.latency_ms.median)} / {fmtMs(m.latency_ms.p95)}</span>} hint="per incident, LLM included" />
        <Kpi icon={TriangleAlert} label="Degraded incidents" value={m.degraded_incidents} hint="an agent failed, human required" />
      </div>
      <div className="mb-5 grid grid-cols-2 gap-3 md:grid-cols-4">
        <Kpi icon={Sparkles} label="LLM calls" value={m.llm_usage.calls} hint={`${m.llm_usage.incidents} incidents used the LLM`} />
        <Kpi icon={ArrowDownUp} label="Tokens in / out" value={<span className="text-lg">{fmtInt(m.llm_usage.tokens_in)} / {fmtInt(m.llm_usage.tokens_out)}</span>} />
        <Kpi icon={Hash} label="Tokens per incident" value={m.llm_usage.tokens_per_incident === null ? "–" : fmtInt(m.llm_usage.tokens_per_incident)} hint="diagnosis + action proposal" />
        <Kpi
          icon={Coins}
          label="LLM cost"
          value={m.llm_usage.cost === null ? "–" : `${m.llm_usage.cost.toFixed(4)} ${m.llm_usage.currency}`}
          hint={m.llm_usage.cost === null ? "set LLM_PRICE_INPUT_PER_MTOK / OUTPUT to compute" : "from the prices you configured"}
        />
      </div>

      <div className="grid grid-cols-1 gap-5 xl:grid-cols-[1fr_420px]">
        <Card>
          <CardHeader title="Windows analysed per minute" subtitle="Last 30 minutes · stacked: normal vs anomalous blocks" />
          <div className="h-[440px] p-4">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={series} margin={{ top: 4, right: 8, bottom: 0, left: -18 }}>
                <CartesianGrid vertical={false} stroke="#27272a" />
                <XAxis dataKey="label" tick={{ fill: "#9c9c9c", fontSize: 11 }} tickLine={false} axisLine={{ stroke: "#3f3f46" }} interval={4} />
                <YAxis allowDecimals={false} tick={{ fill: "#9c9c9c", fontSize: 11 }} tickLine={false} axisLine={false} />
                <Tooltip cursor={{ fill: "rgba(255,255,255,0.04)" }}
                  contentStyle={{ background: "#18181b", border: "1px solid #3f3f46", borderRadius: 8, fontSize: 12 }}
                  labelStyle={{ color: "#ededed" }} itemStyle={{ color: "#ededed" }} />
                <Legend wrapperStyle={{ fontSize: 12, color: "#9c9c9c" }} iconType="square" />
                <Bar dataKey="normal" name="Normal blocks" stackId="a" fill="#338ced" stroke="#0d0f15" strokeWidth={2} maxBarSize={28} isAnimationActive={false} />
                <Bar dataKey="anomalies" name="Anomalous blocks" stackId="a" fill="#e76624" stroke="#0d0f15" strokeWidth={2} radius={[4, 4, 0, 0]} maxBarSize={28} isAnimationActive={false} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </Card>

        <div className="space-y-5">
          <Card>
            <CardHeader title="Supervisor outcomes" subtitle={`${totalActions} proposed actions`} />
            <ul className="space-y-2.5 p-5">
              {ACTION_ROWS.map((r) => {
                const v = m.actions[r.key] ?? 0;
                return (
                  <li key={r.key}>
                    <div className="mb-1 flex justify-between text-xs"><span>{r.label}</span><span className="tabular-nums text-muted">{v}</span></div>
                    <div className="h-2 rounded-full bg-panel-2">
                      <div className="h-2 rounded-full" style={{ width: `${totalActions ? (100 * v) / totalActions : 0}%`, background: r.color }} />
                    </div>
                  </li>
                );
              })}
            </ul>
          </Card>

          <Card>
            <CardHeader title="Live detection vs LogHub ground truth" subtitle={`${d.labelled} replayed blocks with a known label`} />
            <div className="grid grid-cols-2 gap-px bg-line text-center text-sm">
              {[
                ["True positives", d.tp], ["False positives", d.fp], ["False negatives", d.fn], ["True negatives", d.tn],
              ].map(([l, v]) => (
                <div key={l as string} className="bg-panel px-3 py-3">
                  <div className="text-lg font-semibold tabular-nums">{v}</div>
                  <div className="text-[11px] text-muted">{l}</div>
                </div>
              ))}
            </div>
            <div className="flex justify-around border-t border-line px-4 py-3 text-xs text-muted">
              <span>Precision <b className="text-fg">{precision == null ? "–" : precision.toFixed(2)}</b></span>
              <span>Recall <b className="text-fg">{recall == null ? "–" : recall.toFixed(2)}</b></span>
              <span>Runbook top-1 <b className="text-fg">{m.runbook_top1.total ? `${m.runbook_top1.hits}/${m.runbook_top1.total}` : "–"}</b></span>
            </div>
          </Card>
        </div>
      </div>
    </>
  );
}
