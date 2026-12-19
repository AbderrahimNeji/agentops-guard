"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { LogIn, ShieldCheck } from "lucide-react";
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
    <div className="grid min-h-screen place-items-center px-4">
      <form onSubmit={submit} className="w-full max-w-sm space-y-5 rounded-2xl border border-line bg-panel p-7">
        <div className="flex items-center gap-3">
          <div className="grid h-10 w-10 place-items-center rounded-xl bg-info/15 text-info">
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
  );
}
