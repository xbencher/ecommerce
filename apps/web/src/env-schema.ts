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
export const runtimeSecretsSchema = z.object({
  // Shared with the worker, which signs catalog revalidation webhooks with it.
  REVALIDATE_SECRET: z.string().min(32).max(256),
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
