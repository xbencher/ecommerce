import { execFileSync } from "node:child_process";
import { randomBytes } from "node:crypto";

import { expect, type Page } from "@playwright/test";

/** Where the stack listens. 127.0.0.1, not localhost: the apps bind there in Compose. */
export const STOREFRONT = process.env["E2E_STOREFRONT_URL"] ?? "http://127.0.0.1:3000";
export const ADMIN = process.env["E2E_ADMIN_URL"] ?? "http://127.0.0.1:3001";

/** How to reach the stack's containers, e.g. "docker compose" (the default). */
function compose(): readonly string[] {
  return (process.env["E2E_COMPOSE"] ?? "docker compose").split(" ").filter((part) => part !== "");
}

function inApi(args: readonly string[], input: string): string {
  const [command, ...rest] = compose();
  if (command === undefined) throw new Error("E2E_COMPOSE is empty");
  return execFileSync(command, [...rest, "exec", "-T", "api", ...args], {
    input,
    encoding: "utf8",
    stdio: ["pipe", "pipe", "inherit"],
  });
}

export interface Admin {
  readonly email: string;
  readonly password: string;
}

/** A new Super Admin, made with the same CLI an operator uses on first install. */
export function bootstrapAdmin(): Admin {
  const tag = randomBytes(6).toString("hex");
  const admin = {
    email: `e2e-admin-${tag}@example.com`,
    password: `E2e ${randomBytes(12).toString("base64url")} staple`,
  };
  inApi(
    ["python", "-m", "commerce_api.auth.bootstrap", "--email", admin.email, "--name", "E2E Admin"],
    `${admin.password}\n`,
  );
  return admin;
}

/**
 * The current code for an authenticator secret. Computed by the API's own TOTP library in its
 * container, so the test needs no OTP code of its own; the secret goes over stdin, not argv.
 */
export function totpCode(secret: string): string {
  const script = "import sys, pyotp; print(pyotp.TOTP(sys.stdin.read().strip()).now())";
  return inApi(["python", "-c", script], secret).trim();
}

/**
 * Waits for the Cloudflare Turnstile check to pass. Local and CI stacks use Cloudflare's
 * always-pass test keys, so this only waits for the real widget to hand over its token.
 */
export async function passTurnstile(page: Page): Promise<void> {
  await expect(page.locator('input[name="cf-turnstile-response"]')).toHaveValue(/.+/, {
    timeout: 30_000,
  });
}
