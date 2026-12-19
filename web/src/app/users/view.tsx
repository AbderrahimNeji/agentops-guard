"use client";

import { useCallback, useEffect, useState } from "react";
import { UserPlus } from "lucide-react";
import { Badge, Button, Card, CardHeader, PageHeader, Skeleton, fmtDateTime } from "@/components/ui";
import { api, type Role, type User } from "@/lib/api";
import { useAuth } from "@/lib/auth";

export function UsersView() {
  const { can } = useAuth();
  const [users, setUsers] = useState<User[] | null>(null);
  const [form, setForm] = useState({ username: "", password: "", role: "operator" as Role });
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const load = useCallback(() => {
    api.users().then(setUsers).catch(() => setUsers([]));
  }, []);
  useEffect(load, [load]);

  if (!can("admin")) return <p className="text-sm text-muted">Admins only.</p>;

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    try {
      const u = await api.createUser(form.username.trim(), form.password, form.role);
      setMsg({ ok: true, text: `Created ${u.username} (${u.role})` });
      setForm({ username: "", password: "", role: "operator" });
      load();
    } catch (err) {
      setMsg({ ok: false, text: (err as Error).message });
    }
  }

  const input = "h-9 rounded-lg border border-line bg-bg px-3 text-sm placeholder:text-zinc-600 focus:border-zinc-500 focus:outline-none";
  return (
    <>
      <PageHeader eyebrow="Govern" title="Users" subtitle="Who can read the console, decide on actions, or manage accounts. Every login and decision is in the audit trail." />
      <div className="grid grid-cols-1 gap-5 xl:grid-cols-[1fr_380px]">
        <Card className="overflow-hidden">
          {users === null ? <div className="p-4"><Skeleton className="h-32" /></div> : (
            <table className="w-full text-sm">
              <thead className="border-b border-line text-left text-xs text-muted">
                <tr><th className="px-4 py-2.5 font-medium">User</th><th className="px-4 py-2.5 font-medium">Role</th><th className="px-4 py-2.5 font-medium">Created</th></tr>
              </thead>
              <tbody className="divide-y divide-line">
                {users.map((u) => (
                  <tr key={u.id}>
                    <td className="px-4 py-2.5">{u.username}</td>
                    <td className="px-4 py-2.5"><Badge tone={u.role === "admin" ? "critical" : u.role === "operator" ? "warning" : "neutral"}>{u.role}</Badge></td>
                    <td className="px-4 py-2.5 text-xs text-muted">{fmtDateTime(u.created_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </Card>
        <Card className="h-fit">
          <CardHeader title="Add a user" subtitle="Passwords are stored as salted scrypt hashes" />
          <form onSubmit={submit} className="space-y-3 p-5">
            <input aria-label="New username" placeholder="Username" value={form.username} onChange={(e) => setForm({ ...form, username: e.target.value })} className={`${input} w-full`} required minLength={3} />
            <input aria-label="New password" type="password" placeholder="Password (8+ characters)" value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} className={`${input} w-full`} required minLength={8} />
            <select aria-label="Role" value={form.role} onChange={(e) => setForm({ ...form, role: e.target.value as Role })} className={`${input} w-full`}>
              <option value="viewer">viewer</option>
              <option value="operator">operator</option>
              <option value="admin">admin</option>
            </select>
            <Button type="submit" variant="primary" className="w-full"><UserPlus className="h-4 w-4" aria-hidden /> Create user</Button>
            {msg && <p className={msg.ok ? "text-xs text-emerald-400" : "text-xs text-red-400"} role="status">{msg.text}</p>}
          </form>
        </Card>
      </div>
    </>
  );
}
