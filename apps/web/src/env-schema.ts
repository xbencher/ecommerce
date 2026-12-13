import { z } from "zod";

/**
 * Server-side environment contract for the storefront. Parsed once at boot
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
    SITE_URL: httpUrl,
    API_INTERNAL_URL: httpUrl,
    TURNSTILE_SITE_KEY: z.string().regex(/^[0-9A-Za-z_-]{10,100}$/),
  })
  .superRefine((env, ctx) => {
    const isLocal = /^http:\/\/(localhost|127\.0\.0\.1)(:\d+)?\/?$/.test(env.SITE_URL);
    if (env.NODE_ENV === "production" && !env.SITE_URL.startsWith("https://") && !isLocal) {
      ctx.addIssue({ code: "custom", path: ["SITE_URL"], message: "must use https in production" });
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

/**
 * Secrets the server needs only while handling requests. Kept out of `serverEnvSchema`, which
 * is also parsed during `next build`, so no secret is ever required (or baked) at build time.
 * Checked at boot by instrumentation.ts and read lazily via `runtimeSecrets()`.
 */
export const runtimeSecretsSchema = z
  .object({
    // Shared with the worker, which signs catalog revalidation webhooks with it.
    REVALIDATE_SECRET: z.string().min(32).max(256),
    // Set only while rotating: the secret being retired, still accepted
    // (docs/runbooks/operations.md).
    REVALIDATE_SECRET_PREVIOUS: z.preprocess(
      (value) => (value === "" ? undefined : value),
      z.string().min(32).max(256).optional(),
    ),
  })
  .refine((value) => value.REVALIDATE_SECRET_PREVIOUS !== value.REVALIDATE_SECRET, {
    error: "REVALIDATE_SECRET_PREVIOUS must differ from REVALIDATE_SECRET",
    path: ["REVALIDATE_SECRET_PREVIOUS"],
  });

export type RuntimeSecrets = z.infer<typeof runtimeSecretsSchema>;

export function parseRuntimeSecrets(
  source: Readonly<Record<string, string | undefined>>,
): RuntimeSecrets {
  const result = runtimeSecretsSchema.safeParse(source);
  if (!result.success) {
    throw new Error(`Invalid environment configuration:\n${z.prettifyError(result.error)}`);
  }
  return result.data;
}

const localHost = /^(localhost|127\.0\.0\.1)$/;

/**
 * Hosts the browser loads images from directly, for the Content-Security-Policy (ADR 0019):
 * the public catalog media bucket and the endpoint presigned upload previews are signed for.
 * Runtime only, like the secrets: the policy is written per request by proxy.ts.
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
