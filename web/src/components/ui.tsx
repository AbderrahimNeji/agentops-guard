"use client";

import clsx from "clsx";
import {
  AlertTriangle, Ban, CheckCircle2, CircleDashed, Clock, Loader2, ShieldAlert, Siren, ShieldCheck, XCircle,
} from "lucide-react";
import type { ActionStatus, IncidentStatus } from "@/lib/api";

export function Card({ className, children, ...p }: React.HTMLAttributes<HTMLDivElement>) {
  return (
    <div className={clsx("rounded-xl border border-line bg-panel", className)} {...p}>
      {children}
    </div>
  );
}

export function CardHeader({ title, subtitle, right }: { title: React.ReactNode; subtitle?: React.ReactNode; right?: React.ReactNode }) {
  return (
    <div className="flex items-start justify-between gap-4 border-b border-line px-5 py-3.5">
      <div>
        <h2 className="text-sm font-semibold tracking-tight">{title}</h2>
        {subtitle && <p className="mt-0.5 text-xs text-muted">{subtitle}</p>}
      </div>
      {right}
    </div>
  );
}

export function Button({
  variant = "default", size = "md", className, ...p
}: React.ButtonHTMLAttributes<HTMLButtonElement> & { variant?: "default" | "primary" | "good" | "danger" | "ghost"; size?: "sm" | "md" }) {
  return (
    <button
      className={clsx(
        "inline-flex items-center justify-center gap-1.5 rounded-lg font-medium transition-colors disabled:cursor-not-allowed disabled:opacity-50",
        size === "sm" ? "h-7 px-2.5 text-xs" : "h-9 px-3.5 text-sm",
        {
          default: "border border-line bg-panel-2 hover:bg-zinc-800",
          primary: "bg-info text-white hover:bg-blue-500",
          good: "bg-emerald-600 text-white hover:bg-emerald-500",
          danger: "border border-red-900 bg-red-950/60 text-red-200 hover:bg-red-900/60",
          ghost: "text-muted hover:bg-panel-2 hover:text-fg",
        }[variant],
        className,
      )}
      {...p}
    />
  );
}

type Tone = "good" | "warning" | "critical" | "info" | "neutral";
const TONE: Record<Tone, string> = {
  good: "border-emerald-900/80 bg-emerald-950/50 text-emerald-300",
  warning: "border-amber-900/80 bg-amber-950/40 text-amber-300",
  critical: "border-red-900/80 bg-red-950/50 text-red-300",
  info: "border-blue-900/80 bg-blue-950/50 text-blue-300",
  neutral: "border-line bg-panel-2 text-muted",
};

export function Badge({ tone = "neutral", icon: Icon, children, className }: { tone?: Tone; icon?: React.ElementType; children: React.ReactNode; className?: string }) {
  return (
    <span className={clsx("inline-flex items-center gap-1 whitespace-nowrap rounded-md border px-1.5 py-0.5 text-[11px] font-medium", TONE[tone], className)}>
      {Icon && <Icon className="h-3 w-3" aria-hidden />}
      {children}
    </span>
  );
}

const INCIDENT: Record<IncidentStatus, [Tone, React.ElementType, string]> = {
  queued: ["neutral", CircleDashed, "Queued"],
  running: ["info", Loader2, "Agents working"],
  normal: ["neutral", CheckCircle2, "Normal"],
  resolved: ["good", ShieldCheck, "Resolved"],
  awaiting_approval: ["warning", Clock, "Awaiting approval"],
  contained: ["critical", ShieldAlert, "Contained"],
  escalated: ["warning", Siren, "Escalated: unknown incident"],
  failed: ["critical", XCircle, "Failed"],
};

export function IncidentStatusBadge({ status }: { status: IncidentStatus }) {
  const [tone, Icon, label] = INCIDENT[status] ?? INCIDENT.queued;
  return <Badge tone={tone} icon={Icon} className={status === "running" ? "[&>svg]:animate-spin" : ""}>{label}</Badge>;
}

const ACTION: Record<ActionStatus, [Tone, React.ElementType, string]> = {
  executed: ["good", CheckCircle2, "Auto-executed"],
  approved: ["good", ShieldCheck, "Approved"],
  pending: ["warning", Clock, "Needs approval"],
  rejected: ["neutral", XCircle, "Rejected"],
  blocked: ["critical", Ban, "Blocked"],
};

export function ActionStatusBadge({ status }: { status: ActionStatus }) {
  const [tone, Icon, label] = ACTION[status];
  return <Badge tone={tone} icon={Icon}>{label}</Badge>;
}

export function RiskBadge({ risk }: { risk: string }) {
  const tone: Tone = risk === "high" ? "critical" : risk === "medium" ? "warning" : risk === "low" ? "good" : "neutral";
  return <Badge tone={tone} icon={risk === "high" ? AlertTriangle : undefined}>{risk} risk</Badge>;
}

export function Kpi({ label, value, hint, tone }: { label: string; value: React.ReactNode; hint?: React.ReactNode; tone?: "good" | "warning" | "critical" }) {
  return (
    <Card className="px-4 py-3.5">
      <div className="text-xs text-muted">{label}</div>
      <div className={clsx("mt-1 text-2xl font-semibold tabular-nums tracking-tight",
        tone === "good" && "text-emerald-400", tone === "warning" && "text-amber-300", tone === "critical" && "text-red-400")}>
        {value}
      </div>
      {hint && <div className="mt-0.5 text-[11px] text-muted">{hint}</div>}
    </Card>
  );
}

export function Empty({ icon: Icon, title, children }: { icon: React.ElementType; title: string; children?: React.ReactNode }) {
  return (
    <div className="flex flex-col items-center justify-center gap-2 px-6 py-14 text-center">
      <Icon className="h-8 w-8 text-zinc-600" aria-hidden />
      <div className="text-sm font-medium">{title}</div>
      {children && <div className="max-w-sm text-xs text-muted">{children}</div>}
    </div>
  );
}

export function PageHeader({ title, subtitle, right }: { title: string; subtitle?: string; right?: React.ReactNode }) {
  return (
    <div className="mb-5 flex flex-wrap items-end justify-between gap-3">
      <div>
        <h1 className="text-xl font-semibold tracking-tight">{title}</h1>
        {subtitle && <p className="mt-1 text-sm text-muted">{subtitle}</p>}
      </div>
      {right}
    </div>
  );
}

export function Skeleton({ className }: { className?: string }) {
  return <div className={clsx("animate-pulse rounded-lg bg-panel-2", className)} />;
}

export function fmtTime(ts: number) {
  return new Date(ts * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" });
}

export function fmtDateTime(ts: number) {
  return new Date(ts * 1000).toLocaleString([], { month: "short", day: "2-digit", hour: "2-digit", minute: "2-digit", second: "2-digit" });
}

export function fmtMs(ms: number | null | undefined) {
  if (ms == null) return "–";
  return ms < 1000 ? `${Math.round(ms)} ms` : `${(ms / 1000).toFixed(1)} s`;
}

export function runbookLabel(s?: string | null) {
  return s ? s.replaceAll("_", " ") : "–";
}

export function actionLabel(name: string, args: Record<string, unknown>) {
  const t = args?.target;
  return t ? `${name}(${t})` : `${name}()`;
}
