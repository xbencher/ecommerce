import Link from "next/link";
import { connection } from "next/server";
import { Suspense, type ReactNode } from "react";

import { MenuCloser } from "@/components/menu-closer";
import { ThemeToggle } from "@/components/theme-toggle";
import { env } from "@/env";
import { customerApiOrNull } from "@/lib/account";
import { bagCount } from "@/lib/bag";
import { getNavigation } from "@/lib/catalog";
import { storefrontHref } from "@/lib/routes";

const NAV_LINK =
  "relative after:pointer-events-none after:absolute after:inset-x-0 after:bottom-1.5 after:h-px after:origin-left after:scale-x-0 after:bg-current after:transition-transform after:duration-base after:ease-standard hover:after:scale-x-100 inline-flex min-h-9 items-center text-fg no-underline";

/**
 * The product categories come from the catalog at request time (from the tagged cache, not the
 * API each time): builds stay independent of the API, and a new or renamed category shows at once.
 */
async function ProductLinks({
  variant,
}: {
  readonly variant: "menu" | "list";
}): Promise<ReactNode> {
  await connection();
  const nav = await getNavigation();
  const top = nav.categories.filter((category) => category.parent_id === null);
  return top.map((category, index) => (
    <li key={category.id}>
      <Link
        href={storefrontHref(category.path)}
        className={
          variant === "menu"
            ? "group/item flex min-h-11 items-center justify-between gap-6 rounded-xl px-4 py-2.5 text-fg no-underline transition-colors duration-fast ease-standard hover:bg-primary hover:text-on-primary focus-visible:bg-primary focus-visible:text-on-primary"
            : "flex min-h-11 items-center text-fg no-underline"
        }
      >
        <span className="flex items-baseline gap-3">
          {variant === "menu" ? (
            <span aria-hidden="true" className="text-xs tabular-nums opacity-60">
              {String(index + 1).padStart(2, "0")}
            </span>
          ) : null}
          {category.name}
        </span>
        {variant === "menu" ? (
          <span
            aria-hidden="true"
            className="-translate-x-1 opacity-0 transition-[opacity,translate] duration-base ease-standard group-hover/item:translate-x-0 group-hover/item:opacity-100"
          >
            →
          </span>
        ) : null}
      </Link>
    </li>
  ));
}

/**
 * Hover or keyboard focus opens the menu (no JavaScript; MenuCloser shuts it on a choice): the button takes focus, so
 * `focus-within` keeps the panel open while tabbing through its links.
 */
function ProductsMenu(): ReactNode {
  return (
    <li data-menu className="group/products relative">
      <button
        type="button"
        className={`${NAV_LINK} cursor-pointer gap-1.5 bg-transparent`}
        aria-controls="products-menu"
      >
        Products
        <svg
          aria-hidden="true"
          viewBox="0 0 12 12"
          className="size-3 transition-transform duration-base ease-standard group-focus-within/products:rotate-180 group-hover/products:rotate-180"
        >
          <path d="M2 4.5 6 8l4-3.5" fill="none" stroke="currentColor" strokeWidth="1.5" />
        </svg>
      </button>
      <div
        id="products-menu"
        className="invisible absolute top-full left-1/2 z-40 -translate-x-1/2 translate-y-2 pt-3 opacity-0 transition-[opacity,translate,visibility] duration-base ease-decelerate group-focus-within/products:visible group-focus-within/products:translate-y-0 group-focus-within/products:opacity-100 group-hover/products:visible group-hover/products:translate-y-0 group-hover/products:opacity-100 group-data-closed/products:invisible! group-data-closed/products:opacity-0!"
      >
        <ul className="flex w-64 flex-col gap-0.5 rounded-2xl border border-border-subtle bg-surface-raised p-2 text-base tracking-normal shadow-2xl shadow-black/60 light:shadow-black/15">
          <Suspense fallback={null}>
            <ProductLinks variant="menu" />
          </Suspense>
        </ul>
      </div>
    </li>
  );
}

/** Per visitor, so streamed into the cached shell; reads the API's cached count. */
async function BagCount(): Promise<ReactNode> {
  const count = await bagCount();
  return (
    <>
      <span className="sr-only">, {count === 1 ? "1 item" : `${String(count)} items`}</span>
      {count === 0 ? null : (
        <span aria-hidden="true" className="ml-1 tabular-nums">
          ({count})
        </span>
      )}
    </>
  );
}

