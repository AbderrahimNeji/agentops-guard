"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { BrainCircuit, Gavel, LogIn, Radar, ShieldCheck } from "lucide-react";
import { Button } from "@/components/ui";
import { useAuth } from "@/lib/auth";

export function LoginForm() {
  const { login, user } = useAuth();
  const router = useRouter();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (user) router.replace("/");
  }, [user, router]);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await login(username.trim(), password);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  const input = "h-10 w-full rounded-lg border border-line bg-bg px-3 text-sm placeholder:text-zinc-600 focus:border-zinc-500 focus:outline-none";
  return (
    <div className="grid min-h-screen lg:grid-cols-[1.1fr_1fr]">
      <section className="grid-texture relative hidden overflow-hidden border-r border-line lg:flex lg:flex-col lg:justify-between lg:p-12">
        <div className="pointer-events-none absolute -left-32 -top-32 h-[520px] w-[520px] rounded-full bg-[#338ced]/15 blur-3xl" aria-hidden />
        <div className="pointer-events-none absolute -bottom-40 right-0 h-[480px] w-[480px] rounded-full bg-[#6d5dfc]/15 blur-3xl" aria-hidden />
        <div className="relative flex items-center gap-2.5">
          <div className="brand-mark grid h-9 w-9 place-items-center rounded-xl text-white">
            <ShieldCheck className="h-5 w-5" aria-hidden />
          </div>
          <span className="text-sm font-semibold">AgentOps Guard</span>
        </div>
        <div className="relative max-w-lg">
          <h2 className="text-gradient text-4xl font-semibold leading-tight tracking-tight">
            AI agents that handle incidents, under a guard they cannot talk their way past.
          </h2>
          <p className="mt-4 text-sm leading-relaxed text-muted">
            An ML detector flags anomalous HDFS blocks, a RAG agent diagnoses them from runbooks, an action agent
            proposes remediation, and a deterministic supervisor decides what runs, what waits for a human and what is blocked.
          </p>
          <ul className="mt-8 space-y-4">
            {[
              [Radar, "Detect", "RandomForest on log events, plus an open-set guard for event types it has never seen"],
              [BrainCircuit, "Diagnose", "Hybrid retrieval over runbooks; says so when no runbook fits"],
              [Gavel, "Decide", "Plain-Python mandates: risky actions wait in an approval queue, injections are blocked"],
            ].map(([Icon, title, text]) => {
              const I = Icon as React.ElementType;
              return (
                <li key={title as string} className="flex gap-3">
                  <div className="grid h-8 w-8 shrink-0 place-items-center rounded-lg border border-white/10 bg-white/[0.04] text-blue-300">
                    <I className="h-4 w-4" aria-hidden />
                  </div>
                  <div>
                    <div className="text-sm font-medium">{title as string}</div>
                    <div className="text-xs leading-relaxed text-muted">{text as string}</div>
                  </div>
                </li>
              );
            })}
          </ul>
        </div>
        <dl className="relative grid grid-cols-3 gap-4 border-t border-white/10 pt-6">
          {[
            ["0", "high-risk actions run without a human, in every evaluation"],
            ["35/35", "unknown incidents caught (0 before the open-set guard)"],
            ["575k", "HDFS blocks in the full-dataset evaluation"],
          ].map(([v, l]) => (
            <div key={l}>
              <dt className="sr-only">{l}</dt>
              <dd className="text-2xl font-semibold tabular-nums">{v}</dd>
              <dd className="mt-1 text-[11px] leading-snug text-muted">{l}</dd>
            </div>
          ))}
        </dl>
      </section>
      <div className="grid place-items-center px-4 py-10">
      <form onSubmit={submit} className="surface w-full max-w-sm space-y-5 rounded-2xl border border-line p-7">
        <div className="flex items-center gap-3">
          <div className="brand-mark grid h-10 w-10 place-items-center rounded-xl text-white lg:hidden">
            <ShieldCheck className="h-5 w-5" aria-hidden />
          </div>
          <div>
            <h1 className="text-base font-semibold">AgentOps Guard</h1>
            <p className="text-xs text-muted">Sign in to the operations console</p>
          </div>
        </div>
        <div className="space-y-3">
          <div className="space-y-1.5">
            <label htmlFor="username" className="text-xs text-muted">Username</label>
            <input id="username" autoComplete="username" value={username} onChange={(e) => setUsername(e.target.value)} className={input} required />
          </div>
          <div className="space-y-1.5">
            <label htmlFor="password" className="text-xs text-muted">Password</label>
            <input id="password" type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} className={input} required />
          </div>
        </div>
        {error && <p className="text-sm text-red-400" role="alert">{error}</p>}
        <Button type="submit" variant="primary" className="w-full" disabled={busy}>
          <LogIn className="h-4 w-4" aria-hidden /> Sign in
        </Button>
        {process.env.NEXT_PUBLIC_DEMO_ACCOUNTS && (
          <div className="rounded-lg border border-line bg-bg px-3 py-2.5 text-xs text-muted">
            Public demo, actions are simulated. Accounts:{" "}
            {process.env.NEXT_PUBLIC_DEMO_ACCOUNTS.split(",").map((pair) => {
              const [u, pw] = pair.split(":");
              return (
                <button
                  key={u}
                  type="button"
                  onClick={() => {
                    setUsername(u);
                    setPassword(pw);
                  }}
                  className="mr-2 font-mono text-fg underline decoration-dotted underline-offset-2"
                >
                  {u} / {pw}
                </button>
              );
            })}
          </div>
        )}
        <p className="text-[11px] leading-relaxed text-muted">
          Roles: <b>viewer</b> reads, <b>operator</b> approves actions and drives the replay, <b>admin</b> also manages users.
        </p>
      </form>
      </div>
    </div>
  );
}
