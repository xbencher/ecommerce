import Link from "next/link";
import { connection } from "next/server";
import { Suspense, type ReactNode } from "react";

import { env } from "@/env";
import { getNavigation } from "@/lib/catalog";
import { storefrontHref } from "@/lib/routes";

const LINK =
  "inline-flex min-h-9 items-center text-fg-muted no-underline transition-colors duration-fast ease-standard hover:text-link";

/** The product categories, from the tagged catalog cache like the header's menu. */
async function CategoryLinks(): Promise<ReactNode> {
  await connection();
  const nav = await getNavigation();
  return nav.categories
    .filter((category) => category.parent_id === null)
    .map((category) => (
      <li key={category.id}>
        <Link href={storefrontHref(category.path)} className={LINK}>
          {category.name}
        </Link>
      </li>
    ));
}

function Column({
  title,
  children,
}: {
  readonly title: string;
  readonly children: ReactNode;
}): ReactNode {
  return (
    <nav aria-label={title} className="flex flex-col gap-3">
      <h2 className="text-sm font-medium tracking-normal text-fg">{title}</h2>
      <ul className="flex flex-col text-sm">{children}</ul>
    </nav>
  );
}

export function SiteFooter(): ReactNode {
  return (
    <footer className="mt-24 overflow-x-clip border-t border-border-subtle bg-surface-raised">
      <div className="mx-auto flex max-w-7xl flex-col gap-16 px-6 pt-16 pb-8">
        {/* Newsletter call to action: the form itself lives on /newsletter (it needs consent). */}
        <section
          aria-labelledby="footer-newsletter"
          data-reveal="rise"
          className="flex flex-col gap-6 rounded-3xl bg-primary p-8 text-on-primary sm:flex-row sm:items-center sm:justify-between sm:p-12"
        >
          <div className="flex max-w-xl flex-col gap-2">
            <h2 id="footer-newsletter" className="text-3xl sm:text-4xl">
              Join the {env.BRAND_NAME} list.
            </h2>
            <p>New pieces, atelier news and private events, a few times a month.</p>
          </div>
          <Link
            href="/newsletter"
            className="inline-flex min-h-12 shrink-0 items-center gap-2 self-start rounded-full bg-surface px-7 font-medium text-fg no-underline transition-transform duration-base ease-standard motion-safe:hover:scale-105 sm:self-auto"
          >
            Subscribe <span aria-hidden="true">→</span>
          </Link>
        </section>

        <div className="grid gap-12 sm:grid-cols-2 lg:grid-cols-[1.5fr_1fr_1fr_1fr]">
          <div className="flex max-w-xs flex-col gap-4">
            <Link href="/" className="text-2xl font-semibold tracking-tight text-fg no-underline">
              {env.BRAND_NAME}
              <span className="text-primary">.</span>
            </Link>
            <p className="text-sm text-fg-muted">
              Bandanas, mufflers, handbags and T-shirts, made in small runs — ready to wear or
              personalised in our atelier.
            </p>
          </div>
          <Column title="Shop">
            <Suspense fallback={null}>
              <CategoryLinks />
            </Suspense>
            <li>
              <Link href="/search" className={LINK}>
                Search
              </Link>
            </li>
          </Column>
          <Column title="Help">
            <li>
              <Link href="/faq" className={LINK}>
                Questions and answers
              </Link>
            </li>
            <li>
              <Link href="/account" className={LINK}>
                Your account
              </Link>
            </li>
            <li>
              <Link href="/account/orders" className={LINK}>
                Your orders
              </Link>
            </li>
            <li>
              <Link href="/bag" className={LINK}>
                Bag
              </Link>
            </li>
          </Column>
          <Column title="Company">
            <li>
              <Link href="/about" className={LINK}>
                About us
              </Link>
            </li>
            <li>
              <Link href="/journal" className={LINK}>
                Journal
              </Link>
            </li>
            <li>
              <Link href="/newsletter" className={LINK}>
                Newsletter
              </Link>
            </li>
          </Column>
        </div>

        {/* Decorative wordmark: the brand name is already the link above. */}
        <p
          aria-hidden="true"
          className="-mb-4 text-center text-[clamp(3rem,13.5vw,12rem)] leading-none font-semibold tracking-[-0.06em] text-fg/10 select-none"
        >
          {env.BRAND_NAME}
        </p>

        <div className="flex flex-col gap-2 border-t border-border-subtle pt-6 text-xs text-fg-muted sm:flex-row sm:justify-between">
          <p>© {env.BRAND_NAME}. All rights reserved.</p>
          <p>Prices in INR, inclusive of all taxes.</p>
        </div>
      </div>
    </footer>
  );
}
