import type { UrlObject } from "node:url";

/**
 * A storefront path from the API (or built from one) as a link target. Catalog paths are
 * data, not known routes, so they go to <Link> as URL objects rather than typed routes.
 */
export function storefrontHref(path: string): UrlObject {
  const url = new URL(path, "https://storefront.invalid");
  return { pathname: url.pathname, search: url.search };
}

/**
 * A same-site path for a redirect, or null. Redirect targets come from the API, but a value
 * like `//host` or `/\host` would leave the site, so only plain absolute paths pass.
 */
export function localPath(path: string): string | null {
  if (!path.startsWith("/") || path.startsWith("//") || path.includes("\\")) return null;
  const url = new URL(path, "https://storefront.invalid");
  return url.origin === "https://storefront.invalid" ? `${url.pathname}${url.search}` : null;
}

/**
 * Where to go after signing in: a same-site `next` path (e.g. back to the customizer), else
 * the account page. Sign-in pages themselves are never a destination.
 */
export function afterSignIn(next: unknown): string {
  const path = typeof next === "string" ? localPath(next) : null;
  if (path === null || path.startsWith("/account/login")) return "/account";
  return path;
}

/** An absolute URL on this site, typed as one (redirects to catalog paths take this form). */
export function onSite(siteUrl: string, path: string): `${string}:${string}` {
  const url = new URL(path, siteUrl);
  return `${url.protocol.slice(0, -1)}:${url.href.slice(url.protocol.length)}`;
}
