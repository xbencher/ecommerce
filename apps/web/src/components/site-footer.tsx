import Link from "next/link";
import type { ReactNode } from "react";

import { env } from "@/env";

const LINKS = [
  { href: "/journal", label: "Journal" },
  { href: "/faq", label: "Questions" },
  { href: "/newsletter", label: "Newsletter" },
  { href: "/search", label: "Search" },
  { href: "/account", label: "Your account" },
] satisfies readonly {
  href: "/journal" | "/faq" | "/newsletter" | "/search" | "/account";
  label: string;
}[];

/** An ink band closing every page, with the brand set large (ADR 0022). */
export function SiteFooter(): ReactNode {
  return (
    <footer data-theme="ink" className="mt-24 bg-surface text-fg">
      <div className="mx-auto flex max-w-7xl flex-col gap-10 px-6 pt-14 pb-8">
        <nav aria-label="Footer">
          <ul className="label-caps flex flex-wrap gap-x-8 gap-y-3">
            {LINKS.map((link) => (
              <li key={link.href}>
                <Link
                  href={link.href}
                  className="inline-flex min-h-11 items-center text-fg no-underline hover:text-link"
                >
                  {link.label}
                </Link>
              </li>
            ))}
          </ul>
        </nav>
        <p
          aria-hidden="true"
          className="font-display text-[clamp(3.5rem,14vw,12rem)] leading-[0.85] uppercase"
        >
          {env.BRAND_NAME}
        </p>
        <p className="text-sm text-fg-muted">© {env.BRAND_NAME}. Ready to wear, or made yours.</p>
      </div>
    </footer>
  );
}
