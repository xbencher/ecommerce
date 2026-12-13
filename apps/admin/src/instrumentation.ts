import { parseBrowserOrigins, parseServerEnv } from "./env-schema.ts";

/** Runs once when the server boots: crash early on invalid configuration. */
export function register(): void {
  parseServerEnv(process.env);
  parseBrowserOrigins(process.env);
}
