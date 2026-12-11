import "server-only";

import { cacheLife, cacheTag } from "next/cache";

const TIMEOUT_MS = 3000;
const MAX_BYTES = 5 * 1024 * 1024;
// The image renderer reads JPEG and PNG; other formats leave the card typographic.
const ACCEPTED = new Set(["image/jpeg", "image/png"]);

/**
 * A product photo as a data URL for the generated Open Graph card, or null when it cannot be
 * used (unreachable, slow, too large, unsupported format). Successes are cached under the
 * product's tag; failures only briefly, so a transient error does not stick.
 */
export async function ogPhoto(url: string, productId: string): Promise<string | null> {
  "use cache";
  cacheTag("catalog", `product:${productId}`);
  try {
    const parsed = new URL(url);
    if (parsed.protocol !== "https:" && parsed.protocol !== "http:") throw new Error("scheme");
    const response = await fetch(parsed, {
      redirect: "error",
      signal: AbortSignal.timeout(TIMEOUT_MS),
    });
    const type = (response.headers.get("content-type") ?? "").split(";")[0]?.trim() ?? "";
    const length = Number(response.headers.get("content-length") ?? "0");
    if (!response.ok || !ACCEPTED.has(type) || length > MAX_BYTES) throw new Error("unusable");
    const bytes = Buffer.from(await response.arrayBuffer());
    if (bytes.byteLength > MAX_BYTES) throw new Error("too large");
    cacheLife("catalog");
    return `data:${type};base64,${bytes.toString("base64")}`;
  } catch {
    cacheLife("minutes");
    return null;
  }
}
