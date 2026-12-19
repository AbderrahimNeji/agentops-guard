import { Suspense } from "react";
import { Skeleton } from "@/components/ui";
import { LiveView } from "./live-view";

export default function Page() {
  return (
    <Suspense fallback={<Skeleton className="h-96" />}>
      <LiveView />
    </Suspense>
  );
}
