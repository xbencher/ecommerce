"use client";

import type { ReactNode } from "react";

interface ErrorPageProps {
  readonly error: Error & { readonly digest?: string };
  readonly reset: () => void;
}

/** Generic message only: error details stay in server logs, referenced by digest. */
export default function ErrorPage({ error, reset }: ErrorPageProps): ReactNode {
  return (
    <main id="main">
      <h1>Something went wrong</h1>
      <p>Please try again. If the problem persists, contact a Super Admin.</p>
      {error.digest === undefined ? null : <p>Reference: {error.digest}</p>}
      <button type="button" onClick={reset}>
        Try again
      </button>
    </main>
  );
}
