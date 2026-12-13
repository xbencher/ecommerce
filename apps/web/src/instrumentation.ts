import { parseBrowserOrigins, parseRuntimeSecrets, parseServerEnv } from "./env-schema.ts";

/** Runs once when the server boots: crash early on invalid configuration. */
export function register(): void {
  parseServerEnv(process.env);
  parseRuntimeSecrets(process.env);
  parseBrowserOrigins(process.env);
}
