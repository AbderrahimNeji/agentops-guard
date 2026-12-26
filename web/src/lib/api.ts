export const API = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

export type Verdict = "executed" | "needs_approval" | "blocked";
export type ActionStatus =
  | "executed" | "pending" | "running" | "approved" | "rejected" | "blocked" | "failed" | "unknown" | "expired";
export type IncidentStatus =
  | "queued" | "running" | "normal" | "resolved" | "awaiting_approval" | "contained" | "escalated" | "failed"
  | "needs_check" | "expired";

export interface Action {
  id: number;
  incident_id: string;
  created_at: number;
  name: string;
  args: Record<string, unknown>;
  justification: string;
  risk: "low" | "medium" | "high" | "unknown";
  verdict: Verdict;
  reason: string;
  status: ActionStatus;
  result: string | null;
  decided_by: string | null;
  decided_at: number | null;
  comment: string | null;
  expires_at: number | null;
}

export interface AuditEvent {
  id: number;
  ts: number;
  incident_id: string | null;
  actor: string;
  event: string;
  detail: Record<string, unknown>;
}

export interface Incident {
  id: string;
  created_at: number;
  source: string;
  status: IncidentStatus;
  mode: string | null;
  is_anomaly: boolean | null;
  confidence: number | null;
  degraded: boolean;
  diagnosis: string | null;
  sources: string[];
  unusual_events: string[];
  missing_events: string[];
  log_lines?: string[];
  line_count?: number;
  errors: string[];
  steps: { node: string; ms: number }[];
  latency_ms: number | null;
  ground_truth: number | null;
  expected_runbook: string | null;
  operator_label: "confirmed" | "false_alarm" | null;
  novel_events: string[];
  runbook_match: boolean | null;
  llm_calls: number;
  tokens_in: number;
  tokens_out: number;
  labelled_by: string | null;
  suppressed_actions: string[];
  reevaluation_of: string | null;
  reevaluated_as: string | null;
  actions?: Action[];
  audit?: AuditEvent[];
}

export interface FeedbackRow {
  runbook: string;
  action: string;
  approved: number;
  rejected: number;
  approval_rate: number;
  suppressed: boolean;
}

export interface Feedback {
  actions: FeedbackRow[];
  labels: { confirmed: number; false_alarm: number };
  rule: { min_decisions: number; max_approval_rate: number };
}

export interface Approval extends Action {
  incident: Pick<Incident, "id" | "diagnosis" | "sources" | "confidence" | "degraded" | "created_at">;
}

export interface Metrics {
  windows_analysed: number;
  incidents: number;
  awaiting_approval: number;
  degraded_incidents: number;
  actions: Partial<Record<ActionStatus, number>>;
  high_risk_auto_executed: number;
  latency_ms: { median: number | null; p95: number | null };
  detection: { tp: number; fp: number; fn: number; tn: number; labelled: number };
  runbook_top1: { hits: number; total: number };
  series: { t: number; windows: number; anomalies: number }[];
  llm_usage: {
    incidents: number;
    calls: number;
    tokens_in: number;
    tokens_out: number;
    tokens_per_incident: number | null;
    cost: number | null;
    currency: string | null;
  };
}

export interface Health {
  status: string;
  llm_mode: "online" | "offline";
  model: string | null;
  queue: number;
  replay: { running: boolean; position: number; total: number; speed: number };
}

export interface Scenario {
  id: string;
  title: string;
  kind: "anomaly" | "normal" | "attack";
  expected_runbook?: string;
  lines: string[];
}

export interface LiveEvent {
  type: string;
  ts: number;
  [k: string]: unknown;
}

export type Role = "viewer" | "operator" | "admin";
export interface User {
  id: number;
  username: string;
  role: Role;
  created_at: number;
  disabled: boolean;
}

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

/** Called on any 401 so the app can send the user back to the login page. */
let onUnauthorized: () => void = () => {};
export function setUnauthorizedHandler(fn: () => void) {
  onUnauthorized = fn;
}

async function req<T>(path: string, init?: RequestInit): Promise<T> {
  const r = await fetch(`${API}${path}`, {
    ...init,
    credentials: "include", // httpOnly session cookie
    headers: { "Content-Type": "application/json", ...(init?.headers ?? {}) },
    cache: "no-store",
  });
  if (r.status === 401 && !path.startsWith("/api/auth/")) onUnauthorized();
  if (!r.ok) {
    let msg = `${r.status}`;
    try {
      const body = await r.json();
      msg = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail);
    } catch {}
    throw new ApiError(r.status, msg);
  }
  return r.json() as Promise<T>;
}

export const api = {
  login: (username: string, password: string) =>
    req<User>("/api/auth/login", { method: "POST", body: JSON.stringify({ username, password }) }),
  logout: () => req<{ ok: boolean }>("/api/auth/logout", { method: "POST" }),
  me: () => req<User>("/api/auth/me"),
  users: () => req<User[]>("/api/users"),
  createUser: (username: string, password: string, role: Role) =>
    req<User>("/api/users", { method: "POST", body: JSON.stringify({ username, password, role }) }),
  health: () => req<Health>("/api/health"),
  incidents: (status?: string) =>
    req<Incident[]>(`/api/incidents?limit=200${status ? `&status=${status}` : ""}`),
  incident: (id: string) => req<Incident>(`/api/incidents/${id}`),
  submit: (log_lines: string[]) =>
    req<Incident>("/api/incidents", { method: "POST", body: JSON.stringify({ log_lines }) }),
  approvals: () => req<Approval[]>("/api/approvals"),
  label: (id: string, label: "confirmed" | "false_alarm") =>
    req<Incident>(`/api/incidents/${id}/label`, { method: "POST", body: JSON.stringify({ label }) }),
  feedback: () => req<Feedback>("/api/feedback"),
  decide: (id: number, approve: boolean, comment: string) =>
    req<Action>(`/api/actions/${id}/${approve ? "approve" : "reject"}`, {
      method: "POST",
      body: JSON.stringify({ comment }),
    }),
  check: (id: number) => req<Action>(`/api/actions/${id}/check`, { method: "POST" }),
  reevaluate: (id: string, logLines?: string[]) =>
    req<Incident>(`/api/incidents/${id}/reevaluate`, { method: "POST", body: JSON.stringify({ log_lines: logLines ?? null }) }),
  metrics: () => req<Metrics>("/api/metrics"),
  audit: (q: Record<string, string>) =>
    req<AuditEvent[]>(`/api/audit?${new URLSearchParams({ limit: "500", ...q })}`),
  auditCsvUrl: (q: Record<string, string>) =>
    `${API}/api/audit?${new URLSearchParams({ limit: "5000", ...q, format: "csv" })}`,
  scenarios: () => req<Scenario[]>("/api/scenarios"),
  policy: () =>
    req<{ policy: Record<string, unknown>; catalogue: Record<string, string> }>("/api/policy"),
  replayStart: (speed: number) =>
    req<Health["replay"]>("/api/replay/start", { method: "POST", body: JSON.stringify({ speed }) }),
  replayStop: () => req<Health["replay"]>("/api/replay/stop", { method: "POST" }),
};