/** Signed-in customers see how many pieces they saved; everyone else just the heart. */
async function WishlistCount(): Promise<ReactNode> {
  const api = await customerApiOrNull();
  if (api === null) return null;
  const { data } = await api.GET("/account/wishlist");
  const count = data?.products.length ?? 0;
  return (
    <>
      <span className="sr-only">, {count === 1 ? "1 piece" : `${String(count)} pieces`}</span>
      {count === 0 ? null : (
        <span
          aria-hidden="true"
          className="absolute -top-0.5 -right-1 grid min-w-4.5 place-items-center rounded-full bg-primary px-1 text-[0.65rem] leading-4.5 font-semibold text-on-primary tabular-nums"
        >
          {count}
        </span>
      )}
    </>
  );
}

function WishlistLink(): ReactNode {
  return (
    <Link
      href="/account/wishlist"
      className="relative inline-flex size-9 items-center justify-center rounded-full text-fg no-underline transition-colors duration-fast ease-standard hover:text-primary"
    >
      <svg aria-hidden="true" viewBox="0 0 24 24" className="size-5.5">
        <path
          d="M12 20.5s-7.5-4.6-7.5-10.1A4.4 4.4 0 0 1 12 7.6a4.4 4.4 0 0 1 7.5 2.8c0 5.5-7.5 10.1-7.5 10.1Z"
          fill="none"
          stroke="currentColor"
          strokeWidth="1.6"
          strokeLinejoin="round"
        />
      </svg>
      <span className="sr-only">Wishlist</span>
      <Suspense fallback={null}>
        <WishlistCount />
      </Suspense>
    </Link>
  );
}

function SearchForm({ id }: { readonly id: string }): ReactNode {
  return (
    <search>
      <form action="/search" method="get" className="flex items-center gap-2">
        <label htmlFor={id} className="sr-only">
          Search the collection
        </label>
        <input
          id={id}
          type="search"
          name="q"
          required
          minLength={2}
          maxLength={100}
          placeholder="Search"
          className="min-h-8 w-40 rounded-full border border-border-subtle bg-surface-raised px-4 text-sm transition-[width,border-color] duration-base ease-standard hover:border-border-strong focus:w-56"
        />
      </form>
    </search>
  );
}

export function SiteHeader(): ReactNode {
  return (
    <header className="sticky top-0 z-30 border-b border-border-subtle bg-surface/85 backdrop-blur-md backdrop-saturate-150">
      <div className="mx-auto flex max-w-5xl items-center justify-between gap-3 px-4 sm:gap-6 sm:px-6">
        <Link href="/" className="font-display text-2xl text-fg no-underline">
          {env.BRAND_NAME}
        </Link>
        <nav aria-label="Main" className="hidden lg:block">
          <ul className="label-caps flex items-center gap-6">
            <li>
              <Link href="/" className={NAV_LINK}>
                Home
              </Link>
            </li>
            <ProductsMenu />
            <li>
              <Link href="/about" className={NAV_LINK}>
                About us
              </Link>
            </li>
          </ul>
        </nav>
        <div className="flex items-center gap-2 sm:gap-4">
          <div className="hidden lg:block">
            <SearchForm id="site-search" />
          </div>
          {/* On small screens Account moves into the menu, so the bar fits a narrow phone. */}
          <div className="hidden sm:block">
            <Link href="/account" className={`label-caps ${NAV_LINK}`}>
              Account
            </Link>
          </div>
          <ThemeToggle />
          <WishlistLink />
          <Link href="/bag" className={`label-caps ${NAV_LINK}`}>
            Bag
            <Suspense fallback={null}>
              <BagCount />
            </Suspense>
          </Link>
          {/* Small screens: a native disclosure, opened without JavaScript. */}
          <details data-menu className="ui-dropdown relative lg:hidden">
            <summary className="label-caps inline-flex min-h-9 cursor-pointer items-center">
              Menu
            </summary>
            <div className="absolute right-0 z-20 mt-2 flex w-64 flex-col gap-4 rounded-2xl border border-border-subtle bg-surface p-5 shadow-lg">
              <SearchForm id="menu-search" />
              <nav aria-label="Main (menu)">
                <ul className="flex flex-col">
                  <li>
                    <Link href="/" className="flex min-h-11 items-center text-fg no-underline">
                      Home
                    </Link>
                  </li>
                  <li>
                    <p className="label-caps flex min-h-11 items-center text-fg-muted">Products</p>
                    <ul className="flex flex-col border-l border-border-subtle pl-4">
                      <Suspense fallback={null}>
                        <ProductLinks variant="list" />
                      </Suspense>
                    </ul>
                  </li>
                  <li>
                    <Link href="/about" className="flex min-h-11 items-center text-fg no-underline">
                      About us
                    </Link>
                  </li>
                  <li>
                    <Link
                      href="/account"
                      className="flex min-h-11 items-center text-fg no-underline"
                    >
                      Account
                    </Link>
                  </li>
                </ul>
              </nav>
            </div>
          </details>
        </div>
      </div>
      <MenuCloser />
    </header>
  );
}
