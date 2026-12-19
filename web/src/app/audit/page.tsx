import { Suspense } from "react";
import { Skeleton } from "@/components/ui";
import { AuditView } from "./view";

export default function Page() {
  return (
    <Suspense fallback={<Skeleton className="h-96" />}>
      <AuditView />
    </Suspense>
  );
}
