import { Suspense } from "react";
import { Skeleton } from "@/components/ui";
import { IncidentDetail } from "./detail";

export default function Page({ params }: { params: Promise<{ id: string }> }) {
  return (
    <Suspense fallback={<Skeleton className="h-96" />}>
      <IncidentDetail params={params} />
    </Suspense>
  );
}
