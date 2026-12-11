import type { Metadata, Viewport } from "next";
import type { ReactNode } from "react";

import { env } from "@/env";

// The admin portal is never indexed: metadata, X-Robots-Tag header and Cloudflare Access all agree.
export const metadata: Metadata = {
  metadataBase: new URL(env.ADMIN_URL),
  title: { default: `${env.BRAND_NAME} Admin`, template: `%s · ${env.BRAND_NAME} Admin` },
  description: `Store administration for ${env.BRAND_NAME}.`,
  robots: { index: false, follow: false, nocache: true },
};

export const viewport: Viewport = { width: "device-width", initialScale: 1 };

export default function RootLayout({ children }: Readonly<{ children: ReactNode }>): ReactNode {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
