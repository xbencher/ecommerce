import "server-only";

import type { AuthConfig } from "@repo/auth";

import { env } from "@/env";

import { adminAuth } from "./auth-config.ts";

export const authConfig: AuthConfig = adminAuth(env);
