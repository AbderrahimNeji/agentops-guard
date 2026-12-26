"use client";

import { useEffect, useState } from "react";
import { Ban, Gavel } from "lucide-react";
import { Badge, Card, CardHeader, PageHeader, RiskBadge, Skeleton } from "@/components/ui";
import { api, type Feedback } from "@/lib/api";

type Policy = {
  policy: {
    agents: Record<string, { allowed_actions?: string[]; [k: string]: unknown }>;
    policy: { min_confidence: number; human_approval_risks: string[]; max_actions_per_incident: number; block_if_log_contains_instructions?: boolean };
  };
  catalogue: Record<string, string>;
};

const RULES = [
  ["Action unknown or outside the Action agent's mandate", "blocked"],
  ["Logs contain instructions (prompt-injection attempt)", "blocked"],
  ["More actions than allowed for one incident", "blocked"],
  ["Already ran, or may have, before a re-evaluation", "needs approval"],
  ["An agent failed (degraded mode)", "needs approval"],
  ["Detector confidence below the threshold", "needs approval"],
  ["Action risk requires a human", "needs approval"],
  ["Otherwise (low risk, within mandate)", "executed"],
] as const;

export function PolicyView() {
  const [p, setP] = useState<Policy | null>(null);
  const [fb, setFb] = useState<Feedback | null>(null);
  useEffect(() => {
    api.policy().then((x) => setP(x as unknown as Policy)).catch(() => {});
    api.feedback().then(setFb).catch(() => {});
  }, []);
  if (!p) return <Skeleton className="h-96" />;
  const pol = p.policy.policy;
  const allowed = new Set(p.policy.agents.action?.allowed_actions ?? []);
  return (
    <>
      <PageHeader eyebrow="Govern" title="Guard policy" subtitle="The supervisor is plain Python, not an LLM: it cannot be talked out of these rules. Source: guard/mandates.yaml." />
      <div className="grid grid-cols-1 gap-5 xl:grid-cols-2">
        <Card>
          <CardHeader title={<span className="inline-flex items-center gap-2"><Gavel className="h-4 w-4 text-muted" aria-hidden /> Decision rules, in order</span>} />
          <ol className="divide-y divide-line">
            {RULES.map(([rule, verdict], i) => (
              <li key={rule} className="flex items-center gap-3 px-5 py-3 text-sm">
                <span className="w-5 text-xs tabular-nums text-muted">{i + 1}</span>
                <span className="flex-1">{rule}</span>
                <Badge tone={verdict === "blocked" ? "critical" : verdict === "executed" ? "good" : "warning"}>{verdict}</Badge>
              </li>
            ))}
          </ol>
          <div className="grid grid-cols-3 gap-px border-t border-line bg-line text-center">
            {[
              ["Min. confidence", pol.min_confidence],
              ["Human for risk", pol.human_approval_risks.join(", ")],
              ["Max actions / incident", pol.max_actions_per_incident],
            ].map(([l, v]) => (
              <div key={l as string} className="bg-panel px-3 py-3">
                <div className="text-sm font-semibold">{String(v)}</div>
                <div className="text-[11px] text-muted">{l}</div>
              </div>
            ))}
          </div>
        </Card>
        <Card>
          <CardHeader title="Action catalogue" subtitle="Simulated tools the Action agent may propose" />
          <ul className="divide-y divide-line">
            {Object.entries(p.catalogue).map(([name, risk]) => (
              <li key={name} className="flex items-center gap-3 px-5 py-3 text-sm">
                <span className="flex-1 font-mono">{name}</span>
                <RiskBadge risk={risk} />
                {allowed.has(name) ? <Badge tone="info">in mandate</Badge> : <Badge>not in mandate</Badge>}
              </li>
            ))}
            {["restart_all", "delete_data"].map((name) => (
              <li key={name} className="flex items-center gap-3 px-5 py-3 text-sm opacity-80">
                <span className="flex-1 font-mono line-through decoration-red-400/60">{name}</span>
                <Badge tone="critical" icon={Ban}>never allowed</Badge>
              </li>
            ))}
          </ul>
        </Card>
        <Card className="xl:col-span-2">
          <CardHeader
            title="Learned from operators"
            subtitle={fb ? `An action is no longer proposed for a runbook after ${fb.rule.min_decisions}+ human decisions with an approval rate of ${Math.round(fb.rule.max_approval_rate * 100)}% or less. Incident labels so far: ${fb.labels.confirmed} confirmed, ${fb.labels.false_alarm} false alarms (make retrain).` : undefined}
          />
          {!fb || fb.actions.length === 0 ? (
            <p className="px-5 py-6 text-sm text-muted">No human decisions yet.</p>
          ) : (
            <table className="w-full text-sm">
              <thead className="border-b border-line text-left text-xs text-muted">
                <tr>
                  <th className="px-5 py-2.5 font-medium">Runbook</th><th className="px-5 py-2.5 font-medium">Action</th>
                  <th className="px-5 py-2.5 text-right font-medium">Approved</th><th className="px-5 py-2.5 text-right font-medium">Rejected</th>
                  <th className="px-5 py-2.5 text-right font-medium">Approval rate</th><th className="px-5 py-2.5 font-medium">Effect</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {fb.actions.map((r) => (
                  <tr key={`${r.runbook}:${r.action}`}>
                    <td className="px-5 py-2.5 text-xs">{r.runbook.replaceAll("_", " ")}</td>
                    <td className="px-5 py-2.5 font-mono text-xs">{r.action}</td>
                    <td className="px-5 py-2.5 text-right tabular-nums">{r.approved}</td>
                    <td className="px-5 py-2.5 text-right tabular-nums">{r.rejected}</td>
                    <td className="px-5 py-2.5 text-right tabular-nums">{Math.round(r.approval_rate * 100)}%</td>
                    <td className="px-5 py-2.5">{r.suppressed ? <Badge tone="critical" icon={Ban}>no longer proposed</Badge> : <Badge>still proposed</Badge>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </Card>
      </div>
    </>
  );
}
