"use client";

import { useState } from "react";
import { Check, Lock, X } from "lucide-react";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { Button } from "./ui";

/** Approve / reject one pending action as the signed-in operator. The backend refuses anything that is not pending. */
export function DecisionForm({ actionId, onDone, compact }: { actionId: number; onDone: () => void; compact?: boolean }) {
  const { user, can } = useAuth();
  const [comment, setComment] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (!can("operator")) {
    return (
      <p className="inline-flex items-center gap-1.5 text-xs text-muted">
        <Lock className="h-3.5 w-3.5" aria-hidden /> Read-only: your role ({user?.role}) cannot approve actions.
      </p>
    );
  }

  async function decide(approve: boolean) {
    setBusy(true);
    setError(null);
    try {
      await api.decide(actionId, approve, comment);
      onDone();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className={compact ? "flex flex-wrap items-center gap-2" : "space-y-2"}>
      <input
        aria-label="Comment"
        placeholder={`Comment (optional) · deciding as ${user?.username}`}
        value={comment}
        onChange={(e) => setComment(e.target.value)}
        className="h-9 w-full min-w-40 flex-1 rounded-lg border border-line bg-bg px-3 text-sm placeholder:text-zinc-600 focus:border-zinc-500 focus:outline-none"
      />
      <div className="flex items-center gap-2">
        <Button variant="good" disabled={busy} onClick={() => decide(true)}>
          <Check className="h-4 w-4" aria-hidden /> Approve & run
        </Button>
        <Button variant="danger" disabled={busy} onClick={() => decide(false)}>
          <X className="h-4 w-4" aria-hidden /> Reject
        </Button>
        {error && <span className="text-xs text-red-400" role="alert">{error}</span>}
      </div>
    </div>
  );
}
