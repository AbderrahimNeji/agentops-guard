"use client";

import { usePathname } from "next/navigation";
import { useAuth } from "@/lib/auth";
import { LiveProvider } from "@/lib/live";
import { Shell } from "./shell";

/** Login page renders bare; everything else needs a session, then gets the live stream and the shell. */
export function Gate({ children }: { children: React.ReactNode }) {
  const path = usePathname();
  const { user, loading } = useAuth();
  if (path === "/login") return <>{children}</>;
  if (loading || !user) return <div className="min-h-screen bg-bg" aria-busy="true" />;
  return (
    <LiveProvider>
      <Shell>{children}</Shell>
    </LiveProvider>
  );
}
