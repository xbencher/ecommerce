import { csrfToken } from "@repo/auth";
import { Skeleton } from "@repo/ui";
import { Suspense, type ReactNode } from "react";

import { authConfig } from "@/lib/auth";

/**
 * Streams the part of a page that needs the visitor's form token, so the heading and copy stay
 * in the prerendered shell and paint at once.
 */
async function WithToken({
  render,
}: {
  readonly render: (csrf: string) => ReactNode;
}): Promise<ReactNode> {
  return render(await csrfToken(authConfig));
}

export function FormSlot({ render }: { readonly render: (csrf: string) => ReactNode }): ReactNode {
  return (
    <Suspense
      fallback={
        <div aria-busy="true" className="flex flex-col gap-4">
          <p className="sr-only" role="status">
            Loading
          </p>
          <Skeleton className="h-11 w-full" />
          <Skeleton className="h-11 w-full" />
        </div>
      }
    >
      <WithToken render={render} />
    </Suspense>
  );
}
