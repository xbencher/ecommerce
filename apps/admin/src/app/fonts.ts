import { Cormorant_Garamond, Inter } from "next/font/google";

// Self-hosted at build time by next/font: no runtime request to Google, subset to Latin,
// `swap` so text is never invisible. Exposed as CSS variables consumed by the design tokens.
export const displayFont = Cormorant_Garamond({
  subsets: ["latin"],
  weight: ["400", "500", "600"],
  display: "swap",
  variable: "--font-cormorant",
});

export const bodyFont = Inter({
  subsets: ["latin"],
  display: "swap",
  variable: "--font-inter",
});
