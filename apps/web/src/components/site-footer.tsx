import Link from "next/link";
import type { ReactNode } from "react";

import { env } from "@/env";

export function SiteFooter(): ReactNode {
  return (
    <footer className="mt-24 border-t border-border">
      <div className="mx-auto flex max-w-7xl flex-col gap-6 px-6 py-12 sm:flex-row sm:items-center sm:justify-between">
        <p className="font-display text-xl">{env.BRAND_NAME}</p>
        <nav aria-label="Footer">
          <ul className="flex flex-wrap gap-6 text-sm">
            <li>
              <Link href="/journal">Journal</Link>
            </li>
            <li>
              <Link href="/faq">Questions</Link>
            </li>
            <li>
              <Link href="/newsletter">Newsletter</Link>
            </li>
            <li>
              <Link href="/search">Search</Link>
            </li>
            <li>
              <Link href="/account">Your account</Link>
            </li>
          </ul>
        </nav>
      </div>
    </footer>
  );
}
