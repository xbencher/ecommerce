import { SkipLink } from "@repo/ui";
import { ToastProvider } from "@repo/ui/toast";
import { palette } from "@repo/ui/tokens";
import type { Metadata, Viewport } from "next";
import type { ReactNode } from "react";

import { env } from "@/env";

import { bodyFont, displayFont } from "./fonts.ts";
import "./globals.css";

// The admin portal is never indexed: metadata, X-Robots-Tag header and Cloudflare Access all agree.
export const metadata: Metadata = {
  metadataBase: new URL(env.ADMIN_URL),
  title: { default: `${env.BRAND_NAME} Admin`, template: `%s · ${env.BRAND_NAME} Admin` },
  description: `Store administration for ${env.BRAND_NAME}.`,
  robots: { index: false, follow: false, nocache: true },
};

export const viewport: Viewport = {
  width: "device-width",
  initialScale: 1,
  themeColor: palette.ivory,
};

export default function RootLayout({ children }: Readonly<{ children: ReactNode }>): ReactNode {
  return (
    <html lang="en" className={`${displayFont.variable} ${bodyFont.variable}`}>
      <body className="min-h-dvh">
        <SkipLink />
        <ToastProvider>{children}</ToastProvider>
      </body>
    </html>
  );
}
