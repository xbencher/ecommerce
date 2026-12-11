import { isIP } from "node:net";

/** The end user behind a request, forwarded to the API for rate limits, audit and lockout. */
export interface ClientContext {
  readonly ip: string | undefined;
  readonly userAgent: string | undefined;
  readonly requestId: string | undefined;
}

interface HeaderSource {
  get(name: string): string | null;
}

const REQUEST_ID = /^[A-Za-z0-9-]{8,64}$/;

/**
 * Cloudflare sets CF-Connecting-IP and overwrites any client-supplied value; behind the
 * tunnel it is the only trustworthy source. Without it (local development) fall back to the
 * first X-Forwarded-For hop. Anything that is not a literal IP is dropped.
 */
export function clientContextFrom(headers: HeaderSource): ClientContext {
  const forwarded = headers.get("x-forwarded-for")?.split(",")[0]?.trim();
  const candidate = headers.get("cf-connecting-ip")?.trim() ?? forwarded;
  const requestId = headers.get("x-request-id") ?? undefined;
  return {
    ip: candidate !== undefined && isIP(candidate) !== 0 ? candidate : undefined,
    userAgent: headers.get("user-agent")?.slice(0, 512) ?? undefined,
    requestId: requestId !== undefined && REQUEST_ID.test(requestId) ? requestId : undefined,
  };
}

export function forwardedHeaders(context: ClientContext): Record<string, string> {
  const result: Record<string, string> = {};
  if (context.ip !== undefined) result["X-Forwarded-For"] = context.ip;
  if (context.userAgent !== undefined) result["User-Agent"] = context.userAgent;
  if (context.requestId !== undefined) result["X-Request-ID"] = context.requestId;
  return result;
}
