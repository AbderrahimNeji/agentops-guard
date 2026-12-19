"use client";

import clsx from "clsx";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useState } from "react";
import {
  Activity, BarChart3, FileClock, Gauge, LogOut, Pause, Play, Radio, ScrollText, ShieldCheck, Siren, UserCheck, Users,
} from "lucide-react";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useLive } from "@/lib/live";
import { Button } from "./ui";

type NavItem = { href: string; label: string; icon: React.ElementType; badge?: boolean; admin?: boolean };
const NAV: { section: string; items: NavItem[] }[] = [
  { section: "Operate", items: [
    { href: "/", label: "Live operations", icon: Radio },
    { href: "/incidents", label: "Incidents", icon: Siren },
    { href: "/approvals", label: "Approvals", icon: UserCheck, badge: true },
  ] },
  { section: "Analyse", items: [
    { href: "/dashboard", label: "Dashboard", icon: BarChart3 },
    { href: "/audit", label: "Audit trail", icon: FileClock },
  ] },
  { section: "Govern", items: [
    { href: "/policy", label: "Guard policy", icon: ScrollText },
    { href: "/users", label: "Users", icon: Users, admin: true },
  ] },
];

export function Shell({ children }: { children: React.ReactNode }) {
  const path = usePathname();
  const { pendingApprovals } = useLive();
  const { user, can, logout } = useAuth();
  return (
    <div className="flex min-h-screen">
      <aside className="sticky top-0 flex h-screen w-60 shrink-0 flex-col border-r border-line bg-[#0a0c11]/80 backdrop-blur">
        <div className="flex items-center gap-2.5 px-5 py-5">
          <div className="brand-mark grid h-8 w-8 place-items-center rounded-lg text-white">
            <ShieldCheck className="h-4.5 w-4.5" aria-hidden />
          </div>
          <div>
            <div className="text-sm font-semibold leading-tight">AgentOps Guard</div>
            <div className="text-[11px] text-muted">Supervised incident agents</div>
          </div>
        </div>
        <nav className="flex flex-1 flex-col gap-4 overflow-y-auto px-3 pt-1" aria-label="Main">
          {NAV.map(({ section, items }) => {
            const visible = items.filter((n) => !n.admin || can("admin"));
            if (!visible.length) return null;
            return (
              <div key={section} className="flex flex-col gap-0.5">
                <div className="px-3 pb-1 text-[10.5px] font-semibold uppercase tracking-[0.14em] text-zinc-600">{section}</div>
                {visible.map(({ href, label, icon: Icon, badge }) => {
            const active = href === "/" ? path === "/" : path.startsWith(href);
            return (
              <Link
                key={href}
                href={href}
                className={clsx(
                  "relative flex items-center gap-2.5 rounded-lg px-3 py-2 text-sm transition-colors",
                  active ? "bg-white/[0.06] text-fg" : "text-muted hover:bg-white/[0.03] hover:text-fg",
                )}
              >
                {active && <span className="absolute inset-y-1.5 left-0 w-0.5 rounded-full bg-gradient-to-b from-[#338ced] to-[#6d5dfc]" aria-hidden />}
                <Icon className={clsx("h-4 w-4", active && "text-blue-300")} aria-hidden />
                <span className="flex-1">{label}</span>
                {badge && pendingApprovals > 0 && (
                  <span className="rounded-full bg-amber-400/15 px-1.5 text-[11px] font-semibold text-amber-300" aria-label={`${pendingApprovals} pending`}>
                    {pendingApprovals}
                  </span>
                )}
              </Link>
            );
                })}
              </div>
            );
          })}
        </nav>
        <div className="space-y-3 border-t border-line px-4 py-4">
          <div className="flex items-center gap-2.5">
            <div className="grid h-8 w-8 place-items-center rounded-full bg-gradient-to-br from-zinc-700 to-zinc-800 text-xs font-semibold uppercase ring-1 ring-white/10">
              {user?.username.slice(0, 2)}
            </div>
            <div className="min-w-0 flex-1">
              <div className="truncate text-sm">{user?.username}</div>
              <div className="text-[11px] text-muted">{user?.role}</div>
            </div>
            <button onClick={logout} className="rounded-lg p-1.5 text-muted hover:bg-panel-2 hover:text-fg" aria-label="Sign out" title="Sign out">
              <LogOut className="h-4 w-4" aria-hidden />
            </button>
          </div>
          <div className="text-[11px] text-muted">LogHub HDFS · actions are simulated</div>
        </div>
      </aside>
      <div className="flex min-w-0 flex-1 flex-col">
        <TopBar />
        <main className="mx-auto w-full max-w-[1400px] flex-1 px-6 py-6">{children}</main>
      </div>
    </div>
  );
}

