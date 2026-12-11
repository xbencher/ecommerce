export type Realm = "customer" | "admin";

/** Per-app auth wiring, built once from each app's validated environment. */
export interface AuthConfig {
  readonly realm: Realm;
  /** The app's public origin: decides cookie security attributes. */
  readonly appUrl: URL;
  /** The API's private address; only the Next.js server ever calls it. */
  readonly apiUrl: URL;
}

export interface CookieNames {
  readonly access: string;
  readonly refresh: string;
  readonly csrf: string;
  readonly pending: string;
}

/**
 * Over HTTPS every cookie uses the `__Host-` prefix: the browser then insists on Secure,
 * Path=/ and no Domain, so no sibling subdomain can plant or read it. Names also carry the
 * realm because cookies ignore ports, and in development both apps share `localhost`.
 */
export function cookieNames(config: Pick<AuthConfig, "realm" | "appUrl">): CookieNames {
  const prefix = isSecure(config.appUrl) ? "__Host-" : "";
  const realm = config.realm === "admin" ? "a" : "c";
  return {
    access: `${prefix}${realm}_at`,
    refresh: `${prefix}${realm}_rt`,
    csrf: `${prefix}${realm}_csrf`,
    pending: `${prefix}${realm}_pending`,
  };
}

export function isSecure(appUrl: URL): boolean {
  return appUrl.protocol === "https:";
}

export interface CookieOptions {
  readonly httpOnly: true;
  readonly secure: boolean;
  readonly sameSite: "lax";
  readonly path: "/";
  readonly maxAge?: number;
}

/** httpOnly + SameSite=Lax for every auth cookie; JavaScript never sees a token. */
export function cookieOptions(appUrl: URL, maxAgeSeconds?: number): CookieOptions {
  const base = { httpOnly: true, secure: isSecure(appUrl), sameSite: "lax", path: "/" } as const;
  return maxAgeSeconds === undefined ? base : { ...base, maxAge: Math.max(0, maxAgeSeconds) };
}

/** Expire the access cookie a little early so the proxy refreshes before the API refuses. */
export const ACCESS_COOKIE_SKEW_SECONDS = 30;

export function secondsUntil(isoTimestamp: string, now: Date = new Date()): number {
  return Math.floor((Date.parse(isoTimestamp) - now.getTime()) / 1000);
}
