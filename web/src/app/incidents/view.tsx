"use client";

import clsx from "clsx";
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { Siren } from "lucide-react";
import { ActionStatusBadge, Badge, Card, Empty, IncidentStatusBadge, PageHeader, Skeleton, actionLabel, fmtDateTime, fmtMs, runbookLabel } from "@/components/ui";
import { api, type Incident } from "@/lib/api";
import { useLiveRefresh } from "@/lib/live";

const FILTERS = [
  { key: "", label: "All incidents" },
  { key: "awaiting_approval", label: "Awaiting approval" },
  { key: "needs_check", label: "Outcome unknown" },
  { key: "expired", label: "Expired" },
  { key: "contained", label: "Contained" },
  { key: "escalated", label: "Escalated" },
  { key: "resolved", label: "Resolved" },
];

export function IncidentsView() {
  const [filter, setFilter] = useState("");
  const [rows, setRows] = useState<Incident[] | null>(null);
  const load = useCallback(() => {
    api.incidents(filter || undefined).then(setRows).catch(() => setRows([]));
  }, [filter]);
  useEffect(load, [load]);
  useLiveRefresh(["incident.completed", "action.decided"], load);

  return (
    <>
      <PageHeader eyebrow="Operate" title="Incidents" subtitle="Anomalous windows and what the agents and operators did about them." />
      <div className="mb-4 flex gap-1.5" role="tablist" aria-label="Filter incidents">
        {FILTERS.map((f) => (
          <button
            key={f.key}
            role="tab"
            aria-selected={filter === f.key}
            onClick={() => setFilter(f.key)}
            className={clsx("rounded-lg px-3 py-1.5 text-sm", filter === f.key ? "bg-panel-2 text-fg" : "text-muted hover:text-fg")}
          >
            {f.label}
          </button>
        ))}
      </div>
      <Card className="overflow-hidden">
        {rows === null ? (
          <div className="space-y-2 p-4">{[0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-10" />)}</div>
        ) : rows.length === 0 ? (
          <Empty icon={Siren} title="No incidents">Start the log replay or inject a scenario from Live operations.</Empty>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="border-b border-line text-left text-xs text-muted">
                <tr>
                  <th className="px-4 py-2.5 font-medium">Incident</th>
                  <th className="px-4 py-2.5 font-medium">Received</th>
                  <th className="px-4 py-2.5 font-medium">Status</th>
                  <th className="px-4 py-2.5 font-medium">Runbook</th>
                  <th className="px-4 py-2.5 font-medium">Actions</th>
                  <th className="px-4 py-2.5 text-right font-medium">Confidence</th>
                  <th className="px-4 py-2.5 text-right font-medium">Latency</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {rows.map((i) => (
                  <tr key={i.id} className="hover:bg-panel-2/50">
                    <td className="px-4 py-2.5">
                      <Link href={`/incidents/${i.id}`} className="font-mono text-info hover:underline">{i.id}</Link>
                      <div className="text-[11px] text-muted">{i.source}{i.degraded && <> · <span className="text-amber-300">degraded</span></>}</div>
                    </td>
                    <td className="whitespace-nowrap px-4 py-2.5 text-xs text-muted">{fmtDateTime(i.created_at)}</td>
                    <td className="px-4 py-2.5"><IncidentStatusBadge status={i.status} /></td>
                    <td className="px-4 py-2.5 text-xs">{runbookLabel(i.sources[0])}</td>
                    <td className="px-4 py-2.5">
                      <div className="flex flex-wrap gap-1.5">
                        {(i.actions ?? []).map((a) => (
                          <span key={a.id} className="inline-flex items-center gap-1">
                            <span className="font-mono text-[11px]">{actionLabel(a.name, a.args)}</span>
                            <ActionStatusBadge status={a.status} />
                          </span>
                        ))}
                        {(i.actions ?? []).length === 0 && <Badge>none</Badge>}
                      </div>
                    </td>
                    <td className="px-4 py-2.5 text-right tabular-nums">{i.confidence != null ? i.confidence.toFixed(2) : "–"}</td>
                    <td className="px-4 py-2.5 text-right tabular-nums text-muted">{fmtMs(i.latency_ms)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </>
  );
}
