import { Skeleton } from "@repo/ui";
import type { ReactNode } from "react";

/** Shown while any catalog page loads. */
export default function CatalogLoading(): ReactNode {
  return (
    <main
      id="main"
      aria-busy="true"
      className="mx-auto flex w-full max-w-6xl flex-col gap-8 px-6 py-12"
    >
      <span className="sr-only">Loading…</span>
      <Skeleton shape="text" className="h-10 w-64" />
      <Skeleton shape="text" className="w-96 max-w-full" />
      <div className="flex flex-col gap-3">
        {Array.from({ length: 6 }, (_, index) => (
          <Skeleton key={index} shape="block" className="h-14 w-full" />
        ))}
      </div>
    </main>
  );
}
