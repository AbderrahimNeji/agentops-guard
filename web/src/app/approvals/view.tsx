"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { ShieldCheck } from "lucide-react";
import { DecisionForm } from "@/components/decision-form";
import { Badge, Card, Empty, PageHeader, RiskBadge, Skeleton, actionLabel, fmtTime, runbookLabel } from "@/components/ui";
import { api, type Approval } from "@/lib/api";
import { useLive, useLiveRefresh } from "@/lib/live";

export function ApprovalsView() {
  const [items, setItems] = useState<Approval[] | null>(null);
  const { refreshApprovals } = useLive();
  const load = useCallback(() => {
    api.approvals().then(setItems).catch(() => setItems([]));
  }, []);
  useEffect(load, [load]);
  useLiveRefresh(["incident.completed", "action.decided"], load);

  return (
    <>
      <PageHeader eyebrow="Operate"
        title="Approval queue"
        subtitle="Actions the supervisor would not run on its own: high or medium risk, low detector confidence, or an agent failure. Approving runs the action; a request that expires must be re-evaluated first. Blocked actions never appear here."
      />
      {items === null ? (
        <div className="space-y-3">{[0, 1].map((i) => <Skeleton key={i} className="h-44" />)}</div>
      ) : items.length === 0 ? (
        <Card><Empty icon={ShieldCheck} title="Nothing waiting for a human">New requests appear here live as the agents raise them.</Empty></Card>
      ) : (
        <div className="space-y-3">
          {items.map((a) => (
            <Card key={a.id} className="p-5">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div className="space-y-1.5">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-mono text-base font-medium">{actionLabel(a.name, a.args)}</span>
                    <RiskBadge risk={a.risk} />
                    {a.incident.degraded && <Badge tone="warning">degraded mode</Badge>}
                  </div>
                  <div className="text-xs text-muted">
                    Incident <Link href={`/incidents/${a.incident_id}`} className="font-mono text-info hover:underline">{a.incident_id}</Link>
                    {" "}· raised {fmtTime(a.created_at)}{a.expires_at != null && <>, expires {fmtTime(a.expires_at)}</>} · runbook {runbookLabel(a.incident.sources[0])}
                    {a.incident.confidence != null && <> · detector confidence {a.incident.confidence.toFixed(2)}</>}
                  </div>
                </div>
                <Badge tone="warning">Why a human: {a.reason}</Badge>
              </div>
              <div className="my-4 grid gap-3 text-sm md:grid-cols-2">
                <div className="rounded-lg border border-line bg-panel-2 p-3">
                  <div className="mb-1 text-[11px] uppercase tracking-wide text-muted">Diagnosis</div>
                  <p className="line-clamp-4 text-xs leading-relaxed">{a.incident.diagnosis}</p>
                </div>
                <div className="rounded-lg border border-line bg-panel-2 p-3">
                  <div className="mb-1 text-[11px] uppercase tracking-wide text-muted">Action agent&apos;s justification</div>
                  <p className="line-clamp-4 text-xs leading-relaxed">{a.justification || "–"}</p>
                </div>
              </div>
              <DecisionForm actionId={a.id} onDone={() => { load(); refreshApprovals(); }} />
            </Card>
          ))}
        </div>
      )}
    </>
  );
}
