import { z } from "zod";

/**
 * Server-side environment contract for the admin portal. Parsed once at boot
 * (next.config.ts at build, instrumentation.ts at server start); any invalid
 * value aborts the process instead of running half-configured.
 */
const httpUrl = z.url({ protocol: /^https?$/, hostname: z.regexes.hostname });

export const serverEnvSchema = z
  .object({
    NODE_ENV: z.enum(["development", "test", "production"]),
    BRAND_NAME: z.string().trim().min(1).max(80),
    ADMIN_URL: httpUrl,
    API_INTERNAL_URL: httpUrl,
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
  });

export type ServerEnv = z.infer<typeof serverEnvSchema>;

export function parseServerEnv(source: Readonly<Record<string, string | undefined>>): ServerEnv {
  const result = serverEnvSchema.safeParse(source);
  if (!result.success) {
    throw new Error(`Invalid environment configuration:\n${z.prettifyError(result.error)}`);
  }
  return result.data;
}
