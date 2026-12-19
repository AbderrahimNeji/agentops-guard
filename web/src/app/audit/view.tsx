"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useState } from "react";
import { Download, FileClock } from "lucide-react";
import { Card, Empty, PageHeader, Skeleton, fmtDateTime } from "@/components/ui";
import { api, type AuditEvent } from "@/lib/api";
import { useLiveRefresh } from "@/lib/live";

const ACTORS = ["", "detector", "diagnostic", "action", "supervisor", "operator", "user", "system"];

export function AuditView() {
  const [actor, setActor] = useState("");
  const [incident, setIncident] = useState("");
  const [rows, setRows] = useState<AuditEvent[] | null>(null);
  const q = useMemo(() => {
    const o: Record<string, string> = {};
    if (actor) o.actor = actor;
    if (incident.trim()) o.incident_id = incident.trim();
    return o;
  }, [actor, incident]);
  const load = useCallback(() => {
    api.audit(q).then(setRows).catch(() => setRows([]));
  }, [q]);
  useEffect(load, [load]);
  useLiveRefresh(["incident.completed", "action.decided"], load);

  return (
    <>
      <PageHeader eyebrow="Analyse"
        title="Audit trail"
        subtitle="Append-only record of every agent step, supervisor decision and operator action."
        right={
          <a href={api.auditCsvUrl(q)} className="inline-flex h-9 items-center gap-1.5 rounded-lg border border-line bg-panel-2 px-3.5 text-sm hover:bg-zinc-800">
            <Download className="h-4 w-4" aria-hidden /> Export CSV
          </a>
        }
      />
      <div className="mb-4 flex flex-wrap gap-2">
        <label className="sr-only" htmlFor="actor">Actor</label>
        <select id="actor" value={actor} onChange={(e) => setActor(e.target.value)} className="h-9 rounded-lg border border-line bg-panel-2 px-2 text-sm">
          {ACTORS.map((a) => <option key={a} value={a}>{a ? `Actor: ${a}` : "All actors"}</option>)}
        </select>
        <input aria-label="Incident id" placeholder="Incident id" value={incident} onChange={(e) => setIncident(e.target.value)}
          className="h-9 rounded-lg border border-line bg-panel-2 px-3 font-mono text-sm placeholder:font-sans placeholder:text-zinc-600" />
      </div>
      <Card className="overflow-hidden">
        {rows === null ? <div className="p-4"><Skeleton className="h-40" /></div> : rows.length === 0 ? (
          <Empty icon={FileClock} title="No events" />
        ) : (
          <div className="max-h-[70vh] overflow-auto">
            <table className="w-full text-sm">
              <thead className="sticky top-0 border-b border-line bg-panel text-left text-xs text-muted">
                <tr>
                  <th className="px-4 py-2.5 font-medium">Time</th>
                  <th className="px-4 py-2.5 font-medium">Incident</th>
                  <th className="px-4 py-2.5 font-medium">Actor</th>
                  <th className="px-4 py-2.5 font-medium">Event</th>
                  <th className="px-4 py-2.5 font-medium">Detail</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {rows.map((e) => (
                  <tr key={e.id} className="align-top hover:bg-panel-2/50">
                    <td className="whitespace-nowrap px-4 py-2 text-xs tabular-nums text-muted">{fmtDateTime(e.ts)}</td>
                    <td className="px-4 py-2">{e.incident_id && <Link href={`/incidents/${e.incident_id}`} className="font-mono text-xs text-info hover:underline">{e.incident_id}</Link>}</td>
                    <td className="px-4 py-2 text-xs">{e.actor}</td>
                    <td className="px-4 py-2 text-xs">{e.event.replaceAll("_", " ")}</td>
                    <td className="max-w-xl px-4 py-2"><code className="line-clamp-2 break-all text-[11px] text-muted">{JSON.stringify(e.detail)}</code></td>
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
