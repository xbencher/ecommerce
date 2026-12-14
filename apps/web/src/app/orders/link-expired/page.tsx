import type { Metadata } from "next";
import Link from "next/link";
import type { ReactNode } from "react";

export const metadata: Metadata = {
  title: "This link has expired",
  robots: { index: false, follow: false },
};

export default function LinkExpiredPage(): ReactNode {
  return (
    <main id="main" className="mx-auto flex max-w-xl flex-col gap-6 px-6 pt-6 pb-16">
      <h1 className="text-4xl">This link has expired</h1>
      <p className="text-fg-muted">
        Order links in our emails work for 30 days. If you placed the order while signed in, sign in
        and open the link again. Otherwise, reply to any of our emails and we will help.
      </p>
      <p>
        <Link href="/account/login" className="underline underline-offset-4">
          Sign in
        </Link>
      </p>
    </main>
  );
}