function TopBar() {
  const { connected, health, refreshHealth } = useLive();
  const { can } = useAuth();
  const [busy, setBusy] = useState(false);
  const [speed, setSpeed] = useState(2);
  const replay = health?.replay;

  async function toggle() {
    setBusy(true);
    try {
      if (replay?.running) await api.replayStop();
      else await api.replayStart(speed);
      refreshHealth();
    } finally {
      setBusy(false);
    }
  }

  return (
    <header className="sticky top-0 z-10 flex h-14 items-center gap-3 whitespace-nowrap border-b border-line/80 bg-[#07080c]/70 px-6 backdrop-blur-md">
      <div className="flex items-center gap-2 text-xs">
        <span className={clsx(
          "inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 font-medium",
          connected ? "border-emerald-900/70 bg-emerald-950/40 text-emerald-300" : "border-red-900/70 bg-red-950/40 text-red-300",
        )}>
          <span className={clsx("h-1.5 w-1.5 rounded-full", connected ? "live-dot bg-emerald-400" : "bg-red-400")} aria-hidden />
          {connected ? "Live" : "Disconnected from API"}
        </span>
      </div>
      {health && (
        <span
          className={clsx(
            "inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs",
            health.llm_mode === "online" ? "border-blue-900 bg-blue-950/50 text-blue-300" : "border-line bg-panel-2 text-muted",
          )}
          title={health.llm_mode === "online" ? "Diagnosis and actions written by Gemini" : "No API key: deterministic runbook fallback"}
        >
          <Activity className="h-3 w-3" aria-hidden />
          {health.llm_mode === "online" ? `LLM online · ${health.model}` : "LLM offline · runbook fallback"}
        </span>
      )}
      {health && health.queue > 0 && (
        <span className="inline-flex items-center gap-1 text-xs text-muted">
          <Gauge className="h-3 w-3" aria-hidden /> {health.queue} queued
        </span>
      )}
      <div className={clsx("ml-auto items-center gap-2", can("operator") ? "flex" : "hidden")}>
        {replay && (
          <span className="hidden text-xs tabular-nums text-muted lg:inline">
            Replay {replay.position}/{replay.total} blocks
          </span>
        )}
        <label className="sr-only" htmlFor="speed">Replay speed</label>
        <select
          id="speed"
          value={replay?.running ? replay.speed : speed}
          onChange={(e) => setSpeed(Number(e.target.value))}
          disabled={replay?.running}
          className="h-9 rounded-lg border border-line bg-panel-2 px-2 text-sm"
        >
          {[1, 2, 5, 10].map((s) => (
            <option key={s} value={s}>{s}× speed</option>
          ))}
        </select>
        <Button variant={replay?.running ? "default" : "primary"} onClick={toggle} disabled={busy || !health}>
          {replay?.running ? <Pause className="h-4 w-4" aria-hidden /> : <Play className="h-4 w-4" aria-hidden />}
          {replay?.running ? "Pause log replay" : "Start log replay"}
        </Button>
      </div>
    </header>
  );
}
