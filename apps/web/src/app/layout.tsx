import { SkipLink } from "@repo/ui";
import { palette } from "@repo/ui/tokens";
import type { Metadata, Viewport } from "next";
import type { ReactNode } from "react";

import { AnnouncementBar } from "@/components/announcement-bar";
import { ScrollReveal } from "@/components/scroll-reveal";
import { SiteFooter } from "@/components/site-footer";
import { SiteHeader } from "@/components/site-header";
import { ThemeScript } from "@/components/theme-script";
import { env } from "@/env";

import { bodyFont, displayFont } from "./fonts.ts";
import "./globals.css";

export const metadata: Metadata = {
  metadataBase: new URL(env.SITE_URL),
  title: { default: env.BRAND_NAME, template: `%s · ${env.BRAND_NAME}` },
  description: `${env.BRAND_NAME} — bandanas, mufflers and handbags, ready to wear or made to order.`,
  openGraph: { siteName: env.BRAND_NAME, locale: "en_IN", type: "website" },
  twitter: { card: "summary_large_image" },
};

export const viewport: Viewport = {
  width: "device-width",
  initialScale: 1,
  themeColor: palette.white,
};

export default function RootLayout({ children }: Readonly<{ children: ReactNode }>): ReactNode {
  return (
    // The head script may change data-theme before React hydrates; that difference is expected.
    <html
      lang="en-IN"
      data-theme="light"
      className={`${displayFont.variable} ${bodyFont.variable}`}
      suppressHydrationWarning
    >
      <head>
        <ThemeScript />
      </head>
      <body className="flex min-h-dvh flex-col">
        <SkipLink />
        <AnnouncementBar />
        <SiteHeader />
        <div className="flex-1">{children}</div>
        <SiteFooter />
        <ScrollReveal />
      </body>
    </html>
  );
}
