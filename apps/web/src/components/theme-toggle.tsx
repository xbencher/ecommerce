"use client";

import { useSyncExternalStore, type ReactNode } from "react";

/** localStorage key for the shopper's choice; the head script reads the same key. */
export const THEME_KEY = "genz-theme";

function isLight(): boolean {
  return document.documentElement.getAttribute("data-theme") === "light";
}

/** Follows the <html> data-theme attribute, whoever changes it. */
function subscribe(onChange: () => void): () => void {
  const observer = new MutationObserver(onChange);
  observer.observe(document.documentElement, { attributeFilter: ["data-theme"] });
  return () => {
    observer.disconnect();
  };
}

/**
 * Switches the whole page between the default dark theme and light mode, and remembers the
 * choice in this browser. The icons follow `[data-theme]` through CSS, so the server render
 * and the first client render always match.
 */
export function ThemeToggle(): ReactNode {
  const light = useSyncExternalStore(subscribe, isLight, () => false);

  function toggle(): void {
    const next = !isLight();
    if (next) document.documentElement.setAttribute("data-theme", "light");
    else document.documentElement.removeAttribute("data-theme");
    try {
      localStorage.setItem(THEME_KEY, next ? "light" : "dark");
    } catch {
      // Storage can be off (private mode): the switch still works for this page.
    }
  }

  return (
    <button
      type="button"
      onClick={toggle}
      aria-pressed={light}
      className="inline-flex size-9 cursor-pointer items-center justify-center rounded-full bg-transparent text-fg transition-colors duration-fast ease-standard hover:text-primary"
    >
      <span className="sr-only">Light mode</span>
      {/* Moon in dark mode, sun in light mode. */}
      <svg aria-hidden="true" viewBox="0 0 24 24" className="size-5 light:hidden">
        <path
          d="M20 14.5A8 8 0 0 1 9.5 4a8 8 0 1 0 10.5 10.5Z"
          fill="none"
          stroke="currentColor"
          strokeWidth="1.6"
          strokeLinejoin="round"
        />
      </svg>
      <svg aria-hidden="true" viewBox="0 0 24 24" className="hidden size-5 light:block">
        <circle cx="12" cy="12" r="4" fill="none" stroke="currentColor" strokeWidth="1.6" />
        <path
          d="M12 2.5v2M12 19.5v2M2.5 12h2M19.5 12h2M5.3 5.3l1.4 1.4M17.3 17.3l1.4 1.4M5.3 18.7l1.4-1.4M17.3 6.7l1.4-1.4"
          stroke="currentColor"
          strokeWidth="1.6"
          strokeLinecap="round"
        />
      </svg>
    </button>
  );
}
