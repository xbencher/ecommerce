"use client";

import { Button } from "@repo/ui";
import type { ReactNode } from "react";

interface ErrorPageProps {
  readonly error: Error & { readonly digest?: string };
  readonly reset: () => void;
}

/** Generic message only: error details stay in server logs, referenced by digest. */
export default function ErrorPage({ error, reset }: ErrorPageProps): ReactNode {
  return (
    <main
      id="main"
      className="mx-auto flex min-h-dvh max-w-2xl flex-col justify-center gap-6 px-6 py-24"
    >
      <h1 className="text-4xl">Something went wrong</h1>
      <p className="text-fg-muted">
        Please try again. If the problem persists, contact a Super Admin.
      </p>
      {error.digest === undefined ? null : (
        <p className="text-sm text-fg-muted">Reference: {error.digest}</p>
      )}
      <div>
        <Button onClick={reset}>Try again</Button>
      </div>
    </main>
  );
}
