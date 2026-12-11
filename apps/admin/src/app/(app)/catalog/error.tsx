"use client";

import { Button } from "@repo/ui";
import Link from "next/link";
import type { ReactNode } from "react";

interface CatalogErrorProps {
  readonly error: Error & { readonly digest?: string };
  readonly reset: () => void;
}

/** The catalog could not be loaded (API unreachable or failing); the shell stays usable. */
export default function CatalogError({ error, reset }: CatalogErrorProps): ReactNode {
  return (
    <main id="main" className="mx-auto flex w-full max-w-3xl flex-col gap-6 px-6 py-16">
      <h1 className="text-3xl">The catalog is unavailable</h1>
      <p className="text-fg-muted">
        It could not be loaded just now. Your changes so far are saved. Try again in a moment.
      </p>
      {error.digest === undefined ? null : (
        <p className="text-sm text-fg-muted">Reference: {error.digest}</p>
      )}
      <div className="flex flex-wrap gap-4">
        <Button onClick={reset}>Try again</Button>
        <Link href="/" className="inline-flex min-h-11 items-center">
          Back to the dashboard
        </Link>
      </div>
    </main>
  );
}
