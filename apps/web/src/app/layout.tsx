import type { Metadata, Viewport } from "next";
import type { ReactNode } from "react";

import { env } from "@/env";

export const metadata: Metadata = {
  metadataBase: new URL(env.SITE_URL),
  title: { default: env.BRAND_NAME, template: `%s · ${env.BRAND_NAME}` },
  description: `${env.BRAND_NAME} — bandanas, mufflers and handbags, ready to wear or made to order.`,
  alternates: { canonical: "/" },
};

export const viewport: Viewport = { width: "device-width", initialScale: 1 };

export default function RootLayout({ children }: Readonly<{ children: ReactNode }>): ReactNode {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
