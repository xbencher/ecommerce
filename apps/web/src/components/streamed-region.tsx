import { Skeleton } from "@repo/ui";
import { Suspense, type ReactNode } from "react";

/**
 * The per-visitor part of a private page (bag, checkout, order). The page's heading is in the
 * static shell and paints at once; this part streams in below it. The reserved height keeps
 * the footer out of view meanwhile, so nothing visible moves when it arrives.
 */
export function StreamedRegion({
  label,
  children,
}: {
  readonly label: string;
  readonly children: ReactNode;
}): ReactNode {
  return (
    <div className="min-h-[80vh]">
      <Suspense
        fallback={
          <div aria-busy="true" className="flex flex-col gap-6">
            <p className="sr-only" role="status">
              {label}
            </p>
            <Skeleton className="h-32 w-full" />
            <Skeleton className="h-32 w-full" />
          </div>
        }
      >
        {children}
      </Suspense>
    </div>
  );
}
