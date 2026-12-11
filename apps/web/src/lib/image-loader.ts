import type { ImageLoaderProps } from "next/image";

/**
 * Cloudflare Image Transformations: the zone serving the storefront resizes and re-encodes
 * (AVIF/WebP, by Accept header) the R2 original on first request and caches the result at the
 * edge. Only enabled with IMAGE_CDN=cloudflare (next.config.ts); the R2 media host must be an
 * allowed origin in the zone's transformation settings.
 */
export default function cloudflareLoader({ src, width, quality }: ImageLoaderProps): string {
  const options = [`width=${String(width)}`, `quality=${String(quality ?? 75)}`, "format=auto"];
  return `/cdn-cgi/image/${options.join(",")}/${src}`;
}
