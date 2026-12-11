import "server-only";

import {
  parseRuntimeSecrets,
  parseServerEnv,
  type RuntimeSecrets,
  type ServerEnv,
} from "./env-schema.ts";

export const env: ServerEnv = parseServerEnv(process.env);

let secrets: RuntimeSecrets | undefined;

/** Request-time secrets, validated on first use (and at boot by instrumentation.ts). */
export function runtimeSecrets(): RuntimeSecrets {
  secrets ??= parseRuntimeSecrets(process.env);
  return secrets;
}
