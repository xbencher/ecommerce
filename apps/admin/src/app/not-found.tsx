import type { Metadata } from "next";
import Link from "next/link";
import type { ReactNode } from "react";

export const metadata: Metadata = { title: "Page not found", robots: { index: false } };

export default function NotFound(): ReactNode {
  return (
    <main id="main">
      <h1>Page not found</h1>
      <p>The page you are looking for does not exist or has moved.</p>
      <Link href="/">Return to the home page</Link>
    </main>
  );
}
