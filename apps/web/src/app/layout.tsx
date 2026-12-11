import { SkipLink } from "@repo/ui";
import { ToastProvider } from "@repo/ui/toast";
import { palette } from "@repo/ui/tokens";
import type { Metadata, Viewport } from "next";
import type { ReactNode } from "react";

import { env } from "@/env";

import { bodyFont, displayFont } from "./fonts.ts";
import "./globals.css";

export const metadata: Metadata = {
  metadataBase: new URL(env.SITE_URL),
  title: { default: env.BRAND_NAME, template: `%s · ${env.BRAND_NAME}` },
  description: `${env.BRAND_NAME} — bandanas, mufflers and handbags, ready to wear or made to order.`,
  alternates: { canonical: "/" },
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
