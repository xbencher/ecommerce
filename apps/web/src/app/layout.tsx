import { SkipLink } from "@repo/ui";
import { palette } from "@repo/ui/tokens";
import type { Metadata, Viewport } from "next";
import type { ReactNode } from "react";

import { AnnouncementBar } from "@/components/announcement-bar";
import { ScrollReveal } from "@/components/scroll-reveal";
import { SiteFooter } from "@/components/site-footer";
import { SiteHeader } from "@/components/site-header";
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
  themeColor: palette.black,
};

export default function RootLayout({ children }: Readonly<{ children: ReactNode }>): ReactNode {
  return (
    <html lang="en-IN" className={`${displayFont.variable} ${bodyFont.variable}`}>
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
