import { Skeleton } from "@repo/ui";
import type { ReactNode } from "react";

/** Shown while an account page reads the session: the shell streams first, then the page. */
export default function AccountLoading(): ReactNode {
  return (
    <main
      id="main"
      aria-busy="true"
      className="mx-auto flex max-w-2xl flex-col gap-6 px-6 pt-6 pb-16"
    >
      <p className="sr-only" role="status">
        Loading your account
      </p>
      <Skeleton className="h-4 w-32" />
      <Skeleton className="h-10 w-2/3" />
      <Skeleton className="h-4 w-1/2" />
    </main>
  );
}
