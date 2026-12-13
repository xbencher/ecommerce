import { z } from "zod";

/**
 * Server-side environment contract for the admin portal. Parsed once at boot
 * (next.config.ts at build, instrumentation.ts at server start); any invalid
 * value aborts the process instead of running half-configured.
 */
const httpUrl = z.url({ protocol: /^https?$/, hostname: z.regexes.hostname });
// Cloudflare's documented test site keys: always pass, always block, or force a challenge.
const turnstileTestKey = /^[123]x0{20}AA$/;

export const serverEnvSchema = z
  .object({
    NODE_ENV: z.enum(["development", "test", "production"]),
    BRAND_NAME: z.string().trim().min(1).max(80),
    ADMIN_URL: httpUrl,
    API_INTERNAL_URL: httpUrl,
    TURNSTILE_SITE_KEY: z.string().regex(/^[0-9A-Za-z_-]{10,100}$/),
  })
  .superRefine((env, ctx) => {
    const isLocal = /^http:\/\/(localhost|127\.0\.0\.1)(:\d+)?\/?$/.test(env.ADMIN_URL);
    if (env.NODE_ENV === "production" && !env.ADMIN_URL.startsWith("https://") && !isLocal) {
      ctx.addIssue({
        code: "custom",
        path: ["ADMIN_URL"],
        message: "must use https in production",
      });
    }
    if (
      env.NODE_ENV === "production" &&
      !isLocal &&
      turnstileTestKey.test(env.TURNSTILE_SITE_KEY)
    ) {
      ctx.addIssue({
        code: "custom",
        path: ["TURNSTILE_SITE_KEY"],
        message: "is a Cloudflare test key; use the real site key in production",
      });
    }
  });

export type ServerEnv = z.infer<typeof serverEnvSchema>;

export function parseServerEnv(source: Readonly<Record<string, string | undefined>>): ServerEnv {
  const result = serverEnvSchema.safeParse(source);
  if (!result.success) {
    throw new Error(`Invalid environment configuration:\n${z.prettifyError(result.error)}`);
  }
  return result.data;
}

const localHost = /^(localhost|127\.0\.0\.1)$/;

/**
 * Hosts the browser loads images from directly, for the Content-Security-Policy (ADR 0019):
 * the public catalog media bucket and the endpoint presigned uploads and proofs are signed for.
 * Runtime only: the policy is written per request by proxy.ts.
 */
export const browserOriginsSchema = z
  .object({
    NODE_ENV: z.enum(["development", "test", "production"]),
    MEDIA_PUBLIC_BASE_URL: httpUrl,
    S3_PRESIGN_ENDPOINT_URL: httpUrl,
  })
  .superRefine((env, ctx) => {
    if (env.NODE_ENV !== "production") return;
    for (const key of [
      "MEDIA_PUBLIC_BASE_URL",
      "S3_PRESIGN_ENDPOINT_URL",
    ] satisfies (keyof typeof env)[]) {
      const url = new URL(env[key]);
      if (url.protocol !== "https:" && !localHost.test(url.hostname)) {
        ctx.addIssue({ code: "custom", path: [key], message: "must use https in production" });
      }
    }
  });

export type BrowserOrigins = z.infer<typeof browserOriginsSchema>;

export function parseBrowserOrigins(
  source: Readonly<Record<string, string | undefined>>,
): BrowserOrigins {
  const result = browserOriginsSchema.safeParse(source);
  if (!result.success) {
    throw new Error(`Invalid environment configuration:\n${z.prettifyError(result.error)}`);
  }
  return result.data;
}
