import type { ReactNode } from "react";

/**
 * Runs in <head> before the first paint, so a shopper who chose light mode never sees a flash
 * of the dark theme. The storefront's CSP allows inline scripts; the key must match
 * THEME_KEY in theme-toggle.tsx.
 */
const SCRIPT = `try{if(localStorage.getItem("genz-theme")==="light")document.documentElement.dataset.theme="light"}catch(e){}`;

export function ThemeScript(): ReactNode {
  return <script>{SCRIPT}</script>;
}
