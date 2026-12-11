import type { Metadata } from "next";
import Link from "next/link";
import type { ReactNode } from "react";

export const metadata: Metadata = { title: "Page not found", robots: { index: false } };

export default function NotFound(): ReactNode {
  return (
    <main
      id="main"
      className="mx-auto flex min-h-dvh max-w-2xl flex-col justify-center gap-6 px-6 py-24"
    >
      <h1 className="text-4xl">Page not found</h1>
      <p className="text-fg-muted">The page you are looking for does not exist or has moved.</p>
      <Link href="/">Return to the home page</Link>
    </main>
  );
}
