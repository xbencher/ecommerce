import type { components } from "@repo/api-client";

import { localPath } from "./routes.ts";

/**
 * Real status codes for catalog and editorial URLs from the very first request (ADR 0019).
 *
 * Partial Prerendering sends a page's static shell (200) before the page can find out that its
 * slug is unknown or has moved, so an uncached bad URL used to stream a soft 404 or a
 * client-side redirect. The proxy asks the API first (`/catalog/resolve`) and answers 404 or
 * the redirect itself. Answers are kept briefly in memory; if the API is slow or down the page
 * renders as before.
 */

type PathStatus = components["schemas"]["PathStatus"];

export type PathAnswer =
  | { readonly kind: "page" }
  | { readonly kind: "missing" }
  | {
      readonly kind: "redirect";
      readonly location: string;
      readonly status: 301 | 302 | 307 | 308;
    };

const PAGE: PathAnswer = { kind: "page" };

/**
 * The storefront's own top-level routes. Below the editorial and share routes, paths need a
 * check; everything else here is never a catalog path. `path-status.test.ts` keeps this list
 * in step with `src/app`.
 */
export const OWN_ROUTES: ReadonlySet<string> = new Set([
  "about",
  "account",
  "api",
  "bag",
  "checkout",
  "faq",
  "newsletter",
  "orders",
  "search",
  "sitemaps",
  "styleguide",
]);
const CHECKED_BELOW: ReadonlySet<string> = new Set(["collections", "designs", "journal", "pages"]);

/** A URL segment that can name something; anything with a dot is a file, never a page. */
const SEGMENT = /^[A-Za-z0-9_-]{1,200}$/;

/**
 * Every page and route handler under OWN_ROUTES, as its folder path (`[x]` is one segment).
 * A path below an own route that matches none of these would otherwise fall through to the
 * catalog's `[category]/[product]` route and stream a 200 shell before its not-found.
 * `path-status.test.ts` keeps this list in step with `src/app`.
 */
export const OWN_PAGES: readonly string[] = [
  "about",
  "account",
  "account/addresses",
  "account/addresses/[id]",
  "account/addresses/new",
  "account/designs",
  "account/forgot-password",
  "account/login",
  "account/login/two-factor",
  "account/orders",
  "account/reset-password",
  "account/reviews",
  "account/security",
  "account/signup",
  "account/verify-email",
  "account/wishlist",
  "api/customization/uploads",
  "api/health",
  "api/revalidate",
  "api/webhooks/razorpay",
  "bag",
  "checkout",
  "faq",
  "newsletter",
  "newsletter/confirm",
  "newsletter/unsubscribe",
  "newsletter/unsubscribe/one-click",
  "orders/[order]",
  "orders/[order]/invoice",
  "orders/link-expired",
  "orders/link/[token]",
  "search",
  "sitemaps/[name]",
  "styleguide",
];

const OWN_PAGE_SEGMENTS: readonly (readonly string[])[] = OWN_PAGES.map((page) => page.split("/"));

/** `[x]` in a page's folder path matches any one segment; anything else matches itself. */
function matchesPage(page: readonly string[], segments: readonly string[]): boolean {
  return (
    page.length === segments.length &&
    page.every((part, i) => (part.startsWith("[") && part.endsWith("]")) || part === segments[i])
  );
}

/**
 * For a path below one of the site's own routes: whether it is a page or certainly missing.
 * Undefined for any other path, and for files (a segment with a dot), which `public/` serves.
 */
export function ownRouteAnswer(pathname: string): PathAnswer | undefined {
  const path = pathname.length > 1 && pathname.endsWith("/") ? pathname.slice(0, -1) : pathname;
  const segments = path.split("/").slice(1);
  const head = segments[0];
  if (head === undefined || !OWN_ROUTES.has(head)) return undefined;
  if (!segments.every((segment) => SEGMENT.test(segment))) return undefined;
  return OWN_PAGE_SEGMENTS.some((page) => matchesPage(page, segments)) ? PAGE : { kind: "missing" };
}

/** Whether the path could be a catalog, editorial or share page worth checking. */
export function needsCheck(pathname: string): boolean {
  const segments = pathname.split("/").slice(1);
  if (segments.at(-1) === "") segments.pop(); // one trailing slash
  const [head, ...rest] = segments;
  if (head === undefined || OWN_ROUTES.has(head)) return false;
  if (CHECKED_BELOW.has(head) && rest.length === 0) return false;
  if (segments.at(-1) === "opengraph-image") return false;
  return segments.length <= 6 && segments.every((segment) => SEGMENT.test(segment));
}

/** The API's answer, mapped; anything unexpected (or an unsafe target) renders the page. */
export function toAnswer(status: PathStatus): PathAnswer {
  if (status.kind === "missing") return { kind: "missing" };
  const { location: target, status_code: code } = status;
  if (status.kind !== "redirect" || typeof target !== "string" || typeof code !== "number") {
    return PAGE;
  }
  const location = localPath(target);
  return location === null ? PAGE : { kind: "redirect", location, status: code };
}

interface Entry {
  readonly answer: PathAnswer;
  readonly expires: number;
}

/** A bounded, short-lived memory of answers (oldest dropped first). */
export class PathCache {
  readonly #entries = new Map<string, Entry>();
  readonly #maxEntries: number;
  readonly #ttlMs: number;

  constructor(maxEntries: number, ttlMs: number) {
    this.#maxEntries = maxEntries;
    this.#ttlMs = ttlMs;
  }

  get(path: string, now: number): PathAnswer | undefined {
    const entry = this.#entries.get(path);
    if (entry === undefined) return undefined;
    if (entry.expires <= now) {
      this.#entries.delete(path);
      return undefined;
    }
    return entry.answer;
  }

  set(path: string, answer: PathAnswer, now: number): void {
    this.#entries.delete(path);
    this.#entries.set(path, { answer, expires: now + this.#ttlMs });
    while (this.#entries.size > this.#maxEntries) {
      const oldest = this.#entries.keys().next();
      if (oldest.done === true) break;
      this.#entries.delete(oldest.value);
    }
  }
}

/** Shared links are revocable at any moment: always asked fresh. */
function cacheable(pathname: string): boolean {
  return !pathname.startsWith("/designs/");
}

/**
 * The answer for `pathname`, from memory or from `ask` (the API). `ask` returns null when the
 * API could not answer; the page then renders and decides for itself, as before.
 */
export async function resolvePath(
  pathname: string,
  cache: PathCache,
  ask: (path: string) => Promise<PathStatus | null>,
  now: () => number = Date.now,
): Promise<PathAnswer> {
  const path = pathname.length > 1 && pathname.endsWith("/") ? pathname.slice(0, -1) : pathname;
  const known = cacheable(path) ? cache.get(path, now()) : undefined;
  if (known !== undefined) return known;
  const status = await ask(path);
  if (status === null) return PAGE;
  const answer = toAnswer(status);
  if (cacheable(path)) cache.set(path, answer, now());
  return answer;
}
