import { Anton, Inter } from "next/font/google";

// Self-hosted at build time by next/font: no runtime request to Google, subset to Latin,
// `swap` so text is never invisible. Exposed as CSS variables consumed by globals.css.
export const displayFont = Anton({
  subsets: ["latin"],
  weight: "400",
  display: "swap",
  variable: "--font-anton",
});

export const bodyFont = Inter({
  subsets: ["latin"],
  display: "swap",
  variable: "--font-inter",
});
