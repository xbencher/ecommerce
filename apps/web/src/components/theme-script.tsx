import type { ReactNode } from "react";

/**
 * Runs in <head> before the first paint, so a shopper who chose dark mode never sees a flash
 * of the light theme. The storefront's CSP allows inline scripts; the key must match
 * THEME_KEY in theme-toggle.tsx.
 */
const SCRIPT = `try{if(localStorage.getItem("genz-theme")==="dark")document.documentElement.dataset.theme="noir"}catch(e){}`;

export function ThemeScript(): ReactNode {
  return <script>{SCRIPT}</script>;
}
