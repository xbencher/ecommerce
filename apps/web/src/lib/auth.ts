import "server-only";

import type { AuthConfig } from "@repo/auth";

import { env } from "@/env";

import { storefrontAuth } from "./auth-config.ts";

export const authConfig: AuthConfig = storefrontAuth(env);
