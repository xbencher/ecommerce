import "server-only";

import { parseServerEnv, type ServerEnv } from "./env-schema.ts";

export const env: ServerEnv = parseServerEnv(process.env);
