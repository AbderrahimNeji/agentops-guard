"use client";

import { useState, useSyncExternalStore } from "react";
import { Check, X } from "lucide-react";
import { api } from "@/lib/api";
import { Button } from "./ui";

// Operator name, remembered in localStorage and shared by every form on the page.
const listeners = new Set<() => void>();
const operatorStore = {
  subscribe(fn: () => void) {
    listeners.add(fn);
    return () => listeners.delete(fn);
  },
  get: () => localStorage.getItem("operator") ?? "",
  set(v: string) {
    localStorage.setItem("operator", v);
    listeners.forEach((fn) => fn());
  },
};

export function useOperator() {
  const name = useSyncExternalStore(operatorStore.subscribe, operatorStore.get, () => "");
  return [name, operatorStore.set] as const;
}

/** Approve / reject one pending action. The backend refuses anything that is not pending. */
export function DecisionForm({ actionId, onDone, compact }: { actionId: number; onDone: () => void; compact?: boolean }) {
  const [operator, setOperator] = useOperator();
  const [comment, setComment] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function decide(approve: boolean) {
    setBusy(true);
    setError(null);
    try {
      await api.decide(actionId, approve, operator.trim(), comment);
      onDone();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  const input = "h-9 rounded-lg border border-line bg-bg px-3 text-sm placeholder:text-zinc-600 focus:border-zinc-500 focus:outline-none";
  return (
    <div className={compact ? "flex flex-wrap items-center gap-2" : "space-y-2"}>
      <div className={compact ? "contents" : "grid grid-cols-1 gap-2 sm:grid-cols-[180px_1fr]"}>
        <input aria-label="Operator name" placeholder="Your name" value={operator} onChange={(e) => setOperator(e.target.value)} className={input} />
        <input aria-label="Comment" placeholder="Comment (optional)" value={comment} onChange={(e) => setComment(e.target.value)} className={`${input} min-w-40 flex-1`} />
      </div>
      <div className="flex items-center gap-2">
        <Button variant="good" disabled={busy || !operator.trim()} onClick={() => decide(true)}>
          <Check className="h-4 w-4" aria-hidden /> Approve & run
        </Button>
        <Button variant="danger" disabled={busy || !operator.trim()} onClick={() => decide(false)}>
          <X className="h-4 w-4" aria-hidden /> Reject
        </Button>
        {!operator.trim() && <span className="text-[11px] text-muted">Enter your name to decide</span>}
        {error && <span className="text-xs text-red-400" role="alert">{error}</span>}
      </div>
    </div>
  );
}
