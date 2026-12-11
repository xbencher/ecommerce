import type { Metadata } from "next";
import Link from "next/link";
import type { ReactNode } from "react";

export const metadata: Metadata = { title: "Not allowed", robots: { index: false } };

export default function Forbidden(): ReactNode {
  return (
    <main
      id="main"
      className="mx-auto flex min-h-dvh max-w-2xl flex-col justify-center gap-6 px-6 py-24"
    >
      <h1 className="text-4xl">You do not have access to this page</h1>
      <p className="text-fg-muted">
        Your roles do not include this permission. Ask a Super Admin if you need it.
      </p>
      <Link href="/">Return to the dashboard</Link>
    </main>
  );
}
