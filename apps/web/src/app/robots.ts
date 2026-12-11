import type { MetadataRoute } from "next";

import { env } from "@/env";
import { absolute } from "@/lib/seo";

/** Everything public is crawlable; accounts and API endpoints are not. */
export default function robots(): MetadataRoute.Robots {
  return {
    rules: [{ userAgent: "*", allow: "/", disallow: ["/account", "/api/", "/styleguide"] }],
    sitemap: absolute(env.SITE_URL, "/sitemap.xml"),
    host: env.SITE_URL,
  };
}
