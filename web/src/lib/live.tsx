"use client";

import { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import { API, api, type Health, type Incident, type LiveEvent } from "./api";

export type Stage = "detector" | "diagnostic" | "action" | "supervisor";
export const STAGES: Stage[] = ["detector", "diagnostic", "action", "supervisor"];

export interface PipelineRun {
  id: string;
  startedAt: number;
  status: "queued" | "running" | "done";
  stages: Partial<Record<Stage, { ms: number; data: Record<string, unknown> }>>;
  incident?: Incident;
}

interface LiveState {
  connected: boolean;
  health: Health | null;
  logs: { line: string; block: string; ts: number }[];
  runs: PipelineRun[];
  pendingApprovals: number;
  refreshHealth: () => void;
  refreshApprovals: () => void;
  subscribe: (fn: (e: LiveEvent) => void) => () => void;
}

const Ctx = createContext<LiveState | null>(null);

export function LiveProvider({ children }: { children: React.ReactNode }) {
  const [connected, setConnected] = useState(false);
  const [health, setHealth] = useState<Health | null>(null);
  const [logs, setLogs] = useState<LiveState["logs"]>([]);
  const [runs, setRuns] = useState<PipelineRun[]>([]);
  const [pendingApprovals, setPending] = useState(0);
  const subs = useRef(new Set<(e: LiveEvent) => void>());

  const refreshHealth = useCallback(() => {
    api.health().then(setHealth).catch(() => setHealth(null));
  }, []);
  const refreshApprovals = useCallback(() => {
    api.approvals().then((a) => setPending(a.length)).catch(() => {});
  }, []);

  useEffect(() => {
    refreshHealth();
    refreshApprovals();
    const t = setInterval(refreshHealth, 5000);
    return () => clearInterval(t);
  }, [refreshHealth, refreshApprovals]);

  useEffect(() => {
    const es = new EventSource(`${API}/api/stream`, { withCredentials: true });
    es.onopen = () => setConnected(true);
    es.onerror = () => setConnected(false);
    es.onmessage = (m) => {
      const e = JSON.parse(m.data) as LiveEvent;
      subs.current.forEach((fn) => fn(e));
      switch (e.type) {
        case "log":
          setLogs((l) => [...l.slice(-299), { line: e.line as string, block: e.block as string, ts: e.ts }]);
          break;
        case "incident.created": {
          const inc = e.incident as Incident;
          setRuns((r) => [{ id: inc.id, startedAt: e.ts * 1000, status: "queued" as const, stages: {} }, ...r].slice(0, 12));
          break;
        }
        case "incident.running":
          setRuns((r) => r.map((x) => (x.id === e.incident_id ? { ...x, status: "running" } : x)));
          break;
        case "incident.step":
          setRuns((r) =>
            r.map((x) =>
              x.id === e.incident_id
                ? { ...x, stages: { ...x.stages, [e.node as Stage]: { ms: e.ms as number, data: e.data as Record<string, unknown> } } }
                : x,
            ),
          );
          break;
        case "incident.completed": {
          const inc = e.incident as Incident;
          setRuns((r) => r.map((x) => (x.id === inc.id ? { ...x, status: "done", incident: inc } : x)));
          refreshApprovals();
          break;
        }
        case "action.decided":
          refreshApprovals();
          break;
        case "replay.status":
          refreshHealth();
          break;
      }
    };
    return () => es.close();
  }, [refreshApprovals, refreshHealth]);

  const subscribe = useCallback((fn: (e: LiveEvent) => void) => {
    subs.current.add(fn);
    return () => {
      subs.current.delete(fn);
    };
  }, []);

  return (
    <Ctx.Provider value={{ connected, health, logs, runs, pendingApprovals, refreshHealth, refreshApprovals, subscribe }}>
      {children}
    </Ctx.Provider>
  );
}

export function useLive() {
  const v = useContext(Ctx);
  if (!v) throw new Error("useLive outside LiveProvider");
  return v;
}

/** Re-run `fn` whenever a live event of one of `types` arrives. */
export function useLiveRefresh(types: string[], fn: () => void) {
  const { subscribe } = useLive();
  const key = types.join(",");
  useEffect(() => {
    const t = key.split(",");
    return subscribe((e) => {
      if (t.includes(e.type)) fn();
    });
  }, [key, fn, subscribe]);
}
